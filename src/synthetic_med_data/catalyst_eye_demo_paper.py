"""Render a filled-in clinical-trial case report form (CRF) as an HTML page.

Form crf_type_01: the "Catalyst Eye Demo" intraocular-pressure visit form
(study CTL-EYE-DM-001), recreated from a scanned exemplar. The printed form
text is fixed; everything a site coordinator writes by hand — participant
number, medication list, IOP readings, collector initials, collection date —
and the marked radio options (visit, study eye, tonometry method, the Not
Done flags) vary per document. The CLI assigns participant numbers by batch
position (groups of four: 001-001 .. 004-004) and names each document
ctl-eye-dm-ppr-<visit>-<eye>-<participant>.html so the scan stages carry the name through.
Handwritten entries use an embedded handwriting font (see assets/README.md);
the variable values derive deterministically from
the patient bundle, hash-based like the scan artifacts. Dates follow a
per-participant study timeline anchored to the generation day (the
preoperative visit lies ~25 months back), so collection dates respect the
visit order and the print date precedes each collection date; re-running on
a different day shifts the timeline (pass `today` to form_data to pin it).
"""

import argparse
import hashlib
import json
import statistics
from base64 import b64encode
from dataclasses import dataclass, field
from datetime import date, timedelta
from html import escape
from pathlib import Path

from synthetic_med_data.report_common import (
    MONTHS,
    WATERMARK_HTML,
    WATERMARK_URI,
    Resource,
    banner_html,
    by_type,
)

FORM_SUFFIX = "crf_type_01"

STUDY_NAME = "Catalyst Eye Demo"
STUDY_ID = "CTL-EYE-DM-001"
FILE_PREFIX = "ctl-eye-dm-ppr"
GROUP_SIZE = 4  # participants per site group in the participant number
PARTICIPANT_COUNT = 3  # patients used per batch (001-001 .. 001-003)
UNSCHEDULED_FORMS = 3  # unscheduled-visit documents per participant

# Nominal day offsets of the scheduled visits from the preoperative visit.
VISIT_OFFSET_DAYS = {
    "Preoperative": 0,
    "1 Day": 1,
    "1 Month": 30,
    "3 Months": 91,
    "6 Months": 182,
    "12 Months": 365,
    "18 Months": 548,
    "24 Months": 730,
}
DERIVED_PLACEHOLDER = "{Derived by Catalyst AI or entered manually}"

VISITS = (
    "Preoperative",
    "1 Day",
    "1 Month",
    "3 Months",
    "6 Months",
    "12 Months",
    "18 Months",
    "24 Months",
    "Unscheduled",
)

# (key, printed label) for the tonometry method rows, in form order.
IOP_METHODS = (
    ("goldmann", "Goldmann (Preferred), IOP (mmHg):"),
    ("tonopen", "Tono-Pen, IOP (mmHg):"),
    ("icare", "iCare, IOP (mmHg):"),
    ("noncontact", "Non-Contact, IOP (mmHg):"),
)


def load_medication_pool() -> tuple[str, ...]:
    """Read assets/iop-medications.txt: a plain list of medication names a
    coordinator might write on the form, one per line."""
    text = (Path(__file__).parent / "assets" / "iop-medications.txt").read_text()
    return tuple(dict.fromkeys(line.strip() for line in text.splitlines() if line.strip()))


# Real IOP-lowering medications (standard and brand names) a coordinator
# might list, from the reference table shipped in assets/.
MEDICATION_POOL = load_medication_pool()

# How many medications sites typically list (index by hash byte % 10).
MEDICATION_COUNTS = (0, 1, 1, 1, 2, 2, 2, 3, 3, 4)

# Goldmann dominates; the alternatives appear when Goldmann was not usable.
METHOD_WEIGHTS = ("goldmann",) * 8 + ("tonopen",) * 2 + ("icare", "noncontact")

INITIAL_LETTERS = "ABCDEFGHJKLMNPRSTVW"

HANDWRITING_URI = (
    "data:font/ttf;base64,"
    + b64encode((Path(__file__).parent / "assets" / "handwriting.ttf").read_bytes()).decode()
)


