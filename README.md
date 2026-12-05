# CareBridge – Verified Discharge Care Plan

CareBridge converts hospital discharge summaries into simpler care plans that patients and their families can follow at home.

It extracts details such as medicines, dosages, frequency, duration, warning signs and follow-up dates, then presents them in English and Telugu. The project also includes a verification layer that checks the generated instructions against the original document and flags details that are missing, unclear or inconsistent.

The aim is to make discharge instructions easier to understand without changing what the doctor prescribed.

## Features

- **Discharge summary processing:** Accepts PDF and TXT discharge summaries.
- **Medicine extraction:** Identifies medicine names, doses, frequency and duration while retaining their source references.
- **Instruction verification:** Checks whether important details from the original document are preserved in the generated care plan.
- **English and Telugu care plans:** Presents the extracted instructions in both languages.
- **Warning and follow-up details:** Organises warning signs, diet, activity and follow-up instructions.
- **Printable outputs:** Generates a one-page fridge sheet and a 7-day medicine chart.
- **Speech scripts:** Creates text scripts that can be used to read out the care instructions.
- **Review flags:** Marks unclear or potentially incomplete instructions instead of filling in missing medical details.

## How It Works

The system follows a series of processing steps:

1. **Document parsing** – Reads the text and tables from the uploaded discharge summary.
2. **Information extraction** – Identifies patient details, medicines, diagnoses, warning signs and follow-up instructions.
3. **Source verification** – Checks extracted information against the original document.
4. **Care plan generation** – Organises the information into simpler, patient-readable sections.
5. **Telugu translation** – Converts supported care-plan content into Telugu while checking important medical details.
6. **Output verification** – Checks the generated English and Telugu content for missing instructions, changed values and unsupported numbers.
7. **Output generation** – Produces care plans, medicine charts, fridge sheets and a verification report.

If the system encounters an unclear dose, missing information or a possible extraction error, it flags the item for review rather than guessing.

## Technology Used

| Area | Technology |
|---|---|
| Programming language | Python |
| Backend | FastAPI |
| Web interface | HTML, CSS, JavaScript |
| PDF processing | PyMuPDF, pdfplumber |
| Data handling | Python dataclasses, JSON, CSV |
| Testing | pytest, HTTPX |
| Deployment | Docker, Render |

## Project Structure

```text
HC02-Verified-Care-Plan/
│
├── app/
│   ├── main.py
│   └── server.py
│
├── src/
│   ├── document_parser.py
│   ├── information_extractor.py
│   ├── instruction_verifier.py
│   ├── care_plan_generator.py
│   ├── telugu_translator.py
│   ├── simplifier.py
│   ├── readability.py
│   ├── glossary.py
│   ├── models.py
│   ├── pipeline.py
│   └── synthetic.py
│
├── web/
│   └── index.html
│
├── data/
│   ├── abbreviations.json
│   └── drug_reference.csv
│
├── sample_data/
│   └── example documents and generated outputs
│
├── tests/
├── docs/
│   └── architecture.md
│
├── evaluate.py
├── requirements.txt
├── Dockerfile
├── render.yaml
└── README.md
```

## Getting Started

### 1. Clone the repository

```bash
git clone <your-repository-url>
cd HC02-Verified-Care-Plan
```

### 2. Create a virtual environment

```bash
python -m venv venv
```

Activate it:

**Windows**
```bash
venv\Scripts\activate
```

**Linux / macOS**
```bash
source venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Run the web application

```bash
python -m app.main --serve
```

Open the following address in your browser:

```text
http://localhost:8000
```

### 5. Run using the command line

To process a sample discharge summary:

```bash
python -m app.main sample_data/synthetic_discharge_summary.pdf --out out/
```

The generated files will be saved in the `out/` directory.

### 6. Run the tests

```bash
pytest -q
```

### 7. Run the local evaluation

```bash
python evaluate.py --n 300 --pdf 20 --export out_eval/
```

This runs the project's evaluation against locally generated synthetic documents and saves the reports in `out_eval/`.

## Generated Outputs

Depending on the input document, CareBridge generates:

- `care_plan_en.txt` – English care plan
- `care_plan_te.txt` – Telugu care plan
- `fridge_sheet_en.html` – Printable English fridge sheet
- `fridge_sheet_te.html` – Printable Telugu fridge sheet
- `medicine_chart_en.html` – English medicine chart
- `medicine_chart_te.html` – Telugu medicine chart
- `speech_script_en.txt` – English speech script
- `speech_script_te.txt` – Telugu speech script
- `faithfulness_report.json` – Extraction, verification and readability results

The HTML sheets can be opened in a browser and printed.

## Verification and Safety

A key part of CareBridge is its Instruction Integrity Engine.

It checks the extracted information and generated care plans for issues such as:

- Medicines missing from the generated plan.
- Changes to dosage, frequency or duration.
- Missing follow-up dates or warning signs.
- Numbers or medicine names that do not appear in the source.
- Unclear or conflicting instructions.
- Differences in important details between English and Telugu outputs.

Documents with unresolved verification errors are marked for human review.

**CareBridge is a prototype, not a replacement for a doctor or pharmacist.** Patients should confirm unclear instructions with their healthcare provider before acting on them.

## Current Limitations

- Extraction relies mainly on document text, patterns and table layouts. Unusual or wrapped medicine entries may need manual review.
- Scanned PDFs requiring OCR are not currently supported by the default setup.
- Telugu translation uses a phrase-based approach for supported content. Uncovered text may remain in English or be flagged.
- The local evaluation uses synthetic documents created for testing. Performance on the organisers' dataset and evaluation harness still needs to be assessed.
- The generated care plans should be reviewed by a qualified healthcare professional before real-world use.

## Data and Evaluation

The repository includes sample synthetic discharge summaries, test PDFs, a sample abbreviation glossary and a drug reference table.

The glossary and drug table currently act as local stand-ins. They can be replaced with the official resources when those are made available.

Results from `evaluate.py` represent testing on the project's own synthetic data. They should not be treated as clinical validation or official benchmark results.

## Deployment

The project includes a Dockerfile and Render configuration.

To run with Docker:

```bash
docker build -t carebridge .
docker run -p 8000:8000 carebridge
```

The health-check endpoint is:

```text
/api/health
```

The API documentation is available at:

```text
/api/docs
```

---

**CareBridge – Making discharge instructions easier to understand and follow.**
