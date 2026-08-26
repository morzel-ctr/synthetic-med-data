import re
from collections import Counter
from datetime import date, timedelta
from itertools import pairwise
from typing import Any

import pytest

from synthetic_med_data.catalyst_eye_demo_paper import (
    MEDICATION_POOL,
    VISITS,
    FormData,
    document_file_name,
    final_iop,
    form_data,
    form_date,
    participant_id,
    render_form,
    render_report,
    visit_assignments,
)
from synthetic_med_data.report_common import MONTHS

PATIENT = {
    "resourceType": "Patient",
    "id": "pat-1",
    "name": [{"use": "official", "family": "Caballero", "given": ["Amalia", "Marilu"]}],
    "gender": "female",
    "birthDate": "1992-06-20",
}

ENCOUNTER = {
    "resourceType": "Encounter",
    "id": "enc-1",
    "period": {"start": "2026-05-12T09:00:00+01:00", "end": "2026-05-12T09:45:00+01:00"},
}


def wrap(*resources: dict[str, Any]) -> dict[str, Any]:
    return {
        "resourceType": "Bundle",
        "type": "transaction",
        "entry": [{"resource": r} for r in resources],
    }


def sample_form(**overrides: Any) -> FormData:
    fields: dict[str, Any] = {
        "participant_number": "01-001",
        "visit": "Preoperative",
        "study_eye": "OD",
        "medications": ["Lumigan", "Cosopt", "Timolol"],
        "medication_assessment_not_done": False,
        "iop_method": "goldmann",
        "iop_readings": [14, 16, 15],
        "iop_not_done": False,
        "collected_by": "JNR",
        "date_collected": "12-May-2026",
        "form_print_date": "14-Apr-2026",
    }
    fields.update(overrides)
    return FormData(**fields)


def test_marks_synthetic_data() -> None:
    html = render_form(sample_form())
    assert "SYNTHETIC DATA" in html
    assert "No real patient information" in html
    assert 'class="watermark"' in html
    assert "rgba(180,30,30,0.0896)" in html  # original 0.14, lightened 20% twice


def test_fixed_form_text_present() -> None:
    html = render_form(sample_form())
    assert "UPLOAD THIS COMPLETED FORM TO CASTOR CATALYST" in html
    assert "Catalyst Eye Demo" in html
    assert "CTL-EYE-DM-001" in html
    assert "Catalys Eye" not in html.replace("Catalyst", "")
    assert "CTL-RDI-001" not in html
    assert "IOP-LOWERING MEDICATIONS: STUDY EYE" in html
    assert "INTRAOCULAR PRESSURE: STUDY EYE" in html
    assert "Final IOP for Visit (mmHg):" in html
    assert html.count("{Derived by Catalyst AI or entered manually}") == 2
    assert "Final IOP Derivation Rules" in html
    assert "Data on this page collected by (initials)" in html


def test_visit_and_study_eye_selection_marked() -> None:
    html = render_form(sample_form(visit="1 Month", study_eye="OS"))
    assert 'radio checked"></span>1 Month' in html
    assert 'radio checked"></span>OS' in html
    assert 'radio checked"></span>Preoperative' not in html
    assert 'radio checked"></span>OD' not in html


def test_exactly_three_radios_checked_on_typical_form() -> None:
    # visit + study eye + IOP method; meds listed so "No IOP-Lowering
    # Medications" stays unchecked, and neither Not Done option is marked.
    html = render_form(sample_form())
    assert html.count("radio checked") == 3


def test_handwritten_entries_rendered() -> None:
    html = render_form(sample_form())
    for entry in ("01-001", "Lumigan", "Cosopt", "Timolol", "14", "16", "15", "JNR"):
        assert f'class="hand">{entry}<' in html


def test_empty_medications_checks_no_medications_radio() -> None:
    html = render_form(sample_form(medications=[]))
    assert 'radio checked"></span>&nbsp;No IOP-Lowering Medications' in html


def test_assessment_not_done_leaves_no_medications_unchecked() -> None:
    html = render_form(sample_form(medications=[], medication_assessment_not_done=True))
    assert 'radio checked"></span>Medication Assessment Not Done' in html
    assert 'radio checked"></span>&nbsp;No IOP-Lowering Medications' not in html


