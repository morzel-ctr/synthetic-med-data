# synthetic-med-data

Fully synthetic patient medical records in all the forms real medical data shows up in: structured exports (CSV, FHIR), human-readable documents (HTML), and scanned pages (PNG, PDF). Built for testing AI capabilities such as structured-data reading, free-text understanding, de-identification, and OCR. **No real patient data is involved anywhere**; every generated document carries a red "SYNTHETIC DATA" banner and a diagonal watermark.

The generated output (`generated/batch_001/`) is **intentionally committed to the repository** so external users can work with the data immediately, without installing Java/Chrome or running any generation step themselves.

## Pipeline

```
                 seeds + config
                       │
        ┌──────────────▼───────────────┐
   (1)  │   Synthea v4.0.0 (Java JAR)  │   one run per US state, merged
        └──────┬───────────────┬───────┘
               │               │
             csv/            fhir/           ← same records, two formats
                               │
        ┌──────────────────────▼─────────────────────┐
   (2)  │  HTML document generators (Python, stdlib) │
        └──────┬───────────────┬──────────────┬──────┘
               │               │              │
        html/reports/     html/lab/     html/notes/
        chart summary   lab printout   free-text note (PHI woven in)
               │               │              │
        ┌──────▼───────────────▼──────────────▼──────┐
   (3)  │  scan_pages: Chrome → PDF → pdftoppm →     │
        │  Pillow scan effects → PNG pages           │
        └──────┬───────────────┬──────────────┬──────┘
               │               │              │
        png/reports/       png/lab/      png/notes/
               │               │              │
        ┌──────▼───────────────▼──────────────▼──────┐
   (4)  │  scan_pdf: PNG pages → one PDF per doc     │
        └──────┬───────────────┬──────────────┬──────┘
               │               │              │
     scans_pdf/reports/  scans_pdf/lab/  scans_pdf/notes/
```

Every stage is **deterministic**: Synthea runs are seeded and single-threaded, document generators derive their "as of" dates from the data (never the wall clock), and scan artifacts (rotation, paper texture) come from hashes. Re-running any stage reproduces byte-identical output.

### Why Java Synthea (and not PySynthea)?

