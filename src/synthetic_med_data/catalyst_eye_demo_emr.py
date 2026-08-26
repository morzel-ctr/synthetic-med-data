"""Render an ophthalmology EMR-export chart for a Catalyst Eye Demo visit.

Document emr_type_01: a three-page electronic-medical-record export
(problem list, histories, meds, exam findings, IOP, assessment and plan)
recreated from a scanned exemplar, for the same fictitious IOP study as the
paper CRF (CTL-EYE-DM-001). Each batch gets nine documents: the three
unscheduled visits of participants 001-001..001-003, sharing the paper
form's study timeline, ocular medications, IOP method and study-eye value,
and coordinator initials for the matching visit. Demographics, medical
history, systemic medications, allergies, and smoking status derive from
the FHIR bundle; remaining exam findings are realistic ophthalmology
values seeded from hashes.
"""

import argparse
import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import date
from html import escape
from pathlib import Path

from synthetic_med_data.catalyst_eye_demo_paper import (
    HANDWRITING_URI,
    PARTICIPANT_COUNT,
    UNSCHEDULED_FORMS,
    form_data,
    participant_id,
    visit_timeline,
)
from synthetic_med_data.report_common import (
    WATERMARK_HTML,
    WATERMARK_URI,
    Resource,
    banner_html,
    by_type,
    concept_text,
    prettify,
)

EMR_SUFFIX = "emr_type_01"
FILE_PREFIX = "ctl-eye-dm-emr"

CLINIC_PHONE = "541-779-2020"
CLINIC_FAX = "541-770-6838"

PROVIDERS = (
    "Marcus T. Whitfield, MD",
    "Elaine R. Kovac, DO",
    "Priya N. Raman, MD",
)

METHOD_LABELS = {
    "goldmann": "Goldmann Applanation",
    "tonopen": "Tono-Pen",
    "icare": "iCare",
    "noncontact": "Non-Contact Tonometry",
    "": "Goldmann Applanation",
}

VA_POOL = ("20/20", "20/20", "20/25", "20/25", "20/30", "20/40")

# Why the patient came in outside the schedule; drives the narrative text.
VISIT_REASONS = (
    "an elevated IOP reading at the previous visit",
    "a sensation of pressure in the study eye",
    "mild ocular discomfort",
    "a medication tolerability check",
)

# (ICD-10, diagnosis, SNOMED CT code, SNOMED text, comment); which one a
# participant gets depends on whether they are on IOP-lowering drops.
DX_TREATED = (
    "H40.1131",
    "Primary open-angle glaucoma, bilateral, mild stage",
    "77075001",
    "Chronic simple glaucoma (disorder)",
    "POAG, established",
)
DX_UNTREATED = (
    (
        "H40.013",
        "Open angle with borderline findings, low risk, bilateral",
        "81416004",
        "Open angle with borderline findings (disorder)",
        "Glaucoma Suspect",
    ),
    (
        "H40.053",
        "Ocular hypertension, bilateral",
        "4210003",
        "Ocular hypertension (disorder)",
        "OHT monitoring",
    ),
)


@dataclass
class EmrData:
    """Everything on the chart that varies per patient or per visit."""

    account: str
    header_name: str  # CABALLERO, Amalia Marilu
    display_name: str  # Amalia Marilu Caballero
    dob: str
    age_sex: str  # 34F
    address_line: str
    address_city: str
    phone: str
    service_date: str  # 5/6/2026
    service_date_iso: str
    provider: str
    provider_initials: str
    staff: str  # entered-by initials, matches the paper form
    reviewer: str
    study_eye: str
    problem: tuple[str, str, str, str, str]
    chief_complaint: str
    hpi: str
    medical_history: list[tuple[str, str, str, str]] = field(default_factory=list)
    smoking: str = ""
    ocular_meds: list[str] = field(default_factory=list)
    systemic_meds: list[str] = field(default_factory=list)
    allergies: list[str] = field(default_factory=list)
    va_od: str = "20/20"
    va_os: str = "20/20"
    iop_od: str = "16"
    iop_os: str = "16"
    iop_time: str = "8:00a"
    iop_method: str = "Goldmann Applanation"
    tmax_od: str = "20"
    tmax_os: str = "20"
    cd: str = "0.5"
    pachy: str = "540/540"
    problem_date: str = ""  # stable diagnosis entry date (study start)
    brief: bool = False  # undilated pressure-check chart (2 pages)
    participant_number: str = ""  # study number a coordinator jots on page 1


def document_file_name(participant_number: str, occurrence: int, masked: bool) -> str:
    variant = "masked" if masked else "unmasked"
    return f"{FILE_PREFIX}-unscheduled-{occurrence}-{variant}-{participant_number}.html"


