"""Orchestrates the stages. Modular on purpose - no multi-agent framework needed."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

from .care_plan_generator import PlanDoc, build_plan, fridge_sheet_html, timetable_html
from .document_parser import parse_document
from .information_extractor import extract
from .instruction_verifier import verify_extraction, verify_output
from .models import ExtractedSummary, Flag, VerificationReport
from .readability import readability
from .telugu_translator import TeluguTranslator, label


@dataclass
class Result:
    extracted: ExtractedSummary
    reports: dict                 # source / en / te -> VerificationReport
    plans: dict                   # en / te -> PlanDoc
    texts: dict                   # en / te -> str
    fridge: dict                  # en / te -> html
    timetable: dict               # en / te -> html
    readability: dict
    timings: dict
    parse_warnings: list = field(default_factory=list)

    @property
    def all_flags(self) -> list:
        return [f for r in self.reports.values() for f in r.flags] + [
            f for p in self.plans.values() for f in p.translation_flags]

    @property
    def trusted(self) -> bool:
        return all(r.ok for r in self.reports.values())


def run(source, neural_translator=None, llm_extractor=None) -> Result:
    """source: path to .pdf/.txt, or raw text."""
    t0 = time.perf_counter()
    parse_warnings = []
    if isinstance(source, Path) or (isinstance(source, str) and "\n" not in source and Path(source).exists()):
        parsed = parse_document(source)
        text, parse_warnings = "\n\f\n".join(parsed.pages), parsed.warnings
    else:
        text = source
    t1 = time.perf_counter()

    s = extract(text, llm_extractor=llm_extractor)
    s.parse_warnings += parse_warnings
    t2 = time.perf_counter()

    src_report = verify_extraction(s)
    t3 = time.perf_counter()

    plans, texts, reports = {}, {}, {"source": src_report}
    for lang in ("en", "te"):
        tr = TeluguTranslator(neural_translator) if lang == "te" else None
        plan = build_plan(s, lang, report=src_report, translator=tr)
        for f in src_report.flags:      # patient is told about contradictions in their own language
            if f.code == "CONTRADICTORY_FOLLOWUP":
                plan.confirm.append(f"{f.ref}: {label('unclear', lang)}")
        txt = plan.to_text()
        rep = verify_output(s, txt, lang)
        if not rep.ok:
            plan.unverified = True
            txt = plan.to_text()
        plans[lang], texts[lang], reports[lang] = plan, txt, rep
    t4 = time.perf_counter()

    fridge = {l: fridge_sheet_html(p) for l, p in plans.items()}
    tt = {l: timetable_html(p) for l, p in plans.items()}
    return Result(
        extracted=s, reports=reports, plans=plans, texts=texts, fridge=fridge, timetable=tt,
        readability=readability(texts["en"]),
        timings=dict(parse=t1 - t0, extract=t2 - t1, verify_source=t3 - t2, generate_and_verify=t4 - t3,
                     total=time.perf_counter() - t0),
        parse_warnings=parse_warnings,
    )
