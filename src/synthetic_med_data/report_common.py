"""Shared building blocks for the HTML document generators.

FHIR bundle helpers, the synthetic-data markings (banner text, watermark
tile), text humanization (dates, SNOMED semantic tags), and the common CLI.
Document modules (ehr_report, ehr_summary, lab_report, clinical_note) import
from here and keep only their own layout and section logic.
"""

import argparse
import json
import re
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

Resource = dict[str, Any]

UUID_SUFFIX = re.compile(r"_[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$")

SYNTHETIC_NOTICE = (
    "SYNTHETIC DATA &mdash; No real patient information is contained in this document."
)

# Diagonal "SYNTHETIC DATA" tile used as a repeating watermark background so
# coverage is uniform regardless of page length (URL-encoded inline SVG).
WATERMARK_URI = (
    "data:image/svg+xml,%3Csvg%20xmlns='http://www.w3.org/2000/svg'"
    "%20width='460'%20height='300'%3E%3Ctext%20x='230'%20y='160'"
    "%20text-anchor='middle'%20transform='rotate(-32%20230%20150)'"
    "%20font-family='Arial'%20font-weight='700'%20font-size='40'"
    "%20fill='rgba(180,30,30,0.0896)'%3ESYNTHETIC%20DATA%3C/text%3E%3C/svg%3E"
)

WATERMARK_HTML = '<div class="watermark"></div>'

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


def banner_html() -> str:
    return f'<div class="synthetic-banner">&#9888; {SYNTHETIC_NOTICE}</div>'


def document_name(bundle_path: Path, suffix: str) -> str:
    return f"{UUID_SUFFIX.sub('', bundle_path.stem)}_{suffix}.html"


# --- FHIR bundle helpers --------------------------------------------------


def by_type(bundle: Resource) -> dict[str, list[Resource]]:
    grouped: dict[str, list[Resource]] = {}
    for entry in bundle.get("entry", []):
        resource = entry["resource"]
        grouped.setdefault(resource["resourceType"], []).append(resource)
    return grouped


def concept_text(concept: Resource | None) -> str:
    if not concept:
        return ""
    if concept.get("text"):
        return str(concept["text"])
    codings = concept.get("coding", [])
    return str(codings[0].get("display", "")) if codings else ""


def date_of(value: str | None) -> str:
    return value[:10] if value else ""


def datetime_of(value: str | None) -> str:
    return f"{value[:10]} {value[11:16]}" if value else ""


def quantity(observation: Resource) -> str:
    q = observation.get("valueQuantity")
    if q is not None:
        value = q.get("value")
        num = f"{value:g}" if isinstance(value, int | float) else str(value)
        return f"{num} {q.get('unit', '')}".strip()
    for key in ("valueCodeableConcept", "valueString"):
        if key in observation:
            v = observation[key]
            return concept_text(v) if isinstance(v, dict) else str(v)
    if "component" in observation:
        parts = {concept_text(c.get("code")): c for c in observation["component"]}
        systolic = next((c for name, c in parts.items() if "Systolic" in name), None)
        diastolic = next((c for name, c in parts.items() if "Diastolic" in name), None)
        if systolic and diastolic:
            s = systolic.get("valueQuantity", {})
            d = diastolic.get("valueQuantity", {})
            return f"{s.get('value'):g}/{d.get('value'):g} {s.get('unit', '')}".strip()
    return ""


def clinical_status(resource: Resource) -> str:
    codings = resource.get("clinicalStatus", {}).get("coding", [])
    return str(codings[0].get("code", "")) if codings else ""


def data_as_of(resources: dict[str, list[Resource]]) -> str:
    dates = [
        e.get("period", {}).get("end") or e.get("period", {}).get("start", "")
        for e in resources.get("Encounter", [])
    ]
    return date_of(max(dates)) if dates else ""


def age_at(birth_date: str, reference: str) -> str:
    if not birth_date or not reference:
        return ""
    years = int(reference[:4]) - int(birth_date[:4])
    if reference[5:10] < birth_date[5:10]:
        years -= 1
    return f"{years} years"


def patient_extension_text(patient: Resource, url_suffix: str) -> str:
    for ext in patient.get("extension", []):
        if ext.get("url", "").endswith(url_suffix):
            for sub in ext.get("extension", []):
                if sub.get("url") == "text":
                    return str(sub.get("valueString", ""))
    return ""


def identifiers(patient: Resource) -> dict[str, str]:
    found = {}
    for ident in patient.get("identifier", []):
        label = concept_text(ident.get("type")) or "Identifier"
        found[label] = str(ident.get("value", ""))
    return found


def official_name(patient: Resource, use: str = "official") -> str:
    for name in patient.get("name", []):
        if name.get("use") == use:
            return " ".join([*name.get("given", []), name.get("family", "")]).strip()
    return ""


def facility_of(resources: dict[str, list[Resource]], default: str = "Unknown facility") -> str:
    providers = Counter(
        e.get("serviceProvider", {}).get("display", "")
        for e in resources.get("Encounter", [])
        if e.get("serviceProvider", {}).get("display")
    )
    return providers.most_common(1)[0][0] if providers else default


# --- text humanization ----------------------------------------------------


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


# --- CLI ------------------------------------------------------------------


def run_cli(
    description: str | None,
    render: Callable[[Resource], str],
    name_for: Callable[[Path], str],
) -> None:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument(
        "bundles", type=Path, help="FHIR R4 bundle JSON file, or a directory of bundles"
    )
    parser.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        required=True,
        help="directory to write the HTML documents into",
    )
    args = parser.parse_args()
    paths = sorted(args.bundles.glob("*.json")) if args.bundles.is_dir() else [args.bundles]
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for path in paths:
        bundle = json.loads(path.read_text())
        output = args.output_dir / name_for(path)
        output.write_text(render(bundle))
        print(output)
