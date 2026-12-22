"""Tiny language guess (German or English) for when the caller doesn't say."""

import re

_GERMAN_HINTS = {
    "der", "die", "das", "und", "ist", "nicht", "ein", "eine", "für", "mit", "welche",
    "wann", "wie", "muss", "müssen", "gilt", "sind", "nach", "dem", "den", "ich", "wer",
}  # fmt: skip


def detect_lang(text: str) -> str:
    """Return "de" if the text looks German, else "en"."""
    words = re.findall(r"\w+", text.lower())
    if any(ch in text.lower() for ch in "äöüß"):
        return "de"
    hits = sum(word in _GERMAN_HINTS for word in words)
    return "de" if words and hits / len(words) >= 0.15 else "en"
