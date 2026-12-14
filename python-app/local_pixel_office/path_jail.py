"""경로 jail 재검증 / Re-validate jailed paths at the moment of use."""

from __future__ import annotations

import os
import sys
from pathlib import Path

_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)


def _fd_realpath(fd: int) -> str | None:
    """열린 fd의 실제 경로 / Real path of an open file descriptor."""
    if sys.platform == "darwin":
        import fcntl

        # Python fcntl 버퍼는 1024바이트 제한 / Python fcntl string args cap at 1024 bytes
        try:
            raw = fcntl.fcntl(fd, getattr(fcntl, "F_GETPATH", 50), bytes(1024))
        except OSError:
            return None
        if not isinstance(raw, (bytes, bytearray)):
            return None
        return os.fsdecode(bytes(raw).split(b"\0", 1)[0])
    try:
        return os.readlink(f"/proc/self/fd/{fd}")
    except OSError:
        return None


def assert_path_inside_base(path: Path, base: Path) -> Path:
    """
    심볼릭 링크를 거절하고 realpath가 base 안인지 확인한다.
    Reject a trailing symlink and require realpath to stay inside base.
    """
    if path.is_symlink():
        raise ValueError("Symbolic links are not allowed.")
    base_real = os.path.realpath(base)
    target_real = os.path.realpath(path)
    if os.path.commonpath([base_real, target_real]) != base_real:
        raise ValueError(f"Path must stay inside allowed directory: {base}")
    return Path(target_real)


def open_jailed(path: Path, base: Path, flags: int, *, mode: int = 0o600) -> int:
    """
    O_NOFOLLOW로 jail 내부 파일을 연 뒤 fd 경로를 재확인한다.
    Open inside the jail without following a trailing symlink, then re-check the fd.
    """
    fd = os.open(path, flags | _NOFOLLOW, mode)
    try:
        opened = _fd_realpath(fd)
        if not opened:
            raise OSError("Could not resolve opened file path.")
        assert_path_inside_base(Path(opened), base)
        return fd
    except Exception:
        os.close(fd)
        raise


def write_bytes_jailed(path: Path, base: Path, data: bytes) -> None:
    """
    같은 폴더의 임시 파일에 쓴 뒤 replace 한다 (심볼릭을 따라가지 않음).
    Write via a sibling temp file then os.replace so a dest symlink is not followed.
    """
    parent = path.parent
    parent.mkdir(parents=True, exist_ok=True)
    assert_path_inside_base(parent if parent.exists() else base, base)
    tmp = parent / f".{path.name}.jail.tmp"
    # 이전 충돌 잔여 tmp는 심볼릭을 따라가지 않고 제거
    # Drop a leftover tmp name without following a symlink
    if tmp.is_symlink() or tmp.exists():
        tmp.unlink()
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW
    fd = os.open(tmp, flags, 0o600)
    try:
        opened = _fd_realpath(fd)
        if not opened:
            raise OSError("Could not resolve opened file path.")
        assert_path_inside_base(Path(opened), base)
        written = 0
        view = memoryview(data)
        while written < len(data):
            written += os.write(fd, view[written:])
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        tmp.unlink(missing_ok=True)
        raise
    os.close(fd)
    os.replace(tmp, path)
    # replace 이후 최종 경로 재확인 / Re-check the replaced name
    assert_path_inside_base(path, base)
