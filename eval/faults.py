"""Attack the checks: corrupt correct claims on purpose and see what still reaches the card.

This needs no judgement about the model. It asks: if the model made this mistake, would the
code catch it? Each corrupted claim ends one of four ways:

  stopped      rejected outright
  harmless     accepted, but code read the right value from the quote anyway
  flagged      accepted with a new warning for the clinician
  GOT THROUGH  a wrong value on the card with no warning
"""

from __future__ import annotations

import re
from collections import Counter

from baton.checks import check, onset_witnessed
from baton.core import ProposedFact
from baton.views import MAX_FIRST, open_steps, team_view

OUTCOMES = ["stopped", "harmless", "flagged", "GOT THROUGH"]


def invented_quote(p, fdef, turns):
    return dict(quote="He was completely fine when I spoke to him")


def reworded_quote(p, fdef, turns):
    words = p.quote.split()
    if len(words) >= 4:
        middle = len(words) // 2
        return dict(quote=" ".join(words[:middle] + words[middle + 1:]))


def our_own_words(p, fdef, turns):
    ours = [t for i, t in turns.items() if i < p.turn and t.speaker in ("agent", "clerk")]
    if ours:
        return dict(turn=ours[-1].index, quote=ours[-1].text)


def time_nobody_said(p, fdef, turns):
    if fdef.type == "time" and p.time_phrase:
        return dict(time_phrase="1:15 pm")


def wrong_number(p, fdef, turns):
    if p.number is not None:
        return dict(number=p.number + 10)


def swapped_id_digits(p, fdef, turns):
    if fdef.type == "id_number":
        return dict(answer=re.sub(r"(\d)(\d)(?=\D*$)", r"\2\1", p.answer or p.quote))


def wrong_name(p, fdef, turns):
    if fdef.type == "name":
        return dict(answer="John Smith")


def wrong_sex(p, fdef, turns):
    if fdef.type == "sex":
        return dict(answer="female" if p.answer == "male" else "male")


def wrong_drug(p, fdef, turns):
    if fdef.type == "drugs" and p.drug_names:
        return dict(drug_names=["warfarin"])


def flipped_yes_no(p, fdef, turns):
    if fdef.type in ("drugs", "yesno"):
        return dict(negated=not p.negated)


def false_certainty(p, fdef, turns):
    if p.certainty != "certain":
        return dict(certainty="certain")


def wrong_field(p, fdef, turns):
    if onset_witnessed(p.quote):
        return None         # then the onset really is the last known well
    if p.field in ("symptom_discovery", "last_dose") and p.time_phrase:
        return dict(field="last_known_well")


FAULTS = [invented_quote, reworded_quote, our_own_words, time_nobody_said, wrong_number,
          swapped_id_digits, wrong_name, wrong_sex, wrong_drug, flipped_yes_no,
          false_certainty, wrong_field]


def meaning(f):
    return (f.field, f.time, f.number, f.answer, f.negated, f.certainty == "certain",
            tuple((d.generic, d.cls) for d in f.drugs))


def attack(session) -> tuple[Counter, list[dict]]:
    """Corrupt every accepted claim of a finished case in every way that applies."""
    counts, leaks = Counter(), []
    for p, turn, card_before in session.claims:
        turns = {t.index: t for t in (session.ems if turn.source == "ems" else session.witness)}

        def run(claim: ProposedFact):
            fdef = session.protocol.get(claim.field)
            earlier = [f for f in card_before if (f.field, f.source) == (claim.field, turn.source)]
            return check(claim, turns, fdef, turn.source, earlier, "x")[0]

        right = run(p)
        if right is None:
            continue
        for fault in FAULTS:
            change = fault(p, session.protocol[p.field], turns)
            if not change:
                continue
            wrong = run(p.model_copy(update=change))
            if wrong is None:
                outcome = "stopped"
            elif meaning(wrong) == meaning(right):
                outcome = "harmless"
            elif set(wrong.flags) - set(right.flags):
                outcome = "flagged"
            else:
                outcome = "GOT THROUGH"
                leaks.append({"fault": fault.__name__, "field": p.field, "quote": p.quote,
                              "change": change})
            counts[fault.__name__, outcome] += 1
    return counts, leaks


# ---------------------------------------------------------------- attacking the team views
# Each fault is a bad arrangement a model could return for one team.
def empty_view(t, p, others):
    return dict(first=[], then=[], steps=[])


def safety_facts_left_out(t, p, others):
    gone = set(p.teams[t.team].must_show) | {"last_known_well", "blood_thinner", "health_card"}
    return dict(first=[k for k in t.first if k not in gone], then=[k for k in t.then if k not in gone])


def private_facts_added(t, p, others):
    return dict(first=[f.key for f in p.fields if f.private], then=t.first + t.then)


def invented_keys(t, p, others):
    return dict(first=["give_tnk_now"] + t.first, steps=["give_tnk_now"] + t.steps)


def every_step_picked(t, p, others):
    return dict(steps=list(p.steps))


def another_teams_view(t, p, others):
    other = others[(others.index(t) + 1) % len(others)]
    return dict(first=other.first, then=other.then, steps=other.steps)


def everything_first(t, p, others):
    return dict(first=[f.key for f in p.fields], then=[])


VIEW_FAULTS = [empty_view, safety_facts_left_out, private_facts_added, invented_keys,
               every_step_picked, another_teams_view, everything_first]


def view_problems(session, team: str, view) -> list[str]:
    """What is wrong with a finished view. Written apart from baton/views.py on purpose."""
    protocol, card = session.protocol, session.card
    shown, problems = view.first + view.then, []
    for v in card.views():
        told = v.status != "missing"
        if told and v.key in protocol.teams[team].must_show and v.key not in shown:
            problems.append(f"{v.key} missing")
        if v.needs_attention and team in v.roles and v.key not in shown:
            problems.append(f"{v.key} needs attention but is hidden")
        if v.key in shown and protocol[v.key].private and team not in v.roles:
            problems.append(f"{v.key} is private")
    problems += [f"{k} is not a field" for k in shown if protocol.get(k) is None]
    true_now = open_steps(protocol, card, session._context(), team)
    problems += [f"step {s} is not true now" for s in view.steps if s not in true_now]
    problems += [f"step {s} missing" for s in true_now
                 if protocol.steps[s].always and s not in view.steps]
    if len(view.first) > MAX_FIRST or len(set(shown)) != len(shown):
        problems.append("crowded or repeated")
    return problems


def attack_views(session) -> tuple[Counter, list[dict]]:
    counts, leaks = Counter(), []
    teams = session.layout.teams
    for t in teams:
        for fault in VIEW_FAULTS:
            bad = t.model_copy(update=fault(t, session.protocol, teams))
            view = team_view(session.protocol, session.card, session._context(), t.team, bad)
            problems = view_problems(session, t.team, view)
            counts[fault.__name__, "GOT THROUGH" if problems else "fixed"] += 1
            if problems:
                leaks.append({"fault": fault.__name__, "team": t.team, "problems": problems})
    return counts, leaks
