---
description: "Implement a GitHub issue: worktree from main, build, test, visual check, open the PR"
allowed-tools: ["Read", "Write", "Edit", "Glob", "Grep", "Bash", "Agent", "WebFetch"]
---

# Implement an issue

`$ARGUMENTS`: an issue number. Shared rules, environment facts and the size stop are in `.claude/dev-loop.md`.

1. Read the issue, its refinement comment and any manager notes; check that its dependencies have merged.
2. `git worktree add .worktrees/<issue>-<slug> -b fix/<issue>-<slug> origin/main` (or `feat/`), then move the issue to `status:in-progress`.
3. Build it in small conventional commits referencing the issue. Test every criterion; anything stateful runs across two seasons. Change `test_realism.py` only where the refinement authorised it.
4. Before pushing:
   - targeted tests: `$PY -m pytest <paths> -x --no-cov`;
   - for Python: `mypy`, `lint-imports`, `xenon`, `interrogate`, `ruff`, `black`, using the venv's binaries from the worktree root;
   - for GDScript: gdlint, gdformat, GUT and `game/tests/check_coverage.sh`;
   - for a player-visible change: `/visual-check`.

   Never report a check as passing if it did not run.
5. Push and open the PR against `main`. Title `fix(#<n>): <summary>`. The body holds a summary, `Closes #<n>`, the criteria checklist with evidence, the realism impact, a "Front-end" section (what you saw, or the exemption), the size breakdown if past 1.5×, and the Validation Plan.
6. Watch CI to green, move the issue to `status:in-review`, and report in four lines.
