import re
from datetime import date
from typing import Any

from synthetic_med_data.catalyst_eye_demo_emr import (
    document_file_name,
    emr_assignments,
    emr_data,
    render_emr,
)
from synthetic_med_data.catalyst_eye_demo_paper import form_data as paper_form_data

PATIENT = {
    "resourceType": "Patient",
    "id": "pat-1",
    "name": [{"use": "official", "family": "Caballero", "given": ["Amalia", "Marilu"]}],
    "gender": "female",
    "birthDate": "1992-06-20",
    "address": [
        {"line": ["1408 E Barnett Rd"], "city": "Medford", "state": "OR", "postalCode": "97504"}
    ],
    "telecom": [{"system": "phone", "value": "555-286-1445"}],
}

CONDITION = {
    "resourceType": "Condition",
    "id": "cond-1",
    "clinicalStatus": {"coding": [{"code": "active"}]},
    "code": {"text": "Essential hypertension (disorder)"},
    "onsetDateTime": "2019-04-02T09:00:00+01:00",
}

MEDICATION = {
    "resourceType": "MedicationRequest",
    "id": "med-1",
    "status": "active",
    "medicationCodeableConcept": {"text": "lisinopril 10 MG Oral Tablet"},
    "authoredOn": "2023-01-15T09:00:00+01:00",
}

ALLERGY = {
    "resourceType": "AllergyIntolerance",
    "id": "alg-1",
    "code": {"text": "Penicillin V"},
}

SMOKING = {
    "resourceType": "Observation",
    "id": "obs-smoke",
    "code": {"coding": [{"system": "http://loinc.org", "code": "72166-2"}]},
    "effectiveDateTime": "2024-01-01T09:00:00+01:00",
    "valueCodeableConcept": {
        "text": "Never smoked tobacco (finding)",
        "coding": [{"system": "http://snomed.info/sct", "code": "266919005"}],
    },
}


def wrap(*resources: dict[str, Any]) -> dict[str, Any]:
    return {
        "resourceType": "Bundle",
        "type": "transaction",
        "entry": [{"resource": r} for r in resources],
    }


FULL_BUNDLE = wrap(PATIENT, CONDITION, MEDICATION, ALLERGY, SMOKING)
ANCHOR = date(2026, 8, 26)


def test_marks_synthetic_data_on_every_page() -> None:
    html = render_emr(emr_data(FULL_BUNDLE, today=ANCHOR))
    assert "SYNTHETIC DATA" in html
    assert html.count('class="watermark"') == 3  # one per page
    assert html.count('class="sheet') == 3


def test_all_emr_sections_present() -> None:
    html = render_emr(emr_data(FULL_BUNDLE, today=ANCHOR))
    for heading in (
        "Problem List",
        "Chief Complaint",
        "HPI",
        "Ocular History",
        "Medical History",
        "Family History",
        "Smoking Status",
        "Current Ocular Meds",
        "Current Systemic Meds",
        "Ocular Meds History",
        "Allergies",
        "Mood/Orientation",
        "Functional Status",
        "Best Corrected Vision (BcVA)",
        "Visual Acuity",
        "Refractions",
        "External Exam",
        "IOP",
        "Slit Lamp Exam",
        "Gonio Drawing",
        "Fundus",
        "C/D Ratio",
        "Assessment",
        "Plan",
        "Ocular Medications",
    ):
        assert heading in html, heading


def test_no_mock_chart_marker() -> None:
    assert "MOCK CHART" not in render_emr(emr_data(FULL_BUNDLE, today=ANCHOR))


def test_demographics_come_from_fhir() -> None:
    data = emr_data(FULL_BUNDLE, today=ANCHOR)
    html = render_emr(data)
    assert "CABALLERO, Amalia Marilu" in html
    assert "6/20/1992" in html
    assert "1408 E Barnett Rd" in html
    assert "Medford, OR 97504" in html
    assert "555-286-1445" in html
    assert data.age_sex.endswith("F")


def test_clinical_lists_come_from_fhir() -> None:
    html = render_emr(emr_data(FULL_BUNDLE, today=ANCHOR))
    assert "essential hypertension" in html
    assert "lisinopril 10 MG Oral Tablet" in html
    assert "Penicillin V" in html
    assert "never smoked tobacco / 266919005" in html


def condition(text: str, onset: str, cid: str) -> dict[str, Any]:
    return {
        "resourceType": "Condition",
        "id": cid,
        "clinicalStatus": {"coding": [{"code": "active"}]},
        "code": {"text": text},
        "onsetDateTime": onset,
    }


