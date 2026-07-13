"""Render a free-text clinical progress note from a FHIR R4 bundle.

Report note_type_01: two narrative paragraphs — the patient's active
problems, then recently undergone procedures — written in natural clinical
prose with identifying details (name, DOB, address, phone, MRN, provider)
deliberately woven in. Intended for assessing free-text reading and
de-identification; the data is synthetic, as the banner and watermark state.
SNOMED semantic tags like "(disorder)" are stripped for natural prose.
"""

import argparse
import json
import re
from collections import Counter
from html import escape
from pathlib import Path
from typing import Any

from synthetic_med_data.ehr_report import (
    SYNTHETIC_NOTICE,
    UUID_SUFFIX,
    WATERMARK_HTML,
    WATERMARK_URI,
    age_at,
    by_type,
    clinical_status,
    concept_text,
    identifiers,
    official_name,
)

Resource = dict[str, Any]

REPORT_SUFFIX = "note_type_01"
MAX_PROBLEMS = 8
MAX_PROCEDURES = 6

MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]

SEMANTIC_TAG = re.compile(r"\s*\([^)]*\)\s*$")


def report_name(bundle_path: Path) -> str:
    return f"{UUID_SUFFIX.sub('', bundle_path.stem)}_{REPORT_SUFFIX}.html"


def prettify(term: str) -> str:
    cleaned = SEMANTIC_TAG.sub("", term).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    if len(cleaned) > 1 and cleaned[1].islower():
        cleaned = cleaned[0].lower() + cleaned[1:]
    return cleaned


def human_date(value: str) -> str:
    if not value or len(value) < 10:
        return ""
    year, month, day = int(value[:4]), int(value[5:7]), int(value[8:10])
    return f"{MONTHS[month - 1]} {day}, {year}"


def prose_join(items: list[str]) -> str:
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + (", and " if len(items) > 2 else " and ") + items[-1]


def pronouns(gender: str) -> tuple[str, str]:
    return {"female": ("she", "her"), "male": ("he", "his")}.get(gender, ("they", "their"))


def procedure_start(procedure: Resource) -> str:
    return procedure.get("performedPeriod", {}).get("start") or procedure.get(
        "performedDateTime", ""
    )


def problems_paragraph(patient: Resource, resources: dict[str, list[Resource]]) -> str:
    name = official_name(patient)
    ids = identifiers(patient)
    address = (patient.get("address") or [{}])[0]
    address_text = ", ".join(
        filter(
            None,
            [
                " ".join(address.get("line", [])),
                address.get("city", ""),
                f"{address.get('state', '')} {address.get('postalCode', '')}".strip(),
            ],
        )
    )
    phone = next(
        (t.get("value", "") for t in patient.get("telecom", []) if t.get("system") == "phone"),
        "",
    )
    encounters = resources.get("Encounter", [])
    last = max(encounters, key=lambda e: e.get("period", {}).get("start", ""), default={})
    seen_on = human_date(last.get("period", {}).get("start", ""))
    doctor = next(
        (
            p.get("individual", {}).get("display", "")
            for p in last.get("participant", [])
            if p.get("individual", {}).get("display")
        ),
        "",
    )
    facility = str(last.get("serviceProvider", {}).get("display", ""))
    age = age_at(
        patient.get("birthDate", ""), last.get("period", {}).get("start", "")
    ).removesuffix(" years")
    sex = {"female": "woman", "male": "man"}.get(str(patient.get("gender", "")), "patient")
    subject, possessive = pronouns(str(patient.get("gender", "")))

    sentences = [
        f"{name} is a {age}-year-old {sex} born on {human_date(patient.get('birthDate', ''))}"
        f" (MRN {ids.get('Medical Record Number', patient.get('id', ''))}),"
        f" residing at {address_text}" + (f", reachable at {phone}" if phone else "") + "."
    ]
    if seen_on:
        visit = f"{subject.capitalize()} was last seen on {seen_on}"
        if doctor:
            visit += f" by {doctor}"
        if facility:
            visit += f" at {facility}"
        sentences.append(visit + ".")

    active = [
        c
        for c in resources.get("Condition", [])
        if clinical_status(c) == "active" and concept_text(c.get("code"))
    ]
    active.sort(key=lambda c: c.get("onsetDateTime", ""), reverse=True)
    if active:
        phrases = [
            f"{prettify(concept_text(c.get('code')))}"
            + (f" (since {c.get('onsetDateTime', '')[:4]})" if c.get("onsetDateTime") else "")
            for c in active[:MAX_PROBLEMS]
        ]
        lead = f"{possessive.capitalize()} active problem list includes"
        if len(active) > MAX_PROBLEMS:
            lead = (
                f"{possessive.capitalize()} active problem list includes, among "
                f"{len(active)} documented problems,"
            )
        sentences.append(f"{lead} {prose_join(phrases)}.")
    else:
        sentences.append(f"{subject.capitalize()} has no active problems on file.")
    if patient.get("deceasedDateTime"):
        sentences.append(f"The patient died on {human_date(patient.get('deceasedDateTime', ''))}.")
    return " ".join(sentences)


