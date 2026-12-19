"""What the witness line says next. Code decides; the model only reads the replies.

Order of business after every reply:
  safety first (new emergency, wants to stop, driving) -> a follow-up on the answer just
  given -> the next question the card still needs -> close.
Each question is asked at most once, plus one follow-up of each kind.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .card import Card
from .checks import onset_witnessed
from .core import Fact, FieldDef, Protocol, ReplyFlags
from .textutil import contains, normalize

MAX_QUESTIONS = 14
_BEDTIME = ["bed", "asleep", "sleep", "went to bed", "acostó", "acosté", "dormir", "durmió"]
_NIGHT_WAKING = ["got up", "woke up in the night", "during the night", "levantó", "bathroom", "baño"]


@dataclass
class WitnessState:
    language: str = "en"
    asked: list[str] = field(default_factory=list)      # prompt keys, in order
    pending: str | None = None                          # the prompt we're waiting on
    ended: str | None = None
    callback: bool = False
    emergency: str | None = None                        # the family's words, if they report one
    deflected: bool = False
    interpreter_needed: bool = False
    reasked: set[str] = field(default_factory=set)
    blocked: list[dict] = field(default_factory=list)   # messages the guard stopped


@dataclass
class NextMessage:
    parts: list[str]            # message keys sent before the prompt ("ack_dont_know", ...)
    prompt: str | None          # "last_known_well", "last_dose.no_clock", "closing", ...
    end: str | None = None


# --------------------------------------------------------------- does the card need this?
def needs(fdef: FieldDef, card: Card) -> bool:
    key = fdef.key
    family = [f for f in card.for_field(key, "witness") if f.informative]
    if fdef.ask_when == "missing":
        return card.view(fdef).status == "missing"
    if fdef.ask_when == "missing_unless_witnessed":
        return card.view(fdef).status == "missing" and not _onset_seen(card)
    if fdef.ask_when == "not_from_family":
        return not card.for_field(key, "witness")
    if fdef.ask_when == "not_witnessed":
        return not family and not _onset_seen(card)
    if fdef.ask_when == "not_named":
        named = [d for d in card.named_drugs() if d.how in ("exact", "spelled")]
        return not named and not any(f.negated for f in family)
    if fdef.ask_when == "anticoagulant_or_unknown":
        thinner = card.for_field("blood_thinner")
        drugs = card.named_drugs()
        worth_asking = any(d.cls == "anticoagulant" for d in drugs) or (
            not drugs and any(not f.negated for f in thinner))
        return worth_asking and not card.for_field(key, "witness")
    raise ValueError(f"unknown ask_when rule: {fdef.ask_when}")


def _onset_seen(card: Card) -> bool:
    return any(onset_witnessed(f.quote) for f in card.for_field("last_known_well"))


def next_question(protocol: Protocol, card: Card, state: WitnessState) -> str | None:
    if len([k for k in state.asked if "." not in k]) >= MAX_QUESTIONS:
        return None
    for fdef in protocol.fields:
        if fdef.ask and fdef.key not in state.asked and needs(fdef, card):
            return fdef.key
    return None


# --------------------------------------------------------------- follow-ups
def follow_up(protocol: Protocol, card: Card, state: WitnessState, key: str,
              new: list[Fact]) -> str | None:
    """One more question about the answer just given, if it left a gap code can see."""
    ask = protocol[key].ask
    latest = new[-1]

    def ready(kind: str) -> bool:
        return kind in ask and f"{key}.{kind}" not in state.asked

    if not latest.informative:
        return None
    if protocol[key].type == "time" and not any(f.time for f in new) and ready("no_clock"):
        return f"{key}.no_clock"
    if key == "last_known_well" and ready("night"):
        woke = card.view(protocol["wake_up"])
        said = normalize(latest.quote)
        in_bed = any(w in said for w in _BEDTIME) and not any(w in said for w in _NIGHT_WAKING)
        if woke.status in ("reported", "confirmed") and not woke.facts[0].negated and in_bed:
            return f"{key}.night"
    if key == "blood_thinner" and not latest.negated:
        hows = {d.how for d in latest.drugs}
        if hows <= {"generic"} and ready("name"):
            return f"{key}.name"
        if hows & {"possible", "unrecognized"} and ready("spell"):
            return f"{key}.spell"
    return None


# --------------------------------------------------------------- the decision
def decide(protocol: Protocol, card: Card, state: WitnessState, flags: ReplyFlags,
           new_facts: list[Fact]) -> NextMessage:
    """Pick the next message after a family reply. Pure logic, so it is easy to test."""
    if flags.new_emergency:
        return NextMessage([], "new_emergency", end="new emergency")
    if flags.wants_to_stop:
        return NextMessage([], "stopped", end="family asked to stop")

    waiting_on_driver = state.pending in ("opener", "driving_pause")
    if flags.driving == "yes" or (waiting_on_driver and flags.driving != "no"):
        if state.pending == "driving_pause":
            return NextMessage([], "stopped", end="still driving")
        return NextMessage([], "driving_pause")

    parts = []
    if flags.wants_person and not state.callback:
        state.callback = True
        parts.append("person_requested")
    if flags.asks_about_condition:
        state.deflected = True
        parts.append("deflect_condition")
    if flags.upset and not parts:
        parts.append("ack_upset")

    if not waiting_on_driver and state.pending:
        key = state.pending.split(".")[0]
        answers = [f for f in new_facts if f.field == key]
        if not answers and state.pending not in state.reasked:
            state.reasked.add(state.pending)
            return NextMessage(parts or ["reask"], state.pending)
        if answers and not answers[-1].informative and not parts:
            parts.append("ack_dont_know")
        if answers:
            extra = follow_up(protocol, card, state, key, answers)
            if extra:
                return NextMessage(parts, extra)

    question = next_question(protocol, card, state)
    if question:
        return NextMessage(parts, question)
    return NextMessage(parts, "closing", end="complete")


# --------------------------------------------------------------- filling in the templates
def wording(card: Card, protocol: Protocol) -> dict[str, str]:
    """Values for the template placeholders, taken only from facts on the card."""
    name = card.view(protocol["patient_name"])
    sex = card.view(protocol["sex"])
    he, him, his = {"male": ("he", "him", "his"), "female": ("she", "her", "her")}.get(
        sex.facts[0].answer if sex.facts else "", ("they", "them", "their"))
    return {
        "first_name": (name.facts[0].answer or "").split()[0] if name.facts else
                      "your family member",
        "he": he, "him": him, "his": his, "He": he.capitalize(),
        "hospital": re.sub(r"\s*\(.*\)$", "", protocol.hospital),
        "drug_said": _drug_in_their_words(card) or f"{his} blood thinner",
    }


def _drug_in_their_words(card: Card) -> str | None:
    for fact in reversed(card.for_field("blood_thinner", "witness")):
        for d in fact.drugs:
            if d.how == "spelled":
                return d.brand or d.generic
            if d.how in ("exact", "possible"):
                return next((n for n in (d.brand, d.generic) if n and contains(d.said, n)),
                            d.said)
    return None


def template(protocol: Protocol, key: str) -> str:
    if key in protocol.messages:
        return protocol.messages[key]
    base, _, kind = key.partition(".")
    return protocol[base].ask[kind or "question"]