def emr_assignments(bundle_count: int) -> list[tuple[int, int, bool]]:
    """(bundle index, unscheduled occurrence, masked) for every EMR document:
    each visit's chart is exported twice, unmasked and with the patient's
    identifiers redacted."""
    if bundle_count < PARTICIPANT_COUNT:
        msg = f"need at least {PARTICIPANT_COUNT} bundles, got {bundle_count}"
        raise SystemExit(msg)
    return [
        (index, k, masked)
        for index in range(PARTICIPANT_COUNT)
        for k in range(1, UNSCHEDULED_FORMS + 1)
        for masked in (False, True)
    ]


def us_date(value: date) -> str:
    return f"{value.month}/{value.day}/{value.year}"


def short_date(value: date) -> str:
    return f"{value.month:02d}/{value.day:02d}/{value.year % 100:02d}"


def age_years(birth: str, reference: date) -> int:
    years = reference.year - int(birth[:4])
    if (reference.month, reference.day) < (int(birth[5:7]), int(birth[8:10])):
        years -= 1
    return years


def smoking_status(resources: dict[str, list[Resource]], service_iso: str) -> str:
    observations = [
        o
        for o in resources.get("Observation", [])
        if any(c.get("code") == "72166-2" for c in o.get("code", {}).get("coding", []))
        and o.get("effectiveDateTime", "")[:10] <= service_iso
    ]
    if not observations:
        return "Smoking history not on file"
    latest = max(observations, key=lambda o: o.get("effectiveDateTime", ""))
    value = latest.get("valueCodeableConcept", {})
    code = next((c.get("code", "") for c in value.get("coding", [])), "")
    text = prettify(concept_text(value))
    return f"{text} / {code}" if code else text


# Injury conditions belong under Trauma in the medical history, even though
# Synthea tags them "(disorder)" like illnesses.
TRAUMA_HINTS = (
    "fracture",
    "injury",
    "concussion",
    "laceration",
    "sprain",
    "whiplash",
    "burn",
    "wound",
    "dislocation",
    "contusion",
    "subluxation",
    "trauma",
)

# Synthea condition names that are social determinants rather than illnesses
# (they usually carry a "(finding)" or "(situation)" semantic tag).
SOCIAL_HINTS = (
    "employment",
    "education",
    "social",
    "stress",
    "transport",
    "housing",
    "violence",
    "abuse",
    "contact",
    "isolation",
    "refugee",
    "risk activity",
)


def condition_category(raw_name: str) -> str | None:
    """Medical-history row type for a Synthea condition, or None to skip it:
    injuries are Trauma, social determinants Social, the rest Illness."""
    lowered = raw_name.lower()
    if "medication review" in lowered:
        return None  # administrative situation, not patient history
    if any(hint in lowered for hint in TRAUMA_HINTS):
        return "Trauma"
    if lowered.endswith("(disorder)"):
        return "Illness"
    if lowered.endswith("(situation)") or any(hint in lowered for hint in SOCIAL_HINTS):
        return "Social"
    return "Illness"


def condition_rows(
    resources: dict[str, list[Resource]], service_iso: str
) -> list[tuple[str, str, str, str]]:
    conditions = sorted(
        (
            c
            for c in resources.get("Condition", [])
            if c.get("onsetDateTime", "")[:10] <= service_iso
        ),
        key=lambda c: c.get("onsetDateTime", ""),
        reverse=True,
    )
    buckets: dict[str, list[tuple[str, str, str, str]]] = {
        "Illness": [],
        "Trauma": [],
        "Social": [],
    }
    caps = {"Illness": 4, "Trauma": 2, "Social": 2}
    seen: set[str] = set()
    for condition in conditions:
        raw = concept_text(condition.get("code"))
        name = prettify(raw)
        category = condition_category(raw)
        if not name or name in seen or category is None:
            continue
        seen.add(name)
        onset = condition.get("onsetDateTime", "")[:10].replace("-", "/")
        codings = condition.get("clinicalStatus", {}).get("coding", [])
        status = "Active" if codings and codings[0].get("code") == "active" else "Resolved"
        if len(buckets[category]) < caps[category]:
            buckets[category].append((onset, category, name, status))
    # page-1 budget: derived rows plus the "No known ..." fallbacks for empty
    # categories must not exceed 5 rows in total
    traumas, socials = buckets["Trauma"], buckets["Social"]
    fallbacks = (not traumas) + (not socials)
    allowed_illness = 5 - len(traumas) - len(socials) - fallbacks
    illnesses = buckets["Illness"][: max(1, allowed_illness)] if buckets["Illness"] else []
    return illnesses + traumas + socials


def active_medications(
    resources: dict[str, list[Resource]], service_iso: str, cap: int = 4
) -> list[str]:
    requests = sorted(
        (
            m
            for m in resources.get("MedicationRequest", [])
            if m.get("status") == "active" and m.get("authoredOn", "")[:10] <= service_iso
        ),
        key=lambda m: m.get("authoredOn", ""),
        reverse=True,
    )
    meds = []
    for request in requests:
        name = concept_text(request.get("medicationCodeableConcept"))
        name = re.sub(r"^NDA\d+\s+", "", name)  # Synthea catalog artifact
        if name and name not in meds:
            meds.append(name)
        if len(meds) == cap:
            break
    return meds


