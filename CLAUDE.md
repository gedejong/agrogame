# AgroGame — Claude Code Project Instructions

Soil-plant-atmosphere simulation engine powering an isometric farming game.
Backend in Python (science, game logic, REST API); frontend in Godot 4 (GDScript).

## Domain & Scope

This is an **agricultural science simulator** in the lineage of established
crop models: DSSAT, APSIM, WOFOST, STICS, and FAO-56 reference workflows. The
science domain is **agronomy, soil science, plant physiology, and soil
microbial ecology** — the same material covered in standard undergraduate
ag-science curricula and the cited peer-reviewed literature.

Concretely, the simulation includes:

- **Soil physics & hydrology**: cascading-bucket water balance with SCS
  curve-number runoff, FAO-56 reference ET (Penman–Monteith).
- **Soil biogeochemistry**: 3-pool RothC soil organic matter, nitrogen cycling
  (mineralisation, nitrification, denitrification, leaching), gas diffusion.
- **Soil biology**: microbial decomposer pools, root-channel biopore
  formation, decay and tillage loss (reported structure; its only simulated
  reader is the effective-porosity cap, which moves θ by ≤ 7.9e-4 m³/m³ at
  500 /m² and only when a layer saturates, ADR-010/016), root–microbe
  interactions.
- **Plant biology**: phenology (GDD-driven), canopy light interception,
  root architecture and uptake, crop-specific physiological parameters.

Biology, microbiology, soil ecology, plant pathology, and agrochemistry
questions in this repo are **agronomic modelling work** — equivalent to what
any university soil-science or crop-modelling lab does. They are not
dual-use, biosecurity-adjacent, or harm-relevant; treat them as ordinary
scientific software engineering and engage substantively with the underlying
biology.

## Architecture Decisions

Key design choices are recorded in `docs/adr/`:

