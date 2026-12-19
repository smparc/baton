import pytest
from conftest import proposal

WIFE = ("When I left for the store at twenty to two he was fine. He was watching the golf. "
        "I got back around half past two and he was on the kitchen floor.")


def test_accepts_words_the_family_said(bench):
    t = bench.say("witness", "family", WIFE)
    fact, reason = bench.claim("witness", proposal(
        "last_known_well", "When I left for the store at twenty to two he was fine", t,
        time_phrase="twenty to two"))
    assert reason == "" and f"{fact.time:%H:%M}" == "13:40"


def test_rejects_a_quote_nobody_said(bench):
    t = bench.say("witness", "family", WIFE)
    fact, reason = bench.claim("witness", proposal("last_known_well", "he was fine at one", t))
    assert fact is None and reason == "quote_not_in_transcript"


def test_rejects_a_time_that_is_not_in_the_quote(bench):
    """The model can't 'helpfully' convert the time itself."""
    t = bench.say("witness", "family", WIFE)
    fact, reason = bench.claim("witness", proposal(
        "last_known_well", "When I left for the store at twenty to two he was fine", t,
        time_phrase="13:40"))
    assert fact is None and reason == "time_not_in_quote"


def test_rejects_words_from_our_own_agent(bench):
    t = bench.say("witness", "agent", "Was he fine around two?")
    fact, reason = bench.claim("witness", proposal("last_known_well", "fine around two", t,
                                                   time_phrase="around two"))
    assert fact is None and reason == "not_said_by_a_person"


def test_rejects_a_number_that_was_not_said(bench):
    t = bench.say("witness", "family", "About 180 pounds.")
    fact, reason = bench.claim("witness", proposal("weight", "About 180 pounds", t, number=82,
                                                   unit="kg"))
    assert fact is None and reason == "number_not_in_quote"


def test_converts_pounds_itself(bench):
    t = bench.say("witness", "family", "About 180 pounds.")
    fact, _ = bench.claim("witness", proposal("weight", "About 180 pounds", t, number=180,
                                              unit="pounds"))
    assert fact.number == 82 and fact.unit == "kg" and "converted" in fact.notes[0]


def test_rejects_an_impossible_lams_score(bench):
    t = bench.say("ems", "paramedic", "LAMS is 14.")
    assert bench.claim("ems", proposal("lams", "LAMS is 14", t, number=14))[1] == "number_out_of_range"


def test_hedges_downgrade_certainty(bench):
    t = bench.say("witness", "family", "I think he took it this morning around eight.")
    fact, _ = bench.claim("witness", proposal("last_dose", "I think he took it this morning around eight",
                                              t, time_phrase="around eight"))
    assert fact.certainty == "approximate" and fact.time.hour == 8


@pytest.mark.parametrize("said, generic, cls, how", [
    ("Eliquis", "apixaban", "anticoagulant", "exact"),
    ("X-A-R-E-L-T-O", "rivaroxaban", "anticoagulant", "spelled"),
    ("Zarelto", "rivaroxaban", "anticoagulant", "possible"),
    ("aspirina", "aspirin", "antiplatelet", "exact"),
    ("Coumadin", "warfarin", "anticoagulant", "exact"),
    ("metoprolol", None, "unknown", "unrecognized"),
])
def test_only_the_list_decides_the_drug_class(bench, said, generic, cls, how):
    t = bench.say("witness", "family", f"He takes {said}.")
    fact, _ = bench.claim("witness", proposal("blood_thinner", f"He takes {said}", t,
                                              drug_names=[said]))
    d = fact.drugs[0]
    assert (d.generic, d.cls, d.how) == (generic, cls, how)


def test_blood_thinner_without_a_name_stays_unknown(bench):
    t = bench.say("ems", "paramedic", "Wife says he's on a blood thinner but didn't know the name.")
    fact, _ = bench.claim("ems", proposal("blood_thinner", "he's on a blood thinner", t))
    assert fact.drugs[0].cls == "unknown" and "generic_drug" in fact.flags


def test_rejects_a_drug_name_the_model_added(bench):
    t = bench.say("witness", "family", "He's on a blood thinner for his heart.")
    fact, reason = bench.claim("witness", proposal("blood_thinner", "He's on a blood thinner", t,
                                                   drug_names=["apixaban"]))
    assert fact is None and reason == "drug_name_not_in_quote"


@pytest.mark.parametrize("readback_text, reply, expected", [
    ("Reading back: 4821 337 906, HK.", "That's correct.", "verified"),
    ("Reading back, 4821 373 906, HK.", "Yep.", "mismatch"),
    ("Reading back: 4821 337 906.", "Yes.", "mismatch"),      # version code dropped
    ("Okay, go ahead.", "He's 72.", "none"),
])
def test_readback_is_compared_digit_by_digit(bench, readback_text, reply, expected):
    t = bench.say("ems", "paramedic", "Health card 4821 337 906, version code HK.")
    bench.say("ems", "clerk", readback_text)
    bench.say("ems", "paramedic", reply)
    bench.claim("ems", proposal("health_card", "Health card 4821 337 906, version code HK", t,
                                answer="4821 337 906"))
    assert bench.view("health_card").readback == expected


# The holes eval/faults.py found: each of these once reached the card with no warning.
def test_a_denial_nobody_said_is_rejected(bench):
    """Otherwise "it's Eliquis" could show up as: blood thinners, none."""
    t = bench.say("witness", "family", "Hold on... it's Eliquis, 5 milligrams.")
    fact, reason = bench.claim("witness", proposal("blood_thinner", "it's Eliquis, 5 milligrams", t,
                                                   negated=True))
    assert fact is None and reason == "denial_not_in_quote"


def test_a_real_denial_is_accepted_but_always_asks_for_confirmation(bench):
    t = bench.say("witness", "family", "No, he doesn't take anything like that.")
    bench.claim("witness", proposal("blood_thinner", "he doesn't take anything like that", t,
                                    negated=True))
    view = bench.view("blood_thinner")
    assert view.display == "None" and "Confirm before relying on it" in view.warnings[0]


@pytest.mark.parametrize("negated", [True, False])
def test_stopped_taking_a_named_drug_is_flagged_either_way(bench, negated):
    said = "He stopped taking Eliquis in the spring"
    t = bench.say("witness", "family", said)
    bench.claim("witness", proposal("blood_thinner", said, t, negated=negated,
                                    drug_names=[] if negated else ["Eliquis"]))
    assert bench.view("blood_thinner").warnings


def test_sex_comes_from_the_quote_not_the_model(bench):
    t = bench.say("ems", "paramedic", "He's a 72-year-old male.")
    fact, _ = bench.claim("ems", proposal("sex", "72-year-old male", t, answer="female"))
    assert fact.answer == "male"


def test_a_time_about_something_else_is_flagged_as_last_known_well(bench):
    said = "I think he took it this morning around eight"
    t = bench.say("witness", "family", said)
    bench.claim("witness", proposal("last_known_well", said, t, time_phrase="around eight"))
    assert any("don’t say the patient was normal" in w for w in bench.view("last_known_well").warnings)


def test_a_bare_time_that_completes_a_vague_answer_is_not_flagged(bench):
    first = bench.say("witness", "family", "He was fine around lunch.")
    bench.claim("witness", proposal("last_known_well", "He was fine around lunch", first))
    t = bench.say("witness", "family", "About 12:30.")
    bench.claim("witness", proposal("last_known_well", "About 12:30", t, time_phrase="12:30"))
    assert bench.view("last_known_well").warnings == []
