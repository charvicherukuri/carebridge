"""Stage 5B - English -> Telugu with a dictionary-first, verify-always design.

1. Medicine facts (frequency, duration, dose units, food/route words) come from fixed tables in
   glossary.py -> they cannot drift.
2. Free-text advice is looked up in a reviewed phrase bank (TELUGU_PHRASES). Unknown sentences are
   sent to an optional neural backend (e.g. IndicTrans2 - see docs/architecture.md). The backend output is
   accepted ONLY if every number/date in the English sentence survives unchanged; otherwise the sentence is
   kept in English and flagged "needs human translation". Nothing is silently invented.
"""
from __future__ import annotations

import re
from typing import Callable, Optional

from .models import Flag

# ---- UI labels (en, te)
LABELS = {
    "title":        ("Your care plan", "మీ సంరక్షణ ప్రణాళిక"),
    "patient":      ("Patient", "రోగి పేరు"),
    "admitted":     ("Admitted on", "ఆసుపత్రిలో చేరిన తేదీ"),
    "discharged":   ("Discharged on", "డిశ్చార్జ్ తేదీ"),
    "why":          ("Why you were in hospital", "మీరు ఆసుపత్రిలో ఎందుకు ఉన్నారు"),
    "medicines":    ("Your medicines", "మీ మందులు"),
    "dose":         ("Dose", "మోతాదు"),
    "how_often":    ("How often", "ఎన్నిసార్లు"),
    "how_long":     ("For how long", "ఎన్ని రోజులు"),
    "how_to_take":  ("How to take", "ఎలా తీసుకోవాలి"),
    "warning":      ("Go to the hospital immediately if you have:", "ఈ లక్షణాలు ఉంటే వెంటనే ఆసుపత్రికి వెళ్ళండి:"),
    "diet":         ("Food", "ఆహారం"),
    "activity":     ("Activity", "కార్యకలాపాలు"),
    "followup":     ("Come back for check-ups", "తిరిగి పరీక్షకు రావాల్సిన తేదీలు"),
    "confirm_head": ("Please ask your doctor or pharmacist about these:", "ఈ విషయాలను మీ డాక్టర్ లేదా ఫార్మసిస్ట్‌ను అడిగి నిర్ధారించుకోండి:"),
    "not_stated":   ("Not written in the discharge summary - please ask your doctor or pharmacist",
                     "డిశ్చార్జ్ సారాంశంలో రాయలేదు - దయచేసి మీ డాక్టర్ లేదా ఫార్మసిస్ట్‌ను అడగండి"),
    "unclear":      ("This is not clear in the discharge summary - please ask your doctor or pharmacist",
                     "ఇది డిశ్చార్జ్ సారాంశంలో స్పష్టంగా లేదు - దయచేసి మీ డాక్టర్ లేదా ఫార్మసిస్ట్‌ను అడగండి"),
    "no_date":      ("date not written - ask the hospital", "తేదీ రాయలేదు - ఆసుపత్రిని అడగండి"),
    "footer":       ("This plan is made only from your discharge summary. Do not change or stop any medicine without asking your doctor.",
                     "ఈ ప్రణాళిక మీ డిశ్చార్జ్ సారాంశం నుండి మాత్రమే తయారు చేయబడింది. డాక్టర్‌ను అడగకుండా ఏ మందునూ మార్చకండి లేదా ఆపకండి."),
    "unverified":   ("NOT FULLY CHECKED - a person must review this plan before it is used.",
                     "పూర్తిగా సరిచూడలేదు - ఈ ప్రణాళికను ఉపయోగించే ముందు ఒక వ్యక్తి సమీక్షించాలి."),
    "timetable":    ("7-day medicine chart", "7 రోజుల మందుల పట్టిక"),
    "day":          ("Day", "రోజు"),
    "tick":         ("Tick the box each time you take the medicine.", "మందు వేసుకున్న ప్రతిసారి పెట్టెలో టిక్ చేయండి."),
}


def label(key: str, lang: str) -> str:
    en, te = LABELS[key]
    return te if lang == "te" else en


