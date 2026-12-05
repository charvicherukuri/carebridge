"""Lookup tables: abbreviations, drug reference, frequency / form / route normalisation.

Everything that turns a clinical token into patient language lives in *tables*, never in a
generative model, so the wording of a dose or a frequency can never be 'creatively' altered.
"""
from __future__ import annotations

import csv
import json
import re
from functools import lru_cache
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

# ------------------------------------------------------------------ loaders
@lru_cache(maxsize=None)
def load_abbreviations(path: str | None = None) -> dict:
    p = Path(path) if path else DATA_DIR / "abbreviations.json"
    with open(p, encoding="utf-8") as f:
        return json.load(f)


@lru_cache(maxsize=None)
def load_drug_reference(path: str | None = None) -> list[dict]:
    p = Path(path) if path else DATA_DIR / "drug_reference.csv"
    with open(p, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def known_drug_names(path: str | None = None) -> set[str]:
    """All generic + brand names (lower-case) from the drug reference table."""
    names = set()
    for row in load_drug_reference(path):
        names.add(row["generic_name"].strip().lower())
        names.add(row["common_brand"].strip().lower())
    return names


# ------------------------------------------------------------------ frequency
# code -> (english, telugu, doses_per_day)   doses_per_day == 0 means "only if needed"
FREQ = {
    "OD":     ("once a day",           "రోజుకు ఒకసారి",        1),
    "BD":     ("twice a day",          "రోజుకు రెండుసార్లు",     2),
    "TDS":    ("three times a day",    "రోజుకు మూడుసార్లు",     3),
    "QID":    ("four times a day",     "రోజుకు నాలుగుసార్లు",   4),
    "HS":     ("at bedtime",           "రాత్రి పడుకునే ముందు",   1),
    "SOS":    ("only if needed",       "అవసరమైనప్పుడు మాత్రమే",  0),
    "WEEKLY": ("once a week",          "వారానికి ఒకసారి",       1),
}
FREQ_ALIASES = {
    "QD": "OD", "BID": "BD", "TID": "TDS", "QDS": "QID", "PRN": "SOS",
    "ONCE DAILY": "OD", "ONCE A DAY": "OD", "ONCE PER DAY": "OD", "DAILY": "OD",
    "TWICE DAILY": "BD", "TWICE A DAY": "BD", "TWICE PER DAY": "BD",
    "THRICE DAILY": "TDS", "THREE TIMES DAILY": "TDS", "THREE TIMES A DAY": "TDS",
    "FOUR TIMES DAILY": "QID", "FOUR TIMES A DAY": "QID",
    "ONCE A WEEK": "WEEKLY", "ONCE WEEKLY": "WEEKLY", "WEEKLY": "WEEKLY",
    "AT NIGHT": "HS", "AT BEDTIME": "HS",
}
SLOT_NAMES = [("morning", "ఉదయం"), ("afternoon", "మధ్యాహ్నం"), ("night", "రాత్రి")]
_TIMES_EN = {1: "once a day", 2: "twice a day", 3: "three times a day"}
_TIMES_TE = {1: "రోజుకు ఒకసారి", 2: "రోజుకు రెండుసార్లు", 3: "రోజుకు మూడుసార్లు"}

# Regex used by the extractor to locate a frequency token inside a medication line.
FREQ_REGEX = re.compile(
    r"\b(?P<code>OD|QD|BD|BID|TDS|TID|QID|QDS|HS|SOS|PRN)\b"
    r"|(?<![\d-])(?P<pat>[01]-[01]-[01])(?![\d-])"
    r"|\b(?P<words>once\s+(?:a\s+|per\s+)?(?:daily|day)|once\s+(?:a\s+)?week(?:ly)?|twice\s+(?:a\s+|per\s+)?(?:daily|day)"
    r"|thrice\s+daily|three\s+times\s+(?:a\s+)?(?:daily|day)|four\s+times\s+(?:a\s+)?(?:daily|day)|weekly|daily|at\s+night|at\s+bedtime)\b"
    r"|\b(?P<every>(?:every|q)\s*(?P<n>\d{1,2})\s*(?:hours?|hrs?|h)\b)",
    re.I,
)


def normalize_frequency(raw: str | None):
    """Return dict(code, en, te, per_day, slots) or None if the token is not understood.

    Never guesses: an unknown token returns None and the caller flags it.
    """
    if not raw:
        return None
    s = re.sub(r"\s+", " ", raw.strip()).upper()
    s = FREQ_ALIASES.get(s, s)
    if s in FREQ:
        en, te, n = FREQ[s]
        return dict(code=s, en=en, te=te, per_day=n, slots=None)
    m = re.fullmatch(r"([01])-([01])-([01])", s)
    if m:
        bits = [int(x) for x in m.groups()]
        if sum(bits) == 0:
            return None
        names = [SLOT_NAMES[i] for i, b in enumerate(bits) if b]
        en_list = [n[0] for n in names]
        te_list = [n[1] for n in names]
        n = len(names)
        en_join = en_list[0] if n == 1 else ", ".join(en_list[:-1]) + " and " + en_list[-1]
        te_join = te_list[0] if n == 1 else ", ".join(te_list[:-1]) + " మరియు " + te_list[-1]
        return dict(code=s, en=f"{en_join} ({_TIMES_EN[n]})", te=f"{te_join} ({_TIMES_TE[n]})",
                    per_day=n, slots=bits)
    m = re.fullmatch(r"(?:EVERY|Q) ?(\d{1,2}) ?(?:HOURS?|HRS?|H)", s)
    if m:
        h = int(m.group(1))
        if h <= 0 or h > 24:
            return None
        return dict(code=f"Q{h}H", en=f"every {h} hours", te=f"ప్రతి {h} గంటలకు",
                    per_day=max(1, 24 // h), slots=None)
    return None


# ------------------------------------------------------------------ dose forms
FORMS = {  # source token -> (english, telugu)
    "tab": ("tablet", "మాత్ర"), "tablet": ("tablet", "మాత్ర"),
    "cap": ("capsule", "క్యాప్సూల్"), "capsule": ("capsule", "క్యాప్సూల్"),
    "inj": ("injection", "ఇంజెక్షన్"), "injection": ("injection", "ఇంజెక్షన్"),
    "syp": ("syrup", "సిరప్"), "syrup": ("syrup", "సిరప్"),
    "susp": ("suspension", "సస్పెన్షన్"), "suspension": ("suspension", "సస్పెన్షన్"),
    "oint": ("ointment", "ఆయింట్‌మెంట్"), "ointment": ("ointment", "ఆయింట్‌మెంట్"),
    "cream": ("cream", "క్రీమ్"), "gel": ("gel", "జెల్"),
    "drop": ("drops", "చుక్కల మందు"), "drops": ("drops", "చుక్కల మందు"),
    "inhaler": ("inhaler", "ఇన్హేలర్"), "neb": ("nebulisation", "నెబ్యులైజేషన్"),
}
FORM_PREFIX_RE = re.compile(
    r"^(?P<form>tab(?:let)?s?|cap(?:sule)?s?|inj(?:ection)?|syp|syrup|susp(?:ension)?|oint(?:ment)?|cream|gel|drops?|inhaler|neb)\.?\s+",
    re.I,
)


def canonical_form(token: str | None) -> str | None:
    if not token:
        return None
    t = token.lower().rstrip(".")
    if t.endswith("s") and t not in ("drops",):
        t = t[:-1]
    return t if t in FORMS else None


ROUTES = {  # code -> (english, telugu)
    "PO": ("by mouth", "నోటి ద్వారా"), "ORAL": ("by mouth", "నోటి ద్వారా"),
    "IV": ("into a vein", "నరంలోకి"), "IM": ("into a muscle", "కండరంలోకి"),
    "SC": ("under the skin", "చర్మం కింద"), "SL": ("under the tongue", "నాలుక కింద"),
    "INH": ("breathe in", "పీల్చాలి"), "TOP": ("apply on the skin", "చర్మంపై రాయాలి"),
}
FOOD = {  # code -> (english, telugu)
    "after_food": ("after food", "భోజనం తర్వాత"),
    "before_food": ("before food", "భోజనానికి ముందు"),
    "with_food": ("with food", "భోజనంతో పాటు"),
    "empty_stomach": ("on an empty stomach", "ఖాళీ కడుపుతో"),
}
FOOD_REGEX = re.compile(
    r"\b(?P<after>after\s+(?:food|meals?)|pc)\b|\b(?P<before>before\s+(?:food|meals?)|ac)\b"
    r"|\b(?P<with>with\s+(?:food|meals?))\b|\b(?P<empty>empty\s+stomach)\b", re.I)

# ------------------------------------------------------------------ dose / duration
DOSE_REGEX = re.compile(
    r"(?<![\w.])(?P<num>\d+(?:\.\d+)?)\s*(?P<unit>mg|mcg|µg|ug|g|ml|iu|units?|puffs?|drops?|tablets?|tabs?|caps?|capsules?)\b",
    re.I,
)
DOSE_RANGE_REGEX = re.compile(r"\d+(?:\.\d+)?\s*(?:-|–|to)\s*\d+(?:\.\d+)?\s*(?:mg|mcg|g|ml|iu|units?|puffs?|tablets?|tabs?|caps?|capsules?)\b", re.I)
DURATION_REGEX = re.compile(
    r"(?:\bx\s*|×\s*|\bfor\s+)?(?P<n>\d+)\s*(?P<u>days?|weeks?|wks?|months?)\b"
    r"|\b(?P<cont>continue|ongoing|long[\s-]?term|lifelong)\b"
    r"|\b(?P<rev>till\s+(?:next\s+)?review|until\s+(?:next\s+)?review|till\s+follow[\s-]?up|until\s+follow[\s-]?up)\b",
    re.I,
)
UNIT_RENDER = {  # unit (lower) -> (english singular, english plural, telugu)
    "mg": ("mg", "mg", "mg"), "mcg": ("mcg", "mcg", "mcg"), "µg": ("mcg", "mcg", "mcg"), "ug": ("mcg", "mcg", "mcg"),
    "g": ("g", "g", "g"), "ml": ("ml", "ml", "ml"), "iu": ("IU", "IU", "IU"),
    "unit": ("unit", "units", "యూనిట్లు"), "units": ("unit", "units", "యూనిట్లు"),
    "puff": ("puff", "puffs", "పఫ్‌లు"), "puffs": ("puff", "puffs", "పఫ్‌లు"),
    "drop": ("drop", "drops", "చుక్కలు"), "drops": ("drop", "drops", "చుక్కలు"),
    "tab": ("tablet", "tablets", "మాత్ర"), "tabs": ("tablet", "tablets", "మాత్ర"),
    "tablet": ("tablet", "tablets", "మాత్ర"), "tablets": ("tablet", "tablets", "మాత్ర"),
    "cap": ("capsule", "capsules", "క్యాప్సూల్"), "caps": ("capsule", "capsules", "క్యాప్సూల్"),
    "capsule": ("capsule", "capsules", "క్యాప్సూల్"), "capsules": ("capsule", "capsules", "క్యాప్సూల్"),
}
DURATION_UNIT = {"day": "days", "days": "days", "week": "weeks", "weeks": "weeks", "wk": "weeks", "wks": "weeks",
                 "month": "months", "months": "months"}
DURATION_TE = {"days": "రోజులు", "weeks": "వారాలు", "months": "నెలలు"}


def parse_dose(raw: str):
    m = DOSE_REGEX.fullmatch(raw.strip())
    return (m.group("num"), m.group("unit").lower()) if m else None


def render_dose(raw: str | None, lang: str) -> str | None:
    """'500 mg' -> '500 mg';  '1 tab' -> '1 tablet' (en) / '1 మాత్ర' (te).  Number is never changed."""
    if not raw:
        return None
    p = parse_dose(raw)
    if not p:
        return raw.strip()
    num, unit = p
    sing, plural, te = UNIT_RENDER.get(unit, (unit, unit, unit))
    if lang == "te":
        return f"{num} {te}"
    return f"{num} {plural if float(num) > 1 else sing}"


def render_duration(med, lang: str) -> str | None:
    if med.duration_kind == "fixed" and med.duration_value is not None:
        if lang == "te":
            return f"{med.duration_value} {DURATION_TE[med.duration_unit]}"
        unit = med.duration_unit if med.duration_value != 1 else med.duration_unit[:-1]
        return f"{med.duration_value} {unit}"
    if med.duration_kind == "continue":
        return "Keep taking it (no end date is given)" if lang == "en" else "కొనసాగించండి (ముగింపు తేదీ ఇవ్వలేదు)"
    if med.duration_kind == "until_review":
        return "Until your next review visit" if lang == "en" else "తదుపరి సమీక్ష వరకు"
    return None
