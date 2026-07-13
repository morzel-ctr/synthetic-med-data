# Batch 001 — Synthetic Patient Cohort

Fully synthetic medical records for **13 patients** (10 living, plus 3 deceased patients Synthea produced while filling the living quota), generated with [Synthea](https://github.com/synthetichealth/synthea) **v4.0.0**. No real patient data is involved.

Patients have **realistic names** (e.g. "Wilhelmina Farrell", "Buck Hilpert" — digit suffixes disabled via config) and come from **10 cities across 4 states**: Massachusetts (5), California (3), Texas (3), Washington (2). Each has a lifelong medical history simulated up to the reference date 2026-07-13.

The **same records are exported in two formats**:

| Folder | Format | Contents |
|--------|--------|----------|
| `csv/` | CSV (18 files) | One file per record type: `patients.csv` (13 rows), `encounters.csv` (1,000), `conditions.csv` (476), `medications.csv` (699), `observations.csv` (10,247), `procedures.csv` (2,084), `immunizations.csv` (177), plus care plans, allergies, devices, imaging studies, supplies, claims, payers, providers, organizations |
| `fhir/` | FHIR R4 (JSON) | One transaction bundle per patient (13 files), named `FirstName_LastName_<uuid>.json` |
| `metadata/` | JSON | Synthea run metadata, one file per state run |

Note: `payers.csv`, `organizations.csv` and `providers.csv` are run-level reference tables, so they contain one row-set per state run (e.g. each payer appears 4× with per-run statistics). All patient-level clinical files merge cleanly with globally unique IDs.

## HTML documents

Human-readable documents derived from the FHIR bundles (one per patient per type, all carrying a red SYNTHETIC DATA banner and a diagonal watermark):

| Folder | Document | Generator |
|--------|----------|-----------|
| `html/reports/` | `*_report_type_01.html` — EHR chart-summary export (demographics, problem list, medications, vitals, labs, procedures, encounters) | `synthetic_med_data.ehr_report` |
| `html/reports/` | `*_report_type_02.html` — free-form patient summary: bulleted condition/medication/procedure blocks and inline vitals chips instead of tables; RxNorm pack names humanized | `synthetic_med_data.ehr_summary` |
| `html/lab/` | `*_lab_type_01.html` — clinical laboratory printout (panels with H/L flags against standard adult reference intervals) | `synthetic_med_data.lab_report` |
| `html/notes/` | `*_note_type_01.html` — free-text progress note (two prose paragraphs: active problems, recent procedures) with PHI-style identifiers woven in for de-identification testing | `synthetic_med_data.clinical_note` |

Regenerate with:

```bash
uv run python -m synthetic_med_data.ehr_report generated/batch_001/fhir -o generated/batch_001/html/reports
uv run python -m synthetic_med_data.ehr_summary generated/batch_001/fhir -o generated/batch_001/html/reports
uv run python -m synthetic_med_data.lab_report generated/batch_001/fhir -o generated/batch_001/html/lab
uv run python -m synthetic_med_data.clinical_note generated/batch_001/fhir -o generated/batch_001/html/notes
```

## Scan-look PNGs

`png/reports/`, `png/lab/` and `png/notes/` mirror the HTML folders as grayscale PNG pages that look like scanned documents (US Letter pagination, slight per-document rotation, paper texture, softened contrast). One PNG per page, named `<doc>_page_NN.png` — 150 pages total, ~180 KB per page (120 DPI, 16 gray levels). Lab scans are capped at 3 pages per patient; when pages are omitted, the last page carries a stamped notice ("SCAN LIMITED TO 3 OF N PAGES - REMAINING RESULTS NOT INCLUDED"). Deterministic: rotation and texture derive from hashes, so re-running reproduces identical bytes.

Regenerate with (requires Chrome/Chromium and poppler-utils):

```bash
uv run python -m synthetic_med_data.scan_pages generated/batch_001/html/reports -o generated/batch_001/png/reports
uv run python -m synthetic_med_data.scan_pages generated/batch_001/html/lab -o generated/batch_001/png/lab --max-pages 3
uv run python -m synthetic_med_data.scan_pages generated/batch_001/html/notes -o generated/batch_001/png/notes
```

## Scan PDFs

`scans_pdf/reports/`, `scans_pdf/lab/` and `scans_pdf/notes/` combine each document's PNG pages into a single PDF (one per patient per type, 52 total, US Letter, grayscale JPEG page streams like real scanner output). Assembled with Pillow only (MIT-CMU license — safe for commercial closed-source use). Byte-deterministic: PDF timestamps are pinned to the batch reference date.

Regenerate with:

```bash
uv run python -m synthetic_med_data.scan_pdf generated/batch_001/png/reports -o generated/batch_001/scans_pdf/reports
uv run python -m synthetic_med_data.scan_pdf generated/batch_001/png/lab -o generated/batch_001/scans_pdf/lab
uv run python -m synthetic_med_data.scan_pdf generated/batch_001/png/notes -o generated/batch_001/scans_pdf/notes
```

## How it was created

From the repository root:

```bash
./scripts/generate-batch.sh generated/batch_001 12345
```

The script (see `scripts/generate-batch.sh`):

1. Fetches the pinned, sha256-verified Synthea v4.0.0 JAR via `scripts/get-synthea.sh` (~215 MB, gitignored) — requires Java 11+.
2. Runs Synthea once per state (Synthea generates a single state per invocation): Massachusetts/California/Texas/Washington with 3/3/2/2 living patients, seeds 12345/12346/12347/12348 (base seed + run index), clinician seed equal to each run's seed, reference date `20260713`, and the repo config `config/synthea.properties` (enables the CSV exporter alongside the default FHIR R4 exporter, disables hospital/practitioner/CDW/X12 extras, turns off name digit-suffixes, forces single-threaded generation).
3. Merges the four runs into flat `csv/`, `fhir/` and `metadata/` folders with `scripts/merge_synthea_runs.py` (CSV headers written once, rows in run order).

## Reproducibility

Re-running the command above regenerates `csv/` and `fhir/` **byte-identically** (verified). All sources of nondeterminism are pinned: population seed, clinician seed, reference date, and single-threaded generation (thread timing otherwise varies CSV row order and claim-transaction IDs). Only `metadata/` differs between runs — its file names and content embed the wall-clock run timestamp.