@dataclass
class FormData:
    """Everything on the form that is written by hand or marked per visit."""

    participant_number: str
    visit: str
    study_eye: str  # "OD" | "OS"
    medications: list[str] = field(default_factory=list)
    medication_assessment_not_done: bool = False
    iop_method: str = ""  # key from IOP_METHODS, or "" when not done
    iop_readings: list[float] = field(default_factory=list)  # integers except iCare
    iop_not_done: bool = False
    collected_by: str = ""
    date_collected: str = ""
    form_print_date: str = ""
    total_medications: str = ""  # handwritten total, "" = left to Catalyst
    final_iop: str = ""  # handwritten final IOP, "" = left to Catalyst


def participant_id(index: int) -> str:
    """Participant number from batch position: groups of GROUP_SIZE patients,
    001-001 .. 001-004, then 002-001, and so on."""
    return f"{index // GROUP_SIZE + 1:03d}-{index % GROUP_SIZE + 1:03d}"


def document_file_name(
    participant_number: str, visit: str, study_eye: str, occurrence: int = 1
) -> str:
    slug = visit.lower().replace(" ", "-")
    if visit == "Unscheduled":
        slug = f"{slug}-{occurrence}"
    return f"{FILE_PREFIX}-{slug}-{study_eye.lower()}-{participant_number}.html"


def visit_assignments(bundle_count: int) -> list[tuple[str, int, int]]:
    """(visit, bundle index, occurrence) for every document in a batch: the
    first PARTICIPANT_COUNT patients each get every scheduled visit once and
    UNSCHEDULED_FORMS unscheduled visits."""
    if bundle_count < PARTICIPANT_COUNT:
        msg = f"need at least {PARTICIPANT_COUNT} bundles, got {bundle_count}"
        raise SystemExit(msg)
    jobs: list[tuple[str, int, int]] = []
    for index in range(PARTICIPANT_COUNT):
        jobs.extend((visit, index, 1) for visit in VISITS if visit != "Unscheduled")
        jobs.extend(("Unscheduled", index, k) for k in range(1, UNSCHEDULED_FORMS + 1))
    return jobs


def form_date(value: str) -> str:
    """Format an ISO date the way dates are written on the form: 12-May-2026."""
    if not value or len(value) < 10:
        return ""
    return f"{int(value[8:10]):02d}-{MONTHS[int(value[5:7]) - 1][:3]}-{value[:4]}"


def collected_date_text(collected: date, style_byte: int) -> str:
    """Write the collection date the way different coordinators would:
    dd-Mon-yyyy, US m/d/yyyy (padded or not), or ISO."""
    style = style_byte % 4
    if style == 0:
        return form_date(collected.isoformat())
    if style == 1:
        return f"{collected.month}/{collected.day}/{collected.year}"
    if style == 2:
        return collected.isoformat()
    return f"{collected.month:02d}/{collected.day:02d}/{collected.year}"


def final_iop(readings: list[float]) -> float:
    """Apply the form's printed Final IOP derivation rules
    (exemplars/final-iop-rules.txt) to one method's readings: two IOPs take
    the mean; more take the median, discard readings >2 mmHg from it, and
    average the rest."""
    if len(readings) == 1:
        return readings[0]
    if len(readings) == 2:
        return sum(readings) / 2
    median = statistics.median(readings)
    kept = [r for r in readings if abs(r - median) <= 2]
    return sum(kept) / len(kept)


def visit_offset_days(visit: str, digest: bytes) -> int:
    """Days between the preoperative visit and this one. Scheduled visits get
    a few days of jitter around their nominal offset; an unscheduled visit can
    fall anywhere within the two-year study window."""
    if visit == "Unscheduled":
        return 14 + (digest[23] * 256 + digest[24]) % 700
    base = VISIT_OFFSET_DAYS[visit]
    return base if base <= 1 else base + digest[23] % 7 - 3


def visit_timeline(
    patient_id: str, today: date, visit: str, occurrence: int = 1
) -> tuple[date, date]:
    """(printed, collected) dates for one visit on the participant's study
    timeline, anchored to the generation day: the preoperative visit lies
    ~25 months back so every scheduled visit up to 24 months has already
    happened; collection dates follow visit order and each form is printed
    shortly before its visit."""
    pdigest = hashlib.sha256(f"crf-iop:{patient_id}".encode()).digest()
    digest = hashlib.sha256(f"crf-iop:{patient_id}:{visit}:{occurrence}".encode()).digest()
    study_start = today - timedelta(days=740 + pdigest[21] % 30)
    collected = study_start + timedelta(days=visit_offset_days(visit, digest))
    return collected - timedelta(days=1 + digest[22] % 14), collected


