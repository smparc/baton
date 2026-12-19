"""The case card: every accepted fact, plus what code concludes from them.

Within one source, the newest statement wins (people correct themselves). Across
sources, a disagreement is shown as a conflict until a clinician confirms one side.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .checks import (FLAG_TEXT, describe_drug, onset_witnessed, readback, says_well)
from .core import DrugMatch, Fact, FieldDef, Protocol, Turn

SOURCE_NAME = {"ems": "EMS", "witness": "family"}
TIME_CONFLICT = timedelta(minutes=15)
FOUND_WINDOW = timedelta(minutes=5)


@dataclass
class FieldView:
    """What the card shows for one field."""

    key: str
    label: str
    type: str
    group: str
    roles: list[str]
    critical: bool
    status: str                     # missing | unknown | reported | conflict | confirmed
    display: str
    facts: list[Fact] = field(default_factory=list)      # shown as the answer
    earlier: list[Fact] = field(default_factory=list)    # superseded statements
    warnings: list[str] = field(default_factory=list)
    known_at: datetime | None = None
    readback: str | None = None     # id fields: verified | mismatch | none

    @property
    def needs_attention(self) -> bool:
        return self.status == "conflict" or bool(self.warnings) or (
            self.critical and self.status in ("missing", "unknown"))


class Card:
    def __init__(self, protocol: Protocol):
        self.protocol = protocol
        self.facts: list[Fact] = []
        self.ems_turns: list[Turn] = []
        self.call_over = False          # once true, an ID never read back is a warning

    def add(self, fact: Fact) -> bool:
        """Add a checked fact; ignore exact repeats. Returns True if it is new."""
        for f in self.facts:
            if (f.field, f.source, f.turn, f.quote) == (fact.field, fact.source, fact.turn,
                                                        fact.quote):
                return False
        self.facts.append(fact)
        return True

    def for_field(self, key: str, source: str | None = None) -> list[Fact]:
        return [f for f in self.facts
                if f.field == key and (source is None or f.source == source)]

    # ------------------------------------------------------------ views
    def views(self) -> list[FieldView]:
        return [self.view(f) for f in self.protocol.fields]

    def view(self, fdef: FieldDef) -> FieldView:
        facts = sorted(self.for_field(fdef.key), key=lambda f: (f.at, f.turn))
        view = FieldView(fdef.key, fdef.label, fdef.type, fdef.group, fdef.roles,
                         critical=self._critical(fdef), status="missing",
                         display="Not reported yet")
        told = [f for f in facts if f.informative]
        if told:
            view.known_at = min(f.at for f in told)
        confirmed = next((f for f in facts if f.confirmed_by), None)
        if confirmed:
            view.status, view.facts = "confirmed", [confirmed]
            view.earlier = [f for f in facts if f is not confirmed]
        elif not told:
            if facts:
                view.status, view.display = "unknown", "Family doesn’t know"
                view.facts = facts
            return view
        else:
            view.status = "reported"
            view.facts, conflict = self._combine(fdef, told)
            if conflict:
                view.status = "conflict"
            view.earlier = [f for f in facts if f not in view.facts]
        view.display = self._display(fdef, view)
        view.warnings = self._warnings(fdef, view)
        return view

    def _critical(self, fdef: FieldDef) -> bool:
        if fdef.critical_if == "anticoagulant":
            return any(d.cls == "anticoagulant" for d in self.named_drugs())
        return fdef.critical

    def named_drugs(self) -> list[DrugMatch]:
        """Every named blood thinner on the card; exact names replace near-matches."""
        drugs = [d for f in self.for_field("blood_thinner") for d in f.drugs if d.generic]
        sure = {d.generic for d in drugs if d.how in ("exact", "spelled")}
        best: dict[str, DrugMatch] = {}
        for d in drugs:
            if d.how == "possible" and d.generic in sure:
                continue
            if d.generic not in best or best[d.generic].how == "possible":
                best[d.generic] = d
        return list(best.values())

    def _combine(self, fdef: FieldDef, told: list[Fact]) -> tuple[list[Fact], bool]:
        """Pick the facts to show: the newest per source, and whether the sources conflict."""
        if fdef.type == "drugs":
            named = [f for f in told if any(d.generic for d in f.drugs)]
            denied = [f for f in told if f.negated]
            if named:
                keep = []
                for d in self.named_drugs():
                    keep.append(next(f for f in reversed(named) if d in f.drugs))
                keep = list(dict.fromkeys(keep))
                return keep + denied, bool(denied)
            return (denied or told[-1:]), False

        heads: list[Fact] = []
        for source in ("ems", "witness"):
            mine = [f for f in told if f.source == source]
            if fdef.type == "time":         # a clock time beats a later vague phrase
                mine = [f for f in mine if f.time] or mine
            if mine:
                heads.append(mine[-1])
        if len(heads) < 2:
            return heads, False
        a, b = heads
        if fdef.type == "time":
            if a.time and b.time:
                conflict = abs(a.time - b.time) > TIME_CONFLICT
                return (heads if conflict else [b if b.time_phrase else a]), conflict
            return [a if a.time else b], False
        if fdef.type in ("number", "duration") and a.number and b.number:
            conflict = abs(a.number - b.number) > 0.15 * max(a.number, b.number)
            return (heads if conflict else [b]), conflict
        if fdef.type == "yesno":
            conflict = a.negated != b.negated
            return (heads if conflict else [b]), conflict
        return heads, False

    # ------------------------------------------------------------ text for people
    def _display(self, fdef: FieldDef, view: FieldView) -> str:
        if fdef.type == "drugs":
            drugs = self.named_drugs()
            if view.status == "confirmed":
                drugs = [d for d in view.facts[0].drugs]
            parts = [f"{describe_drug(d)}: {d.cls}" if d.generic else describe_drug(d)
                     for d in drugs]
            if any(f.negated for f in view.facts):
                parts.append("None")
            if parts:
                return "; ".join(parts)
            return "; ".join(describe_drug(d) for f in view.facts for d in f.drugs)
        parts = [self.value(fdef, f) for f in view.facts]
        if view.status == "conflict":
            return " vs ".join(f"{p} ({SOURCE_NAME[f.source]})"
                               for p, f in zip(parts, view.facts))
        return "; ".join(dict.fromkeys(parts))

    def value(self, fdef: FieldDef, f: Fact) -> str:
        if fdef.type == "time":
            if not f.time:
                return f"“{f.said_text}”"
            day = " yesterday" if f.time.date() < f.at.date() else ""
            return f"{'~' if f.certainty != 'certain' else ''}{f.time:%H:%M}{day}"
        if fdef.type == "duration":
            approx = "~" if f.certainty != "certain" else ""
            return f"{approx}{f.number:g} min, about {f.time:%H:%M}"
        if fdef.type == "number":
            if fdef.key == "lams":
                return f"{f.number:g} of 5"
            value = f"{f.number:g}" + (f" {f.unit}" if f.unit and f.unit != "years" else "")
            return ("~" if f.certainty != "certain" else "") + value
        if fdef.type == "yesno":
            return "No" if f.negated else "Yes"
        if fdef.type == "id_number":
            n = f.answer or ""
            return f"{n[:4]} {n[4:7]} {n[7:10]} {n[10:]}".strip()
        if fdef.type == "text":
            return f"“{f.quote}”"
        return f.answer or f"“{f.quote}”"

    def _warnings(self, fdef: FieldDef, view: FieldView) -> list[str]:
        warnings = []
        if view.status == "conflict":
            warnings.append("Sources disagree. Confirm one.")
        for f in view.facts:
            for flag in dict.fromkeys(f.flags):
                if flag == "generic_drug" and any(d.generic for d in self.named_drugs()):
                    continue
                if flag == "possible_drug" and not any(d.how == "possible"
                                                       for d in self.named_drugs()):
                    continue
                if flag == "found_words":
                    if not self._is_found_time(f):
                        warnings.append(f"{self._whose(f)} {FLAG_TEXT[flag]}")
                    continue
                warnings.append(FLAG_TEXT[flag])
            if fdef.key == "last_known_well" and self._is_found_time(f):
                warnings.append(f"{self._whose(f)} {FLAG_TEXT['lkw_is_found_time']}")
        if fdef.type in ("id_number", "name") and view.facts:
            status, detail = readback(view.facts[0], self.ems_turns)
            view.readback = status
            if status == "mismatch":
                warnings.append(f"{detail}. {FLAG_TEXT['readback_mismatch']}")
            elif fdef.type == "id_number" and status == "none" and self.call_over:
                warnings.append(FLAG_TEXT["no_readback"])
        return list(dict.fromkeys(warnings))

    @staticmethod
    def _whose(f: Fact) -> str:
        return f"{SOURCE_NAME[f.source]}’s {f.time:%H:%M}" if f.time else (
            f"{SOURCE_NAME[f.source]}’s answer")

    def _is_found_time(self, lkw: Fact) -> bool:
        if not lkw.time or onset_witnessed(lkw.quote):
            return False
        found = [f.time for f in self.for_field("symptom_discovery") if f.time]
        same = any(abs(lkw.time - t) <= FOUND_WINDOW for t in found)
        return same and not says_well(lkw.quote)

    def warning_codes(self) -> set[str]:
        """Codes behind the visible warnings (used by the eval)."""
        codes = set()
        for view in self.views():
            for f in view.facts:
                codes |= set(f.flags)
                if f.field == "last_known_well" and self._is_found_time(f):
                    codes.add("lkw_is_found_time")
            if view.status == "conflict":
                codes.add(f"conflict:{view.key}")
            if view.readback == "mismatch":
                codes.add("readback_mismatch")
        return codes
