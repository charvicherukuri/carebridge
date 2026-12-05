"""Stage 4 / 7 - the Instruction Integrity Engine (the project's differentiator).

Three independent layers of checks. None of them calls an LLM; all are deterministic and unit-tested.

  A. verify_extraction  : is every extracted field literally grounded in the source line? did the
                          extractor MISS a medicine? is any instruction ambiguous / contradictory?
  B. verify_output      : re-read the *generated* plan (English or Telugu) as text and prove that every
                          medicine, dose, frequency, duration and follow-up date survived, that nothing
                          numeric or drug-like was invented, and that no warning sign was dropped.
  C. cross-language     : the same B-checks run on the Telugu text plus a reverse-lookup of the frequency
                          phrase, so a fluent-but-wrong Telugu sentence is caught.

Anything that cannot be verified becomes a Flag - it is never silently accepted.
"""
from __future__ import annotations

import datetime
import re
from collections import defaultdict

from .glossary import (DOSE_REGEX, FORM_PREFIX_RE, FREQ, FREQ_REGEX, known_drug_names,
                       normalize_frequency, render_dose, render_duration)
from .information_extractor import DATE_RE
from .models import ExtractedSummary, Flag, Medication, VerificationReport
from .telugu_translator import label

NUM_TOKEN = re.compile(r"\d+(?:[./-]\d+)*")


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("|", " ")).strip().lower()


# =============================================================== A. extraction checks
def _grounded(med: Medication) -> list[Flag]:
    flags = []
    line = _norm(med.source_line)
    if _norm(med.name) not in line:
        flags.append(Flag("error", "UNGROUNDED_NAME", "Medicine name not found in its source line", med.name))
    if med.dose:
        num, unit = med.dose.split()
        ok = any(m.group("num") == num and m.group("unit").lower() == unit for m in DOSE_REGEX.finditer(med.source_line))
        if not ok:
            flags.append(Flag("error", "UNGROUNDED_DOSE", f"Dose '{med.dose}' not found in source line", med.name))
    if med.freq_raw and _norm(med.freq_raw) not in line:
        flags.append(Flag("error", "UNGROUNDED_FREQUENCY", f"Frequency '{med.freq_raw}' not in source line", med.name))
    if med.duration_raw and _norm(med.duration_raw) not in line:
        flags.append(Flag("error", "UNGROUNDED_DURATION", f"Duration '{med.duration_raw}' not in source line", med.name))
    return flags


def _valid_date(d: str) -> bool:
    m = DATE_RE.fullmatch(d)
    if not m:
        return False
    day, mon, year = map(int, m.groups())
    try:
        datetime.date(year, mon, day)
    except ValueError:
        return False
    return 1990 <= year <= 2100


def _to_tuple(d: str):
    day, mon, year = map(int, DATE_RE.fullmatch(d).groups())
    return (year, mon, day)


def verify_extraction(s: ExtractedSummary, source_text: str | None = None) -> VerificationReport:
    text = source_text if source_text is not None else s.raw_text
    flags: list[Flag] = []
    extracted_lines = {_norm(m.source_line) for m in s.medications}

    if not s.medications:
        flags.append(Flag("error", "NO_MEDICATIONS", "No medicines could be extracted from the document"))
    for m in s.medications:
        flags += m.flags
        flags += _grounded(m)

    # --- completeness: independent scan of the WHOLE document for medicine-looking lines
    for raw in text.splitlines():
        line = raw.strip()
        if not line or _norm(line) in extracted_lines:
            continue
        body = re.sub(r"^\s*(?:[-•*·▪●]|\d+[.)])\s*", "", line)
        body = re.sub(r"^\d+\s*\|\s*", "", body)
        has_form = bool(FORM_PREFIX_RE.match(body)) or bool(re.search(r"\b(?:tab|cap|inj|syp)\.?\s+[A-Z]", body))
        if DOSE_REGEX.search(body) and FREQ_REGEX.search(body) and (has_form or "|" in line or True):
            if re.search(r"drug|frequency", body, re.I):
                continue
            flags.append(Flag("error", "POSSIBLE_MISSED_MEDICINE",
                              "Line looks like a prescription but was not extracted", line))
    names_extracted = " ".join(_norm(m.name) for m in s.medications)
    text_l = _norm(text)
    for d in sorted(known_drug_names()):
        if re.search(rf"\b{re.escape(d)}\b", text_l) and d not in names_extracted:
            # mentioned in the text but absent from the medicine list
            flags.append(Flag("warn", "DRUG_MENTIONED_NOT_LISTED",
                              "A known drug name appears in the document but not in the medicine list", d))

    # --- duplicates
    seen = defaultdict(list)
    for m in s.medications:
        seen[_norm(m.name)].append(m)
    for n, ms in seen.items():
        if len(ms) > 1:
            flags.append(Flag("warn", "DUPLICATE_MEDICINE", "Same medicine listed more than once - check doses", n))

    # --- dates
    for f in s.follow_ups:
        if f.date and not _valid_date(f.date):
            flags.append(Flag("error", "INVALID_DATE", "Follow-up date is not a valid date", f.date))
        elif f.date and s.discharge_date and _valid_date(s.discharge_date) and _to_tuple(f.date) < _to_tuple(s.discharge_date):
            flags.append(Flag("warn", "FOLLOWUP_BEFORE_DISCHARGE", "Follow-up date is before the discharge date", f.date))
        if not f.date:
            flags.append(Flag("warn", "FOLLOWUP_NO_DATE", "Follow-up has no calendar date", f.note))
    by_note = defaultdict(set)
    for f in s.follow_ups:
        if f.date:
            by_note[re.sub(r"[^a-z]+", " ", f.note.lower()).strip()].add(f.date)
    for note, dates in by_note.items():
        if len(dates) > 1:
            flags.append(Flag("warn", "CONTRADICTORY_FOLLOWUP",
                              f"Same visit has different dates: {', '.join(sorted(dates))}", note))

    if not s.warning_signs:
        flags.append(Flag("warn", "NO_WARNING_SIGNS", "No 'return to hospital' warning signs found in the document"))
    if not s.follow_ups:
        flags.append(Flag("warn", "NO_FOLLOWUP", "No follow-up appointment found in the document"))
    for w in s.parse_warnings:
        flags.append(Flag("warn", "PARSE_WARNING", w))

    metrics = dict(medicines=len(s.medications), errors=sum(f.severity == "error" for f in flags),
                   warnings=sum(f.severity == "warn" for f in flags))
    return VerificationReport(flags=flags, metrics=metrics)


