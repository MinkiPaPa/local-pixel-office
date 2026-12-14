"""RAG 감시 폴더 동기화 / Watch-folder sync helpers for RAG indexing."""

from __future__ import annotations

from pathlib import Path

from local_pixel_office.constants import (
    RAG_EMBED_MAX_CHARS,
    RAG_INGEST_EXTENSIONS,
    RAG_INGEST_SKIP_DIR_NAMES,
    RAG_LARGE_TEXT_CHARS,
)
from local_pixel_office.rag.ingest import collect_files, ingest_skip_reason, is_ingestible_file
from local_pixel_office.rag.store import RagStore


def normalize_watch_folder(raw: str | Path | None) -> Path | None:
    """감시 폴더 정규화 / Resolve watch folder or return None if invalid."""
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    try:
        path = Path(text).expanduser().resolve()
    except OSError:
        return None
    if not path.is_dir():
        return None
    return path


def indexed_sources_under_folder(store: RagStore, root: Path) -> list[str]:
    """폴더 아래 인덱스 소스 / Indexed absolute sources under watch folder."""
    root_resolved = root.resolve()
    matched: list[str] = []
    for source in store.index.sources():
        try:
            source_path = Path(source).resolve()
            source_path.relative_to(root_resolved)
        except (OSError, ValueError):
            continue
        matched.append(str(source_path))
    return matched


def watch_folder_sync_plan(
    store: RagStore,
    root: Path,
) -> tuple[list[Path], list[str], list[Path]]:
    """추가·삭제 계획 / Plan files to ingest, remove, and brand-new adds."""
    root_resolved = root.resolve()
    on_disk = {str(path): path for path in collect_files([root_resolved])}
    indexed = set(indexed_sources_under_folder(store, root_resolved))

    to_remove = sorted(indexed - set(on_disk.keys()))
    to_ingest: list[Path] = []
    newly_added: list[Path] = []
    for key, path in sorted(on_disk.items()):
        if key not in indexed:
            to_ingest.append(path)
            newly_added.append(path)
            continue
        # mtime 변경 시 재인덱싱 / Re-index when file mtime changed
        try:
            disk_mtime = path.stat().st_mtime
            disk_size = path.stat().st_size
        except OSError:
            continue
        matching = [chunk for chunk in store.index.chunks if chunk.source == key]
        if not matching:
            to_ingest.append(path)
            continue
        if abs(max(chunk.mtime for chunk in matching) - disk_mtime) > 0.01:
            to_ingest.append(path)
            continue
        # 중단된 대용량 인덱싱 감지 / Re-ingest likely incomplete large-file indexes
        if disk_size >= RAG_LARGE_TEXT_CHARS:
            covered = len(matching) * RAG_EMBED_MAX_CHARS
            if covered < disk_size * 0.35:
                to_ingest.append(path)
    return to_ingest, to_remove, newly_added


def collect_watch_directories(root: Path) -> list[str]:
    """감시할 디렉터리 목록 / Directories to register with QFileSystemWatcher."""
    root_resolved = root.resolve()
    dirs = [str(root_resolved)]
    for candidate in root_resolved.rglob("*"):
        if not candidate.is_dir():
            continue
        try:
            relative = candidate.relative_to(root_resolved)
        except ValueError:
            continue
        if any(part in RAG_INGEST_SKIP_DIR_NAMES for part in relative.parts):
            continue
        dirs.append(str(candidate.resolve()))
    return dirs


def list_skipped_watch_files(root: Path, *, limit: int = 5) -> list[tuple[Path, str]]:
    """감시 폴더에서 스킵된 파일 / Files under watch root skipped from ingest."""
    root_resolved = root.resolve()
    skipped: list[tuple[Path, str]] = []
    for candidate in root_resolved.rglob("*"):
        if not candidate.is_file():
            continue
        try:
            relative = candidate.relative_to(root_resolved)
        except ValueError:
            continue
        if any(part in RAG_INGEST_SKIP_DIR_NAMES for part in relative.parts):
            continue
        reason = ingest_skip_reason(candidate)
        if reason is None:
            continue
        # 숨김·임시 파일은 알림에서 제외 / Ignore dotfiles in skip notices
        if candidate.name.startswith("."):
            continue
        skipped.append((candidate, reason))
        if len(skipped) >= limit:
            break
    return skipped


def is_path_under_watch_folder(path: Path, root: Path) -> bool:
    """감시 폴더 하위 여부 / Whether path is under the watch folder."""
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except (OSError, ValueError):
        return False


def should_handle_watch_path(path: Path, root: Path) -> bool:
    """감시 이벤트 처리 대상 / Whether a path event should trigger sync work."""
    if not is_path_under_watch_folder(path, root):
        return False
    if path.is_dir():
        return True
    if path.suffix.lower() in RAG_INGEST_EXTENSIONS:
        return True
    return is_ingestible_file(path)
