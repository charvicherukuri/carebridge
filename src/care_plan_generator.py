"""Stage 6 - build the patient outputs from the verified structured record.

Outputs: PlanDoc (text + structure) per language, one-page fridge sheet (HTML, print-ready),
7-day medicine chart (HTML), spoken-script (+ optional mp3 via gTTS).

Facts are slot-filled from tables. The timetable never invents clock times: if the summary says
"BD" the chart shows two boxes per day, not "8 am / 8 pm".
"""
from __future__ import annotations

import html
from dataclasses import dataclass, field

from .glossary import FOOD, FORMS, ROUTES, normalize_frequency, render_dose, render_duration
from .models import ExtractedSummary, Flag, Medication
from .simplifier import simplify_list, simplify_text
from .telugu_translator import TeluguTranslator, label


@dataclass
class MedBlock:
    title: str
    lines: list = field(default_factory=list)       # [(label, value)]
    confirm: list = field(default_factory=list)     # [what is unclear]
    med: Medication | None = None


@dataclass
class PlanDoc:
    lang: str
    patient: str | None = None
    admitted: str | None = None
    discharged: str | None = None
    diagnoses: list = field(default_factory=list)
    meds: list = field(default_factory=list)        # list[MedBlock]
    warning: list = field(default_factory=list)
    diet: list = field(default_factory=list)
    activity: list = field(default_factory=list)
    followups: list = field(default_factory=list)
    confirm: list = field(default_factory=list)
    unverified: bool = False
    translation_flags: list = field(default_factory=list)

    # ---------------------------------------------------------------- text
    def to_text(self) -> str:
        L = lambda k: label(k, self.lang)
        out = [L("title")]
        if self.unverified:
            out.append(L("unverified"))
        if self.patient:
            out.append(f"{L('patient')}: {self.patient}")
        if self.admitted:
            out.append(f"{L('admitted')}: {self.admitted}")
        if self.discharged:
            out.append(f"{L('discharged')}: {self.discharged}")
        if self.diagnoses:
            out += ["", L("why")] + [f"- {d}" for d in self.diagnoses]
        if self.meds:
            out += ["", L("medicines")]
            for i, b in enumerate(self.meds, 1):
                out.append(f"{i}. {b.title}")
                out += [f"   {k}: {v}" for k, v in b.lines]
                out.append("")
            out.pop()
        if self.warning:
            out += ["", L("warning")] + [f"- {w}" for w in self.warning]
        if self.diet:
            out += ["", L("diet")] + [f"- {d}" for d in self.diet]
        if self.activity:
            out += ["", L("activity")] + [f"- {a}" for a in self.activity]
        if self.followups:
            out += ["", L("followup")] + [f"- {f}" for f in self.followups]
        if self.confirm:
            out += ["", L("confirm_head")] + [f"- {c}" for c in self.confirm]
        out += ["", L("footer")]
        return "\n".join(out)

    def to_speech(self) -> str:
        """Script for text-to-speech: short sentences, no list markers."""
        L = lambda k: label(k, self.lang)
        parts = [L("title") + "."]
        if self.meds:
            parts.append(L("medicines") + ".")
            for i, b in enumerate(self.meds, 1):
                vals = ", ".join(v for _, v in b.lines)
                parts.append(f"{i}. {b.title}. {vals}.")
        if self.warning:
            parts.append(L("warning"))
            parts += [w + "." for w in self.warning]
        if self.followups:
            parts.append(L("followup") + ".")
            parts += [f + "." for f in self.followups]
        if self.diet:
            parts.append(L("diet") + ".")
            parts += [d + "." for d in self.diet]
        parts.append(label("footer", self.lang))
        return "\n".join(parts)


