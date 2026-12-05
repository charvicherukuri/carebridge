"""Synthetic discharge-summary generator (stand-in for the 2,000 provided summaries).

Produces text, PDF and a ground-truth record for each summary, in several layouts / frequency spellings,
plus ADVERSARIAL variants (ambiguous dose, missing duration, contradictory follow-up, hidden medicine,
abbreviation-heavy, invalid date) used to prove the system flags instead of guessing.

NOTE: because the pipeline and this generator were written together, scores on this data are an
optimistic upper bound. Always run the official evaluate.py on the real data too.
"""
from __future__ import annotations

import datetime as dt
import random
from pathlib import Path

CONDITIONS = {
    "diabetes": dict(
        dx=["Type 2 Diabetes Mellitus", "Hypertension"], proc=[],
        drugs=[("Metformin", "tab", ["500 mg", "850 mg"], ["BD"], ["continue", (30, "days")]),
               ("Glimepiride", "tab", ["1 mg", "2 mg"], ["OD"], ["continue", (30, "days")]),
               ("Insulin Glargine", "inj", ["10 units", "14 units", "20 units"], ["HS"], ["continue"]),
               ("Atorvastatin", "tab", ["10 mg", "20 mg", "40 mg"], ["HS"], [(30, "days"), "continue"]),
               ("Pantoprazole", "tab", ["40 mg"], ["OD"], [(14, "days")])],
        warn=["Blood sugar below 70 mg/dl", "Very high thirst or passing urine very often", "Blurred vision",
              "Repeated vomiting", "Fainting or loss of consciousness"],
        diet=["Avoid sugar, sweets and sugary drinks", "Eat plenty of vegetables and whole grains",
              "Do not skip meals", "Avoid fried and oily food", "Eat small meals many times a day"],
        act=["Walk slowly for 15 to 20 minutes every day", "Check your blood sugar at home as advised"],
        dept="Diabetology OPD"),
    "cardiac": dict(
        dx=["Acute Coronary Syndrome", "Hypertension"], proc=[],
        drugs=[("Aspirin", "tab", ["75 mg"], ["OD"], ["continue"]), ("Clopidogrel", "tab", ["75 mg"], ["OD"], [(30, "days"), (1, "months")]),
               ("Atorvastatin", "tab", ["40 mg"], ["HS"], ["continue"]), ("Metoprolol", "tab", ["25 mg", "50 mg"], ["BD"], ["continue"]),
               ("Ramipril", "tab", ["2.5 mg", "5 mg"], ["OD"], ["continue"]), ("Furosemide", "tab", ["40 mg"], ["OD"], [(7, "days")])],
        warn=["Chest pain or pressure", "Severe shortness of breath", "Fainting or loss of consciousness",
              "Fast heartbeat", "Sudden weight gain or swelling of the feet", "Swelling of both legs"],
        diet=["Eat less salt", "Avoid fried and oily food", "Do not drink alcohol or smoke", "Eat plenty of vegetables and whole grains"],
        act=["Walk slowly for 15 to 20 minutes every day", "Rest and do not lift heavy things"], dept="Cardiology OPD"),
    "postop": dict(
        dx=["Acute Appendicitis", "Osteoarthritis of the knee"], proc=["Laparoscopic Appendectomy", "Total Knee Replacement"],
        drugs=[("Paracetamol", "tab", ["650 mg"], ["TDS"], [(5, "days")]), ("Diclofenac", "tab", ["50 mg"], ["BD"], [(3, "days")]),
               ("Cefixime", "tab", ["200 mg"], ["BD"], [(5, "days")]), ("Pantoprazole", "tab", ["40 mg"], ["OD"], [(5, "days")]),
               ("Tramadol", "tab", ["50 mg"], ["SOS"], [None]), ("Enoxaparin", "inj", ["40 mg"], ["OD"], [(14, "days")])],
        warn=["Heavy bleeding from the wound", "Pus or bad smell from the wound", "Redness or swelling around the wound",
              "Fever with chills", "Severe stomach pain", "Repeated vomiting"],
        diet=["Eat protein-rich food such as dal, eggs and milk", "Drink plenty of warm water", "Avoid fried and oily food"],
        act=["Keep the wound clean and dry", "Do not drive for the first 2 weeks", "Do only light household work"], dept="Surgery OPD"),
    "respiratory": dict(
        dx=["Chronic Obstructive Pulmonary Disease", "Bronchial Asthma"], proc=[],
        drugs=[("Salbutamol", "inhaler", ["2 puffs"], ["QID", "SOS"], [None, "continue"]), ("Budesonide", "inhaler", ["2 puffs"], ["BD"], ["continue"]),
               ("Prednisolone", "tab", ["20 mg", "30 mg", "40 mg"], ["OD"], [(5, "days"), (7, "days")]),
               ("Montelukast", "tab", ["10 mg"], ["HS"], [(30, "days")]), ("Azithromycin", "tab", ["500 mg"], ["OD"], [(3, "days")]),
               ("Amoxicillin-Clavulanate", "tab", ["625 mg"], ["BD"], [(5, "days")])],
        warn=["Wheezing that does not improve with the inhaler", "Blue lips or fingertips", "Severe shortness of breath",
              "Coughing up blood", "Fever with chills"],
        diet=["Drink plenty of warm water", "Eat small meals many times a day", "Do not drink alcohol or smoke"],
        act=["Do the breathing exercises taught in the hospital", "Stay away from dust, smoke and cold air"], dept="Pulmonology OPD"),
    "maternity": dict(
        dx=["Normal Delivery"], proc=["Lower Segment Caesarean Section"],
        drugs=[("Ferrous Ascorbate", "tab", ["100 mg"], ["OD"], [(90, "days")]), ("Folic Acid", "tab", ["5 mg"], ["OD"], [(90, "days")]),
               ("Calcium Carbonate", "tab", ["500 mg"], ["BD"], [(90, "days")]), ("Paracetamol", "tab", ["650 mg"], ["TDS"], [(3, "days")]),
               ("Cefixime", "tab", ["200 mg"], ["BD"], [(5, "days")])],
        warn=["Very heavy bleeding from the vagina", "Bad smelling discharge from the vagina", "Severe headache", "Fits",
              "Fever with chills", "Pus or bad smell from the wound"],
        diet=["Eat iron-rich food such as green leafy vegetables", "Eat protein-rich food such as dal, eggs and milk", "Drink plenty of warm water"],
        act=["Feed the baby whenever the baby wants", "Keep the wound clean and dry", "Rest and do not lift heavy things"], dept="Obstetrics OPD"),
}
FREQ_VARIANTS = {"BD": ["BD", "BID", "twice daily", "1-0-1"], "OD": ["OD", "once daily", "1-0-0"], "TDS": ["TDS", "TID", "thrice daily"],
                 "QID": ["QID"], "HS": ["HS"], "SOS": ["SOS", "PRN"]}
