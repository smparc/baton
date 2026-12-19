# Design notes

Detail behind the [README](../README.md).

## The screens

The board follows [trauma-bay display research](https://dx.doi.org/10.1145/2556288.2557301): one shared view of the patient's current state first, role views second. Amber and red are kept for what needs a person.

- **Whole team** shows every fact, each linked to the exact words behind it.
- **Each other team** (stroke physician, ED, CT, pharmacy, registration, telestroke) gets a screen arranged for this patient: a "Do now" list, the facts it needs first, then what else is useful. In case 3, "he broke out in hives from the dye at a CT scan" leads CT's screen while Pharmacy's leads with the blood thinner. CT and telestroke also get a drafted document to check and copy.
- **When sources disagree** (case 1: the paramedic's "last known well 14:30" is when his wife *found* him), Baton flags it, asks her, and shows her 13:40 beside it. A clinician picks; Baton never does.

## How the model and the code split the work

`transcript → model proposes facts → code checks them → card → code picks the next question and writes the documents`

- **The model only proposes.** It returns facts with quotes, and for each team a list of field names and approved next steps. It never writes to the card, words a next step, chooses a question, classifies a drug or drafts a document.
- **Code decides** (`baton/checks.py`). A quote must be in the transcript; times, numbers and drug names must be in the quote; drug classes come from a fixed list; health card digits must match the readback.
- **A bad layout can't hide danger** (`baton/views.py`). Code puts back must-show facts and anything with a warning, keeps health card, birth date and family phone to the teams allowed them, and shows a next step only while it is true. If the model fails, teams get a standard view.
- **Approved wording only.** Family messages are templates a clinician can edit (`baton/data/protocol.yaml`). The model only translates them, and a guard blocks any time, drug or promise nobody said.
- **Failure is quiet.** A model error changes nothing on the card. A bad translation falls back to English and asks for an interpreter.

## Safety stops in the family texts

Checked before anything else in each reply (`baton/witness.py`, `decide()`):

- **A new emergency** ("a car just hit us"): Baton tells them to call 911 and stops texting. The stroke and ED screens get a red alert with their words, and the ED's "Do now" list starts with calling them back (case 4). The ED gets that step because it may see the family's number.
- **They're driving:** Baton asks them to stop or hand the phone over, and ends if they keep driving.
- **They ask to stop:** it stops.
- **They ask how the patient is:** it says it can't tell them, and that the team will talk with them.
- **They ask for a person:** the stroke and ED teams are told to call them back.

## The eval

`python -m eval.run_eval` writes [`eval/results.md`](../eval/results.md).

- Every correct claim from the four synthetic cases is corrupted up to 12 ways (invented quote, wrong number, swapped health card digits, flipped yes/no and more), to see which mistakes a model could make would reach the card unflagged.
- Every team also gets deliberately bad layouts (empty, safety facts left out, private facts added, invented keys), and the eval checks that no safety fact disappears.
- Each case is scored against an answer key, including what it must do: flag the found-time, pass on a request for a person, or stop and alert the team in case 4.
