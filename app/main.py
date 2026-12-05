"""CLI + launcher.

  python -m app.main sample_data/synthetic_discharge_summary.pdf --out out/     # run pipeline, write all artefacts
  python -m app.main --serve                                                    # web app on http://localhost:8000
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.care_plan_generator import synthesize_audio   # noqa: E402
from src.pipeline import run                           # noqa: E402


def write_outputs(res, out: Path, audio: bool = False) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for lang in ("en", "te"):
        (out / f"care_plan_{lang}.txt").write_text(res.texts[lang], encoding="utf-8")
        (out / f"fridge_sheet_{lang}.html").write_text(res.fridge[lang], encoding="utf-8")
        (out / f"medicine_chart_{lang}.html").write_text(res.timetable[lang], encoding="utf-8")
        (out / f"speech_script_{lang}.txt").write_text(res.plans[lang].to_speech(), encoding="utf-8")
        if audio:
            synthesize_audio(res.plans[lang].to_speech(), lang, str(out / f"audio_{lang}.mp3"))
    report = dict(
        trusted=res.trusted, readability=res.readability, timings_s=res.timings,
        flags=[str(f) for f in res.all_flags], extracted=res.extracted.to_dict(),
        checks={k: v.metrics for k, v in res.reports.items()})
    (out / "faithfulness_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description="HC-02 verified discharge-to-care-plan")
    ap.add_argument("input", nargs="?", help="discharge summary .pdf or .txt")
    ap.add_argument("--out", default="out")
    ap.add_argument("--audio", action="store_true", help="also create mp3 (needs gTTS + internet)")
    ap.add_argument("--serve", action="store_true", help="launch the web app")
    ap.add_argument("--port", type=int, default=8000)
    a = ap.parse_args()
    if a.serve:
        import uvicorn
        uvicorn.run("app.server:app", host="0.0.0.0", port=a.port)
        return
    if not a.input:
        ap.error("give an input file or use --serve")
    res = run(Path(a.input))
    write_outputs(res, Path(a.out), a.audio)
    print(f"Medicines found: {len(res.extracted.medications)} | trusted: {res.trusted} | "
          f"FK grade: {res.readability['fk_grade']} | flags: {len(res.all_flags)} | {res.timings['total']*1000:.0f} ms")
    for f in res.all_flags:
        print("  ", f)
    print(f"Outputs written to {a.out}/")


if __name__ == "__main__":
    main()
