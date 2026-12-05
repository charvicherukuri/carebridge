import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import synthetic as syn
from src.pipeline import run


def test_pdf_and_text_paths_agree():
    for i in range(10):
        d = syn.make_summary(i, seed=7)
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "x.pdf"
            syn.render_pdf(d, p)
            a, b = run(syn.render_text(d)), run(p)
        assert a.texts["en"] == b.texts["en"], d["id"]


def test_sample_pdf_runs():
    p = Path(__file__).resolve().parent.parent / "sample_data" / "synthetic_discharge_summary.pdf"
    if p.exists():
        r = run(p)
        assert r.extracted.medications and r.trusted