def procedures_paragraph(patient: Resource, resources: dict[str, list[Resource]]) -> str:
    first_name = official_name(patient).split(" ")[0]
    subject, _ = pronouns(str(patient.get("gender", "")))
    procedures = [p for p in resources.get("Procedure", []) if concept_text(p.get("code"))]
    procedures.sort(key=procedure_start, reverse=True)
    facilities = Counter(
        e.get("serviceProvider", {}).get("display", "")
        for e in resources.get("Encounter", [])
        if e.get("serviceProvider", {}).get("display")
    )
    facility = facilities.most_common(1)[0][0] if facilities else ""

    if not procedures:
        text = f"{first_name} has no documented procedures on file."
    else:
        recent = procedures[:MAX_PROCEDURES]
        phrases = [
            f"{prettify(concept_text(p.get('code')))} on {human_date(procedure_start(p))}"
            for p in recent
        ]
        text = f"Recently, {first_name} has undergone {prose_join(phrases)}."
        if len(procedures) > MAX_PROCEDURES:
            text += (
                f" These are the most recent of {len(procedures)} procedures"
                " documented in the record."
            )
    if facility and not patient.get("deceasedDateTime"):
        text += f" {subject.capitalize()} will continue to be followed at {facility}."
    return text


STYLE = """
  :root { color-scheme: light; }
  * { box-sizing: border-box; }
  body { font: 14px/1.7 Georgia, "Times New Roman", serif; color: #1a1a1a; margin: 0;
         background: #f2f2f2; }
  .page { max-width: 8.5in; margin: 0 auto; background: #fff; padding: 0.8in 0.9in;
          box-shadow: 0 0 6px rgba(0,0,0,.25); position: relative; overflow: hidden; }
  .watermark { position: absolute; inset: 0; pointer-events: none; z-index: 2;
          background: url("__WATERMARK__") repeat;
          print-color-adjust: exact; -webkit-print-color-adjust: exact; }
  .content { position: relative; z-index: 1; }
  .synthetic-banner { border: 3px solid #b41e1e; background: repeating-linear-gradient(
          -45deg, #fff5f5, #fff5f5 14px, #ffe3e3 14px, #ffe3e3 28px);
          color: #7a1010; font: 700 13px/1.45 Arial, sans-serif; padding: 9px 12px;
          text-align: center; margin: 0 0 16px; letter-spacing: .02em; }
  header.note { border-bottom: 2px solid #1a1a1a; padding-bottom: 8px; margin-bottom: 14px; }
  header.note .facility { font: 700 13px Arial, sans-serif; letter-spacing: .06em;
          text-transform: uppercase; }
  header.note h1 { font: 700 19px Georgia, serif; margin: 4px 0 2px; }
  header.note .meta { font: 12px Arial, sans-serif; color: #444; }
  p.narrative { margin: 0 0 14px; text-align: justify; }
  .signature { margin-top: 26px; font: 13px Arial, sans-serif; }
  .signature .sig-name { font-weight: 700; }
  footer { margin-top: 20px; font: 11px Arial, sans-serif; color: #333;
          border-top: 1px solid #999; padding-top: 6px; }
  @media print { body { background: #fff; } .page { box-shadow: none; padding: 0; } }
""".replace("__WATERMARK__", WATERMARK_URI)


def render_report(bundle: Resource) -> str:
    resources = by_type(bundle)
    patient = resources["Patient"][0]
    name = official_name(patient)
    ids = identifiers(patient)

    encounters = resources.get("Encounter", [])
    last = max(encounters, key=lambda e: e.get("period", {}).get("start", ""), default={})
    note_date = human_date(last.get("period", {}).get("start", ""))
    doctor = next(
        (
            p.get("individual", {}).get("display", "")
            for p in last.get("participant", [])
            if p.get("individual", {}).get("display")
        ),
        "Attending Physician",
    )
    facility = str(last.get("serviceProvider", {}).get("display", "")) or "Unknown facility"

    banner = f'<div class="synthetic-banner">&#9888; {SYNTHETIC_NOTICE}</div>'
    paragraphs = (
        f'<p class="narrative">{escape(problems_paragraph(patient, resources))}</p>'
        f'<p class="narrative">{escape(procedures_paragraph(patient, resources))}</p>'
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Progress Note &mdash; {escape(name)} (SYNTHETIC)</title>
<style>{STYLE}</style>
</head>
<body>
<div class="page">
{WATERMARK_HTML}
<div class="content">
{banner}
<header class="note">
<div class="facility">{escape(facility)}</div>
<h1>Progress Note</h1>
<div class="meta">Patient: {escape(name)} &nbsp;|&nbsp; DOB: {escape(patient.get("birthDate", ""))}
&nbsp;|&nbsp; MRN: {escape(ids.get("Medical Record Number", patient.get("id", "")))}
&nbsp;|&nbsp; Date of note: {escape(note_date)}</div>
</header>
{paragraphs}
<div class="signature">
Electronically signed by<br>
<span class="sig-name">{escape(doctor)}</span><br>
{escape(facility)}{f" &mdash; {escape(note_date)}" if note_date else ""}
</div>
<footer>
Free-text note generated from a FHIR R4 bundle produced by Synthea.
</footer>
</div>
</div>
</body>
</html>
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "bundles", type=Path, help="FHIR R4 bundle JSON file, or a directory of bundles"
    )
    parser.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        required=True,
        help="directory to write the HTML notes into",
    )
    args = parser.parse_args()
    paths = sorted(args.bundles.glob("*.json")) if args.bundles.is_dir() else [args.bundles]
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for path in paths:
        bundle = json.loads(path.read_text())
        output = args.output_dir / report_name(path)
        output.write_text(render_report(bundle))
        print(output)


if __name__ == "__main__":
    main()