# ===================================================================== builder
def _med_block(m: Medication, lang: str, tr: TeluguTranslator | None) -> MedBlock:
    L = lambda k: label(k, lang)
    form = FORMS.get(m.form or "", (None, None))[1 if lang == "te" else 0]
    title = f"{m.name} ({form})" if form else m.name
    b = MedBlock(title=title, med=m)
    unclear = any(f.code == "AMBIGUOUS_INSTRUCTION" for f in m.flags)

    # dose
    if m.dose and not any(f.code == "DOSE_RANGE" for f in m.flags):
        b.lines.append((L("dose"), render_dose(m.dose, lang)))
    else:
        b.lines.append((L("dose"), L("unclear" if m.dose else "not_stated")))
        b.confirm.append(L("dose"))
    # frequency
    fr = normalize_frequency(m.freq_raw)
    if fr:
        b.lines.append((L("how_often"), fr["te" if lang == "te" else "en"]))
    else:
        b.lines.append((L("how_often"), L("not_stated" if not m.freq_raw else "unclear")))
        b.confirm.append(L("how_often"))
    # duration
    d = render_duration(m, lang)
    if d:
        b.lines.append((L("how_long"), d))
    elif m.freq_code == "SOS":
        pass
    else:
        b.lines.append((L("how_long"), L("not_stated")))
        b.confirm.append(L("how_long"))
    # how to take
    how = []
    if m.food:
        how.append(FOOD[m.food][1 if lang == "te" else 0])
    if m.route and m.route in ROUTES and m.route != "PO":
        how.append(ROUTES[m.route][1 if lang == "te" else 0])
    if how:
        b.lines.append((L("how_to_take"), "; ".join(how)))
    if unclear and L("how_often") not in b.confirm:
        b.confirm.append(L("how_often"))
    return b


def build_plan(s: ExtractedSummary, lang: str, report=None, translator: TeluguTranslator | None = None) -> PlanDoc:
    tr = translator if lang == "te" else None
    conv = (lambda items: [tr.translate(x) for x in simplify_list(items)]) if tr else simplify_list
    plan = PlanDoc(lang=lang, patient=s.patient_name, admitted=s.admission_date, discharged=s.discharge_date)

    diag = simplify_list(s.diagnoses + s.procedures)
    if tr:
        diag = [tr.translate(x) for x in diag]
    plan.diagnoses = diag

    for m in s.medications:
        b = _med_block(m, lang, tr)
        plan.meds.append(b)
        plan.confirm += [f"{m.name}: {w}" for w in b.confirm]
    plan.warning = conv(s.warning_signs)
    plan.diet = conv(s.diet)
    plan.activity = conv(s.activity)

    for f in s.follow_ups:
        note = simplify_text(f.note) if f.note else ""
        if tr and note:
            note = tr.translate_department(note)
        if f.date:
            plan.followups.append(f"{f.date} - {note}" if note else f.date)
        else:
            plan.followups.append(f"{note} ({label('no_date', lang)})")
            plan.confirm.append(f"{note}: {label('no_date', lang)}")
    plan.unverified = bool(report and not report.ok)
    if tr:
        plan.translation_flags = list(tr.flags)
    return plan


# ===================================================================== HTML artefacts
_CSS = """
@page { size: A4; margin: 10mm; }
*{box-sizing:border-box} body{font-family:'Noto Sans Telugu','Noto Sans',Arial,sans-serif;margin:0;color:#111}
.sheet{width:190mm;margin:0 auto;font-size:%(fs)spt;line-height:1.25}
h1{font-size:1.5em;margin:0 0 4px;border-bottom:3px solid #0b5;padding-bottom:3px}
h2{font-size:1.1em;margin:7px 0 3px;background:#e8f5ee;padding:2px 6px}
.warn{border:3px solid #c00;background:#fff0f0;padding:4px 8px;margin:6px 0}
.warn h2{background:#c00;color:#fff}
table{border-collapse:collapse;width:100%%} th,td{border:1px solid #444;padding:2px 5px;text-align:left;vertical-align:top}
th{background:#eee} ul{margin:2px 0 2px 16px;padding:0} .cols{display:flex;gap:8px}.cols>div{flex:1}
.confirm{border:2px dashed #e90;background:#fff8e6;padding:3px 8px;margin:6px 0} .unv{background:#c00;color:#fff;padding:3px 8px;font-weight:bold}
.foot{font-size:.8em;margin-top:6px;border-top:1px solid #888;padding-top:3px} .box{font-size:1.3em}
"""


def _e(x) -> str:
    return html.escape(str(x))


