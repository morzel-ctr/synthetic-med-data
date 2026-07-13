from pathlib import Path
from typing import Any

from synthetic_med_data.clinical_note import human_date, prettify, render_report, report_name

PATIENT = {
    "resourceType": "Patient",
    "id": "pat-1",
    "name": [{"use": "official", "family": "Caballero", "given": ["Amalia", "Marilu"]}],
    "gender": "female",
    "birthDate": "1992-06-20",
    "address": [
        {
            "line": ["379 Schuster Port"],
            "city": "Santa Clarita",
            "state": "CA",
            "postalCode": "91390",
        }
    ],
    "telecom": [{"system": "phone", "value": "555-867-9568"}],
    "identifier": [
        {"type": {"text": "Medical Record Number"}, "value": "mrn-123"},
    ],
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
}

PROCEDURE = {
    "resourceType": "Procedure",
    "status": "completed",
    "code": {"text": "Depression screening (procedure)"},
    "performedPeriod": {"start": "2026-05-09T04:21:56+02:00"},
}

ENCOUNTER = {
    "resourceType": "Encounter",
    "class": {"code": "AMB"},
    "type": [{"text": "General examination of patient (procedure)"}],
    "period": {"start": "2026-05-09T04:21:56+02:00", "end": "2026-05-09T04:57:39+02:00"},
    "serviceProvider": {"display": "SAMUEL DIXON FAMILY HEALTH CENTER, INC."},
    "participant": [{"individual": {"display": "Dr. Lucas Vaca"}}],
}


def wrap(*resources: dict[str, Any]) -> dict[str, Any]:
    return {
        "resourceType": "Bundle",
        "type": "transaction",
        "entry": [{"resource": r} for r in resources],
    }


FULL = wrap(PATIENT, ACTIVE_CONDITION, RESOLVED_CONDITION, PROCEDURE, ENCOUNTER)


def test_marks_synthetic_data() -> None:
    html = render_report(FULL)
    assert "SYNTHETIC DATA" in html
    assert 'class="watermark"' in html
    assert "SYNTHETIC%20DATA" in html


def test_note_has_two_narrative_paragraphs() -> None:
    html = render_report(FULL)
    assert html.count('<p class="narrative">') == 2


def test_first_paragraph_covers_identity_and_active_problems() -> None:
    html = render_report(FULL)
    assert "Amalia Marilu Caballero" in html
    assert "chronic sinusitis" in html
    assert "(disorder)" not in html  # SNOMED semantic tags stripped from prose
    assert "acute bronchitis" not in html  # resolved problems stay out


def test_second_paragraph_covers_recent_procedures() -> None:
    html = render_report(FULL)
    assert "depression screening" in html
    assert "May 9, 2026" in html


def test_phi_is_woven_into_the_note() -> None:
    html = render_report(FULL)
    assert "June 20, 1992" in html  # DOB
    assert "379 Schuster Port" in html  # address
    assert "555-867-9568" in html  # phone
    assert "mrn-123" in html  # MRN
    assert "Dr. Lucas Vaca" in html  # practitioner
    assert "SAMUEL DIXON FAMILY HEALTH CENTER, INC." in html  # facility


def test_prettify_strips_snomed_qualifier_and_lowercases() -> None:
    assert prettify("Chronic sinusitis (disorder)") == "chronic sinusitis"
    assert prettify("Housing unsatisfactory (finding)") == "housing unsatisfactory"


def test_human_date() -> None:
    assert human_date("2019-03-16T03:21:56+01:00") == "March 16, 2019"
    assert human_date("1992-06-20") == "June 20, 1992"


def test_report_name_uses_note_type_suffix() -> None:
    bundle = Path("fhir/Amalia_Marilu_Caballero_6ca2e041-838a-6cfd-ad1d-6ea8aa468a98.json")
    assert report_name(bundle) == "Amalia_Marilu_Caballero_note_type_01.html"
