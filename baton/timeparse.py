"""Turn the time words a person said into a clock time.

The model only points at the words ("twenty to two"). This module does the arithmetic,
so a time can reach the card only if someone actually said it. Vague words ("around
lunch") do not parse; the witness line asks a follow-up instead.

English and Spanish only. Anything else returns None and is shown as said.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .textutil import has_hedge, normalize

HOURS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7,
    "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12,
}
MINUTES = {
    "oh five": 5, "five": 5, "ten": 10, "quarter": 15, "fifteen": 15, "twenty": 20,
    "twenty five": 25, "half": 30, "thirty": 30, "thirty five": 35, "forty": 40,
    "forty five": 45, "fifty": 50, "fifty five": 55,
    "cinco": 5, "diez": 10, "cuarto": 15, "quince": 15, "veinte": 20, "veinticinco": 25,
    "media": 30,
}


_ES_HOURS = [h for h in HOURS if h in
             ("una", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve",
              "diez", "once", "doce")]


def _alt(words) -> str:
    return "|".join(sorted((re.escape(w) for w in words), key=len, reverse=True))


_H = rf"(?P<h>\d{{1,2}}|{_alt(HOURS)})"
_M = rf"(?P<m>\d{{1,2}}|{_alt(MINUTES)})"
_AMPM = r"(?P<ap>a\.?\s?m\b\.?|p\.?\s?m\b\.?)"

# Ordered: the first pattern that matches wins.
_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("clock", re.compile(rf"\b(?P<h>\d{{1,2}})[:h](?P<m>\d{{2}})\s*{_AMPM}?")),
    # "the noon news" names a programme, not a time.
    ("noon", re.compile(r"\b(?:noon|midday|mediod[ií]a)\b(?!\s+(?:news|show|hour|meal))")),
    ("midnight", re.compile(r"\b(?:midnight|medianoche)\b(?!\s+(?:news|show|snack))")),
    ("past", re.compile(rf"\b{_M}\s+(?:past|after)\s+{_H}\b")),
    ("to", re.compile(rf"\b{_M}\s+(?:to|till|til|before|of)\s+{_H}\b")),
    ("es", re.compile(rf"\blas?\s+(?P<h>{_alt(_ES_HOURS)}|\d{{1,2}})"
                      rf"(?:\s+y\s+(?P<m>{_alt(MINUTES)}|\d{{1,2}}))?"
                      rf"(?:\s+menos\s+(?P<less>{_alt(MINUTES)}|\d{{1,2}}))?\b")),
    ("spoken", re.compile(rf"\b{_H}\s+{_M}\b(?!\s*(?:mg|milligram|kilo|pound|percent))")),
    ("oclock", re.compile(rf"\b{_H}\s*o\s?'?\s?clock\b")),
    ("hour_ap", re.compile(rf"\b{_H}\s*{_AMPM}")),
    ("bare", re.compile(
        rf"\b(?:at|around|about|by|after|before|since|near|approximately|like)\s+{_H}\b"
        r"(?!\s*(?:minutes?|mins?|hours?|hrs?|days?|weeks?|months?|years?|%|percent))")),
    ("alone", re.compile(rf"^(?:around|about|maybe|at)?\s*{_H}(?:\s*ish|-ish)?$")),
]
_RELATIVE = re.compile(
    r"\b(?P<n>\d+|an?|one|two|three|four|five|ten|fifteen|twenty|thirty|forty|half an?|"
    r"una?|dos|tres|cinco|diez|quince|veinte|treinta|media)\s+"
    r"(?P<u>minutes?|mins?|hours?|hrs?|minutos?|horas?)\s+ago\b|"
    r"\bhace\s+(?P<n2>\d+|una?|dos|tres|cinco|diez|quince|veinte|treinta|media)\s+"
    r"(?P<u2>minutos?|horas?)\b")

# "mañana" alone means "tomorrow" and "tarde" alone means "late", so only the phrases count.
_AM = ["morning", "breakfast", "de la mañana", "por la mañana", "esta mañana", "madrugada",
       "desayuno"]
_PM = ["afternoon", "evening", "tonight", "supper", "dinner", "de la tarde", "por la tarde",
       "esta tarde", "cena"]
_NIGHT = ["night", "last night", "overnight", "noche", "anoche"]
_LUNCH = ["lunch", "lunchtime", "almuerzo"]
_YESTERDAY = ["yesterday", "ayer"]
_LAST_NIGHT = ["last night", "anoche"]


@dataclass
class ParsedTime:
    when: datetime
    approx: bool
    notes: list[str] = field(default_factory=list)


def _has_any(text: str, words: list[str]) -> bool:
    return any(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", text) for w in words)


def _sentence_with(phrase: str, context: str) -> str:
    """The sentence of `context` that holds `phrase` (or the whole context)."""
    for sentence in re.split(r"(?<=[.!?])\s+", context):
        if phrase in sentence:
            return sentence
    return context


def _period(text: str) -> str | None:
    """Which part of the day the words point to, or None if they say nothing or disagree."""
    cues = {name for name, words in (("am", _AM), ("pm", _PM), ("night", _NIGHT),
                                     ("lunch", _LUNCH)) if _has_any(text, words)}
    if cues == {"pm", "night"}:
        return "evening"        # "with supper, so last night"
    if cues == {"am", "night"}:
        return "am"             # "three in the morning, last night"
    return cues.pop() if len(cues) == 1 else None


def _to_24h(hour: int, ap: str | None, period: str | None) -> int | None:
    """Resolve a 12-hour value; None if morning or evening can't be told from the words."""
    if hour > 12 or hour == 0:
        return hour
    if ap:
        return hour % 12 + (12 if ap.startswith("p") else 0)
    if period == "am":
        return hour % 12
    if period == "pm":
        return hour % 12 + 12
    if period == "night":  # "11 at night" is 23:00, "3 at night" is 03:00
        return hour % 12 + (12 if 6 <= hour <= 11 else 0)
    if period == "evening":
        return 0 if hour == 12 else hour + 12
    if period == "lunch":
        return hour % 12 + (0 if hour == 11 else 12)
    return None


