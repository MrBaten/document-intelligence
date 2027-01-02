"""Prompt text, one file per part and version. A changed prompt gets a new version number, so that
results can be traced to the text that produced them. Older versions are in the git history."""

from functools import cache
from pathlib import Path

_VERSIONS = {"rules": 1, "fields": 2, "line_items": 1, "columns": 1, "question": 1}


@cache
def load_prompt(name: str) -> str:
    path = Path(__file__).with_name(f"{name}.v{_VERSIONS[name]}.md")
    return path.read_text(encoding="utf-8").strip()
