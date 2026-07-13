"""Render the laboratory results from a FHIR R4 bundle as a lab-report HTML page.

Report lab_type_01: mimics a clinical laboratory printout (monospace, boxed
panels, H/L flags against standard reference intervals) — a deliberately
different layout from the chart-summary report type 01. Reference intervals
are standard adult values keyed by LOINC code; Synthea does not export
ranges, and flags are computed against these intervals.
"""

import argparse
import json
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
    concept_text,
    date_of,
    datetime_of,
    identifiers,
    official_name,
)

Resource = dict[str, Any]

REPORT_SUFFIX = "lab_type_01"

# Standard adult reference intervals by LOINC code: (low, high, display text).
# Open-ended bounds use None. Sources: common clinical laboratory intervals.
REFERENCE_INTERVALS: dict[str, tuple[float | None, float | None, str]] = {
    "6690-2": (4.5, 11.0, "4.5-11.0"),  # Leukocytes 10*3/uL
    "789-8": (3.9, 5.9, "3.9-5.9"),  # Erythrocytes 10*6/uL
    "718-7": (12.0, 17.5, "12.0-17.5"),  # Hemoglobin g/dL
    "4544-3": (36.0, 50.0, "36-50"),  # Hematocrit %
    "787-2": (80.0, 100.0, "80-100"),  # MCV fL
    "785-6": (27.0, 33.0, "27-33"),  # MCH pg
    "786-4": (33.0, 36.0, "33-36"),  # MCHC g/dL
    "21000-5": (39.0, 46.0, "39-46"),  # RDW fL
    "777-3": (150.0, 450.0, "150-450"),  # Platelets 10*3/uL
    "32207-3": (9.0, 17.0, "9-17"),  # Platelet distribution width fL
    "32623-1": (7.4, 10.4, "7.4-10.4"),  # Platelet mean volume fL
    "2093-3": (None, 200.0, "<200"),  # Total cholesterol mg/dL
    "2571-8": (None, 150.0, "<150"),  # Triglycerides mg/dL
    "18262-6": (None, 130.0, "<130"),  # LDL cholesterol mg/dL
    "2085-9": (40.0, None, ">40"),  # HDL cholesterol mg/dL
}


def report_name(bundle_path: Path) -> str:
    return f"{UUID_SUFFIX.sub('', bundle_path.stem)}_{REPORT_SUFFIX}.html"


def loinc_code(resource: Resource) -> str:
    for coding in resource.get("code", {}).get("coding", []):
        if "loinc" in coding.get("system", ""):
            return str(coding.get("code", ""))
    return ""


def short_test_name(resource: Resource) -> str:
    return concept_text(resource.get("code")).split(" [")[0]


def is_lab(resource: Resource) -> bool:
    for category in resource.get("category", []):
        for coding in category.get("coding", []):
            if coding.get("code") in ("LAB", "laboratory"):
                return True
    return False


def flag_for(code: str, value: float) -> str:
    interval = REFERENCE_INTERVALS.get(code)
    if not interval:
        return ""
    low, high, _ = interval
    if low is not None and value < low:
        return "L"
    if high is not None and value > high:
        return "H"
    return ""


def result_row(observation: Resource) -> str:
    code = loinc_code(observation)
    q = observation.get("valueQuantity", {})
    value = q.get("value")
    if isinstance(value, int | float):
        result, flag = f"{value:g}", flag_for(code, float(value))
    else:
        result, flag = (
            concept_text(observation.get("valueCodeableConcept"))
            or str(observation.get("valueString", "")),
            "",
        )
    interval = REFERENCE_INTERVALS.get(code)
    reference = interval[2] if interval else ""
    flag_cls = ' class="flag"' if flag else ""
    cells = [
        f"<td>{escape(short_test_name(observation))}</td>",
        f"<td>{escape(result)}</td>",
        f"<td{flag_cls}>{flag}</td>",
        f"<td>{escape(str(q.get('unit', '')))}</td>",
        f"<td>{escape(reference)}</td>",
    ]
    return f"<tr>{''.join(cells)}</tr>"


def panel_html(title: str, collected: str, reported: str, observations: list[Resource]) -> str:
    rows = "".join(result_row(o) for o in observations)
    meta = f"Collected: {escape(datetime_of(collected))}"
    if reported:
        meta += f" &nbsp;|&nbsp; Reported: {escape(datetime_of(reported))}"
    return (
        '<div class="panel">'
        f'<div class="panel-head"><span>{escape(title.upper())}</span>'
        f"<span>{meta} &nbsp;|&nbsp; FINAL</span></div>"
        "<table><thead><tr><th>Test</th><th>Result</th><th>Flag</th>"
        "<th>Units</th><th>Reference interval</th></tr></thead>"
        f"<tbody>{rows}</tbody></table></div>"
    )


def panels(resources: dict[str, list[Resource]]) -> list[str]:
    observations = {o["id"]: o for o in resources.get("Observation", []) if is_lab(o)}
    referenced: set[str] = set()
    parts: list[tuple[str, str]] = []  # (sort key, html)

    for report in resources.get("DiagnosticReport", []):
        if not is_lab(report):
            continue
        members = []
        for ref in report.get("result", []):
            oid = ref.get("reference", "").removeprefix("urn:uuid:")
            if oid in observations:
                members.append(observations[oid])
                referenced.add(oid)
        if not members:
            continue
        collected = report.get("effectiveDateTime", "")
        html = panel_html(
            concept_text(report.get("code")), collected, report.get("issued", ""), members
        )
        parts.append((collected, html))

    leftovers = [o for oid, o in observations.items() if oid not in referenced]
    by_date: dict[str, list[Resource]] = {}
    for o in leftovers:
        by_date.setdefault(o.get("effectiveDateTime", ""), []).append(o)
    for collected, members in by_date.items():
        html = panel_html("Miscellaneous laboratory results", collected, "", members)
        parts.append((collected, html))

    parts.sort(key=lambda p: p[0], reverse=True)
    return [html for _, html in parts]


