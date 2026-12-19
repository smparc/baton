"""The four cases, start to finish, with the mock model."""

import pytest

from baton.core import load_cases, load_protocol
from baton.mock import MockLLM
from baton.session import Session

PROTOCOL = load_protocol()
CASES = load_cases()


def play(case_id, model=None):
    s = Session(CASES[case_id], model or MockLLM(), PROTOCOL)
    while s.step_ems():
        pass
    s.start_witness()
    while not s.state.ended:
        s.witness_reply(s.scripted_reply())
    return s


def display(s, key):
    return s.card.view(PROTOCOL[key]).display


@pytest.fixture(scope="module")
def runs():
    return {case_id: play(case_id) for case_id in CASES}


def test_nothing_is_rejected_when_the_model_listens_well(runs):
    assert all(s.rejected == [] for s in runs.values())


def test_every_call_finishes(runs):
    ended = {case_id: s.state.ended for case_id, s in runs.items()}
    assert ended.pop("family_emergency") == "new emergency"       # stops early, by design
    assert set(ended.values()) == {"complete"}


def test_found_down_case(runs):
    s = runs["found_down"]
    assert display(s, "last_known_well") == "14:30 (EMS) vs 13:40 (family)"
    assert display(s, "blood_thinner") == "apixaban (Eliquis): anticoagulant"
    assert display(s, "last_dose") == "~08:00"
    assert s.card.view(PROTOCOL["health_card"]).readback == "verified"
    assert "driving_pause" in s.state.asked and s.state.deflected


def test_wake_up_case_asks_about_the_night_and_skips_last_dose(runs):
    s = runs["wake_up_spanish"]
    assert "last_known_well.night" in s.state.asked and "last_dose" not in s.state.asked
    assert "03:00 (family)" in display(s, "last_known_well")
    assert display(s, "blood_thinner") == "aspirin: antiplatelet"


def test_misheard_drug_case(runs):
    s = runs["misheard_drug"]
    assert "last_known_well" not in s.state.asked, "a witnessed onset shouldn't be asked again"
    assert "blood_thinner.spell" in s.state.asked and "last_dose.no_clock" in s.state.asked
    assert display(s, "blood_thinner") == "rivaroxaban (Xarelto): anticoagulant"
    assert display(s, "last_dose") == "~18:30 yesterday"
    assert s.card.view(PROTOCOL["health_card"]).readback == "mismatch"
    assert s.state.callback


def test_every_message_sent_passes_the_guard(runs):
    assert all(s.state.blocked == [] for s in runs.values())


def test_documents_never_mention_eligibility(runs):
    for s in runs.values():
        docs = " ".join(s.snapshot()["documents"].values()).lower()
        for word in ("eligible", "tnk", "tpa", "thrombolysis", "candidate"):
            assert word not in docs


def test_confirming_settles_the_conflict_and_the_documents(runs):
    s = play("found_down")
    fact = next(f for f in s.card.for_field("last_known_well") if f.source == "witness")
    s.confirm(fact.id, "stroke_md")
    ct = s.snapshot()["documents"]["ct"]
    assert "Last known well: 13:40 [confirmed by Stroke physician]" in ct
    assert "Time since last known well at arrival" in ct