FOODS = [None, None, "after food", "before food", "with food"]
ADVERSARIAL = ["ambiguous_dose", "missing_duration", "contradictory_followup", "hidden_med", "abbrev_heavy", "invalid_date"]
EXPECT = {  # flag codes: at least one must be raised
    "ambiguous_dose": {"MISSING_DOSE", "AMBIGUOUS_INSTRUCTION"}, "missing_duration": {"MISSING_DURATION"},
    "contradictory_followup": {"CONTRADICTORY_FOLLOWUP"}, "hidden_med": {"POSSIBLE_MISSED_MEDICINE"},
    "abbrev_heavy": set(), "invalid_date": {"INVALID_DATE"}}
HOSPITALS = ["Government General Hospital, Guntur", "Sri Sai Multispeciality Hospital", "City Care Hospital, Vijayawada"]
NAMES = ["Ravi Kumar", "Lakshmi Devi", "Srinivas Rao", "Padma Reddy", "Venkata Naidu", "Sita Mahalakshmi", "Mohammed Ali", "Anjali Sharma"]


def _fmt(d: dt.date) -> str:
    return d.strftime("%d/%m/%Y")


def make_summary(i: int, seed: int = 0, kind: str | None = None) -> dict:
    rnd = random.Random(f"{seed}-{i}")
    cond = rnd.choice(list(CONDITIONS))
    c = CONDITIONS[cond]
    adm = dt.date(2026, 9, 1) + dt.timedelta(days=rnd.randint(0, 80))
    dis = adm + dt.timedelta(days=rnd.randint(2, 9))
    meds = []
    for name, form, doses, freqs, durs in rnd.sample(c["drugs"], k=rnd.randint(3, min(5, len(c["drugs"])))):
        f = rnd.choice(freqs)
        d = rnd.choice(durs)
        if f == "SOS":
            d = None
        meds.append(dict(name=name, form=form, dose=rnd.choice(doses), freq_code=f, freq_src=rnd.choice(FREQ_VARIANTS[f]),
                         duration=d, food=rnd.choice(FOODS) if form == "tab" else None, route=rnd.choice(["PO", None]) if form == "tab" else ("SC" if form == "inj" else "INH")))
    dx = rnd.sample(c["dx"], k=min(len(c["dx"]), rnd.randint(1, 2)))
    fu = [(dis + dt.timedelta(days=7), c["dept"]), (dis + dt.timedelta(days=30), "General Medicine OPD")]
    layout = rnd.choice(["table", "inline"])
    warn = rnd.sample(c["warn"], k=min(len(c["warn"]), rnd.randint(3, 5)))
    diet = rnd.sample(c["diet"], k=min(len(c["diet"]), rnd.randint(2, 3)))
    act = list(c["act"])
    extra_course = ""
    expect: set = set()
    if kind == "ambiguous_dose":
        meds[0]["dose"] = None
    elif kind == "missing_duration":
        m = next((m for m in meds if m["freq_code"] != "SOS"), meds[0]); m["duration"] = None; m["force_missing_dur"] = True
    elif kind == "contradictory_followup":
        fu.append((dis + dt.timedelta(days=9), c["dept"]))
    elif kind == "hidden_med":
        extra_course = "Patient is advised to continue Tab Amlodipine 5 mg OD from home as per the cardiology team."
    elif kind == "abbrev_heavy":
        dx = ["T2DM with HTN"] if cond == "diabetes" else ["COPD with SOB"]
        warn = warn[:2] + ["Severe SOB at rest"]
    elif kind == "invalid_date":
        fu[0] = (None, c["dept"])
    if kind:
        expect = EXPECT[kind]
    return dict(id=f"S{i:04d}", seed=seed, kind=kind, condition=cond, patient=rnd.choice(NAMES), age=rnd.randint(25, 80),
                sex=rnd.choice("MF"), hospital=rnd.choice(HOSPITALS), admitted=_fmt(adm), discharged=_fmt(dis), dx=dx, proc=c["proc"][:1] if cond in ("postop", "maternity") else [],
                meds=meds, warn=warn, diet=diet, act=act, followups=[(_fmt(d) if d else "32/11/2026", n) for d, n in fu],
                layout=layout, course=extra_course, expect=sorted(expect))


