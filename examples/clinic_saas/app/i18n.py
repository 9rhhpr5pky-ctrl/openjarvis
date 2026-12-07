"""Тексты интерфейса на русском и казахском."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

LANGS = ("ru", "kk")
DEFAULT_LANG = "ru"


@lru_cache
def strings(lang: str) -> dict:
    lang = lang if lang in LANGS else DEFAULT_LANG
    return json.loads((Path(__file__).parent / "locales" / f"{lang}.json").read_text("utf-8"))


def pick(row: dict, field: str, lang: str) -> str:
    """Поле контента на нужном языке, с запасным вариантом на русском."""
    return (row.get(f"{field}_{lang}") or row.get(f"{field}_ru") or "") if row else ""
