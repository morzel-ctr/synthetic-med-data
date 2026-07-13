"""Render a FHIR R4 patient bundle as an EHR-export-style HTML report.

The output mimics a chart summary printed from an EHR system, with prominent
banners marking the content as synthetic. Deterministic: the "data as of"
stamp is derived from the newest record in the bundle, not the wall clock.
"""

from html import escape
from pathlib import Path
from typing import Any

from synthetic_med_data.report_common import (
    WATERMARK_HTML,
    WATERMARK_URI,
    Resource,
    age_at,
    banner_html,
    by_type,
    clinical_status,
    concept_text,
    data_as_of,
    date_of,
    datetime_of,
    document_name,
    facility_of,
    identifiers,
    official_name,
    patient_extension_text,
    quantity,
    run_cli,
)

REPORT_SUFFIX = "report_type_01"

ENCOUNTER_CLASSES = {
    "AMB": "Ambulatory",
    "EMER": "Emergency",
    "IMP": "Inpatient",
    "ACUTE": "Inpatient (acute)",
    "NONAC": "Inpatient (non-acute)",
    "OBSENC": "Observation",
    "PRENC": "Pre-admission",
    "SS": "Short stay",
    "VR": "Virtual",
    "HH": "Home health",
}


def report_name(bundle_path: Path) -> str:
    return document_name(bundle_path, REPORT_SUFFIX)


# --- HTML assembly -------------------------------------------------------


def tag(name: str, content: str, cls: str = "") -> str:
    attr = f' class="{cls}"' if cls else ""
    return f"<{name}{attr}>{content}</{name}>"


def table(headers: list[str], rows: list[list[str]], note: str = "") -> str:
    if not rows:
        return '<p class="empty">None recorded.</p>'
    head = "".join(tag("th", escape(h)) for h in headers)
    body = "".join(tag("tr", "".join(tag("td", escape(cell)) for cell in row)) for row in rows)
    suffix = f'<p class="note">{escape(note)}</p>' if note else ""
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>{suffix}"


def section(title: str, content: str) -> str:
    return f"<section><h2>{escape(title)}</h2>{content}</section>"


def capped(items: list[Any], limit: int, label: str) -> tuple[list[Any], str]:
    if len(items) <= limit:
        return items, ""
    return items[:limit], f"Showing the {limit} most recent of {len(items)} {label}."


def demographics_html(patient: Resource, as_of: str) -> str:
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
    ids = identifiers(patient)
    maiden = official_name(patient, use="maiden")
    fields = [
        ("Patient name", official_name(patient)),
        ("Maiden name", maiden),
        ("Date of birth", patient.get("birthDate", "")),
        ("Date of death", date_of(patient.get("deceasedDateTime"))),
        ("Age (as of data date)", age_at(patient.get("birthDate", ""), as_of)),
        ("Sex", str(patient.get("gender", "")).capitalize()),
        ("Marital status", concept_text(patient.get("maritalStatus"))),
        (
            "Race / Ethnicity",
            " / ".join(
                filter(
                    None,
                    [
                        patient_extension_text(patient, "us-core-race"),
                        patient_extension_text(patient, "us-core-ethnicity"),
                    ],
                )
            ),
        ),
        ("Address", address_text),
        ("Phone", phone),
        ("Medical record number", ids.get("Medical Record Number", patient.get("id", ""))),
        ("SSN (synthetic)", ids.get("Social Security Number", "")),
    ]
    rows = "".join(
        tag("tr", tag("th", escape(label)) + tag("td", escape(value)))
        for label, value in fields
        if value
    )
    return f'<table class="kv">{rows}</table>'


def conditions_html(conditions: list[Resource]) -> str:
    def row(c: Resource) -> list[str]:
        return [
            concept_text(c.get("code")),
            date_of(c.get("onsetDateTime")),
            date_of(c.get("abatementDateTime")) or "—",
            clinical_status(c) or "unknown",
        ]

    ordered = sorted(conditions, key=lambda c: c.get("onsetDateTime", ""), reverse=True)
    active = [c for c in ordered if clinical_status(c) == "active"]
    other = [c for c in ordered if clinical_status(c) != "active"]
    headers = ["Problem", "Onset", "Resolved", "Status"]
    html = tag("h3", "Active problems") + table(headers, [row(c) for c in active])
    if other:
        html += tag("h3", "Resolved / inactive") + table(headers, [row(c) for c in other])
    return html


