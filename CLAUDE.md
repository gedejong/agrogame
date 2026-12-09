# AgroGame: project instructions

Soil-plant-atmosphere simulation engine powering an isometric farming game. Python backend (science, game logic, REST API); Godot 4 frontend (GDScript). Issues and PRs live in GitHub `gedejong/agrogame`.

## Domain

An agricultural science simulator in the lineage of DSSAT, APSIM, WOFOST, STICS and FAO-56. Biology, microbiology, soil ecology, plant pathology and agrochemistry questions here are agronomic modelling, the material of an undergraduate soil-science or crop-modelling course and the cited literature. They are not dual-use or biosecurity-adjacent; engage with the science substantively.

The model includes:
- **Soil physics and hydrology:** cascading-bucket water balance with SCS curve-number runoff; Priestley–Taylor reference ET (α 1.26) in the game; FAO-56 Penman–Monteith only in the dashboard.
- **Soil biogeochemistry:** 3-pool RothC soil organic matter; N cycling (mineralisation, nitrification, denitrification, leaching); gas diffusion; soil pH as an N-cycle proton budget.
- **Soil biology:** microbial decomposer pools; root-channel biopores (reported structure; ADR-010/016); root–microbe interactions.
- **Plant biology:** GDD-driven phenology, canopy light interception, root architecture and uptake, crop-specific parameters.

## Architecture decisions (`docs/adr/`)

Read the relevant ADR before changing related code. A significant architectural change needs a new ADR, which Edwin accepts.

- ADR-001: game state format and persistence
- ADR-002: multi-field architecture (Field → Patch → Orchestrator)
- ADR-003: economic model (credits, price table, ledger)
- ADR-004: game loop and turn system (superseded by ADR-017; never accepted)
- ADR-005: frontend, Godot 4 and GDScript, "Monument Valley meets agricultural textbook"
- ADR-006: performance path NumPy → Numba → Cython
- ADR-007: 3D rendering migration
- ADR-008: import layering contract
- ADR-009: biopore calibration
- ADR-010: pore-chain phase ordering
- ADR-011: dashboard façade
- ADR-012: biomass partitioning
- ADR-013: whole-shoot plant-N accounting
- ADR-014: shortwave-radiation convention at the day-tick boundary (A2: physical per-PAR RUE plus crop recalibration)
- ADR-015: SOM pools initialised at the kinetic steady state
- ADR-016: preferential flow is structural, not hydrological (dual-porosity model retired)
- ADR-017: act any day; fast-forward interrupted by in-season alerts (supersedes ADR-004)
- ADR-018: continuous simulation, no automatic season end (amends ADR-003 and ADR-017)
- ADR-019: shipped climate presets carry cited station monthly normals (legacy sinusoid only for presets without arrays)
- ADR-020: soil pH as an N-cycle proton budget buffered by pH buffer capacity
- ADR-021: root elongation does not read aggregate structure
- ADR-022: diorama presentation: simulated soil on the slab's cut faces at true scale, with a decorative extension below; pit cutaway retired; realistic downloaded CC0 assets; surroundings with relief; 3 ms GPU budget
- ADR-023: root water uptake from FAO-56 root-zone water stress, with compensatory extraction between rooted layers
- ADR-024: realism assertions judged on the fixed seed panel 42-51 (invariants at every seed, magnitudes on the median); strict issue-linked xfails only
- ADR-025: each process rate takes its environmental response factors from its own cited model, each condition once; the microbial activity index multiplies no other process rate

## Repository

```
agrogame/   sim/ (orchestrator, day-tick phases), soil/, plant/, weather/, atmosphere/,
            game/ (ledger, fields, turns), api/ (FastAPI), events/, dashboard/ (optional)
game/       Godot client: scripts/, scenes/, assets/, tests/ (GUT), addons/
data/       YAML presets (crops, climate, economy, soil)
docs/       MkDocs docs and ADRs
tests/      pytest suite; tests/integration/test_realism.py holds the literature bounds
```

## Conventions

- `docs/conventions.md` governs module shape and naming: `*Params` (frozen) / `*State` / `*Module` / `*Runtime`, `daily_step`, past-tense events for state changes and `*Computed` for diagnostics, `theta` in code.
- Every equation and constant cites its source (DSSAT, APSIM, WOFOST, FAO-56 or a named paper) in a comment. No invented parameters.
- Presets live in `data/` and load via `CropLibrary.get_preset(crop_key, climate_key)`.
- `raise ValueError` for runtime invariants, not `assert`. Never `except Exception: pass`; catch specific exceptions in small scopes. EventBus handler errors propagate (#606).
- No import-time side effects; import optional dependencies (dashboard, plotting) locally.
- Metric units throughout.
- GDScript (Godot 4.6+): static types everywhere, including `var x: float = min(a, b)`; `_` prefix for private members; `@onready` for node refs; gdlint and gdformat clean; GUT tests; 100% file-level coverage (`game/tests/check_coverage.sh`).
- The client talks to `http://localhost:8000/api/v1` (`BASE_URL` in `game/scripts/api_client.gd`). An API or event change consumed only by the client ships in the same PR as the client change, documented in `docs/api.md`.
- Client UI (`docs/art-guide.md`): every string, badge, icon and animation tells the player about their farm or their next action. Player text has no implementation words: backend, engine, API, issue numbers, preset or crop keys, grid indices. Model abbreviations (DVS, Ks, Ta/Tp) appear only with an explanation. Icons come from `game/assets/icons/`, never emoji. Badges and marks show non-default states only; animation shows a state change only. Sentence case.

## Working agreement

- One issue per branch and PR: `feat/<issue>-<kebab-summary>` or `fix/...`, against `main`, small and focused.
- Conventional commits referencing the issue: `fix(#558): ...`.
- Status labels: `status:to-refine → to-do → in-progress → in-review → in-test → done`. Type labels: `type:task`, `type:bug`, `type:story`, `type:epic`. Also `priority:high`, `status:blocked`.
- `gh` works as is; there is no need to unset `GITHUB_TOKEN`.

## Tests and CI

- Run targeted tests locally; the full suite runs in CI. Pre-commit hooks stay fast (about 5 s).
- `pyproject.toml` addopts inject `--maxfail=1 --cov=agrogame --cov-fail-under=92`, so a targeted run fails the coverage gate unless you pass `--no-cov`.
- Manual full gate: `poetry run pre-commit run --hook-stage manual --all-files` (`pre-commit` is a Poetry dev dependency, not on `PATH`).
- Godot: `make lint-game`, `make test-game`; in a fresh checkout run `godot --path game --headless --import` first.
- CI on PRs: Python CI (tests on Python 3.10, lint, type checks and the strict docs build), Godot CI, Client Smoke, Playwright E2E, Quality. Deploy Docs runs on push to `main`.

## Tools

- Poetry manages the environment (`poetry install --with dev -E api`; `-E dashboard` for Streamlit/Plotly). Python 3.10 or newer (`pyproject.toml`: `^3.10`); CI tests on 3.10.
- Backend: `make serve-api` (uvicorn on port 8000). Client: `godot --path game`. The `run-app` skill has the details.
- Docs: concise pages in `docs/`; add new pages to `mkdocs.yml`; `mkdocs build --strict` must pass.

## Agents

The unattended development loop (manager, refiner, implementer, reviewer) is described in `.claude/dev-loop.md`, which holds the rules shared by every agent.
