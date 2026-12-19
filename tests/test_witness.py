import pytest
from conftest import PROTOCOL, proposal

from baton.core import ReplyFlags, Translation, load_cases
from baton.mock import MockLLM, flags
from baton.session import Session
from baton.witness import WitnessState, decide, next_question

CASES = load_cases()


def reply(**kw):
    return ReplyFlags(**flags(**kw))


def waiting_on(prompt, *asked):
    state = WitnessState(asked=list(asked) + [prompt], pending=prompt)
    return state


def test_asks_critical_questions_first(bench):
    assert next_question(PROTOCOL, bench.card, WitnessState()) == "last_known_well"


@pytest.mark.parametrize("driving", ["yes", "unclear", "not_mentioned"])
def test_never_questions_someone_who_might_be_driving(bench, driving):
    nxt = decide(PROTOCOL, bench.card, waiting_on("opener"), reply(driving=driving), [])
    assert nxt.prompt == "driving_pause"


def test_stops_if_they_are_still_driving(bench):
    nxt = decide(PROTOCOL, bench.card, waiting_on("driving_pause", "opener"), reply(driving="yes"), [])
    assert nxt.end == "still driving"


def test_a_new_emergency_ends_the_chat_and_says_911(bench):
    nxt = decide(PROTOCOL, bench.card, waiting_on("weight"), reply(new_emergency=True), [])
    assert nxt.prompt == "new_emergency" and nxt.end
    assert "911" in PROTOCOL.messages["new_emergency"]


def test_is_he_going_to_be_okay_gets_a_kind_non_answer(bench):
    state = waiting_on("weight", "opener")
    nxt = decide(PROTOCOL, bench.card, state, reply(asks_about_condition=True), [])
    assert nxt.parts == ["deflect_condition"] and state.deflected


def test_rephrases_once_then_moves_on(bench):
    state = waiting_on("recent_bleeding_surgery", "opener")
    first = decide(PROTOCOL, bench.card, state, reply(), [])
    assert first.prompt == "recent_bleeding_surgery" and first.parts == ["reask"]
    assert decide(PROTOCOL, bench.card, state, reply(), []).prompt != "recent_bleeding_surgery"


def test_vague_time_gets_one_follow_up(bench):
    t = bench.say("witness", "family", "He was fine around lunch.")
    fact, _ = bench.claim("witness", proposal("last_known_well", "He was fine around lunch", t))
    state = waiting_on("last_known_well", "opener")
    assert decide(PROTOCOL, bench.card, state, reply(), [fact]).prompt == "last_known_well.no_clock"


def test_i_dont_know_is_accepted_the_first_time(bench):
    t = bench.say("witness", "family", "I don't know what he takes.")
    fact, _ = bench.claim("witness", proposal("blood_thinner", "I don't know what he takes", t,
                                              certainty="does_not_know"))
    nxt = decide(PROTOCOL, bench.card, waiting_on("blood_thinner", "opener"), reply(), [fact])
    assert nxt.parts == ["ack_dont_know"] and nxt.prompt != "blood_thinner"


class MeddlingTranslator(MockLLM):
    """A translator that slips a leading time into the Spanish."""

    def ask(self, system, user, schema):
        if schema is Translation and "normal" in user:
            return Translation(text="¿Estaba normal a las dos de la tarde?")
        return super().ask(system, user, schema)


def test_a_translation_that_adds_a_time_is_never_sent():
    s = Session(CASES["wake_up_spanish"], MeddlingTranslator(), PROTOCOL)
    while s.step_ems():
        pass
    s.start_witness()
    s.witness_reply(s.scripted_reply())
    sent = s.witness[-1].text
    assert "dos de la tarde" not in sent and sent.startswith("When was the last time")
    assert s.state.blocked and s.state.interpreter_needed