def allergy_list(resources: dict[str, list[Resource]]) -> list[str]:
    names = []
    for allergy in resources.get("AllergyIntolerance", []):
        raw = concept_text(allergy.get("code"))
        if "allergic disposition" in raw.lower():
            continue  # marker resource, not an allergen
        name = prettify(raw)
        if name:
            names.append(name[:1].upper() + name[1:])
        if len(names) == 3:
            break
    return names


def emr_data(
    bundle: Resource,
    today: date | None = None,
    occurrence: int = 1,
    participant_number: str = "",
) -> EmrData:
    today = today or date.today()
    resources = by_type(bundle)
    patient = resources["Patient"][0]
    pid = str(patient["id"])
    paper = form_data(bundle, today=today, visit="Unscheduled", occurrence=occurrence)
    _, service = visit_timeline(pid, today, "Unscheduled", occurrence)
    service_iso = service.isoformat()
    _, study_start = visit_timeline(pid, today, "Preoperative")
    # the diagnosis is a property of the patient, not of the visit: derive it
    # from their treatment status at the first unscheduled visit
    first_paper = (
        paper
        if occurrence == 1
        else form_data(bundle, today=today, visit="Unscheduled", occurrence=1)
    )

    pdigest = hashlib.sha256(f"emr:{pid}".encode()).digest()
    sdigest = hashlib.sha256(f"emr:{pid}:{occurrence}".encode()).digest()

    given = " ".join(patient.get("name", [{}])[0].get("given", []))
    family = str(patient.get("name", [{}])[0].get("family", ""))
    birth = str(patient.get("birthDate", ""))
    age = age_years(birth, service)
    sex = str(patient.get("gender", ""))[:1].upper()
    address = patient.get("address", [{}])[0]
    telecom = patient.get("telecom", [{}])

    study_value = paper.iop_readings[0] if paper.iop_readings else float(12 + sdigest[5] % 13)
    fellow_value = float(min(30, max(10, int(study_value) + sdigest[6] % 5 - 2)))
    iop_od, iop_os = (
        (study_value, fellow_value) if paper.study_eye == "OD" else (fellow_value, study_value)
    )
    tmax_od = int(max(iop_od, iop_os)) + sdigest[7] % 3
    tmax_os = int(max(iop_od, iop_os)) + sdigest[8] % 3

    provider = PROVIDERS[pdigest[0] % len(PROVIDERS)]
    parts = provider.split(",")[0].split()
    provider_initials = parts[0][0] + parts[-1][0]

    problem = DX_TREATED if first_paper.medications else DX_UNTREATED[pdigest[1] % 2]
    drops = (
        "Currently using " + ", ".join(paper.medications) + " in the study eye."
        if paper.medications
        else "Not currently using any IOP-lowering drops."
    )
    eye_name = "right" if paper.study_eye == "OD" else "left"
    reason = VISIT_REASONS[sdigest[14] % len(VISIT_REASONS)]
    complaint_tail = (
        "presents for an unscheduled IOP check."
        if sdigest[15] % 2
        else f"presents with {reason}; an unscheduled IOP check was performed."
    )
    hpi_variants = (
        f"Pt is here for an unscheduled IOP check of the {eye_name} (study) eye. {drops}",
        f"Pt is here for an unscheduled IOP check of the {eye_name} (study) eye. "
        f"{drops} No prior glaucoma surgeries. Denies vision changes, pain, "
        f"flashes or floaters.",
        f"Pt reports {reason} over the past week. An unscheduled IOP check of the "
        f"{eye_name} (study) eye was performed. {drops} No photophobia, redness, or "
        f"discharge. Denies vision changes, flashes or floaters. Compliance with the "
        f"study medication schedule was reviewed with the patient.",
    )

    return EmrData(
        account=str(10000 + int.from_bytes(pdigest[2:4], "big") % 90000),
        header_name=f"{family.upper()}, {given}",
        display_name=f"{given} {family}",
        dob=us_date(date.fromisoformat(birth)) if birth else "",
        age_sex=f"{age}{sex}",
        address_line=str(address.get("line", [""])[0]),
        address_city=f"{address.get('city', '')}, {address.get('state', '')} "
        f"{address.get('postalCode', '')}".strip(),
        phone=str(telecom[0].get("value", "")) if telecom else "",
        service_date=us_date(service),
        service_date_iso=service.isoformat(),
        provider=provider,
        provider_initials=provider_initials,
        staff=paper.collected_by,
        reviewer="".join("KRTZBLM"[sdigest[9 + i] % 7] for i in range(3)),
        study_eye=paper.study_eye,
        problem=problem,
        chief_complaint=(
            f"is a {age} year old {'female' if sex == 'F' else 'male'} who is an "
            f"established patient and {complaint_tail}"
        ),
        hpi=hpi_variants[sdigest[13] % len(hpi_variants)],
        brief=sdigest[12] % 2 == 0,
        medical_history=condition_rows(resources, service_iso),
        smoking=smoking_status(resources, service_iso),
        ocular_meds=list(paper.medications),
        systemic_meds=active_medications(resources, service_iso, cap=2 + sdigest[16] % 3),
        allergies=allergy_list(resources),
        va_od=VA_POOL[pdigest[4] % len(VA_POOL)],
        va_os=VA_POOL[pdigest[5] % len(VA_POOL)],
        iop_od=f"{iop_od:g}",
        iop_os=f"{iop_os:g}",
        iop_time=f"{7 + sdigest[3] % 4}:{15 * (sdigest[4] % 4):02d}a",
        iop_method=METHOD_LABELS[paper.iop_method],
        tmax_od=str(tmax_od),
        tmax_os=str(tmax_os),
        cd=f"0.{3 + pdigest[6] % 6}",
        pachy=f"{500 + pdigest[7] % 70}/{500 + pdigest[8] % 70}",
        problem_date=short_date(study_start),
        participant_number=participant_number,
    )