def test_medical_history_rows_are_categorized() -> None:
    bundle = wrap(
        PATIENT,
        condition("Essential hypertension (disorder)", "2019-04-02T09:00:00+01:00", "c1"),
        condition("Full-time employment (finding)", "2020-01-05T09:00:00+01:00", "c2"),
        condition("Stress (finding)", "2022-03-07T09:00:00+01:00", "c4"),
        condition("Medication review due (situation)", "2023-04-08T09:00:00+01:00", "c5"),
        condition("Chronic pain (finding)", "2018-05-09T09:00:00+01:00", "c6"),
        condition("Risk activity involvement (finding)", "2017-06-10T09:00:00+01:00", "c7"),
    )
    rows = emr_data(bundle, today=ANCHOR).medical_history
    by_name = {name: kind for _, kind, name, _ in rows}
    assert by_name["essential hypertension"] == "Illness"
    assert by_name["chronic pain"] == "Illness"
    assert by_name["full-time employment"] == "Social"
    assert by_name["stress"] == "Social"
    assert "medication review due" not in by_name  # administrative noise
    assert "risk activity involvement" not in by_name  # social rows capped at 2
    html = render_emr(emr_data(bundle, today=ANCHOR))
    assert "Social history non-contributory" not in html  # real social rows exist


def test_empty_bundle_falls_back_to_no_findings() -> None:
    html = render_emr(emr_data(wrap(PATIENT), today=ANCHOR))
    assert "No known illnesses" in html
    assert "Social history non-contributory" in html
    assert "No Known Drug Allergy" in html
    assert "No Meds" in html


def test_consistent_with_paper_unscheduled_form() -> None:
    for occurrence in (1, 2, 3):
        emr = emr_data(FULL_BUNDLE, today=ANCHOR, occurrence=occurrence)
        paper = paper_form_data(
            FULL_BUNDLE, today=ANCHOR, visit="Unscheduled", occurrence=occurrence
        )
        assert emr.service_date_iso == emr.service_date_iso[:10]
        assert emr.ocular_meds == paper.medications
        assert emr.staff == paper.collected_by
        if paper.iop_readings:
            study = emr.iop_od if paper.study_eye == "OD" else emr.iop_os
            assert float(study) == paper.iop_readings[0]


def test_service_dates_differ_between_occurrences() -> None:
    dates = {emr_data(FULL_BUNDLE, today=ANCHOR, occurrence=k).service_date_iso for k in (1, 2, 3)}
    assert len(dates) > 1


def test_deterministic() -> None:
    assert render_emr(emr_data(FULL_BUNDLE, today=ANCHOR)) == render_emr(
        emr_data(FULL_BUNDLE, today=ANCHOR)
    )


def test_handwritten_patient_number_on_first_page() -> None:
    data = emr_data(FULL_BUNDLE, today=ANCHOR, participant_number="001-002")
    html = render_emr(data)
    assert "data:font/ttf;base64," in html  # embedded handwriting font
    note = re.search(r'<span[^>]*class="handnote"[^>]*>([^<]+)</span>', html)
    assert note is not None
    assert note.group(1) == "Patient number: 001-002"
    assert html.index('class="handnote"') < html.index("Problem List")  # in the header


def test_no_handwritten_note_without_participant_number() -> None:
    html = render_emr(emr_data(FULL_BUNDLE, today=ANCHOR))
    assert 'class="handnote"' not in html


def test_document_file_name_variant_before_patient_id() -> None:
    assert document_file_name("001-001", 1, masked=False) == (
        "ctl-eye-dm-emr-unscheduled-1-unmasked-001-001.html"
    )
    assert document_file_name("001-003", 3, masked=True) == (
        "ctl-eye-dm-emr-unscheduled-3-masked-001-003.html"
    )
    assert not re.search(r"-o[ds]-", document_file_name("001-002", 2, masked=True))


def test_masked_variant_redacts_identifiers() -> None:
    data = emr_data(FULL_BUNDLE, today=ANCHOR, participant_number="001-002")
    masked = render_emr(data, masked=True)
    for secret in (
        data.account,
        "555-286-1445",
        "1408 E Barnett Rd",
        "Medford, OR 97504",
        "CABALLERO, Amalia Marilu",
        "Amalia Marilu Caballero",
        "Caballero",
    ):
        assert secret not in masked, secret
    assert masked.count('class="redact"') >= 7
    assert "Patient number: 001-002" in masked  # the study link stays
    assert "SYNTHETIC DATA" in masked


def test_unmasked_variant_keeps_identifiers() -> None:
    data = emr_data(FULL_BUNDLE, today=ANCHOR, participant_number="001-002")
    html = render_emr(data, masked=False)
    assert data.account in html
    assert "CABALLERO, Amalia Marilu" in html
    assert 'class="redact"' not in html


def test_emr_assignments_masked_and_unmasked_per_visit() -> None:
    jobs = emr_assignments(16)
    assert len(jobs) == 18  # 3 participants x 3 unscheduled visits x 2 variants
    assert set(jobs) == {
        (index, k, masked) for index in range(3) for k in (1, 2, 3) for masked in (False, True)
    }
