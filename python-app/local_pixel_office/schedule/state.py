"""스케줄 last-run 상태 / Persist last-run timestamps for schedule jobs."""

from __future__ import annotations

import json
import time
from pathlib import Path

from local_pixel_office.constants import APP_DATA_DIR
from local_pixel_office.persistence import ensure_private_dir, write_text_atomically

SCHEDULE_STATE_FILE = APP_DATA_DIR / "schedule_state.json"


def _load_raw() -> dict[str, float]:
    """상태 파일 로드 / Load last-run map."""
    if not SCHEDULE_STATE_FILE.exists():
        return {}
    try:
        data = json.loads(SCHEDULE_STATE_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError, TypeError, ValueError):
        return {}
    raw = data.get("last_run", {})
    if not isinstance(raw, dict):
        return {}
    result: dict[str, float] = {}
    for key, value in raw.items():
        try:
            result[str(key)] = float(value)
        except (TypeError, ValueError):
            continue
    return result


def get_last_run(job_id: str) -> float:
    """작업 last-run epoch / Last run unix time for job (0 if never)."""
    return float(_load_raw().get(str(job_id), 0.0) or 0.0)


def mark_job_run(job_id: str, *, when: float | None = None) -> None:
    """작업 실행 시각 기록 / Record last-run time for a job."""
    ensure_private_dir(APP_DATA_DIR, mode=0o700)
    payload = _load_raw()
    payload[str(job_id)] = float(when if when is not None else time.time())
    write_text_atomically(
        SCHEDULE_STATE_FILE,
        json.dumps({"last_run": payload}, indent=2),
        mode=0o600,
    )