def _match(phrase: str):
    for name, pattern in _PATTERNS:
        m = pattern.search(phrase)
        if m:
            return name, m
    return None, None


def _word_value(word: str | None, table: dict[str, int]) -> int | None:
    if word is None:
        return None
    word = word.strip()
    return int(word) if word.isdigit() else table.get(word.replace("-", " "))


_VAGUE_BEFORE = re.compile(r"\b(?:after|before|by|since|until|till|past)\s+(?:the\s+)?$")


def parse_time(phrase: str, context: str, now: datetime, clock_24h: bool = False
               ) -> ParsedTime | None:
    """Parse `phrase` (words copied from a quote) into a datetime no later than `now`.

    `context` is the quote it came from plus earlier answers on the same question; it
    supplies cues such as "this morning" or "last night". `clock_24h` is for paramedics,
    who give digital times on a 24-hour clock.
    """
    p, ctx = normalize(phrase), normalize(context or phrase)
    if not p:
        return None
    sentence = _sentence_with(p, ctx)
    approx = has_hedge(p) or has_hedge(sentence)

    rel = _RELATIVE.search(p)
    if rel:
        n, unit = rel.group("n") or rel.group("n2"), rel.group("u") or rel.group("u2")
        value = 0.5 if n.startswith(("half", "media")) else (
            1 if n in ("a", "an", "una", "un") else _word_value(n, {**MINUTES, **HOURS}))
        if value is None:
            return None
        delta = timedelta(hours=value) if unit.startswith(("h",)) else timedelta(minutes=value)
        return ParsedTime((now - delta).replace(second=0, microsecond=0), True,
                          [f"worked out from '{phrase.strip()}'"])

    name, m = _match(p)
    if m is None:
        return None
    if name == "noon":
        hour, minute, ap = 12, 0, "pm"
    elif name == "midnight":
        hour, minute, ap = 0, 0, None
    else:
        groups = m.groupdict()
        hour = _word_value(groups["h"], HOURS)
        minute = _word_value(groups.get("m"), MINUTES) or 0
        less = _word_value(groups.get("less"), MINUTES)
        if hour is None or hour > 23 or minute > 59:
            return None
        if name == "to" or less:
            minute = 60 - (less or minute)
            hour = (hour - 1) if hour > 1 else 12
            minute, hour = (0, hour + 1) if minute == 60 else (minute, hour)
        after = re.match(rf"\s*{_AMPM}", p[m.end():])
        ap = groups.get("ap") or (after.group("ap") if after else None)
        ap = ap.replace(".", "").replace(" ", "") if ap else None
        if name == "clock" and clock_24h and ap is None:
            ap = "am" if hour < 12 else ("pm" if hour == 12 else None)
        if groups["h"].startswith("0") and len(groups["h"]) == 2 and ap is None:
            ap = "am"  # "07:00" on a 24-hour clock

    if _VAGUE_BEFORE.search(p[:m.start()]):
        approx = True           # "after noon" is not noon
    period = _period(sentence) or _period(ctx)
    hour24 = _to_24h(hour, ap, period)
    notes: list[str] = []
    candidates = [hour24] if hour24 is not None else [hour % 12, hour % 12 + 12]
    options = []
    for h in candidates:
        when = now.replace(hour=h, minute=minute, second=0, microsecond=0)
        if when > now + timedelta(minutes=5):
            when -= timedelta(days=1)
        options.append(when)
    when = max(options)
    if hour24 is None:
        notes.append(f"am/pm not said; read as the most recent {when:%H:%M}")
    if _has_any(ctx, _YESTERDAY) and when.date() == now.date():
        when -= timedelta(days=1)
    if _has_any(ctx, _LAST_NIGHT) and when.hour >= 18 and when.date() == now.date():
        when -= timedelta(days=1)
    return ParsedTime(when, approx, notes)


def find_time_mentions(text: str) -> list[str]:
    """Every clock time or relative time mentioned in `text` (used by the message guard)."""
    t = normalize(text)
    found = [m.group(0) for m in _RELATIVE.finditer(t)]
    for name, pattern in _PATTERNS:
        if name != "alone":
            found += [m.group(0) for m in pattern.finditer(t)]
    return found
