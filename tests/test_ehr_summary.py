from pathlib import Path
from typing import Any

from synthetic_med_data.ehr_summary import medication_display, render_report, report_name

PATIENT = {
    "resourceType": "Patient",
    "id": "pat-1",
    "name": [{"use": "official", "family": "Caballero", "given": ["Amalia", "Marilu"]}],
    "gender": "female",
    "birthDate": "1992-06-20",
    "address": [{"city": "Santa Clarita", "state": "CA"}],
    "identifier": [{"type": {"text": "Medical Record Number"}, "value": "mrn-123"}],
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

PROCEDURE = {
    "resourceType": "Procedure",
    "status": "completed",
    "code": {"text": "Depression screening (procedure)"},
    "performedPeriod": {"start": "2026-05-09T04:21:56+02:00"},
}

VITAL = {
    "resourceType": "Observation",
    "category": [{"coding": [{"code": "vital-signs"}]}],
    "code": {"text": "Body Weight"},
    "effectiveDateTime": "2026-04-25T04:10:00+02:00",
    "valueQuantity": {"value": 64.4, "unit": "kg"},
}

ENCOUNTER = {
    "resourceType": "Encounter",
    "class": {"code": "AMB"},
    "period": {"start": "2026-05-09T04:21:56+02:00", "end": "2026-05-09T04:57:39+02:00"},
    "serviceProvider": {"display": "SAMUEL DIXON FAMILY HEALTH CENTER, INC."},
}


def wrap(*resources: dict[str, Any]) -> dict[str, Any]:
    return {
        "resourceType": "Bundle",
        "type": "transaction",
        "entry": [{"resource": r} for r in resources],
    }


FULL = wrap(PATIENT, ACTIVE_CONDITION, RESOLVED_CONDITION, MEDICATION, PROCEDURE, VITAL, ENCOUNTER)


def test_marks_synthetic_data() -> None:
    html = render_report(FULL)
    assert "SYNTHETIC DATA" in html
    assert 'class="watermark"' in html
    assert "SYNTHETIC%20DATA" in html


def test_conditions_appear_as_bulleted_list_items() -> None:
    html = render_report(FULL)
    assert "<li>chronic sinusitis" in html
    assert "(disorder)" not in html  # SNOMED tags stripped in the free-form layout


def test_resolved_conditions_are_separate_from_active() -> None:
    html = render_report(FULL)
    assert html.index("chronic sinusitis") < html.index("acute bronchitis")


def test_medications_and_procedures_listed() -> None:
    html = render_report(FULL)
    assert "Amoxicillin 250 MG Oral Capsule" in html
    assert "depression screening" in html


def test_vitals_appear_inline_not_in_a_table() -> None:
    html = render_report(FULL)
    assert "64.4" in html
    assert "<table" not in html  # the whole layout is table-free


def test_rxnorm_pack_names_are_humanized() -> None:
    assert (
        medication_display("{28 (norethindrone 0.35 MG Oral Tablet) } Pack [Camila 28 Day]")
        == "norethindrone 0.35 MG Oral Tablet, 28-count pack [Camila 28 Day]"
    )
    assert (
        medication_display("{21 (Drug A) / 7 (Drug B) } Pack")
        == "Drug A, 21-count + Drug B, 7-count pack"
    )
    assert medication_display("Acetaminophen 325 MG Oral Tablet") == (
        "Acetaminophen 325 MG Oral Tablet"
    )


def test_report_name_uses_type_02_suffix() -> None:
    bundle = Path("fhir/Amalia_Marilu_Caballero_6ca2e041-838a-6cfd-ad1d-6ea8aa468a98.json")
    assert report_name(bundle) == "Amalia_Marilu_Caballero_report_type_02.html"
