"""Checks every proposed fact must pass before it reaches the card.

The model proposes; this file decides. The rules:
  1. The quote must be in the transcript, spoken by the paramedic or the family
     (never by our own agent or the clerk).
  2. Times come from words in the quote, parsed by code. Numbers and drug names must
     appear in the quote.
  3. A drug gets its class from a fixed list, never from the model.
  4. A "no" counts only if the person said a negative word.
  5. Suspicious facts are kept but flagged, never silently fixed.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from difflib import SequenceMatcher

import yaml

from .core import DATA, DrugMatch, Fact, FieldDef, ProposedFact, Turn
from .textutil import contains, digits, has_hedge, has_negative, normalize, numbers_in
from .timeparse import parse_time

HUMAN_SPEAKERS = {"paramedic", "family"}

# Words that show someone saw the stroke start, so onset = last known well.
WITNESSED_WORDS = ["saw it happen", "saw him", "saw her", "witnessed", "in front of"]
# Words that show the patient was at their normal self...
WELL_WORDS = WITNESSED_WORDS + ["fine", "normal", "normally", "okay", "ok", "talked", "spoke",
                                "was watching", "bien", "habló", "hablaba"]
LKW_WORDS = WELL_WORDS + ["last known well", "last seen", "last known normal"]
# ...and words that describe finding the patient.
FOUND_WORDS = ["found", "noticed", "discovered", "came home", "got home", "got back",
               "woke up", "on the floor", "encontré", "encontró", "despertó"]

FLAG_TEXT = {
    "found_words": "describes finding the patient, not the last time they were normal.",
    "lkw_is_found_time": "is also when symptoms were found, so it may not be last known well.",
    "not_about_being_well": "The words don’t say the patient was normal at this time. Check it.",
    "negative_in_quote": "The words include a “no” or “stopped”. Check the answer.",
    "denial": "Reported as taking none. Confirm before relying on it.",
    "denial_names_drug": "Reported as taking none, but the words name a blood thinner. Confirm it.",
    "possible_drug": "Close to a name on the drug list, but not an exact match. Confirm it.",
    "unrecognized_drug": "Not on the drug list. Confirm the name.",
    "generic_drug": "Blood thinner named only in general terms, so its class is unknown.",
    "readback_mismatch": "The readback did not match what the paramedic said. Not verified: "
                         "do not match to a chart.",
    "no_readback": "Never read back, so not verified.",
    "time_not_parsed": "Time shown as said; the words were not read as a clock time.",
}


def _has(text: str, words: list[str]) -> bool:
    t = normalize(text)
    return any(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", t) for w in words)


def says_well(text: str) -> bool:
    negated = re.search(r"(?:\bnot|n't|\bno)\s+(?:\w+\s+)?(?:fine|normal|ok|okay|bien)\b",
                        normalize(text))
    return _has(text, WELL_WORDS) and not negated


def onset_witnessed(text: str) -> bool:
    return _has(text, WITNESSED_WORDS)


# --------------------------------------------------------------- drugs
class DrugList:
    def __init__(self, path=DATA / "drugs.yaml"):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        self.generic_terms = raw.pop("generic_terms")
        self.names: dict[str, tuple[str, str | None, str]] = {}  # name -> generic, brand, cls
        for cls, entries in raw.items():
            for generic, brands in entries.items():
                self.names[generic] = (generic, None, cls)
                for name in brands:
                    brand = name if name[0].isupper() else None
                    self.names[name.lower()] = (generic, brand, cls)

    def is_generic_term(self, said: str) -> bool:
        return any(contains(said, t) or contains(t, said) for t in self.generic_terms)

    def match(self, said: str) -> DrugMatch:
        run = re.search(r"(?<!\w)(?:[A-Za-z](?:\s*[-.,]\s*|\s+)){2,}[A-Za-z](?!\w)", said)
        spelled = run is not None   # "X-A-R-E-L-T-O"
        letters = re.sub(r"[^a-záéíóúñü]", "", normalize(run.group(0) if run else said))
        for name, (generic, brand, cls) in self.names.items():
            if contains(said, name) or letters == name.replace(" ", ""):
                return DrugMatch(said, generic, brand, cls, "spelled" if spelled else "exact")
        best, score = None, 0.0
        for name, entry in self.names.items():
            ratio = SequenceMatcher(None, letters, name.replace(" ", "")).ratio()
            if ratio > score:
                best, score = entry, ratio
        if best and score >= 0.75 and len(letters) >= 4:
            return DrugMatch(said, best[0], best[1], best[2], "possible")
        return DrugMatch(said, None, None, "unknown", "unrecognized")


DRUGS = DrugList()


def describe_drug(d: DrugMatch) -> str:
    if d.how == "generic":
        return "Name not given"
    if d.generic is None:
        return f"“{d.said}” (not on the drug list)"
    name = f"{d.generic} ({d.brand})" if d.brand else d.generic
    return f"possibly {name}" if d.how == "possible" else name


# --------------------------------------------------------------- one proposed fact
def check(p: ProposedFact, turns: dict[int, Turn], fdef: FieldDef | None, source: str,
          earlier: list[Fact], new_id: str) -> tuple[Fact | None, str]:
    """Return (fact, "") if the proposal holds up, else (None, reason it was rejected)."""
    if fdef is None:
        return None, "unknown_field"
    turn = turns.get(p.turn)
    if turn is None:
        return None, "no_such_turn"
    if turn.speaker not in HUMAN_SPEAKERS:
        return None, "not_said_by_a_person"
    if not contains(turn.text, p.quote):
        return None, "quote_not_in_transcript"

    certainty = p.certainty
    if certainty == "certain" and has_hedge(p.quote):
        certainty = "approximate"
    fact = Fact(id=new_id, field=fdef.key, source=source, turn=p.turn, speaker=turn.speaker,
                quote=p.quote.strip(), at=turn.at, certainty=certainty, negated=p.negated,
                translation=(p.translation or None))
    if certainty == "does_not_know":
        return fact, ""
    reason = _READERS.get(fdef.type, _read_text)(p, fact, fdef, earlier)
    return (None, reason) if reason else (fact, "")


def _read_text(p: ProposedFact, fact: Fact, fdef: FieldDef, earlier) -> str:
    if p.answer and contains(fact.quote, p.answer):
        fact.answer = p.answer.strip()
    return ""


def _read_name(p, fact, fdef, earlier) -> str:
    if not p.answer or not contains(fact.quote, p.answer):
        return "name_not_in_quote"
    fact.answer = p.answer.strip()
    return ""


def _read_id(p, fact, fdef, earlier) -> str:
    source_text = p.answer if p.answer and contains(fact.quote, p.answer) else fact.quote
    number = digits(source_text)
    if len(number) < 8:
        return "no_id_number_in_quote"
    code = re.search(r"(?:version(?:\s+code)?|code)\s+([a-z]{1,2})\b", normalize(fact.quote))
    fact.answer = number + (code.group(1).upper() if code else "")
    return ""


_MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
_MONTHS_ES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


def _read_date(p, fact, fdef, earlier) -> str:
    words = normalize(fact.quote)       # the quote decides, not the model's answer
    month = next((i for names in (_MONTHS, _MONTHS_ES) for i, m in enumerate(names)
                  if re.search(rf"\b{m}[a-z]*\b", words)), None)
    year = re.search(r"\b(19|20)\d\d\b", words)
    day = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\b", words)
    if month is None or not year or not day:
        return "no_date_in_quote"
    try:
        born = date(int(year.group()), month + 1, int(day.group(1)))
    except ValueError:
        return "no_date_in_quote"
    fact.answer = f"{born.day} {born:%b %Y}"
    return ""


def _read_sex(p, fact, fdef, earlier) -> str:
    words = normalize(fact.quote)       # the quote decides, not the model's answer
    if re.search(r"\b(female|woman|lady|mujer|femenin[oa])\b", words):
        fact.answer = "female"
    elif re.search(r"\b(male|man|gentleman|hombre|masculin[oa])\b", words):
        fact.answer = "male"
    else:
        return "sex_not_in_quote"
    return ""


def _read_bp(p, fact, fdef, earlier) -> str:
    m = re.search(r"\b(\d{2,3})\s*(?:/|over|on|sobre)\s*(\d{2,3})\b", normalize(fact.quote))
    if not m:
        return "no_blood_pressure_in_quote"
    fact.answer = f"{m.group(1)}/{m.group(2)}"
    return ""


def _read_number(p, fact, fdef, earlier) -> str:
    if p.number is None:
        return "no_number"
    if p.number not in numbers_in(fact.quote):
        return "number_not_in_quote"
    value, said_unit = p.number, normalize(p.unit or "")
    if fdef.unit == "kg" and re.match(r"(lb|pound|libra)", said_unit):
        value = round(value * 0.45359)
        fact.notes.append(f"converted from {p.number:g} {p.unit}")
    if fdef.type == "duration":
        if said_unit.startswith(("h",)):
            value *= 60
        fact.time = fact.at + timedelta(minutes=value)
        fact.unit = "min"
    if (fdef.min is not None and value < fdef.min) or (fdef.max is not None and value > fdef.max):
        return "number_out_of_range"
    fact.number = value
    fact.unit = fact.unit or fdef.unit
    return ""


def _read_yesno(p, fact, fdef, earlier) -> str:
    if p.negated and not has_negative(fact.quote):
        return "denial_not_in_quote"
    if not p.negated and has_negative(fact.quote):
        fact.flags.append("negative_in_quote")
    return ""


def _read_time(p, fact, fdef, earlier) -> str:
    if fdef.key == "last_known_well" and _has(fact.quote, FOUND_WORDS) and not says_well(fact.quote):
        fact.flags.append("found_words")
    elif fdef.key == "last_known_well" and not any(     # or it completes a vague answer
            _has(q, LKW_WORDS) for q in [fact.quote] + [f.quote for f in earlier if not f.time]):
        fact.flags.append("not_about_being_well")
    if not p.time_phrase:
        return ""
    if not contains(fact.quote, p.time_phrase):
        return "time_not_in_quote"
    fact.time_phrase = p.time_phrase.strip()
    context = " ".join([f.quote for f in earlier if f.source == fact.source] + [fact.quote])
    parsed = parse_time(fact.time_phrase, context, fact.at,
                        clock_24h=(fact.speaker == "paramedic"))
    if parsed is None:
        fact.flags.append("time_not_parsed")
        return ""
    fact.time = parsed.when
    fact.notes += parsed.notes
    if parsed.approx and fact.certainty == "certain":
        fact.certainty = "approximate"
    return ""


def _read_drugs(p, fact, fdef, earlier) -> str:
    if p.negated:
        if not has_negative(fact.quote):
            return "denial_not_in_quote"
        named = any(contains(fact.quote, name) for name in DRUGS.names)
        fact.flags.append("denial_names_drug" if named else "denial")
        return ""
    for said in p.drug_names:
        if not contains(fact.quote, said):
            return "drug_name_not_in_quote"
        if DRUGS.is_generic_term(said):
            continue
        match = DRUGS.match(said)
        fact.drugs.append(match)
        if match.how == "possible":
            fact.flags.append("possible_drug")
        elif match.how == "unrecognized":
            fact.flags.append("unrecognized_drug")
    if fact.drugs and has_negative(fact.quote):
        fact.flags.append("negative_in_quote")      # "he stopped taking Eliquis"
    if not fact.drugs:
        fact.drugs.append(DrugMatch(fact.quote, None, None, "unknown", "generic"))
        fact.flags.append("generic_drug")
    return ""


_READERS = {
    "text": _read_text, "name": _read_name, "id_number": _read_id, "sex": _read_sex, "date": _read_date,
    "bp": _read_bp, "number": _read_number, "duration": _read_number,
    "yesno": _read_yesno, "time": _read_time, "drugs": _read_drugs,
}


# --------------------------------------------------------------- readback
def readback(fact: Fact, ems_turns: list[Turn]) -> tuple[str, str]:
    """Was this ID read back by the clerk, and did it match? Code compares every digit.

    Returns ("verified" | "mismatch" | "none", detail). A "Yep" to a wrong readback is a
    mismatch, not a confirmation.
    """
    later = [t for t in ems_turns if t.index > fact.turn]
    for i, turn in enumerate(later):
        if turn.speaker != "clerk" or not re.search(r"\bread(?:ing)?\s+back\b|\breadback\b",
                                                    normalize(turn.text)):
            continue
        if fact.field == "patient_name":
            if contains(turn.text, fact.answer or ""):
                return "verified", turn.text
            continue
        read = digits(turn.text)
        said = digits(fact.answer or "")
        if len(read) < 8:
            continue
        code = re.sub(r"\d", "", fact.answer or "")
        if code and not contains(turn.text, code):
            read += "?"             # digits match but the version code was not read back
        reply = next((t.text for t in later[i + 1:] if t.speaker == "paramedic"), "")
        yes = bool(re.search(r"\b(yes|yep|yeah|yup|correct|right|affirmative)\b",
                             normalize(reply)))
        if read == said and yes:
            return "verified", turn.text
        if read != said:
            detail = f"Said {_group(said)}, read back {_group(read)}"
            return "mismatch", detail + (
                f", and the paramedic answered “{reply.strip(' .')}”" if yes else "")
    return "none", ""


def _group(number: str) -> str:
    return f"{number[:4]} {number[4:7]} {number[7:]}" if len(number) == 10 else number
