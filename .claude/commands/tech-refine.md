---
description: "Tech-refine a GitHub issue: measure, sharpen criteria, cite sources, name the front-end surface, size honestly"
allowed-tools: ["Read", "Glob", "Grep", "Bash", "Agent"]
---

# Tech refinement

`$ARGUMENTS`: an issue number. Shared rules and environment facts are in `.claude/dev-loop.md`.

1. Read the issue with its comments, the code it touches and the relevant ADRs. `graphify query "what depends on <Symbol>"` is a quick map of consumers (`graphify-out/` exists; run `graphify --update` if it is stale).
2. Where the cause or effect is uncertain, measure on a prototype in a scratch worktree (seeds 42–51 for anything weather-driven) rather than reasoning about it.
3. Post one comment headed `## Tech Refinement` with:
   - **Size:** files and production lines, tests separately, per half (backend, client); risk; dependencies.
   - **Criteria:** each one checkable pass/fail, quantitative where the science allows, with its literature anchor.
   - **Realism impact:** the bounds expected to move, with old and new values if measured.
   - **Front-end surface:** where the player sees the change and the value shown, or a one-line exemption.
   - **ADR needed?**
   - **Decisions for Edwin:** each with options and a recommendation.
   - **Implementation notes:** key files and an approach where it is non-obvious.
   - **Validation Plan:** concrete steps with expected outcomes, including an edge case.
4. Edit the issue body to carry the sharpened criteria (mark changes "(refined)") and the Validation Plan.
5. Move `status:to-refine` to `status:to-do` only if no decision of Edwin's is outstanding.
