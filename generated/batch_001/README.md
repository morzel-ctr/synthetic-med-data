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
