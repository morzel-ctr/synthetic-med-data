from pathlib import Path
from typing import Any

from synthetic_med_data.lab_report import render_report, report_name

PATIENT = {
    "resourceType": "Patient",
    "id": "pat-1",
    "name": [{"use": "official", "family": "Caballero", "given": ["Amalia", "Marilu"]}],
    "gender": "female",
    "birthDate": "1992-06-20",
    "identifier": [
        {"type": {"text": "Medical Record Number"}, "value": "mrn-123"},
        {"type": {"text": "Social Security Number"}, "value": "999-12-3456"},
    ],
}


def lab_obs(oid: str, code: str, display: str, value: float, unit: str) -> dict[str, Any]:
    return {
        "resourceType": "Observation",
        "id": oid,
        "category": [{"coding": [{"code": "laboratory"}]}],
        "code": {"coding": [{"system": "http://loinc.org", "code": code, "display": display}]},
        "effectiveDateTime": "2019-03-16T03:21:56+01:00",
        "issued": "2019-03-16T05:00:00+01:00",
        "valueQuantity": {"value": value, "unit": unit},
    }


LEUKOCYTES = lab_obs("obs-wbc", "6690-2", "Leukocytes [#/volume] in Blood", 3.9697, "10*3/uL")
HEMOGLOBIN = lab_obs("obs-hgb", "718-7", "Hemoglobin [Mass/volume] in Blood", 19.2, "g/dL")

PANEL = {
    "resourceType": "DiagnosticReport",
    "id": "dr-1",
    "category": [{"coding": [{"code": "LAB"}]}],
    "code": {"text": "CBC panel - Blood by Automated count"},
    "effectiveDateTime": "2019-03-16T03:21:56+01:00",
    "issued": "2019-03-16T05:00:00+01:00",
    "result": [
        {"reference": "urn:uuid:obs-wbc"},
        {"reference": "urn:uuid:obs-hgb"},
    ],
}

NON_LAB_REPORT = {
    "resourceType": "DiagnosticReport",
    "id": "dr-2",
    "category": [{"coding": [{"code": "34117-2"}]}],
    "code": {"text": "History and physical note"},
    "effectiveDateTime": "2019-03-16T03:21:56+01:00",
}


def wrap(*resources: dict[str, Any]) -> dict[str, Any]:
    return {
        "resourceType": "Bundle",
        "type": "transaction",
        "entry": [{"resource": r} for r in resources],
    }


def test_marks_synthetic_data() -> None:
    html = render_report(wrap(PATIENT))
    assert "SYNTHETIC DATA" in html
    assert "No real patient information" in html
    assert 'class="watermark"' in html
    assert "SYNTHETIC%20DATA" in html  # text inside the tiled SVG watermark


def test_panel_groups_referenced_results() -> None:
    html = render_report(wrap(PATIENT, PANEL, LEUKOCYTES, HEMOGLOBIN))
    assert "CBC PANEL" in html  # panel titles are upper-cased in the layout
    assert "Leukocytes" in html
    assert "3.9697" in html


def test_flags_out_of_range_results() -> None:
    html = render_report(wrap(PATIENT, PANEL, LEUKOCYTES, HEMOGLOBIN))
    assert ">L<" in html  # leukocytes 3.97 below 4.5-11.0
    assert ">H<" in html  # hemoglobin 19.2 above 12.0-17.5
    assert "4.5-11.0" in html  # reference interval shown


def test_non_lab_reports_excluded() -> None:
    html = render_report(wrap(PATIENT, NON_LAB_REPORT))
    assert "History and physical note" not in html


def test_unreferenced_lab_results_still_listed() -> None:
    html = render_report(wrap(PATIENT, LEUKOCYTES))
    assert "Leukocytes" in html


def test_report_name_uses_lab_type_suffix() -> None:
    bundle = Path("fhir/Amalia_Marilu_Caballero_6ca2e041-838a-6cfd-ad1d-6ea8aa468a98.json")
    assert report_name(bundle) == "Amalia_Marilu_Caballero_lab_type_01.html"