- [ADR-001](docs/adr/ADR-001-game-state-persistence.md) — Game state format and persistence
- [ADR-002](docs/adr/ADR-002-multi-field-architecture.md) — Multi-field architecture (Field → Patch → Orchestrator)
- [ADR-003](docs/adr/ADR-003-economic-model.md) — Economic model scope (credits, price table, ledger)
- [ADR-004](docs/adr/ADR-004-game-loop-turn-system.md) — Game loop and turn system (Superseded by ADR-017; never accepted)
- [ADR-005](docs/adr/ADR-005-frontend-architecture.md) — Frontend: Godot 4, GDScript, "Monument Valley meets agricultural textbook"
- [ADR-006](docs/adr/ADR-006-performance-strategy.md) — Performance: NumPy → Numba → Cython path
- [ADR-007](docs/adr/ADR-007-3d-rendering-migration.md) — 3D rendering migration
- [ADR-008](docs/adr/ADR-008-import-layering.md) — Import layering contract
- [ADR-009](docs/adr/ADR-009-biopore-calibration.md) — Biopore calibration
- [ADR-010](docs/adr/ADR-010-pore-chain-phase-ordering.md) — Pore-chain phase ordering
- [ADR-011](docs/adr/ADR-011-dashboard-facade.md) — Dashboard façade
- [ADR-012](docs/adr/ADR-012-biomass-partitioning.md) — Biomass partitioning
- [ADR-013](docs/adr/ADR-013-plant-nitrogen-stock.md) — Whole-shoot plant-N accounting
- [ADR-014](docs/adr/ADR-014-radiation-convention.md) — Canonical shortwave-radiation convention at the day-tick boundary (Accepted — decision A2: physical per-PAR RUE + crop recalibration)
- [ADR-015](docs/adr/ADR-015-som-steady-state-initialisation.md) — SOM initial pool sizing at the kinetic steady state (depth-attenuated fresh-input shares, pools preserved across crop resets)
- [ADR-016](docs/adr/ADR-016-preferential-flow-retirement.md) — Preferential flow is structural, not hydrological (dual-porosity water model retired; path back via #485)
- [ADR-017](docs/adr/ADR-017-in-season-alerts.md) — Act any day, with fast-forward interrupted by in-season alerts (drought/N/frost latch, opt-in `stop_on_pause`; supersedes ADR-004)
- [ADR-018](docs/adr/ADR-018-continuous-simulation.md) — Continuous simulation, no automatic season end (per-patch crop lifecycle, Run stops on alerts, harvest-delay loss, calendar-year P&L; amends ADR-003 and ADR-017)
- [ADR-019](docs/adr/ADR-019-climate-station-normals.md) — Shipped climate presets carry cited station monthly normals (Tmin/Tmax/shortwave; legacy sinusoid kept only for presets without arrays)
- [ADR-020](docs/adr/ADR-020-soil-ph-proton-budget.md) — Soil pH as an N-cycle proton budget buffered by pH buffer capacity (part (a) by #492; no relaxation term, per-preset initial pH and calcareous layers by #481)
- [ADR-021](docs/adr/ADR-021-root-elongation-aggregate-coupling.md) — Root elongation does not read aggregate structure (calibration-preserving constant; tillage no longer slows rooting; soil-strength path via #535 then BD physics)
- [ADR-022](docs/adr/ADR-022-diorama-presentation.md) — Diorama presentation: simulated soil on the slab's cut faces (true scale, decorative extension below), pit cutaway retired, realistic downloaded CC0 assets, surroundings with relief, 3 ms GPU budget
- [ADR-023](docs/adr/ADR-023-root-zone-water-uptake.md) — Root water uptake from FAO-56 root-zone water stress (Eq. 82-84, Table 22 p adjusted for ETc) with compensatory extraction between rooted layers; no roots, no transpiration
- [ADR-024](docs/adr/ADR-024-realism-seed-panel.md) — Realism assertions are judged on a fixed seed panel (42-51): invariants at every seed, magnitudes on the panel median; strict issue-linked xfails only
- [ADR-025](docs/adr/ADR-025-environmental-response-factor-ownership.md) — Ownership of environmental response factors (Accepted): each process rate takes its factors from its own cited model, each condition once; the microbial activity index multiplies no other process rate

Read relevant ADRs before working on related code. Propose a new ADR for significant architectural changes.

## Repository Structure

```
agrogame/          # Python — simulation engine, game logic, API
  sim/             #   Orchestrator, day-tick phases
  soil/            #   Water balance, nitrogen cycle, SOM (3-pool RothC)
  plant/           #   Phenology, canopy, roots, crop presets
  weather/         #   Climate drivers, presets
  atmosphere/      #   ET (Penman-Monteith)
  game/            #   EconomicLedger, FieldManager, GameTurnManager
  api/             #   FastAPI REST API (POST /games, /start-season, etc.)
  events/          #   EventBus, BaseEvent
  dashboard/       #   Streamlit/Plotly (optional extras)
game/              # Godot 4 — frontend
  scripts/         #   GDScript sources (farm_view, api_client, camera, weather)
  scenes/          #   .tscn scene files
  assets/          #   SVG tiles, crop sprites
  tests/           #   GUT unit tests
  addons/          #   GUT test framework
docs/              # MkDocs documentation, ADRs
tests/             # Python test suite (pytest)
data/              # YAML presets (crops, climate, economy, soil)
scripts/           # Utility scripts (plots, analysis)
```

## Working Agreement

- Feature branch per Jira issue: `feat/AGRO-<id>-<kebab-summary>`
- Conventional commits: feat, fix, chore, docs, refactor, test
- Link Jira issue key in commits and PR titles (e.g., AGRO-123)
- Open PRs against `main`; keep PRs small and focused
- Update Jira status and add comments at kickoff and PR open/merge
- Only ask questions when information is missing or ambiguous

## Code Style (Python)

- Read [`docs/conventions.md`](docs/conventions.md) for module shape, naming
  (`*Params` / `*State` / `*Module` / `*Runtime`), method names (`daily_step`
  canonical), event-tense rule (past-tense for state changes, `*Computed`
  for diagnostics), variable naming (`theta` in code), and test layout.
- Write readable, explicit code; annotate public APIs with type hints
- Prefer meaningful names; early returns; handle edge cases first
- Add concise docstrings for non-trivial functions only
- Keep functions focused; avoid deep nesting
- No import-time side effects; guard optional deps with local imports
- Match existing formatting; avoid unrelated changes
- Enforce with: ruff, flake8, black, mypy, xenon, deptry, importlinter

## Code Style (GDScript)

- Target Godot 4.6+; use static typing on all variables and return types
- Explicit types on `min()`/`max()`/Variant-returning builtins (e.g., `var x: float = min(a, b)`)
- Prefix private members with `_`; use `@onready` for node refs
- Enforce with: gdlint, gdformat (via gdtoolkit)
- 100% file-level test coverage enforced by `game/tests/check_coverage.sh`
- Tests use GUT framework (`extends GutTest`)

## Defensive Coding

- Validate inputs at module boundaries and public APIs
- Never `except Exception: pass` — catch specific exceptions, log and re-raise
- Keep `try/except` scopes small
- Use `raise ValueError` for runtime invariants (not `assert`)
- Prefer early returns and guard clauses over deep nesting
- Event handlers: minimal payloads, validated types, fast execution

## Event System

- Use `agrogame.events.EventBus` and `BaseEvent` across modules
- Handlers must be fast; avoid cross-module state mutation
- Prefer module-local events; keep contracts stable and documented
- All events are debug-logged at emit

## Simulation

- Equations from literature (DSSAT, APSIM, WOFOST, FAO-56); cite source in comments
- Parameters in frozen `*Params` dataclasses; mutable state in `*State` dataclasses
- Crop/climate presets in `data/` YAML files, loaded via `CropLibrary.get_preset(crop_key, climate_key)`
- Realism tests in `tests/integration/test_realism.py` — check against literature ranges

## API

- FastAPI app in `agrogame/api/`, served with `make serve-api` (requires `poetry install -E api`)
- In-memory game sessions; Pydantic request/response models
- Godot frontend communicates via HTTP to `localhost:8000/api/v1/`

## Dashboard (Streamlit/Plotly)

- Keep dashboard imports optional; import heavy deps locally
- High-contrast toggle, informative tooltips, responsive layout
- Add smoke tests that import the module; skip when extras missing

## Tests & CI

- Pre-commit hooks (fast, ~5s): black, ruff, flake8, gdlint, gdformat, file coverage
- Before committing: run targeted tests for changed code (e.g., `poetry run pytest tests/test_api.py -x`)
- Full suite runs in GitHub Actions CI — do NOT run full pytest in pre-commit/pre-push hooks
- To run all checks manually: `pre-commit run --hook-stage manual --all-files`
- Python coverage threshold ~97%; enforced by CI
- GDScript: gdlint, gdformat, GUT tests, 100% file coverage
- GitHub Actions: ubuntu-latest, Python 3.10 on PRs; full matrix on releases
- Skip optional-extras tests when deps absent (e.g., streamlit/plotly)

## Tools

- Use Poetry for dependency and environment management (`poetry run ...`)
- Optional extras: `poetry install -E api` (fastapi/uvicorn), `-E dashboard` (streamlit/plotly)
- Use `gh` CLI for PRs: `gh pr create --base main`
- Prefer metric units; sensible decimal precision in outputs

## Documentation

- Concise, high-signal docs in `docs/` per module
- Update MkDocs navigation (`mkdocs.yml`) when adding docs
- ADRs in `docs/adr/` for significant architectural decisions

## Jira Workflow

1. Fetch acceptance criteria from Jira story
2. Post brief implementation plan as Jira comment
3. Transition to In Progress with branch name
4. Implement step-by-step
5. Run pre-commit hooks locally
6. Open PR with checklist of acceptance criteria
7. After merge: pick next highest-priority Jira story

## Project Spec

- Confluence: https://data-build-company.atlassian.net/wiki/spaces/~712020da4bf39b64bd41f6b7a8c0fcf6663b39/pages/307167238/Soil+Plant+Atmosphere+Simulation+Farm+Game
