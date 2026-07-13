"""Render a FHIR R4 bundle as a free-form patient summary (report_type_02).

A deliberately non-tabular sibling of report_type_01: content blocks with
headings, bulleted lists (conditions, medications, procedures, vaccines) and
inline vitals chips instead of grids — closer to an after-visit summary than
a chart export. Same synthetic markings, same deterministic behavior.
"""

import argparse
import json
import re
from collections import Counter
from html import escape
from pathlib import Path

from synthetic_med_data.clinical_note import human_date, prettify
from synthetic_med_data.ehr_report import (
    SYNTHETIC_NOTICE,
    UUID_SUFFIX,
    WATERMARK_HTML,
    WATERMARK_URI,
    Resource,
    age_at,
    by_type,
    clinical_status,
    concept_text,
    data_as_of,
    identifiers,
    official_name,
    quantity,
)

REPORT_SUFFIX = "report_type_02"
MAX_BULLETS = 12

# RxNorm names drug packs "{28 (component) } Pack [Brand]" — official, but it
# reads like broken templating in free-form text, so packs are humanized.
# Components can't be split on " / " (multi-ingredient names contain it, e.g.
# "ethinyl estradiol ... / levonorgestrel ..."), so match "N (name)" pairs
# whose closing paren is followed by a separator or the end.
RXNORM_PACK = re.compile(r"^\{(?P<components>.+)\}\s*Pack(?:\s*(?P<brand>\[.+\]))?$")
PACK_COMPONENT = re.compile(r"(?P<count>\d+)\s*\((?P<name>.+?)\)\s*(?:/\s*|$)")

UCUM_UNITS = {"mm[Hg]": "mmHg", "Cel": "°C", "{score}": ""}


def medication_display(name: str) -> str:
    pack = RXNORM_PACK.match(name)
    if not pack:
        return name
    components = PACK_COMPONENT.findall(pack.group("components").strip())
    if not components:
        return name
    parts = [f"{item.strip()}, {count}-count" for count, item in components]
    text = " + ".join(parts) + " pack"
    if pack.group("brand"):
        text += f" {pack.group('brand')}"
    return text


def report_name(bundle_path: Path) -> str:
    return f"{UUID_SUFFIX.sub('', bundle_path.stem)}_{REPORT_SUFFIX}.html"


def bullets(items: list[str], omitted_label: str = "") -> str:
    if not items:
        return '<p class="empty">Nothing on record.</p>'
    shown = items[:MAX_BULLETS]
    html = "<ul>" + "".join(f"<li>{escape(i)}</li>" for i in shown) + "</ul>"
    omitted = len(items) - len(shown)
    if omitted and omitted_label:
        if omitted == 1 and omitted_label.endswith("s"):
            omitted_label = omitted_label[:-1]
        html += f'<p class="more">…and {omitted} more {omitted_label}.</p>'
    return html


def block(title: str, content: str, wide: bool = False) -> str:
    cls = "block wide" if wide else "block"
    return f'<div class="{cls}"><h2>{escape(title)}</h2>{content}</div>'


def person_noun(gender: str, age: str) -> str:
    minor = age.isdigit() and int(age) < 18
    if gender == "female":
        return "girl" if minor else "woman"
    if gender == "male":
        return "boy" if minor else "man"
    return "patient"


def condition_bullet(condition: Resource) -> str:
    name = prettify(concept_text(condition.get("code")))
    onset = condition.get("onsetDateTime", "")[:4]
    ended = condition.get("abatementDateTime", "")[:4]
    if ended:
        return f"{name} ({onset}\u2013{ended})"  # en dash year range
    return f"{name} (since {onset})" if onset else name


def vital_label(name: str) -> str:
    """Trim LOINC display noise ("... [Score] - Reported", panel phrasing)."""
    label = re.sub(r"\s*\[[^\]]*\]", "", name.split(" - ")[0]).strip()
    if label.lower().startswith("blood pressure panel"):
        label = "Blood pressure"
    return label


def vital_value(observation: Resource) -> str:
    value = quantity(observation)
    for ucum, friendly in UCUM_UNITS.items():
        value = value.replace(ucum, friendly)
    return value.strip()


