"""Stage 5A - plain-English wording.

Medicine facts (name / dose / frequency / duration) are NEVER rewritten here - they are slot-filled
from tables in care_plan_generator. This module only touches free-text advice (diet, activity,
warning signs, diagnosis): expand abbreviations, swap jargon for everyday words.
Optional `llm_rewriter` may rewrite a sentence, but its output is accepted only if it introduces no
new number / date / drug (see `safe_rewrite`); otherwise the deterministic text is kept.
"""
from __future__ import annotations

import re
from typing import Callable, Optional

from .glossary import known_drug_names, load_abbreviations

PLAIN_TERMS = {
    "dyspnea": "difficulty in breathing", "dyspnoea": "difficulty in breathing",
    "tachycardia": "fast heartbeat", "palpitations": "fast or uneven heartbeat",
    "syncope": "fainting", "hematemesis": "vomiting blood", "haemoptysis": "coughing up blood",
    "edema": "swelling", "oedema": "swelling", "pyrexia": "fever", "febrile": "with fever",
    "analgesic": "pain-relief medicine", "ambulate": "walk", "ambulation": "walking",
    "hypoglycemia": "low blood sugar", "hypoglycaemia": "low blood sugar",
    "hyperglycemia": "high blood sugar", "hyperglycaemia": "high blood sugar",
    "sutures": "stitches", "suture": "stitch", "incision": "cut made during surgery",
    "abstain from": "do not take", "refrain from": "do not do", "commence": "start",
    "discontinue": "stop", "monitor": "check", "ensure": "make sure", "adequate": "enough",
    "hydration": "drinking enough water", "sedentary": "sitting for long",
}


def expand_abbreviations(text: str, abbrev_path: str | None = None) -> str:
    """Case-sensitive whole-word replacement so 'OD', 'BD' etc. in prose are not mangled."""
    ab = load_abbreviations(abbrev_path)
    for k, v in sorted(ab.items(), key=lambda kv: -len(kv[0])):
        if k in ("PO",):          # route handled by tables
            continue
        text = re.sub(rf"(?<![A-Za-z0-9]){re.escape(k)}(?![A-Za-z0-9])", v["plain"], text)
    return text


def simplify_text(text: str) -> str:
    out = expand_abbreviations(text)
    for k, v in PLAIN_TERMS.items():
        out = re.sub(rf"\b{k}\b", v, out, flags=re.I)
    out = re.sub(r"\s+", " ", out).strip()
    return out[0].upper() + out[1:] if out else out


_NUM = re.compile(r"\d+(?:[./-]\d+)*")


def safe_rewrite(original: str, candidate: str) -> str:
    """Accept an LLM rewrite only if it adds no number/date/known drug that the original lacks."""
    if set(_NUM.findall(candidate)) - set(_NUM.findall(original)):
        return original
    drugs = known_drug_names()
    cand_l, orig_l = candidate.lower(), original.lower()
    if any(d in cand_l and d not in orig_l for d in drugs):
        return original
    return candidate


def simplify_list(items: list[str], llm_rewriter: Optional[Callable[[str], str]] = None) -> list[str]:
    out = []
    for it in items:
        base = simplify_text(it)
        out.append(safe_rewrite(base, llm_rewriter(base)) if llm_rewriter else base)
    return out