STYLE = """
  :root { color-scheme: light; }
  * { box-sizing: border-box; }
  body { font: 12px/1.5 "Courier New", Courier, monospace; color: #000; margin: 0;
         background: #f2f2f2; }
  .page { max-width: 8.5in; margin: 0 auto; background: #fff; padding: 0.6in 0.65in;
          box-shadow: 0 0 6px rgba(0,0,0,.25); position: relative; overflow: hidden; }
  .watermark { position: absolute; inset: 0; pointer-events: none; z-index: 2;
          background: url("__WATERMARK__") repeat;
          print-color-adjust: exact; -webkit-print-color-adjust: exact; }
  .content { position: relative; z-index: 1; }
  .synthetic-banner { border: 3px solid #b41e1e; background: repeating-linear-gradient(
          -45deg, #fff5f5, #fff5f5 14px, #ffe3e3 14px, #ffe3e3 28px);
          color: #7a1010; font: 700 13px/1.45 Arial, sans-serif; padding: 9px 12px;
          text-align: center; margin: 0 0 12px; letter-spacing: .02em; }
  header.lab { border: 3px double #000; padding: 8px 12px; text-align: center; }
  header.lab h1 { font-size: 17px; letter-spacing: .18em; margin: 0; }
  header.lab .facility { font-weight: 700; }
  .info { display: grid; grid-template-columns: 1fr 1fr; gap: 0 18px; margin: 10px 0 14px;
          border: 1px solid #000; padding: 6px 10px; }
  .info div { display: flex; justify-content: space-between; gap: 8px;
          border-bottom: 1px dotted #999; padding: 1px 0; }
  .info b { text-transform: uppercase; font-size: 11px; }
  .panel { border: 1px solid #000; margin-bottom: 14px; }
  .panel-head { display: flex; justify-content: space-between; gap: 10px; background: #000;
          color: #fff; font-weight: 700; font-size: 11px; padding: 3px 8px; flex-wrap: wrap; }
  table { width: 100%; border-collapse: collapse; }
  th, td { text-align: left; padding: 2px 8px; font-size: 12px; }
  thead th { border-bottom: 1px solid #000; font-size: 11px; text-transform: uppercase; }
  tbody tr:nth-child(even) { background: #f7f7f7; }
  td.flag { font-weight: 700; color: #a00000; }
  .legend { font-size: 11px; margin: 4px 0 0; }
  footer { margin-top: 16px; font-size: 11px; border-top: 1px solid #000; padding-top: 6px; }
  @media print { body { background: #fff; } .page { box-shadow: none; padding: 0; } }
""".replace("__WATERMARK__", WATERMARK_URI)


def render_report(bundle: Resource) -> str:
    resources = by_type(bundle)
    patient = resources["Patient"][0]
    name = official_name(patient)
    ids = identifiers(patient)

    lab_dates = [
        o.get("effectiveDateTime", "") for o in resources.get("Observation", []) if is_lab(o)
    ]
    latest = max(lab_dates, default="")
    providers = Counter(
        e.get("serviceProvider", {}).get("display", "")
        for e in resources.get("Encounter", [])
        if e.get("serviceProvider", {}).get("display")
    )
    facility = providers.most_common(1)[0][0] if providers else "Unknown facility"

    banner = f'<div class="synthetic-banner">&#9888; {SYNTHETIC_NOTICE}</div>'
    watermark = WATERMARK_HTML

    patient_info = [
        ("Patient", name),
        ("DOB", patient.get("birthDate", "")),
        ("Age", age_at(patient.get("birthDate", ""), latest)),
        ("Sex", str(patient.get("gender", ""))[:1].upper()),
        ("MRN", ids.get("Medical Record Number", patient.get("id", ""))),
        ("SSN (synthetic)", ids.get("Social Security Number", "")),
        ("Last collected", date_of(latest)),
        ("Report status", "FINAL"),
    ]
    info = "".join(
        f"<div><b>{escape(label)}</b><span>{escape(value)}</span></div>"
        for label, value in patient_info
        if value
    )

    panel_blocks = panels(resources)
    body = "".join(panel_blocks) if panel_blocks else "<p>No laboratory results on file.</p>"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Laboratory Report &mdash; {escape(name)} (SYNTHETIC)</title>
<style>{STYLE}</style>
</head>
<body>
<div class="page">
{watermark}
<div class="content">
{banner}
<header class="lab">
<h1>CLINICAL LABORATORY REPORT</h1>
<div class="facility">{escape(facility)} &mdash; LABORATORY SERVICES</div>
</header>
<div class="info">{info}</div>
{body}
<p class="legend">Flags: H = above reference interval, L = below reference interval.
Reference intervals are standard adult values; not patient-specific.</p>
<footer>
Cumulative laboratory report generated from a FHIR R4 bundle produced by Synthea.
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
        help="directory to write the HTML reports into",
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
