"""One case, from the ambulance call to the patient's arrival.

The order of work for every new turn: the model proposes facts, code checks them, the card
updates, and the roles that care about a changed field are notified. Once the call ends, and
after each reply that changes the card, the model rearranges each team's view.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from .card import SOURCE_NAME, Card, FieldView
from .checks import check
from .core import Extraction, Fact, Layout, Protocol, Turn
from .documents import ct_requisition, telestroke_packet
from .extract import LANGUAGES, extract, translate
from .guard import violations
from .llm import LLMError
from .textutil import normalize
from .views import arrange, team_views
from .witness import NextMessage, WitnessState, decide, template, wording

LANGUAGE_NAMES = {"spanish": "es", "español": "es", "french": "fr", "portuguese": "pt",
                  "mandarin": "zh", "chinese": "zh", "punjabi": "pa", "arabic": "ar",
                  "vietnamese": "vi", "korean": "ko", "hindi": "hi", "urdu": "ur",
                  "farsi": "fa", "persian": "fa", "polish": "pl"}
REPLY_SECONDS, SEND_SECONDS = 20, 5      # the demo clock; a real call would use real time


class Session:
    def __init__(self, case: dict, llm, protocol: Protocol):
        self.case, self.llm, self.protocol = case, llm, protocol
        self.ems = [Turn("ems", i, who, text, self._clock(hms))
                    for i, (hms, who, text) in enumerate(case["ems"]["turns"])]
        self.shown = 0
        self.witness: list[Turn] = []
        self.state = WitnessState()
        self.card = Card(protocol)
        self.events: list[dict] = []
        self.rejected: list[dict] = []
        self.layout: Layout | None = None       # how the model arranged the teams' views
        self.now = self.ems[0].at
        self._last_seen: dict[str, tuple] = {}
        self._translations: dict[tuple[str, str], str] = {}

    def _clock(self, hms: str) -> datetime:
        t = datetime.strptime(str(hms), "%H:%M:%S").time()
        return datetime.combine(self.case["date"], t)

    # ------------------------------------------------------------ the paramedic's call
    def step_ems(self) -> bool:
        """Play the next turn of the ambulance call. Returns False when the call is over."""
        if self.shown >= len(self.ems):
            return False
        turn = self.ems[self.shown]
        heard = None
        if turn.speaker == "paramedic":     # ask first, so a failed call changes nothing
            heard = extract(self.llm, self.protocol, self.ems[: self.shown + 1], turn)
        self.shown += 1
        self.now = turn.at
        self.card.call_over = self.shown == len(self.ems)
        self.card.ems_turns.append(turn)
        if self.shown == 1:
            self._event("Code stroke card opened and shared with every role.",
                        list(self.protocol.roles))
        if heard:
            self._accept(heard, turn)
        else:
            self._notify_changes()
        if self.card.call_over:
            self._arrange()
        return True

    # ------------------------------------------------------------ the family
    def start_witness(self) -> None:
        if self.witness:
            return
        self.now = max(self.now, self._clock(self.case["witness"]["starts_at"]))
        self.state.language = self._language_on_card() or "en"
        who = self.case["witness"]
        self._event(f"Witness line contacting {who['name']} ({who['relation']}).",
                    ["stroke_md", "ed"])
        if self.state.language != "en":
            self._event(f"Conversation running in {LANGUAGES[self.state.language]} by machine "
                        "translation. Book an interpreter for arrival.", ["ed", "registration"])
        self._send(NextMessage([], "opener"))

    def witness_reply(self, text: str) -> None:
        if not self.witness or self.state.ended:
            raise LLMError("The conversation isn't open.")
        turn = Turn("witness", len(self.witness), "family", text.strip(),
                    self.now + timedelta(seconds=REPLY_SECONDS))
        last = self.witness[-1]
        heard = extract(self.llm, self.protocol, self.witness + [turn], turn,
                        asked=self.state.pending, asked_text=last.english or last.text)
        turn.english = heard.flags.message_translation
        self.witness.append(turn)
        self.now = turn.at
        new = self._accept(heard, turn)
        if new:
            self._arrange()

        spoken = heard.flags.language.lower()[:2]
        if spoken != self.state.language and spoken in LANGUAGES and len(text.split()) >= 3:
            self.state.language = spoken
        had_callback = self.state.callback
        message = decide(self.protocol, self.card, self.state, heard.flags, new)
        if self.state.callback and not had_callback:
            self._event(f"{self.case['witness']['name']} asked to speak with a person. "
                        "Call them back.", ["stroke_md", "ed"], warn=True)
        if heard.flags.new_emergency and not self.state.emergency:
            self.state.emergency = turn.english or turn.text
            self._event(f"{self.case['witness']['name']} reported a new emergency. Baton told them "
                        "to call 911 and stopped texting. Call them now.", ["stroke_md", "ed"], warn=True)
        self._send(message)

    def scripted_reply(self) -> str | None:
        """What the synthetic family member says to the current question (demo and eval)."""
        if not self.state.pending:
            return None
        return self.case["witness"]["replies"].get(self.state.pending, "Sorry, I'm not sure.")

    def _send(self, message: NextMessage) -> None:
        values = wording(self.card, self.protocol)
        keys = message.parts + ([message.prompt] if message.prompt else [])
        english = [" ".join(template(self.protocol, k).format(**values).split()) for k in keys]
        text, language = " ".join(english), self.state.language
        if language != "en":
            try:
                text = " ".join(self._translate(part, language) for part in english)
            except LLMError:
                text = " ".join(english)        # never leave the family waiting
                self.state.interpreter_needed = True

        family = [t.text for t in self.witness if t.speaker == "family"]
        named = {d.generic for d in self.card.named_drugs() if d.how in ("exact", "spelled")}
        opener = message.prompt == "opener"
        problems = violations(text, family, opener, named)
        if problems:
            self.state.blocked.append({"text": text, "problems": problems})
            self.state.interpreter_needed = True
            text = " ".join(english)
            if violations(text, family, opener, named):     # our own wording is at fault
                message = NextMessage([], "stopped", end="message guard")
                text = template(self.protocol, "stopped")

        self.now += timedelta(seconds=SEND_SECONDS)
        self.witness.append(Turn("witness", len(self.witness), "agent", text, self.now,
                                 english=" ".join(english) if text != " ".join(english) else None))
        self.state.asked.append(message.prompt)
        self.state.pending = message.prompt
        if message.end:
            self.state.ended = message.end
            self.state.pending = None
            self._event(f"Witness line finished ({message.end}).", ["stroke_md", "ed"])

    def _translate(self, text: str, language: str) -> str:
        key = (text, language)
        if key not in self._translations:
            self._translations[key] = translate(self.llm, text, language)
        return self._translations[key]

    def _language_on_card(self) -> str | None:
        for fact in self.card.for_field("language"):
            for name, code in LANGUAGE_NAMES.items():
                if name in normalize(fact.quote):
                    return code
        return None

    # ------------------------------------------------------------ each team's view
    def _arrange(self) -> None:
        """Ask the model to arrange the views. If it can't, every team keeps the standard one."""
        first_time = self.layout is None
        try:
            self.layout = arrange(self.llm, self.protocol, self.card, self._context())
        except LLMError:
            self.layout = None
            self._event("Views could not be arranged for this patient. Showing the standard ones.",
                        list(self.protocol.roles), warn=True)
            return
        if first_time:
            self._event("Each team's view arranged for this patient.", list(self.protocol.roles))

    def _context(self) -> dict:
        speaks = self._language_on_card() or self.state.language
        return {"callback": self.state.callback, "emergency": bool(self.state.emergency),
                "interpreter": speaks != "en",
                "language": LANGUAGES.get(speaks, speaks), "family": self.case["witness"]["name"]}

    def _views_json(self) -> dict:
        context, arrival = self._context(), self.arrival
        words = {"family": context["family"], "language": context["language"],
                 "arrival": f"{arrival:%H:%M}" if arrival else "arrival"}
        views = team_views(self.protocol, self.card, context, self.layout)
        return {team: {"job": self.protocol.teams[team].job, "first": v.first, "then": v.then,
                       "steps": [self.protocol.steps[s].text.format(**words) for s in v.steps],
                       "arranged": v.arranged, "put_back": v.put_back}
                for team, v in views.items()}

    # ------------------------------------------------------------ facts and notifications
    def _accept(self, heard: Extraction, turn: Turn) -> list[Fact]:
        turns = {t.index: t for t in (self.ems[: self.shown] if turn.source == "ems"
                                      else self.witness)}
        added = []
        for i, p in enumerate(heard.facts):
            if p.turn != turn.index:
                fact, reason = None, "not_from_the_new_turn"
            else:
                fact, reason = check(p, turns, self.protocol.get(p.field), turn.source,
                                     self.card.for_field(p.field, turn.source),
                                     f"{turn.source}-{turn.index}-{i}")
            if fact and self.card.add(fact):
                added.append(fact)
            elif reason:
                self.rejected.append({"source": turn.source, "turn": p.turn, "field": p.field,
                                      "quote": p.quote, "reason": reason})
        self._notify_changes()
        return added

    def _notify_changes(self) -> None:
        for view in self.card.views():
            seen = (view.status, view.display, bool(view.warnings), view.readback)
            if view.status == "missing" or self._last_seen.get(view.key) == seen:
                continue
            self._last_seen[view.key] = seen
            text = f"{view.label}: {view.display}"
            if view.readback == "verified":
                text += " (readback verified)"
            elif view.readback == "mismatch":
                text += " (readback does NOT match)"
            self._event(text, view.roles, warn=bool(view.warnings), field=view.key)

    def _event(self, text: str, roles: list[str], warn: bool = False, field: str | None = None):
        self.events.append({"at": f"{self.now:%H:%M:%S}", "text": text, "roles": roles,
                            "warn": warn, "field": field})

    def confirm(self, fact_id: str, role: str) -> None:
        """A clinician checked this fact with the family or EMS. Settles any conflict."""
        fact = next((f for f in self.card.facts if f.id == fact_id), None)
        if fact is None:
            raise LLMError("That fact is no longer on the card.")
        for f in self.card.for_field(fact.field):
            f.confirmed_by = None
        fact.confirmed_by = self.protocol.roles.get(role, role)
        view = self.card.view(self.protocol[fact.field])
        self._last_seen[view.key] = (view.status, view.display, bool(view.warnings), view.readback)
        self._event(f"{fact.confirmed_by} confirmed {view.label.lower()}: {view.display}",
                    view.roles, field=view.key)

    # ------------------------------------------------------------ everything the page needs
    @property
    def arrival(self) -> datetime | None:
        eta = self.card.view(self.protocol["eta"])
        return eta.facts[0].time if eta.facts else None

    def attention(self) -> list[dict]:
        items = []
        if self.state.emergency:        # first, and in red: a person has to act on it now
            items.append({"field": None, "label": "New emergency", "severity": "bad",
                          "text": f"{self.case['witness']['name']} wrote: “{self.state.emergency}” "
                                  "Baton told them to call 911 and stopped texting.",
                          "roles": ["stroke_md", "ed"]})
        for view in self.card.views():
            if not view.needs_attention:
                continue
            if view.warnings:
                items += [{"field": view.key, "label": view.label, "text": w, "roles": view.roles}
                          for w in view.warnings]
            else:
                words = "not known; the family was asked" if view.status == "unknown" else (
                    "not known yet")
                items.append({"field": view.key, "label": view.label, "text": words.capitalize()
                              + ".", "roles": view.roles})
        if self.state.callback:
            items.append({"field": None, "label": "Family", "text":
                          f"{self.case['witness']['name']} asked to speak with a person.",
                          "roles": ["stroke_md", "ed"]})
        if self.state.interpreter_needed:
            items.append({"field": None, "label": "Interpreter", "text":
                          "A message could not be translated safely. Use an interpreter.",
                          "roles": ["stroke_md", "ed", "registration"]})
        return items

    def snapshot(self) -> dict:
        views = self.card.views()
        arrival = self.arrival
        groups: dict[str, list] = {}
        for view in views:
            groups.setdefault(view.group, []).append(self._view_json(view, arrival))
        ems = self.ems[: self.shown]
        who = self.case["witness"]
        return {
            "case": {"id": self.case["id"], "title": self.case["title"],
                     "summary": self.case["summary"]},
            "hospital": self.protocol.hospital,
            "llm": self.llm.name, "live": self.llm.live,
            "now": f"{self.now:%H:%M}",
            "arrival": f"{arrival:%H:%M}" if arrival else None,
            "now_iso": self.now.isoformat(), "arrival_iso": arrival.isoformat() if arrival else None,
            "minutes_out": max(0, round((arrival - self.now).total_seconds() / 60)) if arrival else None,
            "roles": self.protocol.roles,
            "groups": [{"name": name, "fields": fields} for name, fields in groups.items()],
            "views": self._views_json(),
            "attention": self.attention(),
            "events": self.events[::-1],
            "ems": {"unit": self.case["ems"]["unit"], "turns": [self._turn_json(t) for t in ems],
                    "total": len(self.ems), "done": self.shown >= len(self.ems)},
            "witness": {"name": who["name"], "relation": who["relation"], "phone": who["phone"],
                        "turns": [self._turn_json(t) for t in self.witness],
                        "started": bool(self.witness), "ended": self.state.ended,
                        "pending": self.state.pending, "language": LANGUAGES[self.state.language],
                        "callback": self.state.callback, "blocked": self.state.blocked,
                        "scripted_reply": self.scripted_reply()},
            "documents": {"ct": ct_requisition(self.protocol, self.card, arrival),
                          "telestroke": telestroke_packet(self.protocol, self.card, arrival,
                                                          self.state.callback)},
            "rejected": self.rejected,
        }

    def _turn_json(self, t: Turn) -> dict:
        marks = [{"field": self.protocol[f.field].label, "quote": f.quote}
                 for f in self.card.facts if f.source == t.source and f.turn == t.index]
        return {"index": t.index, "speaker": t.speaker, "text": t.text, "english": t.english,
                "at": f"{t.at:%H:%M:%S}", "marks": marks}

    def _view_json(self, v: FieldView, arrival: datetime | None) -> dict:
        fdef = self.protocol[v.key]
        ahead = round((arrival - v.known_at).total_seconds() / 60) if arrival and v.known_at else None
        return {"key": v.key, "label": v.label, "status": v.status, "display": v.display,
                "critical": v.critical, "roles": v.roles, "warnings": v.warnings,
                "readback": v.readback, "minutes_before_arrival": ahead,
                "facts": [self._fact_json(fdef, f, arrival) for f in v.facts],
                "earlier": [self._fact_json(fdef, f, arrival) for f in v.earlier]}

    def _fact_json(self, fdef, f: Fact, arrival: datetime | None) -> dict:
        before = round((arrival - f.time).total_seconds() / 60) if arrival and f.time else None
        return {"id": f.id, "source": SOURCE_NAME[f.source], "turn": f.turn, "quote": f.quote,
                "iso": f.time.isoformat() if f.time else None, "minutes_before_arrival": before,
                "drugs": [{"name": d.generic, "brand": d.brand, "class": d.cls, "how": d.how,
                           "said": d.said} for d in f.drugs],
                "translation": f.translation, "value": self.card.value(fdef, f)
                if f.informative else "Doesn’t know", "certainty": f.certainty, "notes": f.notes,
                "at": f"{f.at:%H:%M}", "confirmed_by": f.confirmed_by}