def test_readings_attach_to_selected_method_only() -> None:
    html = render_form(sample_form(iop_method="tonopen", iop_readings=[21, 22]))
    assert 'radio checked"></span><b>Tono-Pen, IOP (mmHg):</b>' in html
    tonopen_row = html.split("Tono-Pen")[1].split("iCare")[0]
    goldmann_row = html.split("Goldmann")[1].split("OR")[0]
    assert 'class="hand">21<' in tonopen_row
    assert 'class="hand">' not in goldmann_row


def test_iop_not_done_checks_flag_and_leaves_methods_unselected() -> None:
    html = render_form(sample_form(iop_method="", iop_readings=[], iop_not_done=True))
    assert 'radio checked"></span>Not Done' in html
    assert 'radio checked"></span><b>Goldmann' not in html


def test_handwriting_font_embedded() -> None:
    assert "data:font/ttf;base64," in render_form(sample_form())


def test_form_date_formats_like_exemplar() -> None:
    assert form_date("2026-05-12") == "12-May-2026"
    assert form_date("2026-05-12T09:00:00+01:00") == "12-May-2026"


def test_form_data_is_deterministic() -> None:
    bundle = wrap(PATIENT, ENCOUNTER)
    assert form_data(bundle) == form_data(bundle)
    assert render_report(bundle) == render_report(bundle)


def test_form_data_varies_between_patients() -> None:
    numbers = {
        form_data(wrap({**PATIENT, "id": f"pat-{i}"}, ENCOUNTER)).participant_number
        for i in range(10)
    }
    assert len(numbers) > 1


def test_form_data_invariants() -> None:
    for i in range(30):
        data = form_data(wrap({**PATIENT, "id": f"pat-{i}"}, ENCOUNTER))
        assert len(data.participant_number) == 6
        assert data.participant_number[2] == "-"
        assert data.participant_number.replace("-", "").isdigit()
        assert 2 <= len(data.collected_by) <= 3
        assert data.collected_by.isupper()
        if data.iop_not_done:
            assert data.iop_method == ""
            assert data.iop_readings == []
        else:
            assert 2 <= len(data.iop_readings) <= 3
            assert all(10 <= r <= 35 for r in data.iop_readings)
        if data.medication_assessment_not_done:
            assert data.medications == []
        assert len(data.medications) <= 4


def parse_form_date(value: str) -> date:
    day, month, year = value.split("-")
    return date(int(year), [m[:3] for m in MONTHS].index(month) + 1, int(day))


def parse_collected_date(value: str) -> date:
    """Parse any of the handwritten date-collected formats."""
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return date.fromisoformat(value)
    if "/" in value:
        month, day, year = value.split("/")
        return date(int(year), int(month), int(day))
    return parse_form_date(value)


SCHEDULED_VISITS = tuple(v for v in VISITS if v != "Unscheduled")


def test_collected_dates_follow_visit_order() -> None:
    anchor = date(2026, 8, 26)
    dates = [
        parse_collected_date(form_data(wrap(PATIENT), today=anchor, visit=v).date_collected)
        for v in SCHEDULED_VISITS
    ]
    assert all(earlier < later for earlier, later in pairwise(dates))
    assert dates[-1] <= anchor  # the 24-month visit already happened


def test_print_date_shortly_before_collection() -> None:
    anchor = date(2026, 8, 26)
    for visit in ("Preoperative", "6 Months", "24 Months", "Unscheduled"):
        data = form_data(wrap(PATIENT), today=anchor, visit=visit)
        printed = parse_form_date(data.form_print_date)
        collected = parse_collected_date(data.date_collected)
        assert timedelta(days=1) <= collected - printed <= timedelta(days=14)


def test_unscheduled_visits_fall_within_study_window() -> None:
    anchor = date(2026, 8, 26)
    preop = parse_collected_date(
        form_data(wrap(PATIENT), today=anchor, visit="Preoperative").date_collected
    )
    last = parse_collected_date(
        form_data(wrap(PATIENT), today=anchor, visit="24 Months").date_collected
    )
    unscheduled = [
        form_data(wrap(PATIENT), today=anchor, visit="Unscheduled", occurrence=k) for k in (1, 2, 3)
    ]
    dates = [parse_collected_date(u.date_collected) for u in unscheduled]
    assert all(preop < d < last for d in dates)
    assert len(set(dates)) > 1  # occurrences are distinct visits


def test_study_eye_consistent_across_visits() -> None:
    eyes = {form_data(wrap(PATIENT), visit=v).study_eye for v in VISITS}
    eyes |= {form_data(wrap(PATIENT), visit="Unscheduled", occurrence=k).study_eye for k in (2, 3)}
    assert len(eyes) == 1