# --- HTML building blocks ---------------------------------------------------


def hist_heading(title: str, reviewed: str, *tags: str) -> str:
    note = f"Changed &nbsp; <b>Reviewed {escape(reviewed)}</b>"
    for tag in tags:
        note += f" &nbsp; {tag}"
    return heading(title, note)


def heading(text: str, note: str = "") -> str:
    extra = f'<span class="hnote">{note}</span>' if note else ""
    return f'<div class="hrow"><h2>{escape(text)}</h2>{extra}</div>'


def history_table(rows: list[tuple[str, str, str, str, str]]) -> str:
    body = "".join(
        f"<tr><td>{escape(t)}</td><td>{escape(ty)}</td><td></td>"
        f"<td>{escape(h)}</td><td>{escape(s)}</td><td>{escape(e)}</td></tr>"
        for t, ty, h, s, e in rows
    )
    return (
        '<table class="hist"><tr class="th"><td>Timeline</td><td>Type</td>'
        "<td>Location</td><td>History</td><td>Status</td><td>Entered</td></tr>"
        f"{body}</table>"
    )


def meds_block(title: str, meds: list[str], reviewed: str) -> str:
    lines = "".join(f"<div>{escape(m)}</div>" for m in meds) if meds else "<div>No Meds</div>"
    return (
        f"{heading(title)}"
        f'<div class="medrow"><div class="medlist">{lines}</div>'
        f"<div>Reviewed by {reviewed}</div></div>"
    )


def two_col(rows: list[tuple[str, str, str]]) -> str:
    return "".join(
        f'<tr><td class="lbl">{escape(label)}</td><td>{escape(od)}</td><td>{escape(os_)}</td></tr>'
        for label, od, os_ in rows
    )


GONIO_SVG = (
    '<svg width="120" height="120" viewBox="0 0 140 140">'
    '<circle cx="70" cy="70" r="62" fill="none" stroke="#000" stroke-width="2.5"/>'
    '<circle cx="70" cy="70" r="55" fill="none" stroke="#000" stroke-width="1.5"/>'
    '<line x1="26" y1="26" x2="114" y2="114" stroke="#000" stroke-width="1.5"/>'
    '<line x1="114" y1="26" x2="26" y2="114" stroke="#000" stroke-width="1.5"/>'
    '<text x="52" y="74" font-family="Arial" font-size="14">CB</text></svg>'
)


def mask(text: str, masked: bool) -> str:
    """The text itself, or a redaction bar of roughly its printed width; the
    masked variant never contains the hidden value."""
    if not masked:
        return escape(text)
    return f'<span class="redact" style="width:{max(30, int(len(text) * 5.0))}px"></span>'


def page_header(data: EmrData, page: int, masked: bool = False) -> str:
    return (
        '<div class="pghead">'
        f"<span>Patient <b>{mask(data.header_name, masked)}</b></span>"
        f"<span>DOB <b>{escape(data.dob)} {escape(data.age_sex)}</b></span>"
        f"<span>Provider <b>{escape(data.provider)}</b></span>"
        f"<span>Service Date <b>{escape(data.service_date)}</b></span>"
        f"<span>Printed Date <b>{escape(data.service_date)}</b></span>"
        f"<span>Page <b>{page}</b></span></div>"
    )


