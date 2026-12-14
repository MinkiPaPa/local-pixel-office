"""백그라운드 asyncio 루프 / Background asyncio event loop runner."""

from __future__ import annotations

import asyncio
import concurrent.futures
import threading
from collections.abc import Coroutine
from typing import Any, TypeVar

T = TypeVar("T")


class AsyncRunner:
    """단일 백그라운드 이벤트 루프 / Single background asyncio event loop."""

    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._start_lock = threading.Lock()

    def _run_loop(self) -> None:
        """이벤트 루프 스레드 진입점 / Event loop thread entrypoint."""
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._ready.set()
        self._loop.run_forever()

    def ensure_started(self) -> None:
        """백그라운드 루프 시작 / Start background loop if needed."""
        if self._thread is not None:
            return
        with self._start_lock:
            if self._thread is not None:
                return
            self._thread = threading.Thread(
                target=self._run_loop,
                name="mcp-async-runner",
                daemon=True,
            )
            self._thread.start()
            self._ready.wait()

    def run(self, coro: Coroutine[Any, Any, T], timeout: float | None = None) -> T:
        """코루틴을 백그라운드 루프에서 실행 / Run coroutine on background loop."""
        self.ensure_started()
        if self._loop is None:
            raise RuntimeError("Async runner loop is not available.")
        task_box: list[asyncio.Task[T] | None] = [None]
        started = threading.Event()

        async def _tracked() -> T:
            """실행 중 Task를 잡아 타임아웃 시 cancel / Capture Task so timeout can cancel it."""
            current = asyncio.current_task()
            task_box[0] = current  # type: ignore[assignment]
            started.set()
            return await coro

        future = asyncio.run_coroutine_threadsafe(_tracked(), self._loop)
        if timeout is not None:
            # Task 캡처 전에 타임아웃이 나면 future.cancel만 호출되는 레이스를 줄인다
            # Wait briefly so timeout cancel can hit the asyncio.Task, not only the Future
            started.wait(timeout=min(1.0, max(timeout, 0.05)))
        try:
            return future.result(timeout=timeout)
        except TimeoutError:
            self._cancel_running(future, task_box[0])
            if task_box[0] is None:
                started.wait(timeout=0.2)
                self._cancel_running(future, task_box[0])
            raise

    def _cancel_running(
        self,
        future: concurrent.futures.Future[T],
        task: asyncio.Task[T] | None,
    ) -> None:
        """실행 중 코루틴 취소 / Cancel the in-flight asyncio task after a wait timeout."""
        loop = self._loop
        if loop is None:
            return

        def _cancel() -> None:
            if task is not None and not task.done():
                task.cancel()
            elif not future.done():
                future.cancel()

        try:
            loop.call_soon_threadsafe(_cancel)
        except RuntimeError:
            return
        try:
            future.result(timeout=1.0)
        except (TimeoutError, asyncio.CancelledError, concurrent.futures.CancelledError):
            pass
        except Exception:
            pass

    def submit(self, coro: Coroutine[Any, Any, T]) -> concurrent.futures.Future[T]:
        """대기 없이 코루틴을 큐에 넣는다 / Enqueue a coroutine without blocking the caller."""
        self.ensure_started()
        if self._loop is None:
            raise RuntimeError("Async runner loop is not available.")
        return asyncio.run_coroutine_threadsafe(coro, self._loop)

    def is_loop_alive(self) -> bool:
        """백그라운드 루프 스레드 생존 여부 / Whether the runner thread is still alive."""
        thread = self._thread
        return thread is not None and thread.is_alive()

    def shutdown(self) -> None:
        """이벤트 루프 종료 / Stop background event loop."""
        if self._loop is None:
            return
        try:
            self._loop.call_soon_threadsafe(self._loop.stop)
        except RuntimeError:
            pass
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            # join 실패 시 두 번째 루프를 띄우지 않음 / Keep refs if the loop thread is still alive
            if self._thread.is_alive():
                return
        self._loop = None
        self._thread = None
        self._ready.clear()


mcp_async_runner = AsyncRunner()
