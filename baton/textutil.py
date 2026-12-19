"""Small text helpers shared by the checks. English and Spanish only."""

from __future__ import annotations

import re
import unicodedata

_QUOTES = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
                         "\u2013": "-", "\u2014": "-", "\u00a0": " "})


def normalize(text: str) -> str:
    """Lowercase, straighten quotes and dashes, collapse whitespace."""
    text = unicodedata.normalize("NFKC", text or "").translate(_QUOTES)
    return re.sub(r"\s+", " ", text).strip().lower()


def loose(text: str) -> str:
    """normalize() and also drop punctuation, for comparing a quote with its source."""
    text = re.sub(r"[^\w\s]", " ", normalize(text))
    return re.sub(r"\s+", " ", text).strip()


def contains(haystack: str, needle: str) -> bool:
    """True if `needle` appears in `haystack`, ignoring case, spacing and punctuation."""
    n = loose(needle)
    return bool(n) and f" {n} " in f" {loose(haystack)} "


def digits(text: str) -> str:
    return re.sub(r"\D", "", text or "")


NUMBER_WORDS = {
    # English
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
    "eighteen": 18, "nineteen": 19, "twenty": 20, "twenty five": 25, "thirty": 30,
    "thirty five": 35, "forty": 40, "forty five": 45, "fifty": 50, "sixty": 60,
    "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100, "a hundred": 100,
    # Spanish
    "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6,
    "siete": 7, "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12,
    "trece": 13, "catorce": 14, "quince": 15, "dieciséis": 16, "veinte": 20,
    "veinticinco": 25, "treinta": 30, "cuarenta": 40, "cincuenta": 50,
    "sesenta": 60, "setenta": 70, "ochenta": 80, "noventa": 90, "cien": 100,
}


def numbers_in(text: str) -> set[float]:
    """Every number a person said in `text`, as digits or as a number word."""
    t = normalize(text).replace("-", " ")
    found = {float(x) for x in re.findall(r"\d+(?:\.\d+)?", t)}
    for word, value in NUMBER_WORDS.items():
        if re.search(rf"\b{word}\b", t):
            found.add(float(value))
    if re.search(r"\b(half an hour|media hora)\b", t):
        found |= {0.5, 30.0}
    elif re.search(r"\b(an hour|una hora)\b", t):
        found |= {1.0, 60.0}
    return found


HEDGES = [
    # English
    "around", "about", "approximately", "roughly", "maybe", "probably", "i think",
    "i guess", "not sure", "or so", "ish", "sometime", "something like", "thinks", "believes",
    "might", "could be", "possibly", "perhaps", "unsure",
    # Spanish
    "como", "más o menos", "creo", "tal vez", "quizás", "aproximadamente", "por ahí",
    "unos", "unas", "cree", "a lo mejor", "puede ser",
]

# Words that can carry a "no". A denial has to contain one.
NEGATIVES = ["no", "not", "never", "none", "nothing", "without", "stopped", "quit", "off",
             "nunca", "nada", "ningún", "ninguno", "ninguna", "sin", "dejó", "tampoco"]


def has_negative(text: str) -> bool:
    t = normalize(text)
    return "n't" in t or any(re.search(rf"(?<!\w){w}(?!\w)", t) for w in NEGATIVES)


def has_hedge(text: str) -> bool:
    t = normalize(text)
    return any(re.search(rf"(?<!\w){re.escape(h)}(?!\w)", t) for h in HEDGES) or "-ish" in t
