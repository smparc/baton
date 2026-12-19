"""The model arranges each team's view; these are the things it must not be able to do."""

import pytest

from baton.core import TeamLayout, load_cases, load_protocol
from baton.llm import LLMError
from baton.mock import MockLLM
from baton.session import Session
from baton.views import team_view

PROTOCOL = load_protocol()
CASES = load_cases()
TEAMS = list(PROTOCOL.teams)


def play(case_id, family=True):
    s = Session(CASES[case_id], MockLLM(), PROTOCOL)
    while s.step_ems():
        pass
    if family:
        s.start_witness()
        while not s.state.ended:
            s.witness_reply(s.scripted_reply())
    return s


@pytest.fixture(scope="module")
def done():
    return {case_id: play(case_id) for case_id in CASES}


def arranged(s, team, first=(), then=(), steps=()):
    t = TeamLayout(team=team, first=list(first), then=list(then), steps=list(steps))
    return team_view(PROTOCOL, s.card, s._context(), team, t)


def test_every_team_has_a_job_and_real_fields():
    assert set(PROTOCOL.teams) == set(PROTOCOL.roles)
    for name, team in PROTOCOL.teams.items():
        assert all(name in PROTOCOL[k].roles or not PROTOCOL[k].private for k in team.must_show)
    assert all(set(s.teams) <= set(TEAMS) for s in PROTOCOL.steps.values())


def test_no_two_teams_see_the_same_screen(done):
    for s in done.values():
        views = s.snapshot()["views"]
        screens = [(tuple(v["first"]), tuple(v["then"]), tuple(v["steps"])) for v in views.values()]
        assert len(set(screens)) == len(TEAMS)


def test_every_team_gets_the_facts_it_must_have(done):
    """The cases are complete enough for each team to work from."""
    for case_id, s in done.items():
        for name, team in PROTOCOL.teams.items():
            view = s.snapshot()["views"][name]
            for key in team.must_show:
                status = s.card.view(PROTOCOL[key]).status
                if (case_id, key) in {("wake_up_spanish", "health_card"), ("wake_up_spanish", "last_dose")}:
                    continue        # the family has the card; aspirin needs no last dose
                if case_id == "family_emergency" and key in ("last_dose", "weight", "allergies_kidneys"):
                    continue        # the texts stopped before these were asked
                assert status != "missing" and key in view["first"] + view["then"], (case_id, name, key)


def test_the_view_follows_the_patient(done):
    first = {case_id: s.snapshot()["views"]["ct"]["first"][0] for case_id, s in done.items()}
    assert first == {"found_down": "last_known_well", "wake_up_spanish": "iv_access",
                     "misheard_drug": "allergies_kidneys", "family_emergency": "last_known_well"}


@pytest.mark.parametrize("team", TEAMS)
def test_an_empty_arrangement_still_shows_the_safety_facts(done, team):
    s = done["found_down"]
    view = arranged(s, team)
    assert set(PROTOCOL.teams[team].must_show) <= set(view.first + view.then)


def test_a_warning_cannot_be_hidden(done):
    view = arranged(done["found_down"], "ed", first=["age"])
    assert "last_known_well" in view.then and "last_known_well" in view.put_back


def test_private_facts_stay_with_the_teams_allowed_them(done):
    view = arranged(done["found_down"], "ct", first=["health_card", "date_of_birth", "family_contact"])
    assert not {"health_card", "date_of_birth", "family_contact"} & set(view.first + view.then)


def test_a_step_must_be_true_and_approved(done):
    view = arranged(done["found_down"], "ct", steps=["no_iv_for_scan", "give_tnk_now", "hold_scanner"])
    assert view.steps == ["hold_scanner"]


def test_an_unverified_card_always_stops_registration(done):
    assert arranged(done["misheard_drug"], "registration").steps[0] == "repeat_card"


def test_last_dose_is_left_out_when_it_does_not_matter(done):
    view = done["wake_up_spanish"].snapshot()["views"]["pharmacy"]
    assert "last_dose" not in view["first"] + view["then"]


def test_confirming_the_time_clears_the_step():
    s = play("found_down")
    assert "Confirm last known well. The sources disagree." in s.snapshot()["views"]["stroke_md"]["steps"]
    s.confirm(next(f.id for f in s.card.for_field("last_known_well", "witness")), "stroke_md")
    views = s.snapshot()["views"]
    assert not any("disagree" in x or "dispute" in x for v in views.values() for x in v["steps"])


def test_if_arranging_fails_everyone_gets_the_standard_view():
    class NoLayout(MockLLM):
        def ask(self, system, user, schema):
            if schema.__name__ == "Layout":
                raise LLMError("down")
            return super().ask(system, user, schema)

    s = Session(CASES["found_down"], NoLayout(), PROTOCOL)
    while s.step_ems():
        pass
    views = s.snapshot()["views"]
    assert not any(v["arranged"] for v in views.values())
    assert views["ct"]["first"][0] == "last_known_well"
    assert any("standard ones" in e["text"] for e in s.events)
