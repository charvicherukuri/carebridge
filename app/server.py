"""FastAPI server: serves the CareBridge web UI and runs the verified pipeline.

  uvicorn app.server:app --host 0.0.0.0 --port 8000
  python -m app.main --serve
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi import FastAPI, File, HTTPException, UploadFile   # noqa: E402
from fastapi.responses import FileResponse, JSONResponse      # noqa: E402
from fastapi.staticfiles import StaticFiles                    # noqa: E402

from src.pipeline import run   # noqa: E402

MAX_BYTES = int(os.environ.get("MAX_UPLOAD_MB", "10")) * 1024 * 1024
SAMPLES = {
    "synthetic_discharge_summary": "Standard summary",
    "adversarial_hidden_medicine": "Hidden medicine (fails verification)",
    "adversarial_ambiguous_dose": "Ambiguous dose",
}

app = FastAPI(title="CareBridge HC-02", docs_url="/api/docs", redoc_url=None)


def serialize(res, name: str, file: str) -> dict:
    """Pipeline Result -> JSON the web UI renders (same shape as ui-preview/gen_data.py)."""
    flags = lambda r: [dict(sev=f.severity, code=f.code, msg=f.message, ref=f.ref) for f in r.flags]
    plans = {}
    for lang, p in res.plans.items():
        plans[lang] = dict(
            patient=p.patient, admitted=p.admitted, discharged=p.discharged, diagnoses=p.diagnoses,
            meds=[dict(title=b.title, lines=b.lines, confirm=b.confirm) for b in p.meds],
            warning=p.warning, diet=p.diet, activity=p.activity, followups=p.followups,
            confirm=p.confirm, unverified=p.unverified)
    return dict(
        name=name, file=file, trusted=res.trusted,
        meds=[dict(name=m.name, dose=m.dose, freq=m.freq_raw, dur=m.duration_raw,
                   line=m.source_line, page=m.page) for m in res.extracted.medications],
        reports={k: dict(ok=v.ok, metrics=v.metrics, flags=flags(v)) for k, v in res.reports.items()},
        plans=plans, fridge=res.fridge, timetable=res.timetable, texts=res.texts,
        fk=res.readability["fk_grade"], ms=round(res.timings["total"] * 1000),
        parse_warnings=res.parse_warnings)


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/samples")
def samples():
    out = []
    for stem, title in SAMPLES.items():
        p = ROOT / "sample_data" / f"{stem}.pdf"
        if p.exists():
            out.append(serialize(run(p), title, p.name))
    return JSONResponse(out)


@app.post("/api/process")
async def process(file: UploadFile = File(...)):
    name = file.filename or "upload"
    ext = Path(name).suffix.lower()
    if ext not in (".pdf", ".txt"):
        raise HTTPException(400, "Please upload a PDF (or .txt) discharge summary.")
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, f"File too large (max {MAX_BYTES // 1048576} MB).")
    if not data:
        raise HTTPException(400, "The file is empty.")
    if ext == ".pdf" and not data.startswith(b"%PDF"):
        raise HTTPException(400, "That file is not a valid PDF.")
    # temp file is deleted immediately - uploads are never kept
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / f"upload{ext}"
        p.write_bytes(data)
        try:
            res = run(p)
        except Exception as e:   # noqa: BLE001
            raise HTTPException(422, f"Could not read this document: {type(e).__name__}") from e
    return serialize(res, "Your document", name)


@app.get("/")
def index():
    return FileResponse(ROOT / "web" / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/static", StaticFiles(directory=ROOT / "web"), name="static")
