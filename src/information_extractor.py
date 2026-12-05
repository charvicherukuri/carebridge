"""Stage 2 - text -> structured, source-referenced records (rule-based, deterministic).

Design rule: this module only COPIES what the document says. Every Medication keeps the exact
source line it came from so the verifier (and the patient) can trace it.
An LLM extractor can be plugged in via `extract(..., llm_extractor=fn)`; its output is still run
through the same grounding checks in instruction_verifier.
"""
from __future__ import annotations

import re
from typing import Callable, Optional

from .glossary import (DOSE_REGEX, DOSE_RANGE_REGEX, DURATION_REGEX, DURATION_UNIT, FOOD_REGEX,
                       FORM_PREFIX_RE, FREQ_REGEX, canonical_form, normalize_frequency)
from .models import ExtractedSummary, Flag, FollowUp, Medication

DATE_RE = re.compile(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b")
BULLET_RE = re.compile(r"^\s*(?:[-•*·▪●]|\d+[.)])\s*")
ROUTE_RE = re.compile(r"\b(PO|IV|IM|SC|SL|INH|TOP|oral)\b")
AMBIGUOUS_RE = re.compile(r"\b(as\s+directed|as\s+advised|as\s+per\s+(?:physician|doctor)|to\s+be\s+decided|tbd|per\s+physician|as\s+instructed)\b|\?", re.I)

_TAIL = r"(?:\s+immediately)?(?:\s+if(?:\s+(?:you\s+(?:have|get|notice)|any\s+of\s+the\s+following))?)?"
SECTION_PATTERNS = [
    ("medications", r"(?:discharge\s+)?medications?(?:\s+(?:on\s+discharge|advised))?|treatment\s+advised|medicines?(?:\s+to\s+take)?"),
    ("warning", r"(?:return|come\s+back)\s+to\s+(?:the\s+)?hospital" + _TAIL + r"|warning\s+signs|danger\s+signs|red\s+flags|emergency\s+signs"),
    ("diet", r"diet(?:ary)?(?:\s+advice)?"),
    ("activity", r"(?:physical\s+)?activity(?:\s+advice)?|exercise"),
    ("followup", r"follow[\s-]?up(?:\s+(?:appointments?|visits?|advice))?"),
    ("diagnosis", r"(?:final\s+|principal\s+|primary\s+)?diagnos[ie]s"),
    ("procedure", r"(?:procedures?|surgery|operation)(?:\s+performed)?"),
    ("other", r"hospital\s+course|history|presenting\s+complaints?|investigations?|condition\s+at\s+discharge|advice\s+on\s+discharge|signature|treating\s+doctor|discharge\s+summary"),
]
_SECTION_RES = [(n, re.compile(rf"^\s*(?:{p})\s*(?::|-|–|$)\s*(?P<rest>.*)$", re.I)) for n, p in SECTION_PATTERNS]


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip(" |")


def _split_sections(text: str):
    """Yield (section, line, page) for every non-heading line; heading inline text is kept."""
    section = "header"
    page = 1
    for raw in text.splitlines():
        if raw.strip() == "\f":
            page += 1
            continue
        line = raw.strip()
        if not line:
            continue
        for name, rx in _SECTION_RES:
            m = rx.match(line)
            if m:
                section = name
                line = m.group("rest").strip()
                break
        else:
            pass
        if line:
            yield section, line, page


def _parse_medication(line: str, page: int) -> Optional[Medication]:
    body = BULLET_RE.sub("", line).strip()
    body = re.sub(r"^\d+\s*\|\s*", "", body)         # table serial number cell
    low = body.lower()
    if ("drug" in low or "medicine" in low) and ("dose" in low or "frequency" in low):
        return None                                  # header row
    has_form = FORM_PREFIX_RE.match(body.split("|")[0].strip())
    dose_m = DOSE_REGEX.search(body)
    freq_m = FREQ_REGEX.search(body)
    if not (has_form or dose_m or freq_m):
        return None

    # --- name: first table cell / text before first dose, minus form prefix
    first_cell = body.split("|")[0].strip()
    name_src = first_cell if "|" in body else body
    form = None
    fm = FORM_PREFIX_RE.match(name_src)
    if fm:
        form = canonical_form(fm.group("form"))
        name_src = name_src[fm.end():]
    cut = len(name_src)
    for rx in (DOSE_REGEX, FREQ_REGEX, DURATION_REGEX, ROUTE_RE):
        m = rx.search(name_src)
        if m:
            cut = min(cut, m.start())
    name = _clean(name_src[:cut]).rstrip("-–:,(")
    name = re.sub(r"\s*\(.*$", "", name).strip()
    if not name or not re.search(r"[A-Za-z]{3}", name):
        return None

    rest = body[len(first_cell):] if "|" in body else body[len(body.split(name)[0]) + len(name):] if name in body else body
    med = Medication(name=name, form=form, page=page, source_line=line.strip())

    dm = DOSE_REGEX.search(rest) or dose_m
    if dm:
        med.dose = f"{dm.group('num')} {dm.group('unit').lower()}"
    fq = FREQ_REGEX.search(rest)
    if fq:
        med.freq_raw = _clean(fq.group(0))
        norm = normalize_frequency(med.freq_raw)
        med.freq_code = norm["code"] if norm else None
    dur = None
    for m in DURATION_REGEX.finditer(rest):
        dur = m
        break
    if dur:
        med.duration_raw = _clean(dur.group(0))
        if dur.group("n"):
            med.duration_kind = "fixed"
            med.duration_value = int(dur.group("n"))
            med.duration_unit = DURATION_UNIT[dur.group("u").lower()]
        elif dur.group("cont"):
            med.duration_kind = "continue"
        else:
            med.duration_kind = "until_review"
    fd = FOOD_REGEX.search(rest)
    if fd:
        med.food = ("after_food" if fd.group("after") else "before_food" if fd.group("before")
                    else "with_food" if fd.group("with") else "empty_stomach")
    rt = ROUTE_RE.search(rest)
    if rt:
        med.route = rt.group(1).upper()

    # --- uncertainty flags (never guess)
    if not med.dose:
        med.flags.append(Flag("warn", "MISSING_DOSE", "Dose not written in the summary", med.name))
    elif DOSE_RANGE_REGEX.search(rest):
        med.flags.append(Flag("warn", "DOSE_RANGE", "Dose is written as a range - exact dose unclear", med.name))
    if not med.freq_raw:
        med.flags.append(Flag("warn", "MISSING_FREQUENCY", "How often to take it is not written", med.name))
    elif not med.freq_code:
        med.flags.append(Flag("warn", "UNKNOWN_FREQUENCY", f"Frequency '{med.freq_raw}' not understood", med.name))
    if not med.duration_kind and med.freq_code != "SOS":
        med.flags.append(Flag("warn", "MISSING_DURATION", "For how long to take it is not written", med.name))
    if AMBIGUOUS_RE.search(rest):
        med.flags.append(Flag("warn", "AMBIGUOUS_INSTRUCTION", "Instruction says 'as directed/advised' or contains '?'", med.name))
    return med


def _items(lines: list[tuple[str, int]]) -> list[str]:
    items: list[str] = []
    for line, _ in lines:
        is_bullet = bool(BULLET_RE.match(line))
        clean = _clean(BULLET_RE.sub("", line))
        if not clean:
            continue
        if items and not is_bullet and clean[0].islower() and not items[-1].endswith((".", ":", ";")):
            items[-1] += " " + clean          # wrapped continuation line
        else:
            items.append(clean)
    return items


def extract(text: str, llm_extractor: Optional[Callable[[str], ExtractedSummary]] = None) -> ExtractedSummary:
    if llm_extractor is not None:
        s = llm_extractor(text)
        s.raw_text = text
        return s

    s = ExtractedSummary(raw_text=text)
    buckets: dict[str, list[tuple[str, int]]] = {k: [] for k, _ in SECTION_PATTERNS}
    buckets["header"] = []
    for section, line, page in _split_sections(text):
        buckets[section].append((line, page))

    # --- header fields
    for line in text.splitlines():
        if (m := re.search(r"Patient(?:\s+Name)?\s*:\s*([^|]+?)\s*(?:\||$)", line, re.I)):
            s.patient_name = _clean(m.group(1))
        if (m := re.search(r"(?:Date\s+of\s+Admission|Admission\s+Date|DOA)\s*:\s*(" + DATE_RE.pattern + ")", line, re.I)):
            s.admission_date = m.group(1)
        if (m := re.search(r"(?:Date\s+of\s+Discharge|Discharge\s+Date|DOD)\s*:\s*(" + DATE_RE.pattern + ")", line, re.I)):
            s.discharge_date = m.group(1)

    s.diagnoses = _items(buckets["diagnosis"])
    s.procedures = _items(buckets["procedure"])
    s.warning_signs = _items(buckets["warning"])
    s.diet = _items(buckets["diet"])
    s.activity = _items(buckets["activity"])

    for line, page in buckets["medications"]:
        med = _parse_medication(line, page)
        if med:
            s.medications.append(med)
        elif not re.search(r"drug|dose|frequency|duration|sl\.?\s*no", line, re.I):
            s.parse_warnings.append(f"Line in medication section could not be parsed: '{line}'")

    for line, page in buckets["followup"]:
        clean = BULLET_RE.sub("", line)
        m = DATE_RE.search(clean)
        note = _clean(DATE_RE.sub("", clean)).strip("-–:|, ")
        s.follow_ups.append(FollowUp(date=m.group(0) if m else None, note=note, source_line=line, page=page))
    return s