def fridge_sheet_html(plan: PlanDoc) -> str:
    """One A4 page. Font size shrinks with content so it stays on one page."""
    L = lambda k: label(k, plan.lang)
    n = len(plan.meds) + len(plan.warning) + len(plan.diet) + len(plan.activity) + len(plan.followups)
    fs = 12 if n <= 14 else 11 if n <= 20 else 10 if n <= 26 else 9
    rows = ""
    for b in plan.meds:
        d = dict(b.lines)
        rows += (f"<tr><td><b>{_e(b.title)}</b></td><td>{_e(d.get(L('dose'), ''))}</td>"
                 f"<td>{_e(d.get(L('how_often'), ''))}</td><td>{_e(d.get(L('how_long'), ''))}</td>"
                 f"<td>{_e(d.get(L('how_to_take'), ''))}</td></tr>")
    li = lambda xs: "".join(f"<li>{_e(x)}</li>" for x in xs)
    meta = " &nbsp;|&nbsp; ".join(_e(x) for x in [
        f"{L('patient')}: {plan.patient}" if plan.patient else "",
        f"{L('discharged')}: {plan.discharged}" if plan.discharged else ""] if x)
    return f"""<!doctype html><html lang="{plan.lang}"><head><meta charset="utf-8"><title>{_e(L('title'))}</title>
<style>{_CSS % {'fs': fs}}</style></head><body><div class="sheet">
<h1>{_e(L('title'))}</h1>{'<div class="unv">'+_e(L('unverified'))+'</div>' if plan.unverified else ''}
<div>{meta}</div>
<h2>{_e(L('medicines'))}</h2>
<table><tr><th>{_e(L('medicines'))}</th><th>{_e(L('dose'))}</th><th>{_e(L('how_often'))}</th><th>{_e(L('how_long'))}</th><th>{_e(L('how_to_take'))}</th></tr>{rows}</table>
<div class="warn"><h2>{_e(L('warning'))}</h2><ul>{li(plan.warning)}</ul></div>
<div class="cols"><div><h2>{_e(L('followup'))}</h2><ul>{li(plan.followups)}</ul></div>
<div><h2>{_e(L('diet'))}</h2><ul>{li(plan.diet)}</ul><h2>{_e(L('activity'))}</h2><ul>{li(plan.activity)}</ul></div></div>
{'<div class="confirm"><b>'+_e(L('confirm_head'))+'</b><ul>'+li(plan.confirm)+'</ul></div>' if plan.confirm else ''}
<div class="foot">{_e(L('footer'))}</div></div></body></html>"""


def timetable_html(plan: PlanDoc) -> str:
    """7-day tick chart. One box per prescribed dose; no clock times are invented."""
    L = lambda k: label(k, plan.lang)
    head = "".join(f"<th>{_e(L('day'))} {d}</th>" for d in range(1, 8))
    rows = ""
    for b in plan.meds:
        m = b.med
        fr = normalize_frequency(m.freq_raw) if m else None
        days = 7
        if m and m.duration_kind == "fixed":
            days = m.duration_value * {"days": 1, "weeks": 7, "months": 30}[m.duration_unit]
        cells = ""
        for d in range(1, 8):
            if d > days:
                cells += "<td>-</td>"
            elif fr and fr["per_day"] > 0:
                cells += f"<td class='box'>{'&#9744; ' * fr['per_day']}</td>"
            elif fr and fr["per_day"] == 0:
                cells += f"<td>{_e(fr['te' if plan.lang == 'te' else 'en'])}</td>"
            else:
                cells += f"<td>{_e(L('unclear'))[:40]}</td>"
        freq = dict(b.lines).get(L("how_often"), "")
        dose = dict(b.lines).get(L("dose"), "")
        rows += f"<tr><td><b>{_e(b.title)}</b><br>{_e(dose)}<br><i>{_e(freq)}</i></td>{cells}</tr>"
    return f"""<!doctype html><html lang="{plan.lang}"><head><meta charset="utf-8"><title>{_e(L('timetable'))}</title>
<style>{_CSS % {'fs': 11}} @page{{size:A4 landscape}} .sheet{{width:277mm}} td.box{{font-size:1.6em;text-align:center}}</style></head>
<body><div class="sheet"><h1>{_e(L('timetable'))}</h1><p>{_e(L('tick'))}</p>
<table><tr><th>{_e(L('medicines'))}</th>{head}</tr>{rows}</table>
<div class="foot">{_e(L('footer'))}</div></div></body></html>"""


def synthesize_audio(text: str, lang: str, path: str) -> bool:
    """Optional stretch goal: needs `pip install gTTS` and internet. Returns False if unavailable."""
    try:
        from gtts import gTTS
        gTTS(text=text, lang="te" if lang == "te" else "en").save(path)
        return True
    except Exception:
        return False
