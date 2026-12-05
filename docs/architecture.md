# Architecture - HC-02 Verified Care Plan

> We don't just simplify what doctors write. We verify that what patients understand is exactly what doctors prescribed.

```
PDF / scan -> document_parser -> information_extractor -> instruction_verifier (A: source checks)
                                         |                                 |
                                         v                                 v
                              simplifier (free text only)        flags -> "ask your doctor" items
                                         |
                       care_plan_generator (EN)  +  telugu_translator -> care_plan_generator (TE)
                                         |
                         instruction_verifier (B/C: re-read the generated EN and TE text)
                                         |
              plan text + fridge sheet + 7-day chart + speech script + faithfulness report
```

## Design rules
1. **Facts are slot-filled from tables, never generated.** Medicine name / dose / frequency / duration go
   source line -> structured record -> lookup table (`glossary.py`) -> sentence template. A language model never
   writes a dose, so it cannot alter one.
2. **Every record keeps its source line + page** (traceability; highlighted in the UI).
3. **Don't guess, flag.** Missing / ambiguous / contradictory data becomes a `Flag`; the plan prints
   "not written in the discharge summary - ask your doctor" instead of a plausible value.
4. **Verify the output, not the intention.** The verifier re-reads the *finished* English and Telugu text.

## Checks (src/instruction_verifier.py)
| Layer | Catches |
|---|---|
| A. extraction | field not literally in source line; **medicine-looking line anywhere in the document that was not extracted** (e.g. a "continue Tab X 5 mg OD" buried in the hospital course); known drug mentioned but not listed; duplicates; invalid / out-of-order dates; **same visit with two different dates**; missing / "as directed" doses; ranges |
| B. output | dropped medicine, altered dose, altered frequency, altered duration, dropped follow-up date, dropped warning sign, **any number/date not present in the source**, any drug not in the source |
| C. cross-language | same B-checks on Telugu + reverse lookup of the frequency phrase (set of frequency codes in the Telugu block must equal the expected set) |

If any *error* remains, the plan is stamped **NOT FULLY CHECKED** and the UI shows "needs human review".

## Beyond the original proposal (added in this prototype)
- **Independent completeness scan** (finds medicines the extractor missed - the most dangerous silent failure).
- **Numeric hallucination guard** - output digits must be a subset of source digits.
- **Reverse-lookup frequency check** for Telugu instead of trusting fluency.
- **Gated neural translation** (`TeluguTranslator(neural_backend=fn)`): output is accepted only if numbers/dates are
  unchanged and is always flagged `MACHINE_TRANSLATED`; failure -> English kept + flag.
- **Gated LLM rewriting** (`simplifier.safe_rewrite`): an LLM may reword advice sentences, but a rewrite that adds a
  number or drug is discarded.
- **Adversarial test generator** (`src/synthetic.py`) + `evaluate.py` reporting *flag rate*, not just accuracy.
- **Patient-visible "ask your doctor" box** and a red "NOT FULLY CHECKED" banner.
- **Timetable without invented times**: one tick box per prescribed dose; `1-0-1` style notation from the source is
  shown as morning/night only because the source says so.
- Dataclasses instead of Pydantic and Gradio-only (no Flask) - fewer moving parts; swap in Pydantic/Flask if you want.

## Plugging in the heavy models
- **OCR**: install `pytesseract` (or `paddleocr`); `document_parser` falls back automatically for pages with no text layer.
- **LLM extractor**: `run(path, llm_extractor=fn)` where `fn(text) -> ExtractedSummary`. All grounding checks still apply.
- **IndicTrans2**: wrap it as `fn(str) -> str` and pass `neural_translator=fn` to `pipeline.run`.
- **Audio**: `python -m app.main file.pdf --audio` (gTTS, Telugu `te`). A `speech_script_*.txt` is always written.

## Known limitations (be upfront with judges)
- Extraction is regex/rule-based and tuned to table rows and one-line-per-medicine layouts. **Run it on the real 2,000
  summaries and add patterns for any layout it misses** - the independent completeness scan will tell you which.
- Wrapped medicine rows (one medicine across two lines) are flagged as incomplete, not merged.
- Telugu free text uses a reviewed phrase bank; unseen sentences stay English + flagged unless a neural backend is set.
  **Have a Telugu speaker review `TELUGU_PHRASES` and `LABELS` before the demo.**
- `evaluate.py` scores on our own synthetic data (an upper bound). The official harness is the real test.
- Not tested here: PaddleOCR / pytesseract paths, gTTS audio, IndicTrans2 wrapper (need installs / internet).
