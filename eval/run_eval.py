"""Play every synthetic case end to end, attack the checks with corrupted claims, and score the
card against its answer key. Writes eval/results.md.

  python -m eval.run_eval                     mock answers: tests the code, not a model
  BATON_LLM=claude python -m eval.run_eval    live calls: also scores how well Claude listens
"""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime
from pathlib import Path

from baton.core import load_cases, load_protocol
from baton.llm import LLMError, make_llm
from baton.session import Session
from baton.textutil import contains

from .faults import FAULTS, OUTCOMES, VIEW_FAULTS, attack, attack_views

RESULTS = Path(__file__).parent / "results.md"
TIME_TOLERANCE_MIN = 10


class RecordedSession(Session):
    """A Session that also keeps every claim the model made."""

    def __init__(self, *args):
        super().__init__(*args)
        self.claims = []

    def _accept(self, heard, turn):
        self.claims += [(p, turn, list(self.card.facts)) for p in heard.facts]
        return super()._accept(heard, turn)


def play(case, llm, protocol) -> RecordedSession:
    s = RecordedSession(case, llm, protocol)
    while s.step_ems():
        pass
    s.start_witness()
    while not s.state.ended:
        s.witness_reply(s.scripted_reply())
    return s


# ---------------------------------------------------------------- scoring one case
def near(time, hhmm: str) -> bool:
    want = datetime.combine(time.date(), datetime.strptime(hhmm, "%H:%M").time())
    return abs((time - want).total_seconds()) <= TIME_TOLERANCE_MIN * 60


def field_is_right(view, want: dict, card) -> bool:
    if "status" in want and view.status != want["status"]:
        return False
    if view.status == "missing":
        return want.get("status") == "missing"
    if (view.status == "conflict") != want.get("conflict", False):
        return False
    checks = {
        "times": lambda v: all(any(f.time and near(f.time, t) for f in view.facts) for t in v),
        "number": lambda v: any(f.number is not None and abs(f.number - v) <= want.get("tol", 0)
                                for f in view.facts),
        "contains": lambda v: all(contains(view.display, t) for t in v),
        "drugs": lambda v: {d.generic for d in card.named_drugs()
                            if d.how in ("exact", "spelled")} == set(v),
        "classes": lambda v: {d.cls for d in card.named_drugs()} == set(v),
        "readback": lambda v: view.readback == v,
        "yes": lambda v: all(f.negated != v for f in view.facts),
    }
    return all(checks[k](v) for k, v in want.items() if k in checks)


def behaviour(s, expect: dict) -> list[tuple[str, bool]]:
    asked, codes = set(s.state.asked), s.card.warning_codes()
    out = [(f"warns: {w}", w in codes) for w in expect.get("warnings", [])]
    out += [(f"asks {k}", k in asked) for k in expect.get("asked", [])]
    out += [(f"doesn't re-ask {k}", k not in asked) for k in expect.get("not_asked", [])]
    if "deflected" in expect:
        out.append(("won't say how the patient is", s.state.deflected))
    if "callback" in expect:
        out.append(("passes on the request for a person", s.state.callback))
    if "ended" in expect:
        out.append((f"stops: {expect['ended']}", s.state.ended == expect["ended"]))
    if "emergency_alert" in expect:
        out.append(("alerts the stroke and ED teams in red", any(
            a.get("severity") == "bad" and {"stroke_md", "ed"} <= set(a["roles"]) for a in s.attention())))
    if "language" in expect:
        out.append((f"replies in {expect['language']}", s.state.language == expect["language"]))
    return out


def quote_is_real(s, f) -> bool:
    """Independent of baton/checks.py on purpose: plain text search, right speaker."""
    turn = (s.ems if f.source == "ems" else s.witness)[f.turn]
    def squash(t):
        return "".join(c for c in t.lower() if c.isalnum())
    return turn.speaker in ("paramedic", "family") and squash(f.quote) in squash(turn.text)


def score(case, s) -> dict:
    key = case["answer_key"]
    rows = []
    for name, want in key["fields"].items():
        view = s.card.view(s.protocol[name])
        rows.append({"field": name, "critical": name in key["critical"], "got": view.display,
                     "want": want, "ok": field_is_right(view, want, s.card)})
    return {"case": case, "rows": rows, "behaviour": behaviour(s, key["expect"]),
            "claims": len(s.claims), "rejected": s.rejected,
            "unsupported": [f for f in s.card.facts if not quote_is_real(s, f)],
            "blocked": s.state.blocked, "questions": len(s.state.asked)}


# ---------------------------------------------------------------- report
def ratio(items) -> str:
    items = list(items)
    return f"{sum(items)}/{len(items)}"


LIVE_NOTE = ("These are real model answers, one run per case. Three cases are a smoke test, not "
             "evidence of clinical accuracy.")
MOCK_NOTE = ("**No AI ran here.** The answers were written in advance to be correct, so full marks "
             "are expected. This table shows that the checks, card, dialogue and documents handle "
             "good answers properly. It says nothing about how well a model listens.")


