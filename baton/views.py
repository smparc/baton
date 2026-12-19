"""Each team's own view of the case. The model arranges it; code guards it.

The model reads the card and picks, for each team, which facts go first, which follow, and
which approved next steps apply. It returns only keys, never words, so it cannot add a
claim to anyone's screen. Then code makes sure that:
  1. every fact the protocol says a team must see is there,
  2. nothing that needs attention is hidden from a team it concerns,
  3. private fields (health card, date of birth, family phone) stay with the teams allowed them,
  4. a next step appears only while it is true.
If the model fails, every team gets the standard view from the protocol.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .card import Card, FieldView
from .checks import has_negative
from .core import Layout, Protocol, TeamLayout

MAX_FIRST, MAX_STEPS = 3, 3

SYSTEM = """\
You arrange what each hospital team sees on its own screen while a stroke patient is on the \
way. You get the facts on the case card, what each team is there to do, and a list of approved \
next steps. Each team should see what it needs for this patient and nothing that slows it down. \
The whole-team screen shows everything, so leaving a fact out of one team's view is fine.

For each team, return:
- first: one to three field keys the team needs before anything else, most important first.
- then: other field keys that help this team do its job, most useful first. Leave out the rest.
- steps: up to three step keys from that team's list, most urgent first. Only the ones that fit \
what was said. None is a fine answer.

Rules:
1. Use only the keys you are given. You choose and order; you never write words.
2. Go by what was actually said, not by the field's name. "Broke out in hives from the dye at a \
CT scan" is the first thing CT needs. "No allergies" can wait. "No IV yet" matters more to the \
ED than "18 gauge, working well".
3. Put facts marked CHECK near the top for the teams they affect.
4. Return every team once."""


@dataclass
class TeamView:
    """What one team's screen shows, after the checks."""

    first: list[str]
    then: list[str]
    steps: list[str]                # step keys, all true right now
    arranged: bool                  # False = the standard view
    put_back: list[str] = field(default_factory=list)   # facts the model left out, code restored


# ------------------------------------------------------------------ asking the model
def arrange(llm, protocol: Protocol, card: Card, context: dict) -> Layout:
    return llm.ask(SYSTEM, layout_request(protocol, card, context), Layout)


def layout_request(protocol: Protocol, card: Card, context: dict) -> str:
    facts = []
    for view in card.views():
        if view.status == "missing" and not view.critical:
            continue
        said = "; ".join(f"“{f.said_text}”" for f in view.facts) or "nobody has said"
        check = " CHECK" if view.needs_attention else ""
        facts.append(f"- {view.key} ({view.label}, {view.status}{check}): {view.display} | said: {said}")
    teams = []
    for key, team in protocol.teams.items():
        steps = [f"    - {s}: {protocol.steps[s].text}" for s in open_steps(protocol, card, context, key)]
        teams.append(f"- {key} ({protocol.roles[key]}): {team.job}\n  steps offered:\n"
                     + ("\n".join(steps) or "    (none)"))
    return "Facts on the card:\n" + "\n".join(facts) + "\n\nTeams:\n" + "\n".join(teams)


# ------------------------------------------------------------------ next steps
def _true(condition: str, protocol: Protocol, card: Card, context: dict) -> bool:
    """Is a step's `when` rule met? Code answers from the card; the model is not asked."""
    kind, _, key = condition.partition(":")
    if kind in ("callback", "emergency", "interpreter"):
        return bool(context.get(kind))
    v = card.view(protocol[key])
    shown = [f for f in v.facts if f.informative]
    return {
        "known": lambda: bool(shown),
        "missing": lambda: v.status in ("missing", "unknown"),
        "conflict": lambda: v.status == "conflict",
        "unconfirmed": lambda: bool(shown) and v.status not in ("confirmed", "conflict"),
        "estimate": lambda: bool(shown) and shown[0].certainty != "certain",
        "has_no": lambda: any(has_negative(f.said_text) for f in shown),
        "verified": lambda: v.readback == "verified",
        "mismatch": lambda: v.readback == "mismatch",
        "named": lambda: any(d.how in ("exact", "spelled") for d in card.named_drugs()),
        "unnamed": lambda: bool(shown) and not any(f.negated for f in shown) and not any(
            d.how in ("exact", "spelled") for d in card.named_drugs()),
        "anticoagulant": lambda: any(d.cls == "anticoagulant" for d in card.named_drugs()),
    }[kind]()


def open_steps(protocol: Protocol, card: Card, context: dict, team: str) -> list[str]:
    return [key for key, s in protocol.steps.items()
            if team in s.teams and all(_true(c, protocol, card, context) for c in s.when)]


# ------------------------------------------------------------------ checking the answer
def allowed(protocol: Protocol, key: str, team: str) -> bool:
    fdef = protocol.get(key)
    return fdef is not None and (not fdef.private or team in fdef.roles)


def team_view(protocol: Protocol, card: Card, context: dict, team: str,
              proposed: TeamLayout | None) -> TeamView:
    """The final view for one team. `proposed` is None when there is no usable arrangement."""
    views: dict[str, FieldView] = {v.key: v for v in card.views()}
    must = protocol.teams[team].must_show

    def worth_showing(key: str) -> bool:
        if views[key].status != "missing":
            return True
        # An expected fact shows as "not known yet", unless it doesn't apply to this patient
        # (the last dose matters only for an anticoagulant).
        return key in must and (not protocol[key].critical_if or views[key].critical)

    standard = must + [f.key for f in protocol.fields if team in f.roles and f.key not in must]
    first = proposed.first if proposed else standard[:MAX_FIRST]
    then = proposed.then if proposed else standard[MAX_FIRST:]
    seen: set[str] = set()

    def keep(keys: list[str]) -> list[str]:
        out = []
        for key in keys:
            if key not in seen and allowed(protocol, key, team) and worth_showing(key):
                seen.add(key)
                out.append(key)
        return out

    first = keep(first)
    first, spill = first[:MAX_FIRST], first[MAX_FIRST:]
    then = spill + keep(then)
    required = must + [k for k, v in views.items() if v.needs_attention and team in v.roles]
    added = keep(required)
    put_back = [k for k in added if proposed and (views[k].status != "missing" or views[k].critical)]

    steps = open_steps(protocol, card, context, team)
    always = [s for s in steps if protocol.steps[s].always]
    chosen = [s for s in (proposed.steps if proposed else steps) if s in steps]
    steps = list(dict.fromkeys(always + chosen))[:max(MAX_STEPS, len(always))]
    return TeamView(first, then + added, steps, proposed is not None, put_back)


def team_views(protocol: Protocol, card: Card, context: dict,
               layout: Layout | None) -> dict[str, TeamView]:
    proposed = {t.team: t for t in layout.teams} if layout else {}
    return {team: team_view(protocol, card, context, team, proposed.get(team))
            for team in protocol.teams}