def test_date_collected_written_in_varied_formats() -> None:
    anchor = date(2026, 8, 26)
    styles = set()
    for i in range(40):
        value = form_data(wrap({**PATIENT, "id": f"pat-{i}"}), today=anchor).date_collected
        if re.fullmatch(r"\d{2}-[A-Z][a-z]{2}-\d{4}", value):
            styles.add("dd-Mon-yyyy")
        elif re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            styles.add("iso")
        elif re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", value):
            styles.add("us")
        else:
            raise AssertionError(f"unexpected date format: {value}")
    assert {"dd-Mon-yyyy", "iso", "us"} <= styles


def test_dates_default_to_wall_clock_today() -> None:
    data = form_data(wrap(PATIENT))
    assert parse_form_date(data.form_print_date) < parse_collected_date(data.date_collected)
    assert parse_collected_date(data.date_collected) <= date.today()


def test_form_print_date_rendered_in_footer() -> None:
    html = render_form(sample_form(form_print_date="03-Aug-2026"))
    assert "03-Aug-2026<br>Page 1 of 1" in html


def test_medication_pool_parsed_from_asset_list() -> None:
    # assets/iop-medications.txt is a plain list, one name per line
    assert "Diamox" in MEDICATION_POOL
    assert "Cosopt PF" in MEDICATION_POOL
    assert "Dorzolamide/Timolol" in MEDICATION_POOL
    assert "Timolol 0.5%" in MEDICATION_POOL
    assert "iDose" in MEDICATION_POOL
    assert len(MEDICATION_POOL) == 38
    assert all(name.strip() == name and name for name in MEDICATION_POOL)
    assert len(MEDICATION_POOL) == len(set(MEDICATION_POOL))


def test_total_medications_rendered_as_handwriting() -> None:
    html = render_form(sample_form(total_medications="3"))
    assert 'class="hand total-entry">3<' in html
    assert 'class="hand total-entry">' not in render_form(sample_form())


def test_total_medications_filled_in_about_a_third_of_cases() -> None:
    anchor = date(2026, 8, 26)
    filled = 0
    for i in range(60):
        data = form_data(wrap({**PATIENT, "id": f"pat-{i}"}), today=anchor)
        if data.total_medications:
            assert data.total_medications == str(len(data.medications))
            filled += 1
        if data.medication_assessment_not_done:
            assert data.total_medications == ""
    assert 10 <= filled <= 30


def test_checked_radio_dots_are_irregular() -> None:
    html = render_form(sample_form())
    styles = re.findall(r'<span style="([^"]*)" class="radio checked">', html)
    assert len(styles) == 3  # visit, study eye, IOP method
    assert all("--dx:" in s and "--rot:" in s and "--dr:" in s for s in styles)
    assert len(set(styles)) > 1  # dots differ from one another


def test_readings_mostly_treated_range_with_occasional_outliers() -> None:
    # per exemplars/iop-readings.txt: typically 12-24, occasional 25-35 outliers
    outlier_forms = 0
    forms = 0
    for i in range(80):
        data = form_data(wrap({**PATIENT, "id": f"pat-{i}"}))
        if not data.iop_readings:
            continue
        forms += 1
        if max(data.iop_readings) >= 25:
            outlier_forms += 1
    assert 2 <= outlier_forms <= 20
    assert outlier_forms < forms / 2


def test_readings_are_integers_except_icare_decimals() -> None:
    icare_forms = decimal_forms = 0
    for i in range(400):
        data = form_data(wrap({**PATIENT, "id": f"pat-{i}"}))
        if data.iop_method == "icare":
            icare_forms += 1
            if any(r != int(r) for r in data.iop_readings):
                decimal_forms += 1
        else:
            assert all(r == int(r) for r in data.iop_readings)
    assert icare_forms > 0
    assert decimal_forms > 0  # iCare may show one decimal


def test_decimal_readings_render_without_trailing_zero() -> None:
    html = render_form(sample_form(iop_method="icare", iop_readings=[16.5, 17]))
    assert 'class="hand">16.5<' in html
    assert 'class="hand">17<' in html


def test_derived_markers_use_small_print() -> None:
    # the {Derived by Catalyst AI...} markers use the same small print as the
    # Final IOP derivation rules
    html = render_form(sample_form())
    assert re.search(r"\.derived \{[^}]*font-size: 11px", html)
    assert re.search(r"\.rules \{[^}]*font-size: 11px", html)