def form_data(
    bundle: Resource,
    today: date | None = None,
    participant_number: str | None = None,
    visit: str | None = None,
    occurrence: int = 1,
) -> FormData:
    today = today or date.today()
    resources = by_type(bundle)
    patient = resources["Patient"][0]
    # Patient-level digest: drives what stays constant across a participant's
    # visits (study eye, fallback participant number, study start date).
    pdigest = hashlib.sha256(f"crf-iop:{patient['id']}".encode()).digest()
    visit = visit or VISITS[pdigest[2] % len(VISITS)]
    # Visit-salted digest: the same patient's forms for different visits (and
    # different unscheduled occurrences) get different readings, dates,
    # medications, and coordinator initials.
    digest = hashlib.sha256(f"crf-iop:{patient['id']}:{visit}:{occurrence}".encode()).digest()

    printed, collected = visit_timeline(patient["id"], today, visit, occurrence)

    assessment_not_done = digest[4] % 13 == 0
    medications: list[str] = []
    if not assessment_not_done:
        remaining = list(MEDICATION_POOL)
        for i in range(MEDICATION_COUNTS[digest[5] % 10]):
            medications.append(remaining.pop(digest[6 + i] % len(remaining)))
    fills_total = not assessment_not_done and digest[25] % 3 == 0

    iop_not_done = digest[10] % 17 == 0
    method, readings = "", []
    if not iop_not_done:
        method = METHOD_WEIGHTS[digest[11] % len(METHOD_WEIGHTS)]
        # Realistic treated-glaucoma values (see exemplars/iop-readings.txt):
        # typically 12-24 mmHg, with occasional 25-35 outlier visits. Readings
        # are integers on all devices except iCare, which may show one decimal.
        outlier_visit = digest[26] % 10 == 0
        base = 25 + digest[13] % 11 if outlier_visit else 12 + digest[13] % 13
        readings = [
            float(min(35, max(10, base + digest[14 + i] % 5 - 2)))
            for i in range(3 if digest[12] % 4 else 2)
        ]
        if method == "icare":
            readings = [min(35.0, r + digest[27 + i] % 10 / 10) for i, r in enumerate(readings)]

    initials = "".join(
        INITIAL_LETTERS[digest[19 + i] % len(INITIAL_LETTERS)]
        for i in range(3 if digest[18] % 4 else 2)
    )

    return FormData(
        participant_number=participant_number
        or f"{pdigest[0] % 4 + 1:02d}-{pdigest[1] % 25 + 1:03d}",
        visit=visit,
        study_eye="OD" if pdigest[3] % 2 else "OS",
        medications=medications,
        medication_assessment_not_done=assessment_not_done,
        iop_method=method,
        iop_readings=readings,
        iop_not_done=iop_not_done,
        collected_by=initials,
        date_collected=collected_date_text(collected, digest[28]),
        form_print_date=form_date(printed.isoformat()),
        total_medications=str(len(medications)) if fills_total else "",
        final_iop=f"{round(final_iop(readings), 1):g}" if readings and digest[30] % 3 == 0 else "",
    )


# --- HTML building blocks ---------------------------------------------------


def radio(selected: bool, seed: str) -> str:
    """A radio circle; a checked one gets a hash-seeded, slightly imperfect
    pen mark (offset, rotation, blobby outline) so no two dots look alike."""
    if not selected:
        return '<span class="radio"></span>'
    h = hashlib.sha256(f"dot:{seed}".encode()).digest()
    dx, dy = (h[0] % 15 - 7) / 10, (h[1] % 15 - 7) / 10
    rot = h[2] % 31 - 15
    r = [42 + h[3 + i] % 17 for i in range(4)]
    radius = (
        f"{r[0]}% {100 - r[0]}% {r[2]}% {100 - r[2]}% / {r[1]}% {r[3]}% {100 - r[3]}% {100 - r[1]}%"
    )
    return (
        f'<span style="--dx:{dx}px;--dy:{dy}px;--rot:{rot}deg;--dr:{radius}" '
        'class="radio checked"></span>'
    )


def opt(label: str, selected: bool) -> str:
    return f'<span class="opt">{radio(selected, label)}{label}</span>'


def hand(text: str) -> str:
    return f'<span class="hand">{escape(text)}</span>' if text else "&nbsp;"


def reading_blank(value: str, number: int) -> str:
    return (
        f'<span class="reading"><span class="blank">{hand(value)}</span>'
        f'<span class="cap">Reading {number}</span></span>'
    )