The Python-native port [tietai-synthea](https://github.com/TIET-AI/tietai-synthea) ("PySynthea") was evaluated first, at version **1.0.1**, and dropped: its CSV export is advertised in config but the exporter module was never implemented (enabling it crashes with `No module named 'synthea.export.csv_exporter'`), patients are generated without realistic names ("Unknown Unknown"), and it capped Python at <3.14. The original Java [Synthea](https://github.com/synthetichealth/synthea) has working CSV + FHIR exporters, realistic names, and full seed reproducibility.

## Requirements

- [uv](https://docs.astral.sh/uv/) (Python 3.14 is provisioned automatically)
- Java 11+ (for the Synthea JAR)
- Chrome or Chromium + `poppler-utils` (`pdftoppm`, `pdfinfo`) — only for the scan stages

Setup:

```bash
uv sync
uv run pre-commit install
```

## Running the pipeline

**1. Generate a patient batch** (CSV + FHIR). Downloads the sha256-pinned Synthea v4.0.0 JAR on first run (~215 MB, gitignored):

```bash
./scripts/generate-batch.sh generated/batch_001 12345
```

One Synthea run per state (Massachusetts/California/Texas/Washington, 3/3/2/2 living patients, seeds `base+0..3`), merged into flat `csv/`, `fhir/` and `metadata/` folders. Config in `config/synthea.properties` (realistic names, CSV + FHIR exporters, single-threaded).

**2. Render HTML documents** from the FHIR bundles — three types, one file per patient:

```bash
uv run python -m synthetic_med_data.ehr_report    generated/batch_001/fhir -o generated/batch_001/html/reports
uv run python -m synthetic_med_data.ehr_summary   generated/batch_001/fhir -o generated/batch_001/html/reports
uv run python -m synthetic_med_data.lab_report    generated/batch_001/fhir -o generated/batch_001/html/lab
uv run python -m synthetic_med_data.clinical_note generated/batch_001/fhir -o generated/batch_001/html/notes
uv run python -m synthetic_med_data.catalyst_eye_demo_paper generated/batch_001/fhir -o generated/batch_001/html/crf
uv run python -m synthetic_med_data.catalyst_eye_demo_emr   generated/batch_001/fhir -o generated/batch_001/html/emr
```

| Type | Suffix | Contents |
|------|--------|----------|
| Chart summary | `_report_type_01` | EHR-export style tables: demographics, problem list, medications, immunizations, vitals, labs, procedures, encounters |
| Patient summary | `_report_type_02` | Free-form blocks: bulleted conditions/medications/procedures, inline vitals chips, humanized RxNorm pack names — no tables |
| Lab report | `_lab_type_01` | Clinical-laboratory printout: panels with H/L flags against standard adult reference intervals (Synthea exports no ranges) |
| Progress note | `_note_type_01` | Two free-text paragraphs (active problems, recent procedures) with PHI-style identifiers deliberately woven in for de-identification testing |
| CRF visit form | `crf_type_01` | Filled-in clinical-trial case report form (Catalyst Eye Demo IOP visit form, study CTL-EYE-DM-001): fixed printed layout, handwriting-font entries (participant number, medications, IOP readings, initials, dates) and marked radio options derived hash-deterministically per patient. A batch uses its first three patients (participants 001-001..001-003); each gets every scheduled visit once plus three unscheduled visits (33 documents) named `ctl-eye-dm-ppr-<visit>-<od|os>-<participant>.html` (unscheduled files carry an occurrence index; the eye segment matches the Study Eye marked on the form, constant per participant). Collection dates follow a per-participant study timeline and each print date precedes its collection date. Exception to the never-the-wall-clock rule: the study timeline anchors to the generation day (preoperative visit ~25 months back) |
| EMR chart | `emr_type_01` | Two- or three-page ophthalmology EMR export for the same study (a hash decides per visit between a full dilated-exam chart and a brief undilated pressure check; narrative texts vary too): problem list, histories, meds, allergies and smoking status from the FHIR bundle, exam findings and IOP consistent with the matching unscheduled paper CRF (same service date, ocular meds, method, study-eye value, initials). Every chart comes in an unmasked and a masked variant (account, patient phone, address, and patient name redacted with black bars; the handwritten study number stays), 18 documents per batch (3 participants x 3 unscheduled visits x 2), named `ctl-eye-dm-emr-unscheduled-<n>-<masked|unmasked>-<participant>.html` (no eye segment; charts cover both eyes) |

**3. Turn pages into scan-look PNGs** (grayscale, slight rotation, paper texture, ~180 KB/page at 120 DPI):

```bash
uv run python -m synthetic_med_data.scan_pages generated/batch_001/html/reports -o generated/batch_001/png/reports
uv run python -m synthetic_med_data.scan_pages generated/batch_001/html/lab     -o generated/batch_001/png/lab --max-pages 3
uv run python -m synthetic_med_data.scan_pages generated/batch_001/html/notes   -o generated/batch_001/png/notes
uv run python -m synthetic_med_data.scan_pages generated/batch_001/html/crf     -o generated/batch_001/png/crf
```

`--max-pages N` caps long documents and stamps "SCAN LIMITED TO N OF M PAGES" on the last kept page.

**4. Combine pages into per-document PDFs** (grayscale JPEG page streams, like real scanner output):

```bash
uv run python -m synthetic_med_data.scan_pdf generated/batch_001/png/reports -o generated/batch_001/scans_pdf/reports
uv run python -m synthetic_med_data.scan_pdf generated/batch_001/png/lab     -o generated/batch_001/scans_pdf/lab
uv run python -m synthetic_med_data.scan_pdf generated/batch_001/png/notes   -o generated/batch_001/scans_pdf/notes
uv run python -m synthetic_med_data.scan_pdf generated/batch_001/png/crf     -o generated/batch_001/scans_pdf/crf
```

See `generated/batch_001/README.md` for what the committed batch contains (13 patients across 4 states, seed 12345).

## Repository layout

```
config/synthea.properties      Synthea overrides (exporters, realistic names, 1 thread)
scripts/get-synthea.sh         fetch the pinned, checksummed Synthea JAR
scripts/generate-batch.sh      multi-state batch generation + merge
scripts/merge_synthea_runs.py  merges per-state runs into one batch
src/synthetic_med_data/
  ehr_report.py                chart-summary HTML (report_type_01) + shared FHIR helpers
  lab_report.py                lab-printout HTML (lab_type_01)
  clinical_note.py             free-text note HTML (note_type_01)
  catalyst_eye_demo_paper.py   clinical-trial IOP visit form HTML (crf_type_01)
  catalyst_eye_demo_emr.py     ophthalmology EMR-export chart HTML (emr_type_01)
  assets/                      embedded handwriting font (Schoolbell subset, Apache-2.0)
  scan_pages.py                HTML → scan-look PNG pages
  scan_pdf.py                  PNG pages → per-document PDF
tests/                         pytest suite (35 tests)
generated/batch_001/           committed example batch (data + documents + scans)
```

## Development

Tooling: [Ruff](https://docs.astral.sh/ruff/) (lint + format), [ty](https://docs.astral.sh/ty/) (type check), [pytest](https://pytest.org). Pre-commit hooks run all of them via `uv run`, so versions always match `uv.lock`.

```bash
uv run pytest              # tests
uv run ruff check .        # lint (--fix to auto-fix)
uv run ruff format .       # format
uv run ty check            # type check
uv run pre-commit run --all-files
```

## Licensing notes

Synthea is Apache-2.0. Runtime image handling uses Pillow only (MIT-CMU) — permissive and safe for commercial closed-source use; LGPL alternatives (e.g. img2pdf) were deliberately avoided.