def _med_cells(m: dict, layout: str) -> list[str]:
    dur = m["duration"]
    dur_txt = "continue" if dur == "continue" else (f"{dur[0]} {dur[1]}" if dur else "")
    dose = m["dose"] or "As directed"
    form = {"tab": "Tab", "inj": "Inj", "inhaler": "Inhaler"}[m["form"]]
    return [f"{form} {m['name']}", dose, m["route"] or "", m["freq_src"], dur_txt + (f" ({m['food']})" if m["food"] else "")]


def table_rows(doc: dict) -> list[list[str]]:
    return [_med_cells(m, doc["layout"]) for m in doc["meds"]]


def render_text(doc: dict) -> str:
    L = ["DISCHARGE SUMMARY", doc["hospital"], f"Patient Name: {doc['patient']}", f"Age/Sex: {doc['age']} / {doc['sex']}",
         f"Date of Admission: {doc['admitted']}", f"Date of Discharge: {doc['discharged']}", "",
         "DIAGNOSIS:"] + [f"- {d}" for d in doc["dx"]]
    if doc["proc"]:
        L += ["PROCEDURE:"] + [f"- {p}" for p in doc["proc"]]
    if doc["course"]:
        L += ["HOSPITAL COURSE:", "Uneventful recovery. " + doc["course"]]
    L += ["", "DISCHARGE MEDICATIONS"]
    if doc["layout"] == "table":
        L.append("Sl | Drug | Dose | Route | Frequency | Duration")
        for i, c in enumerate(table_rows(doc), 1):
            L.append(f"{i} | " + " | ".join(c))
    else:
        for i, c in enumerate(table_rows(doc), 1):
            name, dose, route, freq, dur = c
            dur_part = f" x {dur}" if dur[:1].isdigit() else (f" {dur}" if dur.strip() else "")
            L.append(f"{i}. {name} {dose if doc['meds'][i-1]['dose'] else dose} {route} {freq}{dur_part}".replace("  ", " "))
    L += ["", "RETURN TO HOSPITAL IMMEDIATELY IF:"] + [f"- {w}" for w in doc["warn"]]
    L += ["", "DIET:"] + [f"- {d}" for d in doc["diet"]]
    L += ["", "ACTIVITY:"] + [f"- {a}" for a in doc["act"]]
    L += ["", "FOLLOW-UP:"] + [f"- {d} {n}" for d, n in doc["followups"]]
    L += ["", "Treating Doctor: Dr. A. Rao, MD"]
    return "\n".join(L) + "\n"