def method_row(key: str, label: str, data: FormData) -> str:
    selected = data.iop_method == key
    values = [f"{r:g}" for r in data.iop_readings] if selected else []
    values += [""] * (3 - len(values))
    blanks = '<span class="rsep">,</span>'.join(
        reading_blank(v, i + 1) for i, v in enumerate(values)
    )
    return (
        f'<div class="method">{opt(f"<b>{label}</b>", selected)}'
        f'<span class="readings">{blanks}</span></div>'
    )


def medication_rows(data: FormData) -> str:
    entries = [escape(m) for m in data.medications]
    entries += [""] * (4 - len(entries))
    return "".join(
        f'<div class="meds-row"><div class="meds-left">{hand(m)}</div>'
        '<div class="meds-right"></div></div>'
        for m in entries
    )


STYLE = """
  :root { color-scheme: light; }
  * { box-sizing: border-box; }
  @font-face { font-family: "Handwriting"; src: url("__FONT__") format("truetype"); }
  body { font: 13px/1.35 Arial, Helvetica, sans-serif; color: #000; margin: 0;
         background: #f2f2f2; }
  .page { max-width: 8.5in; margin: 0 auto; background: #fff; padding: 0.42in 0.57in 0.3in;
          box-shadow: 0 0 6px rgba(0,0,0,.25); position: relative; overflow: hidden; }
  .watermark { position: absolute; inset: 0; pointer-events: none; z-index: 2;
          background: url("__WATERMARK__") repeat;
          print-color-adjust: exact; -webkit-print-color-adjust: exact; }
  .content { position: relative; z-index: 1; }
  .synthetic-banner { border: 3px solid #b41e1e; background: repeating-linear-gradient(
          -45deg, #fff5f5, #fff5f5 14px, #ffe3e3 14px, #ffe3e3 28px);
          color: #7a1010; font: 700 12px/1.4 Arial, sans-serif; padding: 6px 12px;
          text-align: center; margin: 0 0 8px; letter-spacing: .02em; }
  .hand { font-family: "Handwriting", cursive; font-size: 18px; line-height: 1;
          white-space: nowrap; }
  .radio { display: inline-block; width: 11px; height: 11px; border: 1px solid #000;
          border-radius: 50%; margin-right: 5px; vertical-align: -1.5px; position: relative; }
  .radio.checked::after { content: ""; position: absolute; width: 6.4px; height: 6px;
          left: 1.6px; top: 1.7px; background: #000; border-radius: var(--dr, 50%);
          transform: translate(var(--dx, 0), var(--dy, 0)) rotate(var(--rot, 0deg)); }
  .opt { margin-right: 16px; white-space: nowrap; }
  .opt:last-child { margin-right: 0; }

  /* Scan these documents at a DPI that is a whole multiple of CSS's
     96 dpi (the batch uses 192). Chrome's print pipeline snaps border widths
     to whole CSS pixels, and at non-multiple DPIs (e.g. 150) those snap
     again to 1-or-2 device pixels per line depending on grid phase, so
     identical borders render with visibly different thicknesses. At 192 DPI
     every 1px border is exactly 2 device pixels, every 2px border 4. */
  .hdr { border: 2px solid #000; }
  .hdr-row1 { display: flex; align-items: stretch; }
  .visit-label { width: 72px; display: flex; align-items: center; padding-left: 13px;
          font-weight: 700; font-size: 15px; letter-spacing: .02em; }
  .visit-opts { flex: 1; border-left: 1px solid #000; border-right: 1px solid #000;
          padding: 7px 10px; font-weight: 700; font-size: 13px; }
  .visit-opts > div { padding: 3px 0; }
  .sponsor { width: 150px; display: flex; flex-direction: column; justify-content: center;
          text-align: center; font-weight: 700; font-size: 13px; line-height: 1.5; }
  .hdr-row2 { display: flex; border-top: 2px solid #000; }
  .participant { width: 56%; padding: 6px 10px 5px 13px; font-size: 14px; }
  .participant .hand { margin-left: 34px; }
  .studyeye { flex: 1; border-left: 1px solid #000; padding: 6px 10px 5px 13px;
          font-size: 14px; }
  .studyeye .opt { margin-right: 12px; }

  .upload { text-align: center; font-weight: 700; font-size: 12.5px; margin: 8px 0 8px; }

  .sec-head { display: flex; justify-content: space-between; align-items: baseline;
          margin: 8px 0 5px; }
  .sec-head h2 { font-size: 15px; margin: 0; letter-spacing: .01em; }
  .instructions { margin: 0 0 6px; font-size: 12px; line-height: 1.4; }
  .warn { font-weight: 700; font-style: italic; font-size: 13px; margin: 6px 0 6px; }

  .meds { border: 2px solid #000; margin-bottom: 12px; }
  .meds-head { text-align: center; font-weight: 700; font-size: 13px; padding: 4px 0;
          border-bottom: 1px solid #000; }
  .meds-row { display: flex; border-bottom: 1px solid #000; height: 22px; }
  .meds-row:last-child { border-bottom: none; }
  .meds-left { width: 58%; border-right: 1px solid #000; padding: 2px 0 0 14px; }
  .meds-right { flex: 1; }

  .totalbox { display: flex; border: 2px solid #000; width: 490px; margin: 0 0 10px 128px;
          min-height: 32px; }
  .totalbox .label { width: 268px; padding: 8px 4px 5px 12px; font-size: 12.5px;
          white-space: nowrap; }
  .derived { display: flex; align-items: center; font-size: 11px; line-height: 1.35; }
  .totalbox .derived { position: relative; flex: 1; border-left: 1px solid #000;
          padding: 4px 10px 4px 8px; }
  .total-entry { position: absolute; right: 55px; bottom: 2px; font-size: 22px;
          transform: rotate(-4deg); }

  .method { margin: 6px 0; font-size: 14px; white-space: nowrap; }
  .method .opt { margin-right: 8px; }
  .readings { display: inline-block; }
  .reading { display: inline-flex; flex-direction: column; text-align: center;
          vertical-align: bottom; }
  .blank { display: inline-block; width: 56px; border-bottom: 1px solid #000;
          height: 20px; line-height: 24px; text-align: center; }
  .cap { font-size: 9px; padding-top: 2px; }
  .rsep { display: inline-block; vertical-align: bottom; padding: 0 6px 14px; }
  .or { font-weight: 700; font-size: 14px; margin: 0 0 10px 22px; }

  .finalbox { display: flex; border: 2px solid #000; margin: 10px 0 4px; }
  .finalbox .label { width: 245px; padding: 8px 6px 7px 12px; font-weight: 700;
          font-size: 14px; }
  .finalbox .derived { position: relative; flex: 1; border-left: 1px solid #000;
          padding: 6px 10px; }
  .final-entry { position: absolute; left: 62%; bottom: 2px; font-size: 22px;
          transform: rotate(-3deg); }

  .rules { font-style: italic; font-size: 11px; line-height: 1.3; }
  .rules .head { font-weight: 700; font-size: 11.5px; }
  .rules ol { margin: 0 0 0 14px; padding-left: 14px; }
  .rules p { margin: 0; }

  .footerbox { display: flex; border: 2px solid #000; margin-top: 12px; min-height: 30px;
          align-items: stretch; }
  .footerbox > div { padding: 8px 10px 6px 12px; font-size: 13px; }
  .footerbox .fb-label { width: 43%; }
  .footerbox .fb-hand { width: 17%; border-left: 1px solid #000; text-align: center; }
  .footerbox .fb-date-label { width: 24%; border-left: 1px solid #000; }
  .footerbox .fb-date { flex: 1; border-left: 1px solid #000; text-align: center; }

  .pageinfo { font-size: 12px; margin-top: 6px; line-height: 1.4; }

  @media print { body { background: #fff; } .page { box-shadow: none; padding: 0;
          max-width: none; } }
  @page { size: letter; margin: 0.4in 0.57in 0.22in; }
""".replace("__WATERMARK__", WATERMARK_URI).replace("__FONT__", HANDWRITING_URI)


