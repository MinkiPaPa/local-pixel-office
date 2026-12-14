"""Ollama API 클라이언트 / Ollama API client."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Generator
from dataclasses import dataclass
from typing import Any

import requests

from local_pixel_office.constants import (
    DEFAULT_OLLAMA_HOST,
    OLLAMA_CONNECT_TIMEOUT_SEC,
    OLLAMA_STREAM_TIMEOUT_SEC,
)
from local_pixel_office.ollama_host import resolve_ollama_client_host


class OllamaRequestError(RuntimeError):
    """Ollama HTTP 요청 실패 / Raised when an Ollama HTTP request fails."""


@dataclass
class OllamaModel:
    """Ollama 모델 정보 / Ollama model info."""

    name: str
    size: int | None = None
    modified_at: str | None = None
    capabilities: list[str] | None = None


def _merge_tool_arguments(previous: Any, incoming: Any) -> Any:
    """tool 인자 델타 병합 / Merge streamed tool-call argument fragments."""
    if incoming is None:
        return previous
    if previous in (None, "", {}):
        return incoming
    if isinstance(previous, dict) and isinstance(incoming, dict):
        merged = dict(previous)
        merged.update(incoming)
        return merged
    if isinstance(incoming, str) and isinstance(previous, str):
        if incoming.startswith(previous):
            return incoming
        return previous + incoming
    return incoming


def _merge_tool_calls(previous: Any, incoming: Any) -> list[Any]:
    """스트리밍 tool_calls 병합 / Merge streamed tool_calls by index instead of last-chunk wins."""
    if not isinstance(incoming, list) or not incoming:
        return list(previous) if isinstance(previous, list) else []
    merged: list[Any] = (
        [dict(item) if isinstance(item, dict) else item for item in previous]
        if isinstance(previous, list)
        else []
    )
    for index, call in enumerate(incoming):
        if not isinstance(call, dict):
            if index >= len(merged):
                merged.append(call)
            continue
        if index >= len(merged) or not isinstance(merged[index], dict):
            merged.append(dict(call))
            continue
        dest = dict(merged[index])
        if call.get("id"):
            dest["id"] = call["id"]
        if call.get("type"):
            dest["type"] = call["type"]
        src_fn = call.get("function")
        if isinstance(src_fn, dict):
            dest_fn = dict(dest.get("function") or {})
            incoming_name = src_fn.get("name")
            if incoming_name:
                prev_name = str(dest_fn.get("name") or "")
                next_name = str(incoming_name)
                dest_fn["name"] = (
                    next_name if next_name.startswith(prev_name) else prev_name + next_name
                )
            if "arguments" in src_fn:
                dest_fn["arguments"] = _merge_tool_arguments(
                    dest_fn.get("arguments"), src_fn.get("arguments")
                )
            dest["function"] = dest_fn
        merged[index] = dest
    return merged


def _merge_stream_message(base: dict[str, Any], chunk: dict[str, Any]) -> dict[str, Any]:
    """스트리밍 청크 병합 / Merge streamed assistant message chunks."""
    merged = dict(base)
    if chunk.get("role"):
        merged["role"] = chunk["role"]
    content = chunk.get("content")
    if content:
        merged["content"] = f"{merged.get('content', '')}{content}"
    if chunk.get("tool_calls"):
        merged["tool_calls"] = _merge_tool_calls(merged.get("tool_calls"), chunk.get("tool_calls"))
    return merged


class OllamaClient:
    """Ollama REST API 래퍼 / Ollama REST API wrapper."""

    def __init__(
        self,
        host: str = DEFAULT_OLLAMA_HOST,
        *,
        allow_remote: bool = False,
    ) -> None:
        self.host = resolve_ollama_client_host(host, allow_remote=allow_remote).rstrip("/")
        self._inflight_lock = threading.Lock()
        self._inflight_response: requests.Response | None = None

    def _url(self, path: str) -> str:
        return f"{self.host}{path}"

    def _assert_runtime_safe(self, response: requests.Response | None = None) -> None:
        """원격 호스트 DNS·peer 재검증 / Re-check remote Ollama DNS and peer."""
        from local_pixel_office.ollama_host import assert_ollama_runtime_safe

        error = assert_ollama_runtime_safe(self.host, response)
        if error:
            if response is not None:
                response.close()
            raise OllamaRequestError(error)

    def _set_inflight(self, response: requests.Response | None) -> None:
        """진행 중 HTTP 응답 추적 / Track the active HTTP response for cancellation."""
        with self._inflight_lock:
            self._inflight_response = response

    def cancel_inflight(self) -> None:
        """진행 중 Ollama 요청 중단 / Abort the active Ollama HTTP request."""
        with self._inflight_lock:
            response = self._inflight_response
            self._inflight_response = None
        if response is not None:
            response.close()

    def _request_tags(self) -> requests.Response:
        """태그 목록 GET (취소 추적) / GET /api/tags and register inflight for cancel."""
        self._assert_runtime_safe()
        response = requests.get(
            self._url("/api/tags"),
            timeout=OLLAMA_CONNECT_TIMEOUT_SEC,
            stream=True,
        )
        self._set_inflight(response)
        try:
            self._assert_runtime_safe(response)
            return response
        except Exception:
            # 런타임 검사 실패 시 추적 해제 / Drop inflight if runtime checks close the socket
            self._set_inflight(None)
            raise

    def is_available(self) -> bool:
        """Ollama 서버 연결 확인 / Check Ollama server connectivity."""
        response: requests.Response | None = None
        try:
            response = self._request_tags()
            return response.status_code == 200
        except (requests.RequestException, OllamaRequestError):
            return False
        finally:
            if response is not None:
                response.close()
            self._set_inflight(None)

    def list_models(self) -> list[OllamaModel]:
        """설치된 모델 목록 조회 / List installed models."""
        response: requests.Response | None = None
        try:
            response = self._request_tags()
            response.raise_for_status()
            models: list[OllamaModel] = []
            for item in response.json().get("models", []):
                raw_capabilities = item.get("capabilities")
                capabilities = (
                    [str(capability) for capability in raw_capabilities]
                    if isinstance(raw_capabilities, list)
                    else None
                )
                models.append(
                    OllamaModel(
                        name=item.get("name", ""),
                        size=item.get("size"),
                        modified_at=item.get("modified_at"),
                        capabilities=capabilities,
                    )
                )
            return [m for m in models if m.name]
        except (requests.RequestException, OllamaRequestError):
            return []
        finally:
            if response is not None:
                response.close()
            self._set_inflight(None)

    def _stream_chat_payload(
        self,
        payload: dict[str, Any],
        should_cancel: Callable[[], bool] | None = None,
        on_token: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        """스트리밍 chat API 응답 수집 / Collect one assistant message via streaming API."""
        if should_cancel and should_cancel():
            return {"role": "assistant", "content": ""}
        self._assert_runtime_safe()
        response = requests.post(
            self._url("/api/chat"),
            json=payload,
            stream=True,
            timeout=(OLLAMA_CONNECT_TIMEOUT_SEC, OLLAMA_STREAM_TIMEOUT_SEC),
        )
        self._set_inflight(response)
        self._assert_runtime_safe(response)
        message: dict[str, Any] = {"role": "assistant", "content": ""}
        emitted_len = 0
        try:
            response.raise_for_status()
            for line in response.iter_lines(decode_unicode=True):
                if should_cancel and should_cancel():
                    break
                if not line:
                    continue
                try:
                    data = json.loads(line)
                except json.JSONDecodeError:
                    continue
                chunk = data.get("message", {})
                if isinstance(chunk, dict):
                    message = _merge_stream_message(message, chunk)
                    if on_token:
                        current = str(message.get("content", "") or "")
                        if len(current) > emitted_len:
                            on_token(current[emitted_len:])
                            emitted_len = len(current)
                if data.get("done"):
                    break
        except requests.RequestException as exc:
            if should_cancel and should_cancel():
                return {"role": "assistant", "content": ""}
            raise OllamaRequestError(str(exc)) from exc
        finally:
            response.close()
            self._set_inflight(None)
        return message

    def chat_message(
        self,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        should_cancel: Callable[[], bool] | None = None,
        on_token: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        """단일 assistant 메시지 반환 / Return one assistant message (with optional tools)."""
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": True,
            "think": False,
        }
        if tools:
            payload["tools"] = tools
        message = self._stream_chat_payload(
            payload,
            should_cancel=should_cancel,
            on_token=on_token,
        )
        if not isinstance(message, dict):
            return {"role": "assistant", "content": ""}
        return message

    def chat_stream(
        self,
        model: str,
        messages: list[dict[str, Any]],
        should_cancel: Callable[[], bool] | None = None,
    ) -> Generator[str, None, None]:
        """스트리밍 채팅 / Streaming chat completion."""
        payload = {
            "model": model,
            "messages": messages,
            "stream": True,
            "think": False,
        }
        if should_cancel and should_cancel():
            return
        self._assert_runtime_safe()
        response = requests.post(
            self._url("/api/chat"),
            json=payload,
            stream=True,
            timeout=(OLLAMA_CONNECT_TIMEOUT_SEC, OLLAMA_STREAM_TIMEOUT_SEC),
        )
        self._set_inflight(response)
        self._assert_runtime_safe(response)
        try:
            response.raise_for_status()
            for line in response.iter_lines(decode_unicode=True):
                if should_cancel and should_cancel():
                    break
                if not line:
                    continue
                try:
                    data = json.loads(line)
                except json.JSONDecodeError:
                    continue
                message = data.get("message", {})
                content = message.get("content", "")
                if content:
                    yield content
                if data.get("done"):
                    break
        except requests.RequestException as exc:
            if should_cancel and should_cancel():
                return
            raise OllamaRequestError(str(exc)) from exc
        finally:
            response.close()
            self._set_inflight(None)

    def chat(
        self,
        model: str,
        messages: list[dict[str, Any]],
        on_token: Callable[[str], None] | None = None,
        should_cancel: Callable[[], bool] | None = None,
    ) -> str:
        """단일 응답 채팅 / Non-streaming chat completion."""
        if on_token:
            chunks: list[str] = []
            for token in self.chat_stream(model, messages, should_cancel=should_cancel):
                chunks.append(token)
                on_token(token)
            return "".join(chunks)
        message = self.chat_message(model, messages, should_cancel=should_cancel)
        return str(message.get("content", "") or "")

    def embed(self, model: str, text: str) -> list[float]:
        """텍스트 임베딩 / Create text embedding via Ollama."""
        if not text.strip():
            return []
        response: requests.Response | None = None
        try:
            self._assert_runtime_safe()
            response = requests.post(
                self._url("/api/embeddings"),
                json={"model": model, "prompt": text},
                timeout=(OLLAMA_CONNECT_TIMEOUT_SEC, OLLAMA_STREAM_TIMEOUT_SEC),
                stream=True,
            )
            self._set_inflight(response)
            self._assert_runtime_safe(response)
            response.raise_for_status()
            data = response.json()
            embedding = data.get("embedding", [])
            return [float(v) for v in embedding]
        except (requests.RequestException, TypeError, ValueError, OllamaRequestError):
            return []
        finally:
            if response is not None:
                response.close()
            self._set_inflight(None)

    def list_embed_models(self) -> list[str]:
        """임베딩 가능 모델 후보 / List models that may support embeddings."""
        names = [m.name for m in self.list_models()]
        preferred = [n for n in names if "embed" in n.lower()]
        return preferred + [n for n in names if n not in preferred]

    @staticmethod
    def _is_chat_model(model: OllamaModel) -> bool:
        """채팅 가능 모델 여부 / Whether the model supports chat completion."""
        if model.capabilities:
            capabilities = {capability.lower() for capability in model.capabilities}
            if "completion" in capabilities:
                return True
            if "embedding" in capabilities and "completion" not in capabilities:
                return False
        return "embed" not in model.name.lower()

    def list_chat_models(self) -> list[str]:
        """채팅용 모델 목록 / List models suitable for chat completion."""
        models = self.list_models()
        chat = [model.name for model in models if self._is_chat_model(model)]
        return chat if chat else [model.name for model in models]

    def show_model(self, model: str) -> dict[str, Any]:
        """모델 상세 조회 / Fetch model details from Ollama."""
        self._assert_runtime_safe()
        response = requests.post(
            self._url("/api/show"),
            json={"model": model},
            timeout=OLLAMA_CONNECT_TIMEOUT_SEC,
        )
        self._assert_runtime_safe(response)
        response.raise_for_status()
        data = response.json()
        return data if isinstance(data, dict) else {}

    def model_supports_vision(self, model: str) -> bool:
        """비전(이미지) 지원 여부 / Whether the model supports image input."""
        from local_pixel_office.ollama_vision import model_name_suggests_vision

        name = model.strip()
        if not name:
            return False
        try:
            data = self.show_model(name)
            capabilities = data.get("capabilities")
            if isinstance(capabilities, list) and capabilities:
                return any(str(capability).lower() == "vision" for capability in capabilities)
        except requests.RequestException:
            pass
        return model_name_suggests_vision(name)