# ---- reviewed phrase bank (lower-case English -> Telugu)
TELUGU_PHRASES = {
    # warning signs
    "chest pain or pressure": "ఛాతీలో నొప్పి లేదా ఒత్తిడి",
    "severe shortness of breath": "తీవ్రమైన ఊపిరి ఆడకపోవడం",
    "fainting or loss of consciousness": "స్పృహ తప్పడం లేదా మూర్ఛపోవడం",
    "fever with chills": "చలితో కూడిన జ్వరం",
    "heavy bleeding from the wound": "గాయం నుండి ఎక్కువ రక్తస్రావం",
    "pus or bad smell from the wound": "గాయం నుండి చీము లేదా దుర్వాసన",
    "redness or swelling around the wound": "గాయం చుట్టూ ఎరుపు లేదా వాపు",
    "repeated vomiting": "పదే పదే వాంతులు",
    "swelling of both legs": "రెండు కాళ్ళలో వాపు",
    "blurred vision": "చూపు మసకబారడం",
    "very high thirst or passing urine very often": "అతిగా దాహం లేదా చాలా తరచుగా మూత్రం రావడం",
    "wheezing that does not improve with the inhaler": "ఇన్హేలర్ వాడినా తగ్గని ఈల శబ్దంతో కూడిన ఊపిరి",
    "blue lips or fingertips": "పెదవులు లేదా వేలి కొనలు నీలం రంగులోకి మారడం",
    "no or less baby movements": "బిడ్డ కదలికలు లేకపోవడం లేదా తగ్గడం",
    "severe stomach pain": "తీవ్రమైన కడుపు నొప్పి",
    "fits": "మూర్ఛలు (ఫిట్స్)",
    "severe headache": "తీవ్రమైన తలనొప్పి",
    "bad smelling discharge from the vagina": "యోని నుండి దుర్వాసనతో కూడిన స్రావం",
    "fast heartbeat": "గుండె వేగంగా కొట్టుకోవడం",
    "coughing up blood": "దగ్గులో రక్తం పడటం",
    "sudden weight gain or swelling of the feet": "అకస్మాత్తుగా బరువు పెరగడం లేదా పాదాల వాపు",
    "blood sugar below 70 mg/dl": "రక్తంలో చక్కెర 70 mg/dl కంటే తక్కువ",
    # diet
    "eat small meals many times a day": "తక్కువ మోతాదులో, రోజుకు చాలాసార్లు భోజనం చేయండి",
    "avoid sugar, sweets and sugary drinks": "చక్కెర, స్వీట్లు మరియు తీపి పానీయాలు మానండి",
    "eat plenty of vegetables and whole grains": "ఎక్కువగా కూరగాయలు మరియు ముడి ధాన్యాలు తినండి",
    "eat less salt": "ఉప్పు తక్కువగా తినండి",
    "avoid fried and oily food": "వేపుళ్లు మరియు నూనె ఎక్కువగా ఉన్న ఆహారం మానండి",
    "drink plenty of warm water": "ఎక్కువగా గోరువెచ్చని నీరు తాగండి",
    "eat protein-rich food such as dal, eggs and milk": "పప్పు, గుడ్లు, పాలు వంటి ప్రోటీన్ ఎక్కువగా ఉన్న ఆహారం తినండి",
    "do not skip meals": "భోజనం మానేయకండి",
    "do not drink alcohol or smoke": "మద్యం తాగకండి, పొగ త్రాగకండి",
    "eat iron-rich food such as green leafy vegetables": "ఆకుకూరల వంటి ఐరన్ ఎక్కువగా ఉన్న ఆహారం తినండి",
    # activity
    "walk slowly for 15 to 20 minutes every day": "రోజూ 15 నుండి 20 నిమిషాలు నెమ్మదిగా నడవండి",
    "rest and do not lift heavy things": "విశ్రాంతి తీసుకోండి, బరువైన వస్తువులు ఎత్తకండి",
    "do not drive for the first 2 weeks": "మొదటి 2 వారాలు వాహనం నడపకండి",
    "do only light household work": "తేలికపాటి ఇంటి పనులు మాత్రమే చేయండి",
    "do the breathing exercises taught in the hospital": "ఆసుపత్రిలో నేర్పిన శ్వాస వ్యాయామాలు చేయండి",
    "keep the wound clean and dry": "గాయాన్ని శుభ్రంగా, పొడిగా ఉంచండి",
    "stay away from dust, smoke and cold air": "దుమ్ము, పొగ, చల్లని గాలికి దూరంగా ఉండండి",
    "check your blood sugar at home as advised": "చెప్పినట్లుగా ఇంట్లో రక్తంలో చక్కెర పరీక్షించుకోండి",
    "feed the baby whenever the baby wants": "బిడ్డకు కావలసినప్పుడల్లా పాలు ఇవ్వండి",
    # diagnoses / procedures
    "type 2 diabetes (sugar)": "టైప్ 2 మధుమేహం (షుగర్)",
    "type 2 diabetes mellitus": "టైప్ 2 మధుమేహం (షుగర్)",
    "sudden heart blood vessel blockage": "గుండె రక్తనాళాల్లో అకస్మాత్తుగా అడ్డంకి",
    "acute coronary syndrome": "గుండె రక్తనాళాల్లో అకస్మాత్తుగా అడ్డంకి",
    "long-term lung disease (copd)": "దీర్ఘకాలిక ఊపిరితిత్తుల వ్యాధి (COPD)",
    "chronic obstructive pulmonary disease": "దీర్ఘకాలిక ఊపిరితిత్తుల వ్యాధి (COPD)",
    "bronchial asthma": "ఆస్తమా (శ్వాసనాళాల వ్యాధి)",
    "high blood pressure": "అధిక రక్తపోటు", "hypertension": "అధిక రక్తపోటు",
    "key-hole appendix removal operation": "అపెండిక్స్ తొలగింపు శస్త్రచికిత్స",
    "laparoscopic appendectomy": "అపెండిక్స్ తొలగింపు శస్త్రచికిత్స",
    "knee replacement operation": "మోకాలి మార్పిడి శస్త్రచికిత్స",
    "total knee replacement": "మోకాలి మార్పిడి శస్త్రచికిత్స",
    "acute appendicitis": "అపెండిక్స్ వాపు (అపెండిసైటిస్)",
    "osteoarthritis of the knee": "మోకాలి కీళ్ల అరుగుదల",
    "very heavy bleeding from the vagina": "యోని నుండి చాలా ఎక్కువ రక్తస్రావం",
    "normal delivery": "సాధారణ ప్రసవం", "normal vaginal delivery": "సాధారణ ప్రసవం",
    "caesarean (operation) delivery": "సిజేరియన్ ప్రసవం (ఆపరేషన్)",
    "lower segment caesarean section": "సిజేరియన్ ప్రసవం (ఆపరేషన్)",
}

