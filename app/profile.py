"""User-approved profile data and an immutable snapshot for each question."""
import json
from dataclasses import dataclass

from .engines import LOCAL
from .imports import MAX_CHARS

PROFILE_PATH = LOCAL / "profile.json"


@dataclass(frozen=True)
class Profile:
    resume: str = ""
    vacancy: str = ""
    spoken: tuple[str, ...] = ()


def load_profile(path=PROFILE_PATH):
    if not path.exists():
        return Profile()
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Invalid profile")
    values = [data.get(key, "") for key in ("resume", "vacancy")]
    if any(not isinstance(s, str) or len(s) > MAX_CHARS for s in values):
        raise ValueError("Invalid profile")
    return Profile(*values)


def save_profile(profile, remember, path=PROFILE_PATH):
    if not remember or not (profile.resume or profile.vacancy):
        path.unlink(missing_ok=True)
        return
    # Deliberately exclude microphone transcripts and the source document path.
    data = {"resume": profile.resume, "vacancy": profile.vacancy}
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    try:
        temporary.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
