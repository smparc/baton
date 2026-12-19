"""The data that moves through Baton, and the protocol file that configures it."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel

DATA = Path(__file__).parent / "data"
CASES = DATA / "cases"

Certainty = Literal["certain", "approximate", "unsure", "does_not_know"]


# --------------------------------------------------------------- what the model returns
class ProposedFact(BaseModel):
    """One fact the model claims to have heard. Nothing here is trusted until checks pass."""

    field: str
    turn: int
    quote: str
    answer: str | None
    time_phrase: str | None
    number: float | None
    unit: str | None
    drug_names: list[str]
    negated: bool
    certainty: Certainty
    translation: str | None


class ReplyFlags(BaseModel):
    """What else the latest reply tells us. Only used on the witness line."""

    language: str
    driving: Literal["yes", "no", "unclear", "not_mentioned"]
    asks_about_condition: bool
    new_emergency: bool
    wants_person: bool
    wants_to_stop: bool
    upset: bool
    message_translation: str | None


class Extraction(BaseModel):
    facts: list[ProposedFact]
    flags: ReplyFlags


class Translation(BaseModel):
    text: str


class TeamLayout(BaseModel):
    """How the model would arrange one team's view. Keys only, so it can't write anything."""

    team: str
    first: list[str]
    then: list[str]
    steps: list[str]


class Layout(BaseModel):
    teams: list[TeamLayout]


# --------------------------------------------------------------- what the app keeps
@dataclass
class Turn:
    source: str                 # "ems" or "witness"
    index: int
    speaker: str                # "paramedic", "clerk", "agent" or "family"
    text: str
    at: datetime
    english: str | None = None  # agent: the template; family: machine translation


@dataclass
class DrugMatch:
    said: str
    generic: str | None
    brand: str | None
    cls: str                    # "anticoagulant", "antiplatelet" or "unknown"
    how: str                    # "exact", "spelled", "possible", "unrecognized" or "generic"


@dataclass(eq=False)
class Fact:
    """A claim that passed the checks: someone said it, and we know who, when and how."""

    id: str
    field: str
    source: str
    turn: int
    speaker: str
    quote: str
    at: datetime
    certainty: str
    negated: bool
    translation: str | None = None
    answer: str | None = None
    time_phrase: str | None = None
    time: datetime | None = None
    number: float | None = None
    unit: str | None = None
    drugs: list[DrugMatch] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)     # how code read the words
    flags: list[str] = field(default_factory=list)     # warning codes
    confirmed_by: str | None = None

    @property
    def informative(self) -> bool:
        return self.certainty != "does_not_know"

    @property
    def said_text(self) -> str:
        return self.translation or self.quote


# --------------------------------------------------------------- protocol
@dataclass
class FieldDef:
    key: str
    label: str
    type: str
    group: str
    roles: list[str]
    hint: str
    critical: bool = False
    critical_if: str | None = None
    private: bool = False           # only the teams in `roles` may ever see it
    unit: str | None = None
    min: float | None = None
    max: float | None = None
    ask_when: str | None = None
    ask: dict[str, str] = field(default_factory=dict)


@dataclass
class Team:
    job: str                        # told to the model, and shown on the team's screen
    must_show: list[str]            # always on this team's view, whatever the model says


@dataclass
class Step:
    """An approved next step. The model may pick it; code decides whether it is true."""

    text: str
    teams: list[str]
    when: list[str]
    always: bool = False            # shown whenever it is true, picked or not


@dataclass
class Protocol:
    hospital: str
    roles: dict[str, str]
    teams: dict[str, Team]
    steps: dict[str, Step]
    fields: list[FieldDef]
    messages: dict[str, str]

    def __getitem__(self, key: str) -> FieldDef:
        return self._by_key[key]

    def __post_init__(self):
        self._by_key = {f.key: f for f in self.fields}

    def get(self, key: str) -> FieldDef | None:
        return self._by_key.get(key)


def load_protocol(path: Path = DATA / "protocol.yaml") -> Protocol:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return Protocol(hospital=raw["hospital"], roles=raw["roles"],
                    teams={k: Team(**t) for k, t in raw["teams"].items()},
                    steps={k: Step(**s) for k, s in raw["steps"].items()},
                    fields=[FieldDef(**f) for f in raw["fields"]], messages=raw["messages"])


def load_cases() -> dict[str, dict]:
    cases = [yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted(CASES.glob("*.yaml"))]
    return {c["id"]: c for c in cases}
