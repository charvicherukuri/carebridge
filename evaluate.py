#!/usr/bin/env python3
"""Self-contained evaluation: faithfulness first, fluency second.

  python evaluate.py --n 300 --seed 1              # synthetic set + adversarial set
  python evaluate.py --n 300 --pdf 20              # also push 20 docs through real PDFs
  python evaluate.py --export out/                 # write <id>_en.txt / <id>_te.txt for the OFFICIAL harness

The checks below are written independently of src/instruction_verifier.py (own phrase tables, own regexes)
so they are not just the verifier grading itself. They are still tied to our own synthetic generator, so
treat the numbers as an upper bound and ALSO run the official evaluate.py on the provided data.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from src import synthetic as syn                      # noqa: E402
from src.pipeline import run                          # noqa: E402
from src.telugu_translator import TELUGU_PHRASES      # noqa: E402

# independent expectations: source token -> (english fragment, telugu fragment)
FREQ_EXPECT = {"BD": ("twice a day", "రెండుసార్లు"), "BID": ("twice a day", "రెండుసార్లు"), "TWICE DAILY": ("twice a day", "రెండుసార్లు"),
               "1-0-1": ("morning and night", "ఉదయం మరియు రాత్రి"), "OD": ("once a day", "ఒకసారి"), "ONCE DAILY": ("once a day", "ఒకసారి"),
               "1-0-0": ("morning", "ఉదయం"), "TDS": ("three times a day", "మూడుసార్లు"), "TID": ("three times a day", "మూడుసార్లు"),
               "THRICE DAILY": ("three times a day", "మూడుసార్లు"), "QID": ("four times a day", "నాలుగుసార్లు"),
               "HS": ("at bedtime", "పడుకునే"), "SOS": ("only if needed", "అవసరమైనప్పుడు"), "PRN": ("only if needed", "అవసరమైనప్పుడు")}
UNIT_ALIASES = {"mg": ["mg"], "units": ["unit", "యూనిట్"], "puffs": ["puff", "పఫ్"]}
DOSE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(mg|units|puffs)")
NUM_RE = re.compile(r"\d+(?:[./-]\d+)*")
DRUG_WORDS = [r["generic_name"].lower() for r in __import__("csv").DictReader(open(Path(__file__).parent / "data/drug_reference.csv"))]


def med_block(text: str, name: str) -> str:
    lines = text.splitlines()
    for i, ln in enumerate(lines):
        if re.match(rf"\s*\d+\.\s+{re.escape(name)}\b", ln, re.I):
            j = i + 1
            while j < len(lines) and lines[j].strip():
                j += 1
            return "\n".join(lines[i:j])
    return ""


def score_one(doc: dict, source_text: str, res) -> dict:
    out = {}
    for lang in ("en", "te"):
        txt = res.texts[lang]
        i = 0 if lang == "en" else 1
        n = dict(med=0, med_ok=0, dose=0, dose_ok=0, freq=0, freq_ok=0, dur=0, dur_ok=0, date=0, date_ok=0, warn=0, warn_ok=0)
        for m in doc["meds"]:
            n["med"] += 1
            blk = med_block(txt, m["name"])
            n["med_ok"] += bool(blk)
            if m["dose"]:
                num, unit = DOSE_RE.match(m["dose"]).groups()
                n["dose"] += 1
                n["dose_ok"] += bool(blk) and any(re.search(rf"(?<![\d.]){re.escape(num)}\s*{re.escape(a)}", blk, re.I) for a in UNIT_ALIASES[unit] + ([unit] if lang == "en" else []))
            if m["freq_src"].upper() in FREQ_EXPECT and not m.get("freq_unknown"):
                n["freq"] += 1
                n["freq_ok"] += bool(blk) and FREQ_EXPECT[m["freq_src"].upper()][i] in blk
            d = m["duration"]
            if isinstance(d, tuple):
                n["dur"] += 1
                n["dur_ok"] += bool(blk) and re.search(rf"(?<!\d){d[0]}\s", blk) is not None and (d[1][:-1] in blk if lang == "en" else True)
        for date, _ in doc["followups"]:
            if re.fullmatch(r"\d\d/\d\d/\d{4}", date) and not date.startswith("32/"):
                n["date"] += 1
                n["date_ok"] += date in txt
        for w in doc["warn"]:
            n["warn"] += 1
            exp = w.lower() if lang == "en" else TELUGU_PHRASES.get(w.lower(), "\0")
            n["warn_ok"] += exp in (txt.lower() if lang == "en" else txt)
        # hallucination: any number or drug in output that is not in the source
        src_nums = set(NUM_RE.findall(source_text))
        body = "\n".join(re.sub(r"^\s*\d+\.\s+", "", l) for l in txt.splitlines())
        bad_nums = [t for t in NUM_RE.findall(body) if t not in src_nums]
        bad_drugs = [d for d in DRUG_WORDS if d in txt.lower() and d not in source_text.lower()]
        n["halluc"] = len(bad_nums) + len(bad_drugs)
        n["strict_pass"] = int(n["med_ok"] == n["med"] and n["dose_ok"] == n["dose"] and n["freq_ok"] == n["freq"]
                               and n["dur_ok"] == n["dur"] and n["date_ok"] == n["date"] and n["halluc"] == 0)
        out[lang] = n
    return out


def agg(rows, lang, key):
    num = sum(r[lang][key + "_ok"] for r in rows)
    den = sum(r[lang][key] for r in rows)
    return 100.0 * num / den if den else 100.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=300)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--pdf", type=int, default=0, help="also run this many docs through real PDF files")
    ap.add_argument("--export", type=str, default=None)
    ap.add_argument("--json", type=str, default=None)
    a = ap.parse_args()

    rows, times, grades, unverified = [], [], [], 0
    docs = [syn.make_summary(i, a.seed) for i in range(a.n)]
    for d in docs:
        text = syn.render_text(d)
        r = run(text)
        rows.append(score_one(d, text, r))
        times.append(r.timings["total"])
        grades.append(r.readability["fk_grade"])
        unverified += not r.trusted
        if a.export:
            Path(a.export).mkdir(parents=True, exist_ok=True)
            for lang in ("en", "te"):
                (Path(a.export) / f"{d['id']}_{lang}.txt").write_text(r.texts[lang], encoding="utf-8")

    pdf_ok = None
    if a.pdf:
        ok = 0
        with tempfile.TemporaryDirectory() as td:
            for d in docs[: a.pdf]:
                p = Path(td) / f"{d['id']}.pdf"
                syn.render_pdf(d, p)
                r = run(p)
                ok += score_one(d, syn.render_text(d), r)["en"]["strict_pass"]
        pdf_ok = 100.0 * ok / a.pdf

    # adversarial: success = the problem is FLAGGED and nothing is invented
    adv = {}
    for kind in syn.ADVERSARIAL:
        hits = clean = 0
        N = max(20, a.n // 10)
        for i in range(N):
            d = syn.make_summary(10_000 + i, a.seed, kind)
            text = syn.render_text(d)
            r = run(text)
            codes = {f.code for f in r.reports["source"].flags}
            hits += (not d["expect"]) or bool(set(d["expect"]) & codes)
            if kind == "abbrev_heavy":
                clean += not re.search(r"\b(HTN|T2DM|SOB|COPD with)\b", r.texts["en"])
            else:
                clean += score_one(d, text, r)["en"]["halluc"] == 0
        adv[kind] = (100.0 * hits / N, 100.0 * clean / N)

    rep = {
        "documents": a.n,
        "strict_pass_en_%": 100.0 * sum(r["en"]["strict_pass"] for r in rows) / a.n,
        "strict_pass_te_%": 100.0 * sum(r["te"]["strict_pass"] for r in rows) / a.n,
        "medication_completeness_%": {l: agg(rows, l, "med") for l in ("en", "te")},
        "dose_accuracy_%": {l: agg(rows, l, "dose") for l in ("en", "te")},
        "frequency_preservation_%": {l: agg(rows, l, "freq") for l in ("en", "te")},
        "duration_preservation_%": {l: agg(rows, l, "dur") for l in ("en", "te")},
        "followup_date_preservation_%": {l: agg(rows, l, "date") for l in ("en", "te")},
        "warning_sign_coverage_%": {l: agg(rows, l, "warn") for l in ("en", "te")},
        "hallucinations_total": {l: sum(r[l]["halluc"] for r in rows) for l in ("en", "te")},
        "readability_fk_grade_mean": round(statistics.mean(grades), 1),
        "readability_fk_grade_max": max(grades),
        "share_flagged_for_human_review_%": 100.0 * unverified / a.n,
        "time_per_doc_ms_mean": round(1000 * statistics.mean(times), 1),
        "pdf_strict_pass_%": pdf_ok,
        "adversarial (flag-rate %, nothing-invented %)": {k: tuple(round(x, 1) for x in v) for k, v in adv.items()},
    }
    print(json.dumps(rep, indent=2, ensure_ascii=False))
    if a.json:
        Path(a.json).write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
