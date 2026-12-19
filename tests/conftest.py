import sys
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from baton.card import Card  # noqa: E402
from baton.checks import check  # noqa: E402
from baton.core import ProposedFact, Turn, load_protocol  # noqa: E402

PROTOCOL = load_protocol()


def at(hhmm: str, day: int = 14) -> datetime:
    h, m = map(int, hhmm.split(":"))
    return datetime(2026, 11, day, h, m)


def proposal(field, quote, turn=0, **kw):
    base = dict(answer=None, time_phrase=None, number=None, unit=None, drug_names=[],
                negated=False, certainty="certain", translation=None)
    base.update(kw)
    return ProposedFact(field=field, quote=quote, turn=turn, **base)


class Bench:
    """A card plus a transcript, so a test can say what was said and what the model claimed."""

    def __init__(self):
        self.card = Card(PROTOCOL)
        self.turns = {"ems": {}, "witness": {}}
        self.n = 0

    def say(self, source, speaker, text, when="14:55", day=14):
        index = len(self.turns[source])
        turn = Turn(source, index, speaker, text, at(when, day))
        self.turns[source][index] = turn
        if source == "ems":
            self.card.ems_turns.append(turn)
        return index

    def claim(self, source, p):
        self.n += 1
        fact, reason = check(p, self.turns[source], PROTOCOL.get(p.field), source,
                             self.card.for_field(p.field), f"t{self.n}")
        if fact:
            self.card.add(fact)
        return fact, reason

    def view(self, key):
        return self.card.view(PROTOCOL[key])


@pytest.fixture
def bench():
    return Bench()
