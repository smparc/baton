"""Documents built by code from the card. The model never writes these.

Each line carries its source and how sure the speaker was. Neither document says what
treatment the patient should or shouldn't get; that's the physician's call.
"""

from __future__ import annotations

from datetime import datetime

from .card import SOURCE_NAME, Card, FieldView
from .core import Protocol

_CERTAINTY = {"certain": "", "approximate": ", approximate", "unsure": ", unsure",
              "does_not_know": ""}


def _line(view: FieldView, label: str | None = None) -> str:
    label = label or view.label
    if view.status in ("missing", "unknown"):
        return f"{label}: {'not known (family asked)' if view.status == 'unknown' else 'not reported'}"
    if view.status == "conflict":
        return f"{label}: CONFLICT: {view.display}. Not resolved."
    f = view.facts[0]
    source = f"confirmed by {f.confirmed_by}" if f.confirmed_by else (
        f"{SOURCE_NAME[f.source]}-reported{_CERTAINTY[f.certainty]}, unconfirmed")
    said = view.display
    if f.translation and view.type == "text":
        said = f"“{f.translation}” (machine translation of “{f.quote}”)"
    return f"{label}: {said} [{source}]"


def _since(view: FieldView, at: datetime | None) -> str | None:
    """Time from last known well to arrival, only when nothing about it is in dispute."""
    if view.status == "conflict":
        return "Time since last known well: not calculated (sources disagree)"
    if not view.facts or not view.facts[0].time or not at:
        return None
    minutes = int((at - view.facts[0].time).total_seconds() // 60)
    return f"Time since last known well at arrival (about {at:%H:%M}): {minutes // 60} h {minutes % 60:02d} min"


def ct_requisition(protocol: Protocol, card: Card, arrival: datetime | None) -> str:
    v = {view.key: view for view in card.views()}
    lines = ["CODE STROKE: reason for exam (drafted from the case card; check before sending)",
             _line(v["last_known_well"]), _since(v["last_known_well"], arrival),
             _line(v["symptom_discovery"]), _line(v["wake_up"]), _line(v["deficits"]),
             _line(v["lams"]), _line(v["allergies_kidneys"]), _line(v["iv_access"]),
             _line(v["blood_thinner"]), _line(v["last_dose"])]
    lines += _open_questions(v)
    return "\n".join(line for line in lines if line)


def telestroke_packet(protocol: Protocol, card: Card, arrival: datetime | None,
                      callback: bool) -> str:
    v = {view.key: view for view in card.views()}
    name = v["patient_name"].display if v["patient_name"].facts else "Name not reported"
    age = f", {v['age'].facts[0].number:g}-year-old" if v["age"].facts else ""
    sex = f" {v['sex'].facts[0].answer}" if v["sex"].facts else ""
    id_status = {"verified": "readback verified", "mismatch": "READBACK MISMATCH, not verified",
                 "none": "not read back"}.get(v["health_card"].readback or "", "not reported")
    lines = [f"STROKE CONSULT PACKET, {protocol.hospital}",
             f"Patient: {name}{age}{sex}. Health card: {id_status}.",
             *_open_questions(v), "",
             _line(v["last_known_well"]), _since(v["last_known_well"], arrival),
             _line(v["symptom_discovery"]), _line(v["wake_up"]), _line(v["deficits"]),
             _line(v["lams"]), _line(v["glucose"]), _line(v["blood_pressure"]),
             _line(v["heart_rhythm"]), _line(v["alertness"]),
             _line(v["blood_thinner"]), _line(v["last_dose"]),
             _line(v["recent_bleeding_surgery"]), _line(v["allergies_kidneys"]),
             _line(v["baseline_function"]),
             _line(v["weight"]), _line(v["decision_maker"]), _line(v["language"])]
    if callback:
        lines.append("Family has asked to speak with a person.")
    return "\n".join(line for line in lines if line is not None)


def _open_questions(v: dict[str, FieldView]) -> list[str]:
    items = []
    for view in v.values():
        if view.status == "conflict":
            items.append(f"OPEN: {view.label}: sources disagree ({view.display})")
        elif view.critical and view.status in ("missing", "unknown"):
            items.append(f"OPEN: {view.label}: not known")
        elif view.readback == "mismatch":
            items.append(f"OPEN: {view.label}: readback did not match")
    return items