# =============================================================== B/C. output checks
def _med_block(lines: list[str], name: str) -> str | None:
    rx = re.compile(rf"^\s*\d+\.\s+{re.escape(name)}\b", re.I)
    for i, ln in enumerate(lines):
        if rx.match(ln):
            j = i + 1
            while j < len(lines) and lines[j].strip():
                j += 1
            return "\n".join(lines[i:j])
    return None


def _section_count(lines: list[str], heading: str) -> int | None:
    for i, ln in enumerate(lines):
        if ln.strip() == heading:
            n, j = 0, i + 1
            while j < len(lines) and lines[j].strip():
                n += lines[j].lstrip().startswith("- ")
                j += 1
            return n
    return None


def _freq_set(text: str, lang: str) -> set:
    idx = 1 if lang == "te" else 0
    return {code for code, v in FREQ.items() if v[idx] in text}


def verify_output(s: ExtractedSummary, plan_text: str, lang: str, source_text: str | None = None) -> VerificationReport:
    src = source_text if source_text is not None else s.raw_text
    lines = plan_text.splitlines()
    flags: list[Flag] = []
    tag = lang.upper()
    stats = defaultdict(int)

    for m in s.medications:
        stats["meds"] += 1
        blk = _med_block(lines, m.name)
        if blk is None:
            flags.append(Flag("error", "DROPPED_MEDICINE", f"[{tag}] medicine missing from plan", m.name))
            continue
        stats["meds_present"] += 1
        if m.dose and not any(f.code == "DOSE_RANGE" for f in m.flags):
            stats["doses"] += 1
            if render_dose(m.dose, lang) in blk:
                stats["doses_ok"] += 1
            else:
                flags.append(Flag("error", "ALTERED_DOSE", f"[{tag}] dose '{m.dose}' not preserved", m.name))
        fr = normalize_frequency(m.freq_raw)
        if fr:
            stats["freqs"] += 1
            expected = fr["te" if lang == "te" else "en"]
            if expected in blk and _freq_set(blk, lang) == _freq_set(expected, lang):
                stats["freqs_ok"] += 1
            else:
                flags.append(Flag("error", "ALTERED_FREQUENCY", f"[{tag}] frequency '{m.freq_raw}' not preserved", m.name))
        dur = render_duration(m, lang)
        if dur:
            stats["durs"] += 1
            if dur in blk:
                stats["durs_ok"] += 1
            else:
                flags.append(Flag("error", "ALTERED_DURATION", f"[{tag}] duration '{m.duration_raw}' not preserved", m.name))

    for f in s.follow_ups:
        if f.date:
            stats["dates"] += 1
            if f.date in plan_text:
                stats["dates_ok"] += 1
            else:
                flags.append(Flag("error", "DROPPED_FOLLOWUP", f"[{tag}] follow-up date missing", f.date))

    for key, src_items in (("warning", s.warning_signs), ("diet", s.diet), ("activity", s.activity)):
        got = _section_count(lines, label(key, lang))
        stats[f"{key}_src"] += len(src_items)
        stats[f"{key}_out"] += got or 0
        if len(src_items) and (got or 0) < len(src_items):
            sev = "error" if key == "warning" else "warn"
            flags.append(Flag(sev, f"DROPPED_{key.upper()}", f"[{tag}] {len(src_items)} in source, {got or 0} in plan", key))

    # --- hallucination: numbers / drugs that are not in the source
    allowed = set(NUM_TOKEN.findall(src))
    allowed_atoms = {a for t in allowed for a in re.split(r"[./-]", t)}
    body = "\n".join(re.sub(r"^\s*\d+\.\s+", "", ln) for ln in lines)
    invented = [t for t in NUM_TOKEN.findall(body) if t not in allowed and not set(re.split(r"[./-]", t)) <= allowed_atoms]
    for t in sorted(set(invented)):
        flags.append(Flag("error", "INVENTED_NUMBER", f"[{tag}] number/date '{t}' is in the plan but not in the source", t))
    src_l, out_l = _norm(src), _norm(plan_text)
    for d in sorted(known_drug_names()):
        if re.search(rf"\b{re.escape(d)}\b", out_l) and not re.search(rf"\b{re.escape(d)}\b", src_l):
            flags.append(Flag("error", "INVENTED_MEDICINE", f"[{tag}] drug '{d}' not in the source", d))
    stats["invented"] = len(set(invented))

    return VerificationReport(flags=flags, metrics=dict(stats))


def verify_all(s: ExtractedSummary, plans_text: dict[str, str]) -> dict[str, VerificationReport]:
    """Returns {'source': report, 'en': report, 'te': report}."""
    out = {"source": verify_extraction(s)}
    for lang, txt in plans_text.items():
        out[lang] = verify_output(s, txt, lang)
    return out


def confirmation_items(report: VerificationReport) -> list[Flag]:
    """Everything a human/patient must double-check: all warnings and errors."""
    return list(report.flags)
