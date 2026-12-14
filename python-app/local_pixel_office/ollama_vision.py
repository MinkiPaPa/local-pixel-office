"""Ollama 비전 모델 판별 / Ollama vision model detection."""

from __future__ import annotations

from local_pixel_office.constants import OLLAMA_VISION_MODEL_NAME_HINTS
from local_pixel_office.ollama_client import OllamaClient


def model_name_suggests_vision(model: str) -> bool:
    """모델명 힌트로 비전 지원 추정 / Guess vision support from model name."""
    lowered = model.lower()
    return any(hint in lowered for hint in OLLAMA_VISION_MODEL_NAME_HINTS)


def vision_unsupported_message(model: str) -> str:
    """이미지 미지원 안내 메시지 / User-facing message when vision is unsupported."""
    return (
        f"선택한 모델「{model}」은(는) 이미지 처리를 지원하지 않습니다.\n\n"
        "llava, llama3.2-vision, gemma4 등 비전 모델로 변경하거나, "
        "이미지 첨부를 제거한 뒤 다시 전송해 주세요."
    )


def image_attachment_validation_error(
    client: OllamaClient,
    model: str,
    has_images: bool,
) -> str | None:
    """이미지 첨부 가능 여부 검사 / Validate image attachments for the selected model."""
    if not has_images:
        return None
    selected = model.strip()
    if not selected:
        return "모델이 선택되지 않았습니다."
    if client.model_supports_vision(selected):
        return None
    return vision_unsupported_message(selected)
