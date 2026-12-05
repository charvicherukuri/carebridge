import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fastapi.testclient import TestClient
from app.server import app

C = TestClient(app)
S = Path(__file__).resolve().parent.parent / "sample_data"


def test_health_and_index():
    assert C.get("/api/health").json() == {"status": "ok"}
    r = C.get("/")
    assert r.status_code == 200 and "CareBridge" in r.text


def test_process_pdf():
    r = C.post("/api/process", files={"file": ("a.pdf", (S / "synthetic_discharge_summary.pdf").read_bytes(), "application/pdf")})
    j = r.json()
    assert r.status_code == 200 and j["trusted"] and j["meds"] and j["plans"]["te"]["meds"]


def test_hidden_medicine_not_trusted():
    r = C.post("/api/process", files={"file": ("h.pdf", (S / "adversarial_hidden_medicine.pdf").read_bytes(), "application/pdf")})
    assert r.status_code == 200 and not r.json()["trusted"]


def test_rejects_bad_files():
    assert C.post("/api/process", files={"file": ("x.exe", b"MZ", "application/octet-stream")}).status_code == 400
    assert C.post("/api/process", files={"file": ("x.pdf", b"not a pdf", "application/pdf")}).status_code == 400
    assert C.post("/api/process", files={"file": ("x.pdf", b"", "application/pdf")}).status_code == 400
