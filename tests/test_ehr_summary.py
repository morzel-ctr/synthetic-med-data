from pathlib import Path
from typing import Any

from synthetic_med_data.ehr_summary import (
    bullets,
    medication_display,
    render_report,
    report_name,
)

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


def test_reference_based_medications_are_resolved() -> None:
    medication = {
        "resourceType": "Medication",
        "id": "med-epogen",
        "code": {"text": "1 ML Epoetin Alfa 4000 UNT/ML Injection [Epogen]"},
    }
    request = {
        "resourceType": "MedicationRequest",
        "status": "completed",
        "medicationReference": {"reference": "urn:uuid:med-epogen"},
        "authoredOn": "2020-03-01T10:00:00+01:00",
    }
    html = render_report(wrap(PATIENT, medication, request))
    assert "Epoetin Alfa" in html


def test_deceased_patient_uses_past_tense() -> None:
    deceased = dict(PATIENT, deceasedDateTime="2020-03-14T10:00:00+01:00")
    html = render_report(wrap(deceased, ENCOUNTER))
    assert "was a" in html
    assert "is a" not in html
    assert "The patient died on March 14, 2020." in html


def test_children_are_not_called_man_or_woman() -> None:
    child = dict(PATIENT, gender="male", birthDate="2023-01-01")
    html = render_report(wrap(child, ENCOUNTER))  # encounter ends 2026 -> age 3
    assert "3-year-old boy" in html


def test_omitted_count_of_one_is_singular() -> None:
    html = bullets([f"item {i}" for i in range(13)], "immunizations")
    assert "and 1 more immunization.</p>" in html


def test_vitals_labels_and_units_are_humanized() -> None:
    pressure = {
        "resourceType": "Observation",
        "category": [{"coding": [{"code": "vital-signs"}]}],
        "code": {"text": "Blood pressure panel with all children optional"},
        "effectiveDateTime": "2026-04-25T04:10:00+02:00",
        "component": [
            {
                "code": {"text": "Diastolic Blood Pressure"},
                "valueQuantity": {"value": 73, "unit": "mm[Hg]"},
            },
            {
                "code": {"text": "Systolic Blood Pressure"},
                "valueQuantity": {"value": 136, "unit": "mm[Hg]"},
            },
        ],
    }
    pain = {
        "resourceType": "Observation",
        "category": [{"coding": [{"code": "vital-signs"}]}],
        "code": {"text": "Pain severity - 0-10 verbal numeric rating [Score] - Reported"},
        "effectiveDateTime": "2026-04-25T04:10:00+02:00",
        "valueQuantity": {"value": 1, "unit": "{score}"},
    }
    temperature = {
        "resourceType": "Observation",
        "category": [{"coding": [{"code": "vital-signs"}]}],
        "code": {"text": "Body temperature"},
        "effectiveDateTime": "2026-04-25T04:10:00+02:00",
        "valueQuantity": {"value": 37.008, "unit": "Cel"},
    }
    html = render_report(wrap(PATIENT, pressure, pain, temperature))
    assert "Blood pressure</b> 136/73 mmHg" in html
    assert "with all children optional" not in html
    assert "Pain severity</b> 1<" in html  # [Score]/{score} noise gone, no unit
    assert "&#176;C" in html or "°C" in html
    assert "Cel" not in html
    assert "mm[Hg]" not in html


def test_duplicate_procedures_are_collapsed() -> None:
    html = render_report(wrap(PATIENT, PROCEDURE, dict(PROCEDURE)))
    assert html.count("depression screening") == 1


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


def test_multi_ingredient_pack_components_are_humanized() -> None:
    name = (
        "{7 (ethinyl estradiol 0.01 MG Oral Tablet) / "
        "84 (ethinyl estradiol 0.03 MG / levonorgestrel 0.15 MG Oral Tablet) } "
        "Pack [Seasonique]"
    )
    assert medication_display(name) == (
        "ethinyl estradiol 0.01 MG Oral Tablet, 7-count + "
        "ethinyl estradiol 0.03 MG / levonorgestrel 0.15 MG Oral Tablet, 84-count "
        "pack [Seasonique]"
    )


def test_report_name_uses_type_02_suffix() -> None:
    bundle = Path("fhir/Amalia_Marilu_Caballero_6ca2e041-838a-6cfd-ad1d-6ea8aa468a98.json")
    assert report_name(bundle) == "Amalia_Marilu_Caballero_report_type_02.html"