def render_pdf(doc: dict, path: str | Path) -> None:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    ss = getSampleStyleSheet()
    H, B = ss["Heading3"], ss["BodyText"]
    story = [Paragraph("DISCHARGE SUMMARY", ss["Title"]), Paragraph(doc["hospital"], B),
             Paragraph(f"Patient Name: {doc['patient']}", B), Paragraph(f"Age/Sex: {doc['age']} / {doc['sex']}", B),
             Paragraph(f"Date of Admission: {doc['admitted']}", B), Paragraph(f"Date of Discharge: {doc['discharged']}", B),
             Spacer(1, 8), Paragraph("DIAGNOSIS:", H)] + [Paragraph(f"- {d}", B) for d in doc["dx"]]
    if doc["proc"]:
        story += [Paragraph("PROCEDURE:", H)] + [Paragraph(f"- {p}", B) for p in doc["proc"]]
    if doc["course"]:
        story += [Paragraph("HOSPITAL COURSE:", H), Paragraph("Uneventful recovery. " + doc["course"], B)]
    story.append(Paragraph("DISCHARGE MEDICATIONS", H))
    if doc["layout"] == "table":
        data = [["Sl", "Drug", "Dose", "Route", "Frequency", "Duration"]] + [[str(i)] + c for i, c in enumerate(table_rows(doc), 1)]
        t = Table(data, colWidths=[25, 135, 75, 45, 80, 125])
        t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.grey), ("FONTSIZE", (0, 0), (-1, -1), 9),
                               ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                               ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey)]))
        story.append(t)
    else:
        for line in render_text(doc).split("DISCHARGE MEDICATIONS\n")[1].split("\n\nRETURN")[0].splitlines():
            story.append(Paragraph(line, B))
    story += [Spacer(1, 8), Paragraph("RETURN TO HOSPITAL IMMEDIATELY IF:", H)] + [Paragraph(f"- {w}", B) for w in doc["warn"]]
    story += [Paragraph("DIET:", H)] + [Paragraph(f"- {d}", B) for d in doc["diet"]]
    story += [Paragraph("ACTIVITY:", H)] + [Paragraph(f"- {a}", B) for a in doc["act"]]
    story += [Paragraph("FOLLOW-UP:", H)] + [Paragraph(f"- {d} {n}", B) for d, n in doc["followups"]]
    story += [Spacer(1, 10), Paragraph("Treating Doctor: Dr. A. Rao, MD", B)]
    SimpleDocTemplate(str(path), pagesize=A4, topMargin=30, bottomMargin=30).build(story)