def vitals_chips(observations: list[Resource]) -> str:
    latest: dict[str, Resource] = {}
    for o in sorted(observations, key=lambda o: o.get("effectiveDateTime", "")):
        cats = o.get("category", [{}])
        codings = cats[0].get("coding", [{}]) if cats else [{}]
        if codings[0].get("code") == "vital-signs":
            latest[concept_text(o.get("code"))] = o
    chips = [
        f'<span class="chip"><b>{escape(vital_label(name))}</b> {escape(vital_value(o))}</span>'
        for name, o in sorted(latest.items())
        if quantity(o)
    ]
    if not chips:
        return '<p class="empty">Nothing on record.</p>'
    date = max(o.get("effectiveDateTime", "")[:10] for o in latest.values())
    return (
        f'<div class="chips">{"".join(chips)}</div>'
        f'<p class="more">Most recent value per measure; last recorded {escape(date)}.</p>'
    )


STYLE = """
  :root { color-scheme: light; }
  * { box-sizing: border-box; }
  body { font: 13px/1.55 "Segoe UI", Helvetica, Arial, sans-serif; color: #1c1c1c;
         margin: 0; background: #f2f2f2; }
  .page { max-width: 8.5in; margin: 0 auto; background: #fff; padding: 0.65in 0.7in;
          box-shadow: 0 0 6px rgba(0,0,0,.25); position: relative; overflow: hidden; }
  .watermark { position: absolute; inset: 0; pointer-events: none; z-index: 2;
          background: url("__WATERMARK__") repeat;
          print-color-adjust: exact; -webkit-print-color-adjust: exact; }
  .content { position: relative; z-index: 1; }
  .synthetic-banner { border: 3px solid #b41e1e; background: repeating-linear-gradient(
          -45deg, #fff5f5, #fff5f5 14px, #ffe3e3 14px, #ffe3e3 28px);
          color: #7a1010; font-weight: 700; padding: 9px 12px;
          text-align: center; margin: 0 0 16px; letter-spacing: .02em; }
  header.doc { margin-bottom: 6px; }
  header.doc .facility { font-size: 12px; font-weight: 600; letter-spacing: .08em;
          text-transform: uppercase; color: #555; }
  header.doc h1 { font-size: 22px; margin: 2px 0 4px; }
  p.intro { margin: 0 0 16px; font-size: 13.5px; }
  .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
  .block { border: 1px solid #c9c9c9; border-radius: 4px;
           padding: 10px 14px; break-inside: avoid; }
  .block.wide { grid-column: 1 / -1; }
  .block h2 { font-size: 13px; margin: 0 0 6px; text-transform: uppercase;
          letter-spacing: .05em; }
  ul { margin: 0; padding-left: 20px; }
  li { margin: 2px 0; }
  p.empty { margin: 2px 0; color: #666; font-style: italic; }
  p.more { margin: 6px 0 0; color: #555; font-style: italic; font-size: 12px; }
  .chips { display: flex; flex-wrap: wrap; gap: 6px; }
  .chip { border: 1px solid #bbb; border-radius: 12px; padding: 2px 10px; font-size: 12px;
          background: #fafafa; white-space: nowrap; }
  .chip b { font-weight: 600; }
  footer { margin-top: 18px; font-size: 11px; color: #444; border-top: 1px solid #999;
          padding-top: 6px; }
  @media print { body { background: #fff; } .page { box-shadow: none; padding: 0; } }
""".replace("__WATERMARK__", WATERMARK_URI)


