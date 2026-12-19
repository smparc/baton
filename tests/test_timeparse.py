from datetime import datetime

import pytest

from baton.timeparse import find_time_mentions, parse_time

NOW = datetime(2026, 11, 14, 14, 55)
MORNING = datetime(2026, 11, 16, 7, 28)


@pytest.mark.parametrize("phrase, context, now, expected", [
    ("twenty to two", "When I left for the store at twenty to two he was fine.", NOW, "14 13:40"),
    ("around half past two", "I got back around half past two.", NOW, "14 14:30"),
    ("quarter past 3 pm", "at quarter past 3 pm", datetime(2026, 11, 14, 16, 0), "14 15:15"),
    ("1:40", "he was fine at 1:40", NOW, "14 13:40"),
    ("8 a.m.", "8 a.m.", NOW, "14 08:00"),
    ("noon", "right at noon", NOW, "14 12:00"),
    ("eight", "He took it at eight", NOW, "14 08:00"),
    ("twenty to one", "at twenty to one", NOW, "14 12:40"),
    ("two hours ago", "about two hours ago", NOW, "14 12:55"),
    ("half an hour ago", "half an hour ago", NOW, "14 14:25"),
    # Spanish
    ("a las once", "Anoche se acostó a las once y estaba bien.", MORNING, "15 23:00"),
    ("como a las tres", "Sí, como a las tres se levantó al baño.", MORNING, "16 03:00"),
    ("las siete menos cuarto", "a las siete menos cuarto de la mañana", NOW, "14 06:45"),
    ("las tres y media", "a las tres y media de la tarde", datetime(2026, 11, 14, 16, 0),
     "14 15:30"),
    ("hace una hora", "Empezó hace una hora", NOW, "14 13:55"),
])
def test_reads_the_words_people_use(phrase, context, now, expected):
    parsed = parse_time(phrase, context, now)
    assert parsed and parsed.when.strftime("%d %H:%M") == expected


@pytest.mark.parametrize("phrase", ["around lunch", "the noon news", "this morning", "last night",
                                    "after supper", "when the mail came"])
def test_vague_words_never_become_a_clock_time(phrase):
    assert parse_time(phrase, phrase, NOW) is None


def test_cues_in_the_same_sentence_beat_cues_elsewhere():
    context = "He takes it with breakfast and supper. I think he took it this morning around eight."
    parsed = parse_time("around eight", context, NOW)
    assert parsed.when.hour == 8 and parsed.approx


def test_earlier_answer_supplies_the_cue():
    """'Around six thirty' only makes sense with the earlier 'with supper, so last night'."""
    context = ("He takes it with supper, so last night. I'm not sure exactly when. "
               "We ate around six thirty, so probably right around then.")
    parsed = parse_time("around six thirty", context, datetime(2026, 11, 19, 10, 45))
    assert parsed.when == datetime(2026, 11, 18, 18, 30)


def test_missing_am_pm_is_assumed_recent_and_said_so():
    parsed = parse_time("twenty to two", "at twenty to two", NOW)
    assert "am/pm not said" in parsed.notes[0]


def test_paramedic_digital_times_are_24_hour():
    parsed = parse_time("10:20", "A coworker saw it happen at 10:20", NOW, clock_24h=True)
    assert parsed.when.hour == 10 and not parsed.notes


def test_never_in_the_future():
    parsed = parse_time("11:30 pm", "11:30 pm", datetime(2026, 11, 16, 7, 0))
    assert parsed.when == datetime(2026, 11, 15, 23, 30)


def test_finds_times_hidden_in_a_message():
    assert find_time_mentions("Was that around 2 pm?")
    assert find_time_mentions("¿Fue como a las tres?")
    assert not find_time_mentions("In the last three months, has he had any surgery?")
