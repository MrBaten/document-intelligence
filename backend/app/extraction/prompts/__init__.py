"""Prompt text, one file per part and version. Change a prompt by adding a new version."""

from functools import cache
from pathlib import Path

_VERSIONS = {"rules": 1, "fields": 1, "line_items": 1, "columns": 1}


@cache
def load_prompt(name: str) -> str:
    path = Path(__file__).with_name(f"{name}.v{_VERSIONS[name]}.md")
    return path.read_text(encoding="utf-8").strip()
