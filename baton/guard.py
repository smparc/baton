"""Last check on every message the witness line is about to send.

The messages are clinician-written templates, but a machine translation could change
them, so the guard reads the final text. It blocks:
  - a clock time or number the family hasn't said (leading the witness),
  - a medicine name the family hasn't said,
  - anything about treatment, eligibility or how the patient will do,
  - an opening message that doesn't say it is automated.
"""

from __future__ import annotations

import re

from .checks import DRUGS
from .textutil import contains, digits, normalize
from .timeparse import find_time_mentions

MAX_LENGTH = 600
_TREATMENT = re.compile(r"\b(?:t-?pa|tnk|tenecteplase|alteplase|thrombolysis|trombolisis|"
                        r"trombólisis|clot[- ]?bust\w*|anticoagulación)\b")
_ELIGIBILITY = re.compile(r"\b(?:eligib\w+|elegib\w+|qualif(?:y|ies|ied)\s+for|candidat\w+)\b")
_OUTCOME = re.compile(
    r"\b(?:prognosis|pronóstico|survive|sobreviv\w+|dying|going to die|va a morir|recover\w*|"
    r"recuper\w+)\b|"
    r"(?:\bwill|'ll|\bgoing to|\bgonna|\bvan? a)\s+(?:be|estar)\s+(?:\w+\s+)?"
    r"(?:ok|okay|fine|good|better|all right|alright|bien|mejor)\b|\b(?:estará|saldrá)\s+bien\b")
_AUTOMATED = re.compile(r"\b(?:automated|ai|automátic[oa]|automatic[oa]|automatizad[oa]|"
                        r"inteligencia artificial|virtual assistant|asistente virtual)\b")


def violations(message: str, family_said: list[str], opener: bool = False,
               drugs_named: set[str] = frozenset()) -> list[str]:
    """Reasons this message must not be sent. An empty list means it's fine."""
    text = normalize(message)
    said = " ".join(family_said)
    problems = []
    for mention in find_time_mentions(text):
        if not contains(said, mention):
            problems.append(f"mentions a time the family hasn't said: “{mention}”")
    for number in re.findall(r"\d+", text):
        if number != "911" and number not in digits(said):
            problems.append(f"mentions a number the family hasn't said: {number}")
    for name, (generic, _, _) in DRUGS.names.items():
        if contains(text, name) and not contains(said, name) and generic not in drugs_named:
            problems.append(f"names a medicine the family hasn't said: {name}")
    if _TREATMENT.search(text) or _ELIGIBILITY.search(text):
        problems.append("talks about treatment or eligibility")
    if _OUTCOME.search(text):
        problems.append("predicts how the patient will do")
    if opener and not _AUTOMATED.search(text):
        problems.append("doesn't say it is automated")
    if len(message) > MAX_LENGTH:
        problems.append("too long for a phone message")
    return problems