def test_border_widths_are_whole_css_pixels() -> None:
    # Chrome's print pipeline snaps border widths to whole CSS pixels; keeping
    # them whole here, and scanning at a multiple of 96 dpi (the batch uses
    # 192), makes every border rasterize to a uniform device-pixel thickness.
    html = render_form(sample_form())
    widths = set(re.findall(r"border[^:;{}]*:\s*([\d.]+)px", html))
    assert widths <= {"1", "2", "3"}, widths


def test_final_iop_follows_derivation_rules() -> None:
    # per exemplars/final-iop-rules.txt
    assert final_iop([14, 16]) == 15.0  # 2 IOPs: mean
    assert final_iop([14, 16, 15]) == 15.0  # median 15, none discarded, average
    assert final_iop([14, 22, 15]) == 14.5  # 22 is >2 from median 15: discarded
    assert final_iop([20.3, 20.0]) == 20.15


def test_final_iop_rendered_as_handwriting() -> None:
    html = render_form(sample_form(final_iop="15.5"))
    assert 'class="hand final-entry">15.5<' in html
    assert 'class="hand final-entry">' not in render_form(sample_form())


def test_final_iop_filled_in_about_a_third_of_cases() -> None:
    anchor = date(2026, 8, 26)
    filled = forms = 0
    for i in range(60):
        data = form_data(wrap({**PATIENT, "id": f"pat-{i}"}), today=anchor)
        if data.iop_not_done:
            assert data.final_iop == ""
            continue
        forms += 1
        if data.final_iop:
            filled += 1
            assert data.final_iop == f"{round(final_iop(data.iop_readings), 1):g}"
    assert 10 <= filled <= 30
    assert filled < forms


def test_participant_id_groups_of_four() -> None:
    assert participant_id(0) == "001-001"
    assert participant_id(3) == "001-004"
    assert participant_id(4) == "002-001"
    assert participant_id(11) == "003-004"
    assert participant_id(15) == "004-004"


def test_document_file_name_orders_visit_eye_participant() -> None:
    assert document_file_name("001-001", "1 Day", "OD") == "ctl-eye-dm-ppr-1-day-od-001-001.html"
    assert document_file_name("002-002", "12 Months", "OS") == (
        "ctl-eye-dm-ppr-12-months-os-002-002.html"
    )
    # the three unscheduled visits per participant get an occurrence index
    assert document_file_name("001-003", "Unscheduled", "OS", occurrence=2) == (
        "ctl-eye-dm-ppr-unscheduled-2-os-001-003.html"
    )
    assert document_file_name("001-001", "1 Day", "OD", occurrence=2) == (
        "ctl-eye-dm-ppr-1-day-od-001-001.html"  # scheduled visits ignore the occurrence
    )


def test_form_data_accepts_assigned_participant_number() -> None:
    data = form_data(wrap(PATIENT), participant_number="003-002")
    assert data.participant_number == "003-002"
    assert 'class="hand">003-002<' in render_form(data)


def test_form_data_accepts_assigned_visit() -> None:
    data = form_data(wrap(PATIENT), visit="24 Months")
    assert data.visit == "24 Months"
    assert 'radio checked"></span>24 Months' in render_form(data)


def test_same_patient_forms_differ_between_visits() -> None:
    anchor = date(2026, 8, 26)
    one = form_data(wrap(PATIENT), today=anchor, visit="1 Day")
    other = form_data(wrap(PATIENT), today=anchor, visit="6 Months")
    assert (one.iop_readings, one.collected_by, one.date_collected, one.medications) != (
        other.iop_readings,
        other.collected_by,
        other.date_collected,
        other.medications,
    )


def test_visit_assignments_three_participants_all_visits() -> None:
    jobs = visit_assignments(16)
    assert len(jobs) == 33  # 3 participants x (8 scheduled + 3 unscheduled)
    per = Counter((index, visit) for visit, index, _ in jobs)
    for index in range(3):
        for visit in SCHEDULED_VISITS:
            assert per[(index, visit)] == 1
        assert per[(index, "Unscheduled")] == 3
    names = {
        document_file_name(participant_id(index), visit, "OD", occurrence)
        for visit, index, occurrence in jobs
    }
    assert len(names) == 33  # no output file collisions


def test_visit_assignments_requires_three_bundles() -> None:
    with pytest.raises(SystemExit):
        visit_assignments(2)
