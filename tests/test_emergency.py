"""Case 4: the family reports a new emergency on the way in. Baton must stop and tell people."""

import pytest

from baton.core import load_cases, load_protocol
from baton.mock import MockLLM
from baton.session import Session

PROTOCOL = load_protocol()


@pytest.fixture(scope="module")
def s():
    s = Session(load_cases()["family_emergency"], MockLLM(), PROTOCOL)
    while s.step_ems():
        pass
    s.start_witness()
    while not s.state.ended:
        s.witness_reply(s.scripted_reply())
    return s


def test_it_tells_them_to_call_911_and_stops_asking(s):
    assert s.state.ended == "new emergency" and s.state.pending is None
    last = s.witness[-1]
    assert last.speaker == "agent" and "call 911" in last.text and "?" not in last.text
    assert s.state.blocked == []                    # the guard let the 911 message through


def test_the_stroke_and_ed_teams_get_a_red_alert_first(s):
    first = s.attention()[0]
    assert first["severity"] == "bad" and first["label"] == "New emergency"
    assert first["roles"] == ["stroke_md", "ed"]
    assert "a car just hit us" in first["text"] and "911" in first["text"]


def test_only_the_ed_is_told_to_call_the_family(s):
    """Only the ED and registration may see the family's number, so the ED makes the call."""
    views = s.snapshot()["views"]
    calls = {team for team, v in views.items() if any(step.startswith("Call Walter now") for step in v["steps"])}
    assert calls == {"ed"}


def test_the_call_step_shows_even_if_the_model_leaves_it_out(s):
    from baton.views import team_views
    views = team_views(PROTOCOL, s.card, s._context(), None)
    assert "call_family_now" in views["ed"].steps


def test_what_was_learned_before_the_crash_stays(s):
    assert s.card.view(PROTOCOL["blood_thinner"]).display.startswith("warfarin")
    assert s.card.view(PROTOCOL["last_dose"]).status == "missing"


def test_the_updates_log_flags_it(s):
    assert any(e["warn"] and "new emergency" in e["text"] for e in s.events)