def medications_html(medications: list[Resource]) -> str:
    ordered = sorted(medications, key=lambda m: m.get("authoredOn", ""), reverse=True)
    ordered.sort(key=lambda m: m.get("status") != "active")  # active first, stable
    shown, note = capped(ordered, 40, "medication orders")
    rows = [
        [
            concept_text(m.get("medicationCodeableConcept")),
            date_of(m.get("authoredOn")),
            str(m.get("status", "")),
            concept_text((m.get("reasonCode") or [None])[0]),
        ]
        for m in shown
    ]
    return table(["Medication", "Ordered", "Status", "Reason"], rows, note)


def observations_html(observations: list[Resource], category: str) -> tuple[str, str]:
    def obs_category(o: Resource) -> str:
        cats = o.get("category", [{}])
        codings = cats[0].get("coding", [{}]) if cats else [{}]
        return str(codings[0].get("code", ""))

    selected = [o for o in observations if obs_category(o) == category]
    return_latest = category == "vital-signs"
    if return_latest:
        latest: dict[str, Resource] = {}
        for o in sorted(selected, key=lambda o: o.get("effectiveDateTime", "")):
            latest[concept_text(o.get("code"))] = o
        shown, note = sorted(latest.values(), key=lambda o: concept_text(o.get("code"))), ""
    else:
        ordered = sorted(selected, key=lambda o: o.get("effectiveDateTime", ""), reverse=True)
        shown, note = capped(ordered, 30, "laboratory results")
    rows = [
        [
            datetime_of(o.get("effectiveDateTime")),
            concept_text(o.get("code")),
            quantity(o) or "—",
        ]
        for o in shown
    ]
    return table(["Date", "Observation", "Result"], rows, note), (
        date_of(max((o.get("effectiveDateTime", "") for o in selected), default=""))
    )


def procedures_html(procedures: list[Resource]) -> str:
    def start(p: Resource) -> str:
        return p.get("performedPeriod", {}).get("start") or p.get("performedDateTime", "")

    ordered = sorted(procedures, key=start, reverse=True)
    shown, note = capped(ordered, 30, "procedures")
    rows = [
        [date_of(start(p)), concept_text(p.get("code")), str(p.get("status", ""))] for p in shown
    ]
    return table(["Date", "Procedure", "Status"], rows, note)


def immunizations_html(immunizations: list[Resource]) -> str:
    ordered = sorted(immunizations, key=lambda i: i.get("occurrenceDateTime", ""), reverse=True)
    rows = [
        [date_of(i.get("occurrenceDateTime")), concept_text(i.get("vaccineCode"))] for i in ordered
    ]
    return table(["Date", "Vaccine"], rows)


def allergies_html(allergies: list[Resource]) -> str:
    if not allergies:
        return '<p class="nka">No Known Allergies</p>'
    rows = [
        [
            concept_text(a.get("code")),
            str((a.get("category") or [""])[0]),
            str(a.get("criticality", "")),
            clinical_status(a),
        ]
        for a in allergies
    ]
    return table(["Allergen", "Category", "Criticality", "Status"], rows)


def encounters_html(encounters: list[Resource]) -> str:
    ordered = sorted(encounters, key=lambda e: e.get("period", {}).get("start", ""), reverse=True)
    shown, note = capped(ordered, 25, "encounters")
    rows = []
    for e in shown:
        types = e.get("type") or [None]
        rows.append(
            [
                datetime_of(e.get("period", {}).get("start")),
                concept_text(types[0]),
                ENCOUNTER_CLASSES.get(e.get("class", {}).get("code", ""), ""),
                str(e.get("serviceProvider", {}).get("display", "")),
            ]
        )
    return table(["Date", "Type", "Class", "Provider"], rows, note)


def care_plans_html(care_plans: list[Resource]) -> str:
    rows = []
    for plan in sorted(care_plans, key=lambda p: p.get("period", {}).get("start", "")):
        for category in plan.get("category", []):
            name = concept_text(category)
            if name:
                rows.append(
                    [
                        date_of(plan.get("period", {}).get("start")),
                        date_of(plan.get("period", {}).get("end")) or "ongoing",
                        name,
                        str(plan.get("status", "")),
                    ]
                )
                break
    return table(["Start", "End", "Care plan", "Status"], rows)


