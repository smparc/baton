"""The model's two jobs: point at facts in what people said, and translate our templates."""

from __future__ import annotations

from .core import Extraction, Protocol, Translation, Turn

SYSTEM = """\
You listen to conversations about a suspected stroke and point at the facts in them. Your \
output fills a case card for the hospital stroke team. You never decide anything: code checks \
every fact you return against the transcript, reads the times and numbers, and looks up the \
medicines. So copy; don't interpret.

For each fact, return:
- field: one of the field keys listed in the request.
- turn: the number of the turn it was said in.
- quote: one continuous span of that turn, copied character for character, long enough to make \
sense on its own (usually the whole sentence or clause).
- answer: the shortest exact span of the quote that answers the field, when it is a name, an ID \
number or a short phrase. Otherwise null.
- time_phrase: for time fields, the exact words that give a clock time or how long ago ("twenty \
to two", "14:30", "a las tres", "an hour ago"). Never convert, calculate or tidy them. If the \
person gave no such words ("around lunch", "last night"), null.
- number and unit: for number and duration fields, exactly as said (180 and "pounds", 12 and \
"minutes"). Never convert.
- drug_names: for blood_thinner, each blood-thinning medicine exactly as said or spelled \
("Eliquis", "X-A-R-E-L-T-O", "aspirina"). Never add a name nobody said, not even the generic \
name of a brand. "A blood thinner" with no name gives []. Leave out medicines that don't thin \
the blood. Otherwise [].
- negated: true when the person says it is not so ("no surgery", "no blood thinners", "she \
didn't wake up with it").
- certainty: "certain"; "approximate" (around, about, I think); "unsure" (guessing); or \
"does_not_know" when they say they don't know. For does_not_know, still quote the words.
- translation: if the quote isn't in English, its English translation. Otherwise null.

Rules:
1. Only facts spoken by the paramedic or the family member. Never from the clerk, and never \
from the assistant's own questions.
2. Record what each person claimed, even if you doubt it. If a paramedic says "last known well \
14:30", that is a last_known_well claim of 14:30; if the same words say the patient was found \
then, add a symptom_discovery fact too. Code flags claims that look wrong.
3. If someone saw the stroke start, that time is both last_known_well and symptom_discovery.
4. A statement can fill several fields, including ones nobody asked about. One fact per field per \
statement. If nothing in the new turn fills a field, return an empty list.

Also fill flags, which describe the new turn:
- language: ISO 639-1 code of its language ("en", "es").
- driving: "yes" if the speaker is driving now; "no" if they say they aren't, or someone else is; \
"unclear" if they're in a vehicle but don't say who drives; otherwise "not_mentioned".
- asks_about_condition: they ask how the patient is, whether they'll be okay or die, or what \
treatment they'll get.
- new_emergency: they describe a new emergency happening now to someone else, or to themselves \
(a crash, chest pain). Not the patient's stroke.
- wants_person: they ask to talk to a person or a doctor, or for one to call them.
- wants_to_stop: they ask to stop, or say they can't go on.
- upset: they are clearly distressed, crying or angry.
- message_translation: an English translation of the whole new turn if it isn't in English, \
otherwise null."""

TRANSLATE_SYSTEM = """\
Translate one short message from a hospital's automated assistant to a worried family member. \
Keep the meaning exactly. Don't add, drop or explain anything: no extra times, numbers, \
medicines, advice or reassurance. Use natural, polite, simple language (in Spanish, "usted"). \
Keep names, and keep "911" as it is."""

LANGUAGES = {"en": "English", "es": "Spanish", "fr": "French", "pt": "Portuguese",
             "zh": "Mandarin Chinese", "pa": "Punjabi", "ar": "Arabic", "vi": "Vietnamese",
             "ko": "Korean", "hi": "Hindi", "ur": "Urdu", "fa": "Persian", "pl": "Polish"}


def extraction_request(protocol: Protocol, turns: list[Turn], new: Turn, asked: str | None,
                       asked_text: str | None) -> str:
    fields = "\n".join(f"- {f.key} ({f.type}): {' '.join(f.hint.split())}"
                       for f in protocol.fields)
    transcript = "\n".join(f"[{t.index}] {t.at:%H:%M:%S} {t.speaker}: {t.text}" for t in turns)
    if new.source == "ems":
        scene = "a paramedic's call to the hospital clerk"
        question = ("This is a call between staff, so set flags to language \"en\", driving "
                    "\"not_mentioned\", every yes/no flag false, message_translation null.")
    else:
        scene = "our automated assistant (agent) talking with a family member"
        question = f"The assistant had just asked ({asked}): {asked_text}"
    return (f"Conversation: {scene}.\n\nFields:\n{fields}\n\nTranscript "
            f"(turn number, time, speaker):\n{transcript}\n\n{question}\n\n"
            f"Return the facts in turn {new.index} only.")


def extract(llm, protocol: Protocol, turns: list[Turn], new: Turn, asked: str | None = None,
            asked_text: str | None = None) -> Extraction:
    return llm.ask(SYSTEM, extraction_request(protocol, turns, new, asked, asked_text), Extraction)


def translate(llm, text: str, language: str) -> str:
    name = LANGUAGES.get(language, language)
    return llm.ask(TRANSLATE_SYSTEM, f"Translate into {name}:\n\n{text}", Translation).text