def render_report(bundle: Resource) -> str:
    resources = by_type(bundle)
    patient = resources["Patient"][0]
    name = official_name(patient)
    ids = identifiers(patient)
    as_of = data_as_of(resources)

    providers = Counter(
        e.get("serviceProvider", {}).get("display", "")
        for e in resources.get("Encounter", [])
        if e.get("serviceProvider", {}).get("display")
    )
    facility = providers.most_common(1)[0][0] if providers else "Unknown facility"

    conditions = sorted(
        resources.get("Condition", []), key=lambda c: c.get("onsetDateTime", ""), reverse=True
    )
    active = [condition_bullet(c) for c in conditions if clinical_status(c) == "active"]
    resolved = [condition_bullet(c) for c in conditions if clinical_status(c) != "active"]

    medications = sorted(
        resources.get("MedicationRequest", []),
        key=lambda m: m.get("authoredOn", ""),
        reverse=True,
    )
    # Orders reference their drug either inline (medicationCodeableConcept)
    # or via a linked Medication resource (medicationReference).
    medication_names = {
        m["id"]: concept_text(m.get("code")) for m in resources.get("Medication", [])
    }

    def medication_name(request: Resource) -> str:
        inline = concept_text(request.get("medicationCodeableConcept"))
        if inline:
            return inline
        ref = request.get("medicationReference", {}).get("reference", "")
        return medication_names.get(ref.removeprefix("urn:uuid:"), "")

    med_items = [
        f"{medication_display(medication_name(m))}"
        f" ({m.get('status', '')}, {human_date(m.get('authoredOn', ''))})"
        for m in medications
        if medication_name(m)
    ]

    procedures = sorted(
        resources.get("Procedure", []),
        key=lambda p: p.get("performedPeriod", {}).get("start") or p.get("performedDateTime", ""),
        reverse=True,
    )
    proc_items = list(
        dict.fromkeys(  # same procedure on the same day appears once
            f"{prettify(concept_text(p.get('code')))} — "
            + human_date(
                p.get("performedPeriod", {}).get("start") or p.get("performedDateTime", "")
            )
            for p in procedures
            if concept_text(p.get("code"))
        )
    )

    vaccines = sorted(
        resources.get("Immunization", []),
        key=lambda i: i.get("occurrenceDateTime", ""),
        reverse=True,
    )
    vaccine_items = [
        f"{concept_text(i.get('vaccineCode'))} — {human_date(i.get('occurrenceDateTime', ''))}"
        for i in vaccines
        if concept_text(i.get("vaccineCode"))
    ]

    allergies = resources.get("AllergyIntolerance", [])
    allergy_html = (
        bullets([prettify(concept_text(a.get("code"))) for a in allergies])
        if allergies
        else "<p><b>No known allergies.</b></p>"
    )

    deceased = str(patient.get("deceasedDateTime", ""))
    age_reference = deceased or as_of  # age at death for deceased patients
    age = age_at(patient.get("birthDate", ""), age_reference).removesuffix(" years")
    noun = person_noun(str(patient.get("gender", "")), age)
    city = (patient.get("address") or [{}])[0].get("city", "")
    verb = "was" if deceased else "is"
    intro = (
        f"{name} {verb} a {age}-year-old {noun} from {city},"
        f" born {human_date(patient.get('birthDate', ''))}"
        f" (MRN {ids.get('Medical Record Number', patient.get('id', ''))})."
    )
    if deceased:
        intro += f" The patient died on {human_date(deceased)}."
    intro += f" This summary reflects the record at {facility} as of {human_date(as_of)}."

    banner = f'<div class="synthetic-banner">&#9888; {SYNTHETIC_NOTICE}</div>'
    blocks = [
        block("Current medical conditions", bullets(active, "active conditions"), wide=True),
        block("Resolved conditions", bullets(resolved, "resolved conditions")),
        block("Allergies", allergy_html),
        block("Medications", bullets(med_items, "medication orders"), wide=True),
        block("Latest vital signs", vitals_chips(resources.get("Observation", [])), wide=True),
        block("Recent procedures", bullets(proc_items, "procedures")),
        block("Immunizations", bullets(vaccine_items, "immunizations")),
    ]

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Patient Summary &mdash; {escape(name)} (SYNTHETIC)</title>
<style>{STYLE}</style>
</head>
<body>
<div class="page">
{WATERMARK_HTML}
<div class="content">
{banner}
<header class="doc">
<div class="facility">{escape(facility)}</div>
<h1>Patient Summary</h1>
</header>
<p class="intro">{escape(intro)}</p>
<div class="grid">
{"".join(blocks)}
</div>
<footer>
Patient summary generated from a FHIR R4 bundle produced by Synthea.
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