STYLE = """
  :root { color-scheme: light; }
  * { box-sizing: border-box; }
  body { font-family: "Times New Roman", Georgia, serif; color: #111; margin: 0;
         background: #f2f2f2; }
  .page { max-width: 8.5in; margin: 0 auto; background: #fff; padding: 0.7in 0.75in;
          box-shadow: 0 0 6px rgba(0,0,0,.25); position: relative; overflow: hidden; }
  .watermark { position: absolute; inset: 0; pointer-events: none; z-index: 2;
          background: url("__WATERMARK__") repeat;
          print-color-adjust: exact; -webkit-print-color-adjust: exact; }
  .content { position: relative; z-index: 1; }
  .synthetic-banner { border: 3px solid #b41e1e; background: repeating-linear-gradient(
          -45deg, #fff5f5, #fff5f5 14px, #ffe3e3 14px, #ffe3e3 28px);
          color: #7a1010; font: 700 13px/1.45 Arial, sans-serif; padding: 9px 12px;
          text-align: center; margin: 0 0 14px; letter-spacing: .02em; }
  header.doc h1 { font-size: 21px; margin: 2px 0 1px; }
  header.doc .facility { font: 600 13px Arial, sans-serif; }
  header.doc .meta { font: 12px Arial, sans-serif; color: #333; margin-bottom: 4px; }
  hr.rule { border: 0; border-top: 2px solid #111; margin: 8px 0 4px; }
  section { margin-top: 14px; }
  h2 { font: 700 13px Arial, sans-serif; background: #dcdcdc; border: 1px solid #999;
       padding: 3px 7px; margin: 0 0 6px; text-transform: uppercase; letter-spacing: .04em; }
  h3 { font: 700 12px Arial, sans-serif; margin: 8px 0 3px; }
  table { width: 100%; border-collapse: collapse; font: 12px Arial, sans-serif; }
  th, td { border: 1px solid #aaa; padding: 3px 6px; text-align: left; vertical-align: top; }
  thead th { background: #efefef; }
  table.kv th { width: 200px; background: #efefef; font-weight: 700; }
  p.empty, p.note { font: italic 11px Arial, sans-serif; color: #444; margin: 3px 0; }
  p.nka { font: 700 12px Arial, sans-serif; margin: 3px 0; }
  footer { margin-top: 18px; font: 11px Arial, sans-serif; color: #333; }
  @media print { body { background: #fff; } .page { box-shadow: none; padding: 0; } }
""".replace("__WATERMARK__", WATERMARK_URI)


def render_report(bundle: Resource) -> str:
    resources = by_type(bundle)
    patient = resources["Patient"][0]
    as_of = data_as_of(resources)
    name = official_name(patient)

    facility = facility_of(resources)

    labs_html, _ = observations_html(resources.get("Observation", []), "laboratory")
    vitals_html, last_vitals = observations_html(resources.get("Observation", []), "vital-signs")

    banner = banner_html()
    watermark = WATERMARK_HTML

    sections = [
        section("Patient demographics", demographics_html(patient, as_of)),
        section("Allergies", allergies_html(resources.get("AllergyIntolerance", []))),
        section("Problem list", conditions_html(resources.get("Condition", []))),
        section("Medications", medications_html(resources.get("MedicationRequest", []))),
        section("Immunizations", immunizations_html(resources.get("Immunization", []))),
        section(f"Vital signs (most recent per measure, last recorded {last_vitals})", vitals_html),
        section("Laboratory results", labs_html),
        section("Procedures", procedures_html(resources.get("Procedure", []))),
        section("Care plans", care_plans_html(resources.get("CarePlan", []))),
        section("Encounter history", encounters_html(resources.get("Encounter", []))),
    ]

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Patient Health Summary &mdash; {escape(name)} (SYNTHETIC)</title>
<style>{STYLE}</style>
</head>
<body>
<div class="page">
{watermark}
<div class="content">
{banner}
<header class="doc">
<div class="facility">{escape(facility)}</div>
<h1>Patient Health Summary</h1>
<div class="meta">Continuity of care export &mdash; data current as of {escape(as_of)}</div>
<hr class="rule">
</header>
{"".join(sections)}
<footer>
Document generated from a FHIR R4 bundle produced by Synthea.
Identifiers, names, addresses and clinical events are simulated.
</footer>
</div>
</div>
</body>
</html>
"""


def main() -> None:
    run_cli(__doc__, render_report, report_name)


if __name__ == "__main__":
    main()
