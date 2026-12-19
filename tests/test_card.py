from conftest import proposal


def ems_lkw(bench):
    text = "Last known well 14:30, that's when his wife found him on the kitchen floor."
    t = bench.say("ems", "paramedic", text, "14:52")
    bench.claim("ems", proposal("last_known_well", text, t, time_phrase="14:30"))
    bench.claim("ems", proposal("symptom_discovery", "14:30, that's when his wife found him", t,
                                time_phrase="14:30"))


def test_found_time_reported_as_last_known_well_is_flagged(bench):
    ems_lkw(bench)
    view = bench.view("last_known_well")
    assert view.status == "reported"
    assert view.warnings == ["EMS’s 14:30 is also when symptoms were found, so it may not be last known well."]
    assert "found_words" in view.facts[0].flags


def test_family_and_ems_disagree_so_the_card_shows_both(bench):
    ems_lkw(bench)
    t = bench.say("witness", "family", "When I left at twenty to two he was fine.")
    bench.claim("witness", proposal("last_known_well", "When I left at twenty to two he was fine",
                                    t, time_phrase="twenty to two"))
    view = bench.view("last_known_well")
    assert view.status == "conflict"
    assert view.display == "14:30 (EMS) vs 13:40 (family)"


def test_a_clinician_settles_the_conflict(bench):
    ems_lkw(bench)
    t = bench.say("witness", "family", "When I left at twenty to two he was fine.")
    fact, _ = bench.claim("witness", proposal("last_known_well", "When I left at twenty to two he was fine",
                                              t, time_phrase="twenty to two"))
    fact.confirmed_by = "Stroke physician"
    view = bench.view("last_known_well")
    assert view.status == "confirmed" and view.display == "13:40" and len(view.earlier) == 1


def test_witnessed_onset_is_not_mistaken_for_found_time(bench):
    t = bench.say("ems", "paramedic", "A coworker saw it happen at 10:20.", "10:41", day=19)
    for key in ("last_known_well", "symptom_discovery"):
        bench.claim("ems", proposal(key, "A coworker saw it happen at 10:20", t, time_phrase="10:20"))
    assert bench.view("last_known_well").warnings == []


def test_the_newest_statement_from_one_person_wins(bench):
    for text, phrase in [("He was fine at one.", "one"), ("Sorry, it was two o'clock.", "two o'clock")]:
        t = bench.say("witness", "family", text)
        bench.claim("witness", proposal("last_known_well", text, t, time_phrase=phrase))
    view = bench.view("last_known_well")
    assert view.display == "14:00" and view.status == "reported" and len(view.earlier) == 1


def test_naming_the_drug_replaces_the_vague_answer(bench):
    t = bench.say("ems", "paramedic", "He's on a blood thinner.")
    bench.claim("ems", proposal("blood_thinner", "He's on a blood thinner", t))
    t = bench.say("witness", "family", "It's Eliquis.")
    bench.claim("witness", proposal("blood_thinner", "It's Eliquis", t, drug_names=["Eliquis"]))
    view = bench.view("blood_thinner")
    assert view.display == "apixaban (Eliquis): anticoagulant" and view.warnings == []


def test_last_dose_only_matters_for_an_anticoagulant(bench):
    assert not bench.view("last_dose").critical
    t = bench.say("witness", "family", "It's Eliquis.")
    bench.claim("witness", proposal("blood_thinner", "It's Eliquis", t, drug_names=["Eliquis"]))
    assert bench.view("last_dose").critical and bench.view("last_dose").needs_attention


def test_denying_a_named_drug_is_a_conflict(bench):
    t = bench.say("ems", "paramedic", "Patient's on warfarin.")
    bench.claim("ems", proposal("blood_thinner", "on warfarin", t, drug_names=["warfarin"]))
    t = bench.say("witness", "family", "No, no blood thinners.")
    bench.claim("witness", proposal("blood_thinner", "no blood thinners", t, negated=True))
    assert bench.view("blood_thinner").status == "conflict"


def test_family_doesnt_know_is_not_the_same_as_missing(bench):
    t = bench.say("witness", "family", "I have no idea, I wasn't there.")
    bench.claim("witness", proposal("last_known_well", "I have no idea, I wasn't there", t,
                                    certainty="does_not_know"))
    assert bench.view("last_known_well").status == "unknown"
    assert bench.view("weight").status == "missing"