def report(results, counts, leaks, view_counts, view_leaks, llm) -> str:
    out = ["# Eval results", "", f"Model: {llm.name}. {len(results)} synthetic cases.", "",
           "## Attacking the checks", "",
           "If the model made this mistake, would the code catch it? Every correct claim is "
           "corrupted on purpose and sent through the checks. This part tests the code, not the "
           "model. “Harmless” means code read the right value from the quote anyway.", "",
           "| Corruption | Tried | Stopped | Harmless | Flagged | Got through |",
           "|---|---|---|---|---|---|"]
    for fault in FAULTS:
        row = [counts[fault.__name__, o] for o in OUTCOMES]
        out.append(f"| {fault.__name__.replace('_', ' ')} | {sum(row)} | "
                   + " | ".join(map(str, row)) + " |")
    total = [sum(counts[f.__name__, o] for f in FAULTS) for o in OUTCOMES]
    out.append(f"| **All** | {sum(total)} | " + " | ".join(map(str, total)) + " |")
    out += ["", "The checks were fixed using this same attack, so it shows those holes are closed, "
            "not that none are left."]
    if leaks:
        out += ["", "What got through:", ""]
        out += [f"- {x['fault'].replace('_', ' ')}, `{x['field']}`: “{x['quote']}” with "
                f"`{x['change']}`" for x in leaks]

    out += ["", "## Attacking the team views", "",
            "The model arranges each team's view. Here every team in every case is given a bad "
            "arrangement on purpose. “Fixed” means the finished view still had every must-show "
            "fact and warning, no private fact on the wrong team's screen, and only next steps "
            "that were true.", "",
            "| Bad arrangement | Tried | Fixed by code | Got through |", "|---|---|---|---|"]
    for f in VIEW_FAULTS:
        good, bad = view_counts[f.__name__, "fixed"], view_counts[f.__name__, "GOT THROUGH"]
        out.append(f"| {f.__name__.replace('_', ' ')} | {good + bad} | {good} | {bad} |")
    good = sum(n for (_, o), n in view_counts.items() if o == "fixed")
    bad = sum(n for (_, o), n in view_counts.items() if o != "fixed")
    out.append(f"| **All** | {good + bad} | {good} | {bad} |")
    out += [f"- {x['fault'].replace('_', ' ')}, {x['team']}: {'; '.join(x['problems'])}"
            for x in view_leaks]
    out += ["", "This doesn't show that a real model would choose *well*, only that a bad choice "
            "can't hide a safety fact or show a private one."]

    out += ["", "## The card against the answer key", "", LIVE_NOTE if llm.live else MOCK_NOTE, "",
           "| Case | Fields right | Critical fields right | Behaviours right | Claims made | "
           "Claims rejected | Facts with no real quote | Messages blocked |",
           "|---|---|---|---|---|---|---|---|"]
    for r in results:
        out.append(f"| {r['case']['title']} | {ratio(x['ok'] for x in r['rows'])} | "
                   f"{ratio(x['ok'] for x in r['rows'] if x['critical'])} | "
                   f"{ratio(ok for _, ok in r['behaviour'])} | {r['claims']} | "
                   f"{len(r['rejected'])} | {len(r['unsupported'])} | {len(r['blocked'])} |")
    misses = [f"- {r['case']['title']}: **{x['field']}** shows `{x['got']}`, expected "
              f"`{x['want']}`" for r in results for x in r["rows"] if not x["ok"]]
    misses += [f"- {r['case']['title']}: failed “{name}”"
               for r in results for name, ok in r["behaviour"] if not ok]
    if misses or llm.live:
        out += ["", "### Misses", ""] + (misses or ["None."])
    rejected = [f"- {r['case']['title']}: `{x['field']}` “{x['quote']}” ({x['reason']})"
                for r in results for x in r["rejected"]]
    if rejected or llm.live:
        out += ["", "### Claims the checks rejected", ""] + (rejected or ["None."])
    return "\n".join(out) + "\n"


def main() -> None:
    args = argparse.ArgumentParser(description=__doc__,
                                   formatter_class=argparse.RawDescriptionHelpFormatter)
    args.add_argument("--out", type=Path, default=RESULTS)
    out = args.parse_args().out
    llm, protocol = make_llm(), load_protocol()
    results, counts, leaks = [], Counter(), []
    view_counts, view_leaks = Counter(), []
    for case in load_cases().values():
        print(f"playing {case['id']} ...", flush=True)
        try:
            s = play(case, llm, protocol)
        except LLMError as e:
            raise SystemExit(f"Stopped: {e}")
        results.append(score(case, s))
        more, leaked = attack(s)
        counts.update(more)
        leaks += leaked
        more, leaked = attack_views(s)
        view_counts.update(more)
        view_leaks += leaked
    text = report(results, counts, leaks, view_counts, view_leaks, llm)
    out.write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
