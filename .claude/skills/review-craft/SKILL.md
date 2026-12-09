---
name: review-craft
description: "How to review well on AgroGame — what blocks a merge, what is a note, and what to stay silent about. Load before reviewing any PR."
allowed-tools: ["Read", "Glob", "Grep", "Bash", "WebFetch"]
---

# Review craft

Mechanics live in `/review-pr` and `/po-review`. This is the judgement layer. A careful reviewer rarely fails by missing bugs; more often they block good work over things that don't matter, until the one real defect is lost among fifteen preferences. The discipline is subtraction.

## The one question

For each thing you notice: **if this ships exactly as written, what goes wrong?** If you can name a concrete failure (a wrong number reaching the player, a test that cannot fail, a season that silently diverges, a save that won't load), it blocks. If the honest answer is "nothing, but I'd write it differently", say nothing. Between the two sit notes: things that will cost someone real time later. Raise them once, mark them non-blocking, and drop them if declined.

## What blocks, roughly by severity

- A number that is wrong, or that nothing proves is right: an unasserted displayed value, a formula no test pins, an uncited constant.
- A test that cannot fail. Prove it by mutation rather than by reading.
- Science without provenance. An invented number is worse than a missing one, because it looks real.
- A silent behaviour change: an undeclared calibration or realism move, a save that stops loading, an event contract shifting under the client.
- Evidence asserted rather than run: "tests pass" without numbers, a plan described but not executed, a green tick from a narrowed or skipped job.
- A player-visible change the client does not show where the spec says.
- Player text that names the implementation (backend, engine, issue numbers, internal keys), or a badge, icon or animation that shows no state the player can act on.
- Ordinary correctness: wrong logic, an unhandled edge case, a leak, a race.

**A hole in the PR's own thesis blocks.** When a PR exists to close a hole (a guard, validator, detector or gate) and you can *reproduce* a bypass, it blocks however exotic the input, and a cheap fix argues for blocking, not against. A theoretical bypass is a note.

## Say nothing about

What linters and type checkers enforce; style the codebase is already consistent about; alternatives that are different rather than better; anything outside the criteria that is not a defect; hypotheticals with no path to occurring.

## Approving

Approval is a decision. If something blocks, block on it; if nothing does, approve cleanly, without a list of reservations ("approve with nits" on a science change is how calibration drifts). State what you **verified** ("I ran the mutation; the named test fails") separately from what you **accepted on trust**. A good review of good work can be three sentences.

## Adversarial, not hostile

Mutate, recompute, run the thing, read the gate rather than the tick. Then write without heat: the defect, the evidence, what would clear it. If an author rebuts you with evidence, change your verdict and say you were wrong. If the criteria themselves are wrong, escalate rather than enforce them.

Before posting, read it as the author would: does it make you want to write better code, or to argue? If the second, cut it to what would genuinely go wrong.
