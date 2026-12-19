import pytest
from conftest import PROTOCOL

from baton.guard import violations
from baton.witness import template

FAMILY = ["When I left at twenty to two he was fine.", "It's Eliquis."]


@pytest.mark.parametrize("message", [
    "Was he fine at 1 pm?",                        # a time nobody said
    "Did this start around noon?",
    "Was that about an hour ago?",
    "Is he on warfarin or Xarelto?",               # medicines nobody said
    "So he takes 5 mg of Eliquis?",                # a number nobody said
    "He may be a candidate for the clot-busting drug.",
    "Don't worry, he's going to be okay.",
    "He'll be just fine.",
    "Everything's gonna be alright.",
    "Su esposa estará bien.",
    "¿Se puso mal a las tres?",
    "Él va a estar bien.",
])
def test_blocks_leading_or_reassuring_messages(message):
    assert violations(message, FAMILY)


def test_allows_repeating_the_familys_own_words():
    assert violations("When did he last take Eliquis? You said twenty to two.", FAMILY) == []


def test_the_opener_must_say_it_is_automated():
    assert violations("Hi, I'm Sam from the stroke team.", [], opener=True)


def test_every_approved_message_passes_its_own_guard():
    values = dict(first_name="Robert", he="he", him="him", his="his", He="He",
                  hospital="Riverbend Regional Hospital", drug_said="Eliquis")
    keys = list(PROTOCOL.messages) + [f"{f.key}.{k}".removesuffix(".question")
                                      for f in PROTOCOL.fields for k in f.ask]
    for key in keys:
        text = template(PROTOCOL, key).format(**values)
        assert violations(text, FAMILY, opener=(key == "opener")) == [], key
