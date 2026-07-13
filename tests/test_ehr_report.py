from pathlib import Path
from typing import Any

from synthetic_med_data.ehr_report import render_report, report_name


def wrap(*resources: dict[str, Any]) -> dict[str, Any]:
    return {
        "resourceType": "Bundle",
        "type": "transaction",
        "entry": [{"resource": r} for r in resources],
    }


PATIENT = {
    "resourceType": "Patient",
    "id": "pat-1",
    "name": [
        {"use": "official", "family": "Caballero", "given": ["Amalia", "Marilu"]},
        {"use": "maiden", "family": "Quezada", "given": ["Amalia"]},
    ],
    "gender": "female",
    "birthDate": "1992-06-20",
    "maritalStatus": {"text": "Married"},
    "address": [
        {
            "line": ["379 Schuster Port"],
            "city": "Santa Clarita",
            "state": "CA",
            "postalCode": "91390",
        }
    ],
    "telecom": [{"system": "phone", "value": "555-286-9124"}],
    "identifier": [
        {"type": {"text": "Medical Record Number"}, "value": "mrn-123"},
        {"type": {"text": "Social Security Number"}, "value": "999-12-3456"},
    ],
}

ENCOUNTER = {
    "resourceType": "Encounter",
    "id": "enc-1",
    "class": {"code": "AMB"},
    "type": [{"text": "General examination of patient (procedure)"}],
    "period": {"start": "2026-04-25T04:00:00+02:00", "end": "2026-04-25T05:00:00+02:00"},
    "serviceProvider": {"display": "SAMUEL DIXON FAMILY HEALTH CENTER, INC."},
}

ACTIVE_CONDITION = {
    "resourceType": "Condition",
    "code": {"text": "Chronic sinusitis (disorder)"},
    "clinicalStatus": {"coding": [{"code": "active"}]},
    "onsetDateTime": "2010-08-14T05:21:03+02:00",
}

RESOLVED_CONDITION = {
    "resourceType": "Condition",
    "code": {"text": "Acute bronchitis (disorder)"},
    "clinicalStatus": {"coding": [{"code": "resolved"}]},
    "onsetDateTime": "2015-01-01T00:00:00+01:00",
    "abatementDateTime": "2015-01-20T00:00:00+01:00",
}

MEDICATION = {
    "resourceType": "MedicationRequest",
    "status": "active",
    "medicationCodeableConcept": {"text": "Amoxicillin 250 MG Oral Capsule"},
    "authoredOn": "2026-04-25T04:30:00+02:00",
}

VITALS_OLD = {
    "resourceType": "Observation",
    "category": [{"coding": [{"code": "vital-signs"}]}],
    "code": {"text": "Body Weight"},
    "effectiveDateTime": "2020-01-01T00:00:00+01:00",
    "valueQuantity": {"value": 60.0, "unit": "kg"},
}

VITALS_NEW = {
    "resourceType": "Observation",
    "category": [{"coding": [{"code": "vital-signs"}]}],
    "code": {"text": "Body Weight"},
    "effectiveDateTime": "2026-04-25T04:10:00+02:00",
    "valueQuantity": {"value": 64.4, "unit": "kg"},
}

BLOOD_PRESSURE = {
    "resourceType": "Observation",
    "category": [{"coding": [{"code": "vital-signs"}]}],
    "code": {"text": "Blood Pressure"},
    "effectiveDateTime": "2026-04-25T04:10:00+02:00",
    "component": [
        {
            "code": {"text": "Diastolic Blood Pressure"},
            "valueQuantity": {"value": 78, "unit": "mm[Hg]"},
        },
        {
            "code": {"text": "Systolic Blood Pressure"},
            "valueQuantity": {"value": 120, "unit": "mm[Hg]"},
        },
    ],
}


def test_report_prominently_marks_synthetic_data() -> None:
    html = render_report(wrap(PATIENT))
    assert "no real patient information is contained in this document" in html.lower()
    assert 'class="watermark"' in html
    assert "SYNTHETIC%20DATA" in html  # text inside the tiled SVG watermark


def test_report_shows_demographics() -> None:
    html = render_report(wrap(PATIENT))
    assert "Amalia Marilu Caballero" in html
    assert "1992-06-20" in html
    assert "Santa Clarita" in html
    assert "999-12-3456" in html


def test_no_known_allergies_shown_when_none_recorded() -> None:
    html = render_report(wrap(PATIENT))
    assert "No Known Allergies" in html


def test_conditions_split_by_status() -> None:
    html = render_report(wrap(PATIENT, ACTIVE_CONDITION, RESOLVED_CONDITION))
    active_pos = html.index("Chronic sinusitis")
    resolved_pos = html.index("Acute bronchitis")
    assert active_pos < resolved_pos  # active problems listed before resolved


def test_medications_listed() -> None:
    html = render_report(wrap(PATIENT, MEDICATION))
    assert "Amoxicillin 250 MG Oral Capsule" in html


def test_vitals_show_only_most_recent_measurement() -> None:
    html = render_report(wrap(PATIENT, VITALS_OLD, VITALS_NEW, BLOOD_PRESSURE))
    assert "64.4" in html
    assert "60.0" not in html
    assert "120/78" in html


def test_encounters_listed_with_provider() -> None:
    html = render_report(wrap(PATIENT, ENCOUNTER))
    assert "General examination of patient" in html
    assert "SAMUEL DIXON FAMILY HEALTH CENTER" in html


def test_report_name_strips_uuid_and_adds_type_suffix() -> None:
    bundle = Path("fhir/Amalia_Marilu_Caballero_6ca2e041-838a-6cfd-ad1d-6ea8aa468a98.json")
    assert report_name(bundle) == "Amalia_Marilu_Caballero_report_type_01.html"


def test_html_is_escaped() -> None:
    evil = dict(ACTIVE_CONDITION, code={"text": "<script>alert(1)</script>"})
    html = render_report(wrap(PATIENT, evil))
    assert "<script>" not in html
