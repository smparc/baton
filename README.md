# Baton: the patient's story, told once

While an ambulance brings in a stroke patient, the hospital is often missing two facts: when the patient was last normal, and which blood thinner they take. The family usually knows both. Baton asks them before the ambulance arrives.

**Demo video (2.5 min):** [watch on Loom](https://www.loom.com/share/6f2dcaab83d948cbbede6b7194b6298d)

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt    # Python 3.12+
.venv/bin/python -m baton            # http://localhost:8000, no account needed
.venv/bin/python -m eval.run_eval    # attacks the checks, writes eval/results.md
```

## Problem

I worked on research into stroke delays at a regional hospital ([218 cases](https://uwaterloo.ca/news/researchers-identify-barriers-faster-stroke-treatment)) and read 46 staff survey responses. Missing information was the most widespread complaint: 13 people in 7 of 9 roles, including 3 of 5 emergency physicians. In their own words, the facts are often missing:

![Three survey answers. "Acquiring time of onset, PMH, meds. EMS sometimes does not have these details and a family member is never present to provide collateral history." "For less clear cases, not having family to provide collateral, and in some cases not having translation available makes assessment difficult." "Patient usually comes with full medical history including pmhx, time of onset. Sometimes medication list is unclear."](docs/survey-missing-facts.png)

So staff chase the family and the timeline:

![Three survey answers. "Sometimes have to make a call to family who may be enroute in a private vehicle to confirm details pertinent to TNK eligibility." "Ease of log into Cerner. Ability to have fast access to family phone numbers to confirm collateral history." "Making sure the proper orders are in cerner and clarifying onset of symptoms."](docs/survey-chasing-family.png)

<sub>Cropped from the survey, names and roles left out. PMH: past medical history. Collateral: what family can tell you. TNK: the clot-busting drug.</sub>

## Before and after

The before and after shows the inefficiencies in the current process of onboarding a stroke patient backed with actual data shown above and compares it to how Baton resolves the issues.

![Animation: one stroke patient arriving at two hospitals, without and with Baton](docs/before-after.gif)

With Baton, the nine questions only the family can answer are settled before he arrives. It's an illustration, not a measured result. To step through it, open [`docs/before-after.html`](docs/before-after.html) in a browser.

## Solution (Track B, with a family-facing front end)

1. **Listen.** Turn the paramedic's call into one case card, each fact linked to the words behind it.
2. **Ask only what's missing.** Text the family (automated, and only if they aren't driving) in their language.
3. **Tailor each team's screen.** The AI picks what each team sees first; code guards it. In case 3, hives from scan dye lead CT's screen. Whole team shows everything.
4. **Stop if something is urgent.** A family member reporting a new emergency is told to call 911, and the stroke and ED screens turn red (case 4).

When sources disagree, Baton shows both: in case 1 the paramedic's 14:30 is when his wife *found* him, and she says 13:40. A clinician picks.

More information can be found in [docs/DESIGN.md](docs/DESIGN.md).

## Technical approach

`transcript → model proposes facts → code checks them → card → code picks the next question and writes the documents`

- **The model only proposes** facts with quotes, and each team's order. It never writes to the card, picks a question or words a message.
- **Code decides** (`baton/checks.py`, `baton/views.py`): quotes must be in the transcript, drug classes come from a fixed list, health card digits must match the readback, and no layout can hide a safety fact.
- **Approved wording only.** Family messages are clinician-editable templates (`baton/data/protocol.yaml`), and a guard blocks any time, drug or promise nobody said.

**Eval:** every correct claim in four synthetic cases is corrupted up to 12 ways. None of 362 reach the card unflagged, and all 168 bad team layouts are fixed ([results](eval/results.md)).

## How I built with AI

I used Claude Code to read my research and criticize my idea. I also used it to build the Before and After animation as well as the presentation deck and the live scenarios. Most of the code was written by AI, but I did the final revisions and built the product UI and design.

Where I had to correct it:

- **One of Claude's other idea was a chart summary for the stroke team.** It didn't help the other steps in my survey, so I pushed for one story passed to every team.
- **Testing it, every team tab looked the same.** I had it rebuilt so the AI arranges each team's screen, with code keeping safety facts in place.

## Impact: what I'd measure

Door-to-needle time; share of patients with both facts confirmed before arrival; how often clinicians correct the card. Stop the pilot for any wrong fact that a clinician confirmed.

## Limitations and risks

- **Model quality is unmeasured.** The checks catch wrong claims, not facts the model never mentions.
- **Not clinician-reviewed:** each team's must-show list and next steps are mine.
- **Also simulated:** patients, calls, texts, paging, speech-to-text and the hospital. The Spanish needs a fluent reviewer.
- **No reply isn't handled yet;** the team only sees which facts are still needed.
- **Right words, wrong meaning:** "I take Eliquis", said by the wife about herself, passes the checks. That is why clinicians confirm.
- **Consent, privacy and liability** need answers before a pilot, and software can't fix the stretcher policy or night staffing.
- **Prior art:** in [VOICE](https://arxiv.org/abs/2507.22898), physicians trusted only 40% of AI stroke-interview reports, so Baton shows quotes, not a summary.

## Next steps (two more weeks)

First, run the live model on the answer keys and fix what it gets wrong. Then real audio with noise (sirens and accents) and see how well the AI interpreter performs with it, 30+ cases written by paramedics and stroke nurses, and a stroke coordinator editing the protocol. The same pattern could fit virtual-care intake.

I also want to build something more flexible with time because hospitals won't always be 12 minutes away, it could be 5 or 10, and the question is how can we get all the information before the hospital arrives. Thus, it will also turn into an optimization question where we need to ask the right questions for the proper information within the timeframe

## Time spent

20min - Ideating for the Product
30min - Built with Claude Code
1hr - Debug and Fix Product 
10min - Create the animation and video recording
