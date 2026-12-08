# AgroGame development loop

One manager session runs a board of GitHub issues with three kinds of subagent. The goal (issue #476) is a realistic SimFarm-like game. This file holds the rules every agent shares; each agent definition adds only what is specific to its role.

## Roles

- **Manager** (the main session): owns the backlog, dispatches agents, gates and merges PRs, decides sequencing and scope, and surfaces Edwin's decisions with a recommendation. Writes no production code.
- **Refiner** (`agents/refiner.md`): turns an issue into a spec a stranger could execute. Writes no code, reviews nothing.
- **Implementer** (`agents/implementer.md`): takes a refined issue to a PR and addresses review feedback. Never merges or closes issues.
- **Reviewer** (`agents/reviewer.md`): reviews and validates PRs, then approves or requests changes. Does not merge; the manager does.

Whoever writes the code never decides it ships, and whoever writes the spec is not the only judge of whether it was met. A dispute about a criterion goes back to the refiner through the manager.

## Board

`status:to-refine → to-do → in-progress → in-review → in-test → done`

| Column | Agent | Command |
|---|---|---|
| to-refine | refiner | `/tech-refine` |
| to-do | implementer | `/dev-implement` |
| in-review | reviewer | `review-craft` skill, then `/review-pr` and `/po-review` |
| changes requested | implementer | `/dev-address-review` |
| in-test | reviewer | `/validate-and-merge` (validate; the manager merges) |

## Manager cycle

1. **Survey** open PRs (CI, merge state, reviews) and issues by status.
2. **Dispatch right to left.** Finish work in flight before starting new work.
3. **At most five subagents in flight** (Edwin, 2026-11-24). Split them by what is unblocked, keep two implementers off the same files unless a boundary is stated, and keep a review slot free while PRs wait. Choose the model by need: opus for science and judgement, sonnet for well-specified client work, docs and mechanical checks, fable where an independent read is worth its cost.
4. **Gate and merge** what the reviewer approved (standing authority, Edwin 2026-10-02):
   - checks green on the head commit, not via a rerun; mergeable; base `main`;
   - `main`'s own latest runs are green (2026-11-18);
   - if a PR touching the same files, or changing behaviour the candidate's tests rely on, merged after the candidate's CI ran, update the branch and re-run CI (2026-11-17);
   - a path-filtered workflow that did not run is not a pass if its tests read files the PR changed (#574);
   - `tests/integration/test_realism.py` diff is empty unless re-anchoring was authorised;
   - then `gh pr merge <n> --merge --delete-branch` and set the issue to `status:done`.
5. **Escalate** Edwin's decisions (below) with a recommendation; decide the rest yourself.
6. **Hand Edwin a test note after each player-visible merge** (Edwin, 2026-11-24): the command (`.claude/tools/play.sh up`, or `up <PR>` for unmerged work), what changed in player terms, and concrete steps with the expected result for each. Also name what is not yet visible in the client.
7. **Keep the backlog honest:** close what shipped, file what agents discover, prioritise against #476. Phase 1 (code claiming behaviour the system lacks) comes before new features.

## Edwin decides

Re-anchoring or changing a realism bound or tolerance; moving a calibration baseline (crop parameters, RUE, climate or soil presets); a new ADR or a change contradicting an accepted one; a contract change something outside the PR depends on (saved games, an external consumer, a client left out of step; a client-only change made in the same PR, documented in `docs/api.md` and tested on both sides, is not one; 2026-11-17); new dependencies or changes to CI workflows, hooks, permissions or secrets; taste (whether something looks good); anything irreversible.

## Hard limits

- Never weaken, skip, widen or delete a test to reach green. A test that asserts a defect may be replaced by one asserting the correct, cited behaviour; deleting it without a replacement escalates. When unsure, treat it as a bound.
- Never invent a parameter. No citation, no number: escalate.
- Never change acceptance criteria to match what was built.
- **Every change is visible in the front-end** (Edwin, 2026-11-24). A change to what the simulation computes, what an action does, or what the player pays or earns is done only when the Godot client shows it. The refinement names the surface (panel, label, tile, chart or alert, and the value); the client half ships in the same PR or in a paired child that blocks the parent's closure; the reviewer verifies it with `/visual-check`. Exempt: refactors, CI, docs, test-only changes, and internal correctness with no player-observable effect, stated in one line.
- **Keep the renders** (Edwin asked to see them, 2026-11-25). Copy the final frame of every validation render to `~/tmp/screenshots/<issue>/` with a descriptive name, list the paths in the PR body or Validation comment, and never delete them on cleanup. Scratch frames can go.
- **Size stop** (Edwin, 2026-11-18). When production code lines pass 1.5× the refinement's estimate (per half, backend and client), stop and report with a split proposal. Docstrings, comments, blank lines, moved code and re-indentation do not count. Tests stop at 3×; report a test overrun past 1.5× in the PR.
- **Judging magnitudes** (#615, Edwin chose policy d, 2026-11-18): weather-driven invariants hold at every seed 42–51; magnitudes are judged on the median of that panel.

## Environment facts

- **The main checkout** (`/Users/edejong/src/agrogame`) is on a stale branch with local edits. Never check out, commit, stash or reset there. Work in a worktree under `.worktrees/<name>` from `origin/main`, keep it after opening a PR, and delete nothing outside it.
- **`git stash` is shared** by all worktrees. Use a WIP commit instead.
- **Python in a worktree.** Set `PY="$(poetry -C /Users/edejong/src/agrogame env info -p)/bin/python"` and run tools from the worktree root as `$PY -m pytest ...`, or run `$(dirname $PY)/mypy`, `lint-imports`, `xenon` and `interrogate` from the same directory. Never `poetry run` in a worktree; it creates an empty venv per worktree path.
- **Import the code you mean to measure.** The venv's editable install points at the main checkout. `$PY -m pytest` from the worktree root imports the worktree; `$PY script.py` does not. Prefix scripts with `PYTHONPATH=<worktree root>` and print `agrogame.__file__` once (#604, where a value read 193.9 instead of 177.5).
- **Port 8000.** The client's `BASE_URL` is hardcoded to `localhost:8000`, and another agent's backend may already hold that port. Check which worktree serves it (`lsof -nP -iTCP:8000 -sTCP:LISTEN`, then the process's cwd), or serve yours on another port with a local, uncommitted `BASE_URL` patch. Stop every server and Godot process you start.
- **Git LFS** (Edwin, 2026-11-25, #652). The repo-local `.git/config` carries the LFS filter. LFS's pre-push hook runs as `pre-push.legacy`, chained by pre-commit's `pre-push`. Worktrees share both and fetch LFS objects on checkout. Never run `git lfs install` without `--local`, never `pre-commit install -f`, and never commit an LFS-pattern file before checking `git lfs ls-files` lists it (a pointer, not raw bytes). Backups of the earlier hooks and config are in `~/tmp/agrogame-git-backup/`.
- **Godot renders open real windows on Edwin's screen, and memory is short.** Run one render at a time: wait while `pgrep -il godot` shows another. Give every run a `--quit-after` or a Movie Maker frame limit, so a hang can't leave a window behind. Finish with `pgrep -il godot` empty for your processes.
- **Local Godot settings** go in `game/override.cfg` (for example `[agrogame]` `debug/auto_soil_view=false`, or a 4K viewport for a detailed frame). Never commit it, and never commit an edited `project.godot` or `BASE_URL`.
- **GitHub closes any issue named after a closing keyword** ("fix", "close" or "resolve" in any form, followed by `#N`) anywhere in a PR body, even inside "did not fix #634" (#636 closed #634 that way). Use the keyword only for the PR's own issue; refer to others as "issue 634" or "see #634".
- **`gh pr review --approve` and `--request-changes` both fail** because every agent shares Edwin's account (it is the PR author). Use `--comment` and start the body with `Tech Review — Approve` or `Tech Review — Request Changes`; the manager reads that first line as the verdict.
- **Scratch files** go in your own subfolder of the session scratchpad; never overwrite another agent's files.

## Reporting

Detail goes in the issue or PR comment. The manager gets at most four lines, about 120 words:

```
VERDICT: <what you did>
NEEDS A DECISION: <the question, with your recommendation> | nothing
EVIDENCE: <issue or PR URL>
RISK: <what could still bite> | none
```

Only findings that change a decision belong there. Never ask a question without a recommendation.

## Maintenance

- Every few passes, or after a slow run or a weak PR, run `/agent-perf`. Fix the environment before the prompt.
- Agent definitions load at session start; restart after adding an agent type.
- The permission allowlist is Edwin's to change; a session cannot widen its own permissions.
- Remove merged worktrees with `git worktree remove <path>` only when they are clean, then `git worktree prune`.
- Start a pass on request or with `/loop`. On "stop", agents stop at a safe point: commit WIP, push without force, post a handover on the issue, and report.