def render_form(data: FormData) -> str:
    visit_opts_1 = "".join(opt(escape(v), v == data.visit) for v in VISITS[:5])
    visit_opts_2 = "".join(opt(escape(v), v == data.visit) for v in VISITS[5:])
    eye_opts = "".join(opt(eye, eye == data.study_eye) for eye in ("OD", "OS"))

    no_meds_selected = not data.medications and not data.medication_assessment_not_done
    no_meds_radio = radio(no_meds_selected, "No IOP-Lowering Medications")
    total_entry = (
        f'<span class="hand total-entry">{escape(data.total_medications)}</span>'
        if data.total_medications
        else ""
    )
    final_entry = (
        f'<span class="hand final-entry">{escape(data.final_iop)}</span>' if data.final_iop else ""
    )
    rows = [method_row(key, label, data) for key, label in IOP_METHODS]
    methods = rows[0] + '<div class="or">OR</div>' + "".join(rows[1:])
    stars = "*" * 15

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>IOP Visit Form &mdash; {escape(data.participant_number)} (SYNTHETIC)</title>
<style>{STYLE}</style>
</head>
<body>
<div class="page">
{WATERMARK_HTML}
<div class="content">
{banner_html()}
<div class="hdr">
<div class="hdr-row1">
<div class="visit-label">VISIT</div>
<div class="visit-opts"><div>{visit_opts_1}</div><div>{visit_opts_2}</div></div>
<div class="sponsor">{STUDY_NAME}<br>{STUDY_ID}</div>
</div>
<div class="hdr-row2">
<div class="participant"><b>Participant Number:</b>{hand(data.participant_number)}</div>
<div class="studyeye"><b>Study Eye:</b>&nbsp; {eye_opts}</div>
</div>
</div>
<div class="upload">{stars}&nbsp; UPLOAD THIS COMPLETED FORM TO CASTOR CATALYST &nbsp;{stars}</div>

