---
description: "PO review: score delivered work against the issue's acceptance criteria, simulation realism and the front-end rule"
allowed-tools: ["Bash", "Grep", "Read", "Agent", "WebFetch"]
---

# Acceptance review

`$ARGUMENTS`: an issue number, optionally with a PR number. Load `review-craft` first. Shared rules are in `.claude/dev-loop.md`.

1. **Score every criterion** MET, PARTIAL, NOT MET or DEFERRED (deferred only with a filed follow-up). MET needs evidence you checked: read the actual assertion, recompute the expected value from the formula and the test's inputs, and call out weak assertions (`> 0`, "not None").
2. **Realism,** for any change to simulation code:
   - run `test_realism.py` at the PR head, and the same scenario on `main` and the PR (seeds 42–51 for weather-driven results, magnitudes on the median);
   - report the numbers and the delta. A change claiming an effect that shows a zero delta is not triggering;
   - check magnitudes and units against cited literature (1 t/ha = 100 g/m²), and check that no pool goes negative.
3. **Front-end:** the change is visible in the client where the refinement said, or its exemption holds.
4. **Scope:** flag files or behaviour beyond the criteria.
5. **Post** `## PO Review — ACCEPT | ACCEPT WITH FOLLOW-UP | REVISE` on the issue with the scorecard, and a one-line summary on the PR. If the technical review also approved, move the issue to `status:in-test`.
