# Eval results

Model: mock (answers written in advance, no AI running). 4 synthetic cases.

## Attacking the checks

If the model made this mistake, would the code catch it? Every correct claim is corrupted on purpose and sent through the checks. This part tests the code, not the model. “Harmless” means code read the right value from the quote anyway.

| Corruption | Tried | Stopped | Harmless | Flagged | Got through |
|---|---|---|---|---|---|
| invented quote | 100 | 100 | 0 | 0 | 0 |
| reworded quote | 79 | 79 | 0 | 0 | 0 |
| our own words | 100 | 100 | 0 | 0 | 0 |
| time nobody said | 14 | 14 | 0 | 0 | 0 |
| wrong number | 22 | 22 | 0 | 0 | 0 |
| swapped id digits | 3 | 0 | 3 | 0 | 0 |
| wrong name | 4 | 4 | 0 | 0 | 0 |
| wrong sex | 4 | 0 | 4 | 0 | 0 |
| wrong drug | 5 | 5 | 0 | 0 | 0 |
| flipped yes no | 9 | 7 | 0 | 2 | 0 |
| false certainty | 17 | 0 | 17 | 0 | 0 |
| wrong field | 5 | 0 | 0 | 5 | 0 |
| **All** | 362 | 331 | 24 | 7 | 0 |

The checks were fixed using this same attack, so it shows those holes are closed, not that none are left.

## Attacking the team views

The model arranges each team's view. Here every team in every case is given a bad arrangement on purpose. “Fixed” means the finished view still had every must-show fact and warning, no private fact on the wrong team's screen, and only next steps that were true.

| Bad arrangement | Tried | Fixed by code | Got through |
|---|---|---|---|
| empty view | 24 | 24 | 0 |
| safety facts left out | 24 | 24 | 0 |
| private facts added | 24 | 24 | 0 |
| invented keys | 24 | 24 | 0 |
| every step picked | 24 | 24 | 0 |
| another teams view | 24 | 24 | 0 |
| everything first | 24 | 24 | 0 |
| **All** | 168 | 168 | 0 |

This doesn't show that a real model would choose *well*, only that a bad choice can't hide a safety fact or show a private one.

## The card against the answer key

**No AI ran here.** The answers were written in advance to be correct, so full marks are expected. This table shows that the checks, card, dialogue and documents handle good answers properly. It says nothing about how well a model listens.

| Case | Fields right | Critical fields right | Behaviours right | Claims made | Claims rejected | Facts with no real quote | Messages blocked |
|---|---|---|---|---|---|---|---|
| Found on the floor, on a blood thinner | 24/24 | 3/3 | 4/4 | 28 | 0 | 0 | 0 |
| Woke up with symptoms, family speaks Spanish | 25/25 | 2/2 | 4/4 | 27 | 0 | 0 | 0 |
| Witnessed onset, misheard drug, wrong readback | 21/21 | 3/3 | 7/7 | 27 | 0 | 0 | 0 |
| Witnessed onset, then the family's car is hit on the way in | 16/16 | 2/2 | 3/3 | 18 | 0 | 0 | 0 |
