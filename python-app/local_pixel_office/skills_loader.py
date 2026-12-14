"""사용자/번들 스킬(md) 로드 / Load markdown skill packs for agent profiles."""

from __future__ import annotations

from pathlib import Path

from local_pixel_office.constants import APP_DATA_DIR
from local_pixel_office.runtime_paths import python_app_root

# 사용자 스킬 디렉터리 / User-editable skill packs
USER_SKILLS_DIR = APP_DATA_DIR / "skills"
_MAX_SKILL_CHARS = 4_000
_MAX_SKILLS_PER_PROFILE = 5


def bundled_skills_dir() -> Path:
    """번들 스킬 경로 / Bundled skills under python-app or Resources."""
    return python_app_root() / "skills"


def skill_search_roots() -> list[Path]:
    """스킬 검색 루트 (사용자 우선) / Ordered skill roots (user first)."""
    roots: list[Path] = []
    for candidate in (USER_SKILLS_DIR, bundled_skills_dir()):
        if candidate.is_dir() and candidate not in roots:
            roots.append(candidate)
    return roots


def _read_skill_file(path: Path) -> str:
    """스킬 파일 읽기 / Read one markdown skill file."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return ""
    return text.strip()[:_MAX_SKILL_CHARS]


def load_skills_for_profile(profile_id: str) -> list[tuple[str, str]]:
    """
    프로필별 스킬 (파일명, 본문).
    Load skills named ``{profile}.md``, ``{profile}-*.md``, or ``common.md``.
    """
    profile = str(profile_id or "general").strip().lower() or "general"
    collected: list[tuple[str, str]] = []
    seen_names: set[str] = set()
    for root in skill_search_roots():
        candidates = sorted(root.glob("*.md"))
        for path in candidates:
            stem = path.stem.lower()
            if stem != "common" and stem != profile and not stem.startswith(f"{profile}-"):
                continue
            if path.name in seen_names:
                continue
            body = _read_skill_file(path)
            if not body:
                continue
            # 코드 실행형 스킬 거부 / Reject executable-looking skill packs
            lowered = body.lower()
            if "```python" in lowered or "```bash" in lowered or "os.system" in lowered:
                continue
            seen_names.add(path.name)
            collected.append((path.name, body))
            if len(collected) >= _MAX_SKILLS_PER_PROFILE:
                return collected
    return collected


def format_skills_system_prompt(profile_id: str) -> str:
    """프로필 스킬을 system 프롬프트 조각으로 / Skills fragment for system prompt."""
    skills = load_skills_for_profile(profile_id)
    if not skills:
        return ""
    parts = [
        "Skill packs for this agent (local markdown; follow when relevant):",
    ]
    for name, body in skills:
        parts.append(f"### {name}\n{body}")
    return "\n\n".join(parts)