DEPARTMENTS = {
    "diabetology": "మధుమేహ వైద్య విభాగం", "cardiology": "గుండె వైద్య విభాగం",
    "pulmonology": "ఊపిరితిత్తుల వైద్య విభాగం", "surgery": "శస్త్రచికిత్స విభాగం",
    "obstetrics": "ప్రసూతి విభాగం", "orthopaedics": "ఎముకల వైద్య విభాగం",
    "general medicine": "సాధారణ వైద్య విభాగం", "outpatient clinic (opd)": "ఔట్‌పేషెంట్ క్లినిక్ (OPD)",
}

_NUM = re.compile(r"\d+(?:[./-]\d+)*")


def _key(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip().rstrip(".").lower())


class TeluguTranslator:
    """neural_backend: optional callable(str)->str (e.g. wraps IndicTrans2). Output is gated, never trusted."""

    def __init__(self, neural_backend: Optional[Callable[[str], str]] = None):
        self.neural_backend = neural_backend
        self.flags: list[Flag] = []

    def translate(self, english: str) -> str:
        k = _key(english)
        if k in TELUGU_PHRASES:
            return TELUGU_PHRASES[k]
        if self.neural_backend:
            try:
                cand = self.neural_backend(english)
            except Exception:
                cand = None
            if cand and _NUM.findall(cand) == _NUM.findall(english):
                self.flags.append(Flag("warn", "MACHINE_TRANSLATED",
                                       "Sentence translated by neural model - recommend human check", english))
                return cand
            if cand:
                self.flags.append(Flag("error", "TRANSLATION_NUMBER_MISMATCH",
                                       "Neural translation changed a number/date; rejected", english))
        self.flags.append(Flag("warn", "NO_TELUGU_TRANSLATION",
                               "No reviewed Telugu wording; sentence left in English", english))
        return english

    def translate_department(self, english: str) -> str:
        """Visit / department names: translate the words we know, leave the rest as written (not flagged)."""
        out = english
        for k in sorted(DEPARTMENTS, key=len, reverse=True):
            out = re.sub(re.escape(k), DEPARTMENTS[k], out, flags=re.I)
        return out

    def translate_list(self, items: list[str]) -> list[str]:
        return [self.translate(i) for i in items]