<div class="sec-head"><h2>IOP-LOWERING MEDICATIONS: STUDY EYE</h2>
{opt("Medication Assessment Not Done", data.medication_assessment_not_done)}</div>
<p class="instructions">List all IOP-Lowering Medications (including Diamox [acetazolamide]
and Neptazane [methazolamide])<br>
used for the study eye <i>at the start of this visit</i>.</p>
<p class="warn">Please DO NOT list new medications started at this visit.</p>
<div class="meds">
<div class="meds-head">{no_meds_radio}&nbsp;No IOP-Lowering Medications</div>
{medication_rows(data)}
</div>
<div class="totalbox"><div class="label">Total Number of IOP-Lowering Medications:</div>
<div class="derived">{DERIVED_PLACEHOLDER}{total_entry}</div></div>

<div class="sec-head"><h2>INTRAOCULAR PRESSURE: STUDY EYE</h2>
{opt("Not Done", data.iop_not_done)}</div>
<p class="instructions">Goldmann tonometry is preferred for this study. If Goldmann tonometry
was performed, record only those results.<br>
If Goldmann tonometry was not performed, record the measurement(s) next to the appropriate
measurement instrument.<br>
Record only readings completed; leave all other fields blank.</p>
{methods}
<div class="finalbox"><div class="label">Final IOP for Visit (mmHg):</div>
<div class="derived">{DERIVED_PLACEHOLDER}{final_entry}</div></div>
<div class="rules">
<p class="head">Final IOP Derivation Rules &ndash; Performed by Castor Catalyst or entered
manually if this form is not submitted to Catalyst.</p>
<ol>
<li>Use only Goldmann IOP(s) if available at that visit.</li>
<li>If not, use Tono-Pen IOPs only. If Tono-Pen not available, use iCare only.
If iCare not available, use Non-Contact.</li>
</ol>
<p>Then,</p>
<p>If there are 2 IOPs, take the mean.</p>
<p>If there are &gt;2 IOPs,</p>
<ol>
<li>Calculate the median</li>
<li>Discard any reading &gt;2mmHg away from the median in either direction</li>
<li>Average the remaining values</li>
</ol>
</div>

<div class="footerbox">
<div class="fb-label">Data on this page collected by (initials)</div>
<div class="fb-hand">{hand(data.collected_by)}</div>
<div class="fb-date-label">Date collected:</div>
<div class="fb-date">{hand(data.date_collected)}</div>
</div>
<div class="pageinfo">{escape(data.form_print_date)}<br>Page 1 of 1</div>
</div>
</div>
</body>
</html>
"""


def render_report(bundle: Resource) -> str:
    return render_form(form_data(bundle))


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
    for visit, index, occurrence in visit_assignments(len(paths)):
        if index not in bundles:
            bundles[index] = json.loads(paths[index].read_text())
        number = participant_id(index)
        data = form_data(
            bundles[index], participant_number=number, visit=visit, occurrence=occurrence
        )
        output = args.output_dir / document_file_name(number, visit, data.study_eye, occurrence)
        output.write_text(render_form(data))
        print(output)


if __name__ == "__main__":
    main()
