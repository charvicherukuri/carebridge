"""Dependency-free Flesch-Kincaid grade / reading-ease for the English plan."""
from __future__ import annotations

import re

_VOWELS = "aeiouy"


def count_syllables(word: str) -> int:
    w = re.sub(r"[^a-z]", "", word.lower())
    if not w:
        return 0
    n, prev = 0, False
    for ch in w:
        v = ch in _VOWELS
        if v and not prev:
            n += 1
        prev = v
    if w.endswith("e") and not w.endswith(("le", "ee")) and n > 1:
        n -= 1
    return max(1, n)


def readability(text: str) -> dict:
    """Every non-empty line counts as a sentence end (plan lines are short imperative items)."""
    sentences = []
    for line in text.splitlines():
        line = re.sub(r"^\s*(?:\d+[.)]|[-•*])\s*", "", line).strip()
        if not line:
            continue
        sentences.extend(s for s in re.split(r"(?<=[.!?])\s+", line) if s.strip())
    words = [w for s in sentences for w in re.findall(r"[A-Za-z][A-Za-z'-]*", s)]
    if not sentences or not words:
        return dict(fk_grade=0.0, reading_ease=100.0, words=0, sentences=0, avg_sentence_len=0.0)
    syl = sum(count_syllables(w) for w in words)
    wps = len(words) / len(sentences)
    spw = syl / len(words)
    return dict(
        fk_grade=round(0.39 * wps + 11.8 * spw - 15.59, 1),
        reading_ease=round(206.835 - 1.015 * wps - 84.6 * spw, 1),
        words=len(words), sentences=len(sentences), avg_sentence_len=round(wps, 1),
    )