def render_emr(data: EmrData, masked: bool = False) -> str:
    service_short = short_date(date.fromisoformat(data.service_date_iso))
    timeline_date = data.service_date_iso.replace("-", "/")
    entered = f"{data.staff} {service_short}"
    reviewed = f"{data.reviewer}  {data.service_date}"
    icd10, dx_text, snomed, snomed_text, comment = data.problem

    history_rows = [
        (timeline_date, "Illness", "No Known Ocular Illness", "Active", entered),
        (timeline_date, "Trauma", "No Known Ocular Trauma", "Active", entered),
        (timeline_date, "Procedure", "No Known Ocular Procedures", "Active", entered),
    ]
    fallbacks = {
        "Illness": "No known illnesses",
        "Trauma": "No known trauma",
        "Social": "Social history non-contributory",
    }
    medical_rows = []
    for kind, fallback in fallbacks.items():
        typed = [
            (onset.replace("-", "/"), k, name, status, entered)
            for onset, k, name, status in data.medical_history
            if k == kind
        ]
        medical_rows.extend(typed or [(timeline_date, kind, fallback, "Active", entered)])

    ocular_meds = data.ocular_meds
    allergy_text = ", ".join(data.allergies) if data.allergies else "No Known Drug Allergy"
    meds_line = f"allergies - {allergy_text}" if data.allergies else "no allergies"
    if data.brief:
        plan_tests = ""
        plan_education = (
            "<p>IOP reviewed against baseline; no change in management indicated today. "
            "Dilated examination deferred &ndash; not indicated for this visit.</p>"
        )
    else:
        plan_tests = (
            f"<br>\nOCT: {escape(data.service_date)}<br>\n"
            f"HVF: {escape(data.service_date)}<br>\n"
            f"Gonio: {escape(data.service_date)}<br>\n"
            f"Fundus: {escape(data.service_date)}"
        )
        plan_education = (
            "<p>Patient educated about glaucoma and the importance of follow up. Glaucoma "
            "is a progressive disease and the patient is at risk without continued follow "
            "up. HVF and OCT RNFL are reassuring today.<br>\n"
            "Recommend continuing the current management per study protocol.</p>"
        )

    handnote = ""
    if data.participant_number:
        # a coordinator's jot: position and slant vary a little per document
        seed = hashlib.sha256(
            f"note:{data.participant_number}:{data.service_date_iso}".encode()
        ).digest()
        rot = -(1 + seed[0] % 4)
        left = 38 + seed[1] % 14
        handnote = (
            f'<span style="left:{left}%;transform:rotate({rot}deg)" class="handnote">'
            f"Patient number: {escape(data.participant_number)}</span>"
        )
    page1 = f"""
{banner_html()}
<div class="acct">{handnote}
<div class="acct-left">
<div><span class="pair"><span class="l">Account</span> <b>{mask(data.account, masked)}</b></span>
<span class="pair pad"><span class="l">Birthdate</span> <b>{escape(data.dob)}</b></span>
<span class="pair pad"><span class="l">Age</span> <b>{escape(data.age_sex)}</b></span></div>
<div><span class="pair"><span class="l">Phone</span> <b>{mask(data.phone, masked)}</b></span></div>
<div class="refdoc">Referring Doctor</div>
</div>
<div class="acct-mid"><b>{mask(data.address_line, masked)}</b><br>
<b>{mask(data.address_city, masked)}</b></div>
<div class="acct-right">
<div><span class="l">Phone</span> <b>{CLINIC_PHONE}</b></div>
<div><span class="l">Fax</span> <b>{CLINIC_FAX}</b></div>
<div><span class="pair"><span class="l">Service Date</span>
<b>{escape(data.service_date)}</b></span>
<span class="pair pad"><span class="l">Page</span> <b>1</b></span></div>
</div>
</div>
{heading("Problem List")}
<p>Date: {escape(data.problem_date)} &nbsp;Age Of Onset: &nbsp; Provider:
{escape(data.provider_initials)} &nbsp;ICD9: &nbsp; ICD10: {escape(icd10)}
{escape(dx_text)} &nbsp;SNOMED CT: {escape(snomed)}<br>
{escape(snomed_text)} &nbsp;Location: OU &nbsp;Status: Active &nbsp;Health Status: &nbsp;
Comments: {escape(comment)}</p>
{heading("Chief Complaint")}
<p>{mask(data.display_name, masked)} {escape(data.chief_complaint)}</p>
{heading("HPI")}
<div class="hpi"><span>Location</span><p>{escape(data.hpi)}</p></div>
{hist_heading("Ocular History", reviewed, "Medical")}
{history_table(history_rows)}
{hist_heading("Medical History", reviewed, "Medical", "Social")}
{history_table(medical_rows)}
{hist_heading("Family History", reviewed, "Medical", "Family")}
{history_table([(timeline_date, "Family", "/ No pertinent family history", "Active", entered)])}
{hist_heading("Smoking Status", reviewed, "Medical", "Family", "Social")}
{history_table([("", "Smoking", data.smoking, "Active", entered)])}
{meds_block("Current Ocular Meds", ocular_meds, reviewed)}
{meds_block("Current Systemic Meds", data.systemic_meds, reviewed)}
{meds_block("Ocular Meds History", ocular_meds, reviewed)}
{heading("Allergies")}
<div class="medrow"><div>Reviewed by {reviewed}</div><div>{escape(allergy_text)}</div></div>
{heading("Mood/Orientation")}
<div class="medrow"><div>Mood/Oriented</div><div>Mood normal, Alert and Oriented x3</div></div>
{heading("Functional Status")}
<p>{escape(service_short)} &nbsp;140827004 &nbsp;Mentally alert &nbsp;Active</p>
{heading("Best Corrected Vision (BcVA)")}
<table class="bcva"><tr class="th"><td>Type</td><td>BcVA OD</td><td>BcVA OS</td>
<td>BcVA OU</td><td>Remarks</td></tr>
<tr><td>Refraction</td><td>{escape(data.va_od)}</td><td>{escape(data.va_os)}</td><td></td><td></td></tr>
<tr><td>Contact Lens</td><td></td><td></td><td></td><td></td></tr>
<tr><td>Visual Acuity</td><td>{escape(data.va_od)}</td><td>{escape(data.va_os)}</td>
<td></td><td></td></tr>
</table>
{heading("Visual Acuity")}
<div class="medrow"><div><b>Dominant Eye:</b></div><div><b>Hand</b></div></div>
"""

    exam_block = f"""
<div class="va-block">
<div><span class="l">Type</span> &nbsp;<b>Visual Acuity</b>
<span class="l pad">Method</span> &nbsp;<b>Snellen</b></div>
<div><b>OD</b> &nbsp;scDva {escape(data.va_od)}</div>
<div><b>OS</b> &nbsp;scDva {escape(data.va_os)}</div>
<div><b>OU</b></div>
</div>
{heading("Refractions")}
<div class="va-block">
<div><b>Manifest</b> &nbsp; OD Rx Plano Sph &nbsp; Dva {escape(data.va_od)}</div>
<div class="ind">OS Rx Plano Sph &nbsp; Dva {escape(data.va_os)}</div>
</div>
{heading("External Exam")}
<table class="exam"><tr class="th"><td></td><td>OD</td><td>OS</td></tr>
{
        two_col(
            [
                (
                    "Pupils",
                    "Pupils equal, briskly reactive to light, no APD.",
                    "Pupils equal, briskly reactive to light, no APD.",
                ),
                ("Motility", "Full", "Full"),
                ("Alignment", "OT", "OT"),
                ("Confrontation Fields", "Full to FC", "Full to FC"),
                ("External", "Normal", "Normal"),
                ("Orbit and Adnexa", "Normal", "Normal"),
            ]
        )
    }
</table>
{heading("IOP")}
<div class="tmax"><b>T-Max</b> OD <span class="box">{escape(data.tmax_od)}</span>
OS <span class="box">{escape(data.tmax_os)}</span>
<span class="pach">Pach &nbsp;OD <span class="box wide"></span> OS
<span class="box wide"></span></span></div>
<table class="iop"><tr class="th"><td>Date</td><td>Time</td><td>Staff</td><td>OD</td><td>OS</td>
<td>Method</td><td>Timing</td><td>Adj OD</td><td>Adj OS</td><td>Gonio</td><td>VF</td><td>OCT</td>
<td>Comments</td></tr>
<tr><td>{escape(service_short)}</td><td>{escape(data.iop_time)}</td><td>{escape(data.staff)}</td>
<td>{escape(data.iop_od)}</td><td>{escape(data.iop_os)}</td><td>{escape(data.iop_method)}</td>
<td></td><td></td><td></td><td></td><td></td><td></td><td></td></tr>
</table>
{heading("Slit Lamp Exam")}
<table class="slit">
{
        "".join(
            f'<tr><td class="lbl">{label}</td><td>OD {od}<br>OS {os_}</td></tr>'
            for label, od, os_ in [
                (
                    "Lids and Lashes",
                    "Lid Margins Clear, Lashes Without Collarettes or Scurf",
                    "Lid Margins Clear, Lashes Without Collarettes or Scurf",
                ),
                ("Tearfilm", "normal tearfilm", "normal tearfilm"),
                ("Conjunctiva", "Normal Bulbar and Palpebral.", "Normal Bulbar and Palpebral."),
                (
                    "Cornea",
                    "clear epithelium, stroma and endothelium",
                    "clear epithelium, stroma and endothelium",
                ),
                ("Anterior Chamber", "deep and quiet", "deep and quiet"),
                (
                    "Iris",
                    "Normal appearing iris without neovascularization, atrophy or synechiae.",
                    "Normal appearing iris without neovascularization, atrophy or synechiae.",
                ),
                ("Lens", "clear", "clear"),
                (
                    "Anterior Vitreous",
                    "normal without pigment or cell",
                    "normal without pigment or cell",
                ),
                ("Angles", "Gonio.", ""),
            ]
        )
    }
</table>
"""

    gonio_block = f"""
{heading("Gonio Drawing")}
<div class="gonio-note">OD: CB, 1+ pigment &nbsp;OS: CB, 1+ pigment</div>
<div class="gonio"><div><div class="glabel">OD</div>{GONIO_SVG}</div>
<div><div class="glabel">OS</div>{GONIO_SVG}</div></div>
"""

    fundus_block = f"""
{heading("Fundus")}
<table class="exam"><tr class="th"><td></td><td>OD</td><td>OS</td></tr>
{
        two_col(
            [
                (
                    "Dilation",
                    "Dilated retinal examination was performed.",
                    "Dilated retinal examination was performed.",
                ),
                ("View", "Good View", "Good View"),
                (
                    "Optic Discs",
                    "Normal appearing optic disc with pink, sharp rim.",
                    "Normal appearing optic disc with pink, sharp rim.",
                ),
                ("Cup to Discs", f"Average {data.cd}.", f"Average {data.cd}."),
                ("Macula", "Normal Color and Contour for Age", "Normal Color and Contour for Age"),
                (
                    "Vessels",
                    "vessels are of normal caliber without significant tortuosity",
                    "vessels are of normal caliber without significant tortuosity",
                ),
                ("Periphery", "Attached.", "Attached."),
                ("Vitreous", "Vitreous clear.", "Vitreous clear."),
            ]
        )
    }
</table>
{heading("C/D Ratio")}
<table class="cd"><tr class="th"><td>Date</td><td>OD Vertical</td><td>OD Horizontal</td>
<td>OS Vertical</td><td>OS Horizontal</td><td>Staff</td><td>Comments</td></tr>
<tr><td>{escape(data.service_date_iso.replace("-", "/"))}</td><td>{escape(data.cd)}</td>
<td>{escape(data.cd)}</td><td>{escape(data.cd)}</td><td>{escape(data.cd)}</td>
<td>{escape(data.reviewer)}</td><td></td></tr>
</table>
"""

    assess_block = f"""
{heading("Assessment")}
<table class="assess"><tr class="th"><td>Seq</td><td>ICD9</td><td>Diagnosis</td><td>SNOMEDCT</td>
<td>ICD10</td><td>Location</td><td>Provider</td><td>Status</td><td>Comments</td></tr>
<tr><td>1</td><td>{escape(icd10[:6])}</td><td>{escape(dx_text)}</td>
<td>{escape(snomed)} -- {escape(snomed_text)}</td>
<td>{escape(icd10)} -- {escape(dx_text)}</td>
<td>OU</td><td>{escape(data.provider_initials)}</td><td>Active</td><td>{escape(comment)}</td></tr>
</table>
{heading("Plan")}
<div class="plan"><span class="plandate">{escape(service_short)}</span>
<div>
<p>1. &nbsp;{escape(comment)} OU &ndash; IOP checked today outside the scheduled visit windows.
Findings reviewed with the patient.</p>
<p class="kv">Fhx glaucoma: no<br>
Hx trauma: no<br>
Steroid responder: unknown<br>
Meds: {escape(meds_line)}<br>
Tmax: {escape(data.tmax_od)}/{escape(data.tmax_os)}<br>
Pachy: {escape(data.pachy)}{plan_tests}</p>
{plan_education}
<p>2. &nbsp;Return for the next scheduled study visit for IOP check with
Dr. {escape(data.provider.split(",")[0])}.</p>
</div></div>
{heading("Ocular Medications")}
<p>{escape(", ".join(ocular_meds)) if ocular_meds else "No Meds"}</p>
"""

    if data.brief:
        # undilated pressure-check chart: no gonio drawings, fundus, or C/D
        pages = [page1, page_header(data, 2, masked) + exam_block + assess_block]
    else:
        pages = [
            page1,
            page_header(data, 2, masked) + exam_block + gonio_block,
            page_header(data, 3, masked) + fundus_block + assess_block,
        ]
    sheets = "".join(
        f'<div class="sheet">{WATERMARK_HTML}<div class="content">{body}</div></div>'
        for body in pages
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>EMR Chart &mdash;
{escape(data.participant_number) if masked else escape(data.header_name)} (SYNTHETIC)</title>
<style>{STYLE}</style>
</head>
<body>
{sheets}
</body>
</html>
"""


STYLE = """
  :root { color-scheme: light; }
  * { box-sizing: border-box; }
  body { font: 11px/1.26 Tahoma, Verdana, Arial, sans-serif; color: #000; margin: 0;
         background: #f2f2f2; }
  .sheet { max-width: 8.5in; margin: 0 auto 16px; background: #fff;
          padding: 0.32in 0.5in 0.22in; box-shadow: 0 0 6px rgba(0,0,0,.25);
          position: relative; overflow: hidden; page-break-after: always; }
  .sheet:last-child { page-break-after: auto; }
  .watermark { position: absolute; inset: 0; pointer-events: none; z-index: 2;
          background: url("__WATERMARK__") repeat;
          print-color-adjust: exact; -webkit-print-color-adjust: exact; }
  .content { position: relative; z-index: 1; }
  .synthetic-banner { border: 3px solid #b41e1e; background: repeating-linear-gradient(
          -45deg, #fff5f5, #fff5f5 14px, #ffe3e3 14px, #ffe3e3 28px);
          color: #7a1010; font: 700 11px/1.35 Arial, sans-serif; padding: 4px 12px;
          text-align: center; margin: 0 0 5px; letter-spacing: .02em; }
  p { margin: 1px 0 4px; }
  .l { color: #333; font-size: 10.5px; }
  .pair { white-space: nowrap; }
  .pair.pad { margin-left: 22px; }
  .pad { margin-left: 22px; }

  .acct { display: flex; border: 1.5px solid #000; padding: 6px 12px 3px; gap: 12px;
          margin-bottom: 7px; position: relative; }
  @font-face { font-family: "Handwriting"; src: url("__FONT__") format("truetype"); }
  .handnote { position: absolute; bottom: 3px; font-family: "Handwriting", cursive;
          font-size: 17px; white-space: nowrap; z-index: 1; }
  .redact { display: inline-block; background: #141414; height: 10px; border-radius: 1px;
          vertical-align: baseline; print-color-adjust: exact;
          -webkit-print-color-adjust: exact; }
  .acct-left { flex: 1.2; } .acct-left > div { margin-bottom: 4px; }
  .acct-mid { flex: 1; }
  .acct-right { flex: 1; text-align: right; } .acct-right > div { margin-bottom: 3px; }
  .refdoc { margin-top: 10px; font-size: 10.5px; }

  .hrow { display: flex; align-items: baseline; gap: 30px; margin: 5px 0 1px; }
  h2 { font: italic 700 14px/1.2 Verdana, Tahoma, sans-serif; color: #1c2f7c; margin: 0;
       letter-spacing: .01em; }
  .hnote { font-size: 10px; } .hnote b { font-size: 10px; }

  table { border-collapse: collapse; width: 100%; }
  td { padding: 1px 8px 1px 0; vertical-align: top; }
  tr.th td { font-weight: 700; }
  .hist td:nth-child(1) { width: 11%; } .hist td:nth-child(2) { width: 10%; }
  .hist td:nth-child(3) { width: 10%; } .hist td:nth-child(4) { width: 45%; }
  .hist td:nth-child(5) { width: 10%; }
  .medrow { display: flex; gap: 40px; margin: 1px 0 2px; }
  .medrow > div:first-child { min-width: 320px; }
  .bcva td:nth-child(1) { width: 22%; } .bcva td:nth-child(2), .bcva td:nth-child(3),
  .bcva td:nth-child(4) { width: 18%; }
  .va-block > div { margin: 1px 0; } .ind { margin-left: 76px; }
  .exam td.lbl { width: 20%; } .exam td { width: 40%; }
  .tmax { margin: 3px 0 6px; }
  .box { display: inline-block; min-width: 46px; border: 1.5px solid #000; text-align: center;
         font-weight: 700; padding: 1px 4px; margin: 0 10px 0 4px; }
  .box.wide { min-width: 90px; height: 20px; vertical-align: middle; }
  .pach { margin-left: 60px; }
  .iop td { padding-right: 10px; font-size: 10.5px; }
  .slit td.lbl { width: 20%; }
  .gonio { display: flex; gap: 110px; margin: 4px 0 0 60px; }
  .glabel { font: italic 700 15px Verdana, sans-serif; color: #555; margin-bottom: 8px; }
  .gonio-note { text-align: right; margin-right: 60px; font-size: 13px; }
  .cd td, .assess td { font-size: 10.5px; }
  .plan { display: flex; gap: 14px; }
  .plandate { min-width: 58px; }
  .plan .kv { margin: 8px 0 8px 24px; }
  .plan p { margin-bottom: 8px; }

  .pghead { display: flex; gap: 10px; font-size: 10px; margin-bottom: 10px;
          justify-content: space-between; flex-wrap: wrap; }
  .pghead b { font-size: 10.5px; }

  @media print { body { background: #fff; } .sheet { box-shadow: none; padding: 0;
          max-width: none; margin: 0; } }
  @page { size: letter; margin: 0.32in 0.5in 0.22in; }
""".replace("__WATERMARK__", WATERMARK_URI).replace("__FONT__", HANDWRITING_URI)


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
        help="directory to write the HTML documents into",
    )
    args = parser.parse_args()
    paths = sorted(args.bundles.glob("*.json")) if args.bundles.is_dir() else [args.bundles]
    args.output_dir.mkdir(parents=True, exist_ok=True)
    bundles: dict[int, Resource] = {}
    for index, occurrence, masked in emr_assignments(len(paths)):
        if index not in bundles:
            bundles[index] = json.loads(paths[index].read_text())
        number = participant_id(index)
        data = emr_data(bundles[index], occurrence=occurrence, participant_number=number)
        output = args.output_dir / document_file_name(number, occurrence, masked)
        output.write_text(render_emr(data, masked=masked))
        print(output)


if __name__ == "__main__":
    main()
