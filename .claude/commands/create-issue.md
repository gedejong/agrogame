---
description: "Create a well-structured GitHub issue from a description or review finding"
allowed-tools: ["Bash", "Grep", "Read"]
---

# Create an issue

`$ARGUMENTS`: a description or finding.

1. Search for duplicates (`gh issue list --search "<terms>" --state all`). If one exists, update it or comment on it instead of filing a second.
2. Ground it: real file paths and lines, and numbers rather than adjectives ("NL maize 503 g/m² against 1600 expected"). `graphify explain "<Symbol>"` helps for architecture issues.
3. Body sections:
   - **Problem:** two or three sentences with the evidence.
   - **Acceptance Criteria:** testable, single-purpose, quantitative where possible, cited.
   - **Front-end:** where the player will see it, or the exemption.
   - **Validation Plan:** steps with expected outcomes.
   - **Notes:** dependencies, related issues, ADRs.
4. `gh issue create --repo gedejong/agrogame --title ... --body-file ... --label type:<task|bug|story|epic> --label status:to-refine`, plus `priority:high` if warranted.
5. Report the number and URL, and any related issues found.
