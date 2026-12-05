# HC02 - Verified Care Plan
Discharge summary -> plain-language **English + Telugu** care plan, one-page fridge sheet, 7-day medicine chart,
speech script - with an **Instruction Integrity Engine** that proves nothing was added, dropped or altered.

## Quick start
```bash
pip install -r requirements.txt
python -m app.main sample_data/synthetic_discharge_summary.pdf --out out/   # CLI, writes every artefact
python -m app.main --serve                                                   # web app at http://localhost:8000
pytest -q                                                                    # 20 tests (verifier must catch corruption)
python evaluate.py --n 300 --pdf 20 --export out_eval/                       # metrics + files for the official harness
```
Open `out/fridge_sheet_te.html` in a browser -> Print -> A4 (one page).

## Try the "refuses to guess" demos
```bash
python -m app.main sample_data/adversarial_hidden_medicine.pdf   # medicine buried in free text -> ERROR, plan stamped NOT FULLY CHECKED
python -m app.main sample_data/adversarial_ambiguous_dose.pdf    # "as directed" dose -> plan says "ask your doctor", no dose invented
```

## Layout
`src/` pipeline stages | `app/` CLI + FastAPI server (`server.py`) | `web/index.html` UI | `evaluate.py` metrics | `tests/` | `docs/architecture.md` (design, checks, limits) |
`data/` stand-in abbreviation glossary + drug table (**replace with the provided ones**: `load_abbreviations(path)`, `load_drug_reference(path)`).

## Metrics reported (evaluate.py)
strict pass (any dropped med / altered dose / invented number = fail), medication completeness, dose, frequency, duration,
follow-up date, warning-sign coverage, hallucination count, Flesch-Kincaid grade, flagged-for-review share, ms/doc, and
flag-rate on 6 adversarial document types. See `docs/architecture.md` for honest caveats.

## Deploy
`docker build -t carebridge . && docker run -p 8000:8000 carebridge`, or push to GitHub and create a Render Web Service (uses `render.yaml`). Health check: `/api/health`.
