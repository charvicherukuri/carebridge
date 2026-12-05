"""The verifier must CATCH corruption, not just pass clean output. Run: pytest -q"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.information_extractor import extract
from src.instruction_verifier import verify_extraction, verify_output
from src.pipeline import run
from src.readability import readability

DOC = """DISCHARGE SUMMARY
Patient Name: Ravi Kumar
Date of Admission: 12/11/2026
Date of Discharge: 18/11/2026
DIAGNOSIS:
- Type 2 Diabetes Mellitus
DISCHARGE MEDICATIONS
1. Tab Metformin 500 mg PO BD x 30 days (after food)
2. Tab Aspirin 75 mg OD x 5 days
RETURN TO HOSPITAL IMMEDIATELY IF:
- Chest pain or pressure
- Repeated vomiting
DIET:
- Do not skip meals
FOLLOW-UP:
- 25/11/2026 Diabetology OPD
"""


def codes(report):
    return {f.code for f in report.flags}


def test_clean_document_is_trusted():
    r = run(DOC)
    assert r.trusted
    assert [m.name for m in r.extracted.medications] == ["Metformin", "Aspirin"]
    assert "500 mg" in r.texts["en"] and "30 days" in r.texts["te"].replace("రోజులు", "days")


def test_dropped_medicine_detected():
    s = extract(DOC)
    txt = run(DOC).texts["en"].replace("2. Aspirin", "2. Something")
    assert "DROPPED_MEDICINE" in codes(verify_output(s, txt, "en"))


def test_altered_dose_detected():
    s = extract(DOC)
    txt = run(DOC).texts["en"].replace("500 mg", "5000 mg")
    c = codes(verify_output(s, txt, "en"))
    assert "ALTERED_DOSE" in c and "INVENTED_NUMBER" in c


def test_altered_frequency_detected():
    s = extract(DOC)
    txt = run(DOC).texts["en"].replace("twice a day", "once a day")
    assert "ALTERED_FREQUENCY" in codes(verify_output(s, txt, "en"))


def test_telugu_frequency_swap_detected():
    s = extract(DOC)
    txt = run(DOC).texts["te"].replace("రోజుకు రెండుసార్లు", "రోజుకు ఒకసారి")
    assert "ALTERED_FREQUENCY" in codes(verify_output(s, txt, "te"))


def test_changed_followup_date_detected():
    s = extract(DOC)
    txt = run(DOC).texts["en"].replace("25/11/2026", "26/11/2026")
    c = codes(verify_output(s, txt, "en"))
    assert "DROPPED_FOLLOWUP" in c and "INVENTED_NUMBER" in c


def test_invented_medicine_detected():
    s = extract(DOC)
    txt = run(DOC).texts["en"] + "\nAlso take Ibuprofen when needed."
    assert "INVENTED_MEDICINE" in codes(verify_output(s, txt, "en"))


def test_dropped_warning_sign_detected():
    s = extract(DOC)
    txt = run(DOC).texts["en"].replace("- Repeated vomiting\n", "")
    assert "DROPPED_WARNING" in codes(verify_output(s, txt, "en"))


def test_hidden_medicine_in_free_text_flagged():
    doc = DOC.replace("DISCHARGE MEDICATIONS", "HOSPITAL COURSE:\nContinue Tab Amlodipine 5 mg OD at home.\nDISCHARGE MEDICATIONS")
    assert "POSSIBLE_MISSED_MEDICINE" in codes(verify_extraction(extract(doc)))


def test_ambiguous_dose_is_flagged_and_not_invented():
    doc = DOC.replace("Tab Aspirin 75 mg OD", "Tab Aspirin as directed OD")
    r = run(doc)
    assert "MISSING_DOSE" in codes(r.reports["source"])
    assert "75" not in r.texts["en"].split("Aspirin")[1].split("\n\n")[0]
    assert "Not written in the discharge summary" in r.texts["en"]


def test_contradictory_followup_flagged():
    doc = DOC + "- 28/11/2026 Diabetology OPD\n"
    assert "CONTRADICTORY_FOLLOWUP" in codes(run(doc).reports["source"])


def test_unverified_banner_when_errors():
    doc = DOC.replace("DISCHARGE MEDICATIONS", "HOSPITAL COURSE:\nContinue Tab Amlodipine 5 mg OD.\nDISCHARGE MEDICATIONS")
    r = run(doc)
    assert not r.trusted and r.plans["en"].unverified and "NOT FULLY CHECKED" in r.texts["en"]


def test_readability_class8():
    assert readability(run(DOC).texts["en"])["fk_grade"] <= 8


def test_fridge_sheet_and_timetable_have_every_medicine():
    r = run(DOC)
    for lang in ("en", "te"):
        for html in (r.fridge[lang], r.timetable[lang]):
            assert "Metformin" in html and "Aspirin" in html
    assert r.timetable["en"].count("&#9744;") == 2 * 7 + 1 * 5   # BD x7 days + OD x5 days, no invented times
