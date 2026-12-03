# Code Conventions

Concise reference for AgroGame Python conventions. Aimed at someone landing a
new module: read this in five minutes, then go build. Documents what the
codebase already does — not aspirational future state. Drift fixes are tracked
under audit umbrella **#280**.

For frontend (Godot/GDScript) conventions, see
[CLAUDE.md](https://github.com/gedejong/agrogame/blob/main/CLAUDE.md) §
"Code Style (GDScript)".

## 1. Module shape

Canonical layout for a domain module under `agrogame/soil/` or `agrogame/plant/`:

```
agrogame/<area>/<module>/
  __init__.py     # public API exports + __all__
  params.py       # frozen *Params dataclass(es)
  state.py        # mutable *State dataclass(es)
  module.py       # *Module — pure logic; subscribes nothing
  runtime.py      # *Runtime — wires the module to the EventBus
  events.py       # frozen domain events (BaseEvent subclasses)
```

Reference implementation: `agrogame/soil/aggregation/` — canonical layout
and orchestrator-wired in `sim/orchestrator.py`. Other close-to-canonical
modules: `agrogame/soil/micronutrients/`, `agrogame/soil/redox/`.

### Documented exceptions

| Module | Deviation | Reason |
|--------|-----------|--------|
| `agrogame/sim/` | Flat (`orchestrator.py`, `engine.py`, `builder.py`, `calendar.py`, `management.py`) | Composition root — no domain state of its own |
| `agrogame/soil/som/` | `pools.py` instead of `state.py` | Three-pool RothC names the pool, not generic state |
| `agrogame/soil/microbes/` | `biomass.py` + `responses.py` | Pre-canonical; rename tracked in #288 |
| `agrogame/soil/water/` | Adds `models/` sub-package, `legacy.py`, `scs.py`, `constants.py`, `types.py` | Multiple water-balance implementations + SCS curve number table |
| `agrogame/soil/canopy/`, `phenology/`, `agrogame/plant/roots/` | `types.py` replaces `state.py`; extra `factory.py` builds the module from presets | Older convention from before the canonical shape was agreed; rename optional |
| `agrogame/atmosphere/` | Only contains `et/` | Single-child wrapper — collapse if no second child appears |

When introducing a new module, follow the canonical layout. When deviating,
add a row to the table above.

## 2. Naming

| Concept | Convention | Example |
|---------|-----------|---------|
| Immutable parameters | `<Domain>Params` (frozen `@dataclass`) | `BioporeParams`, `PoreNetworkParams` |
| Mutable state | `<Domain>State` (`@dataclass`, mutable lists) | `BioporeState`, `RedoxState` |
| Pure-logic class | `<Domain>Module` | `BioporeModule`, `PoreNetworkModule` |
| Event-bus runtime | `<Domain>Runtime` | `BioporesRuntime`, `AggregationRuntime` |
| Domain events | `*Updated` / `*Applied` / `*Occurred` / `*Changed` | `RootTurnoverOccurred` |
| Diagnostic events | `*Computed` | `WaterStressComputed`, `PoreNetworkComputed` |

The runtime suffix may be plural (`BioporesRuntime`) when the domain itself
is plural and the singular form looks awkward — `*Module` and `*Params` stay
singular regardless. Ad-hoc and not worth a rename; flagged for review under #282.

### Pydantic vs dataclass

- **Pydantic `BaseModel`** only at I/O boundaries: configuration loading
  (`agrogame/soil/models.py`, `agrogame/params/models.py`), the API
  (`agrogame/api/models.py`), and YAML preset loaders.
- **`@dataclass`** for everything internal — module state, params, events,
  ad-hoc result records.

Rationale: Pydantic carries a validation/serialization tax that's only
worthwhile at trust boundaries. Internal flow is faster and clearer with
plain dataclasses.

### Cross-day memory outside `*State`

Memory that a runtime, a cycle or the orchestrator carries from one day to
the next outside a `*State` container is simulation state, and the patch
save must include it: a stage-2 evaporation clock, a running-mean window, a
cadence counter, a pending slow-release schedule. Inherit
`agrogame.params.memory.RuntimeMemory` and name the attributes in `_MEMORY`.
They travel in the patch's `runtime_memory` key and are restored in place,
so aliases survive a load (#577). The full-graph guard in
`tests/integration/test_save_continuation.py` enforces this: memory that
is left out shows up as a leaf that differs after a load.

A crop change keeps the same memory by one rule (#583): memory whose source
is the soil or the atmosphere is **soil-owned** and `reset_crop` carries it
across; memory that mirrors the crop's own state (root fractions, canopy
stress, yesterday's growth) is **crop-owned** and resets, because its source
is rebuilt with the crop. List the crop-owned names in `_CROP_MEMORY`;
everything else in `_MEMORY` is soil-owned. `tests/unit/test_runtime_memory.py`
pins the classification, and the no-op fallow-to-fallow walk in
`tests/integration/test_reset_crop_memory.py` catches soil memory left out.

## 3. Method names

`daily_step(...)` is the canonical name for the once-per-day computation on
a `*Module`. Existing aliases that predate the convention:
- `update_daily` — `agrogame/soil/water/legacy.py` (legacy `SoilWaterBalance`
  3-tuple API, deliberately retained)
- `compute` — `agrogame/soil/pore_network/module.py`

`step_day` exists at the orchestrator/field layer
(`agrogame/sim/orchestrator.py`, `agrogame/game/field.py`) and is
intentional — different abstraction, not a `*Module` daily step.

The `*Module` `update_daily` rename tracked in **#282** is now complete
(shims removed in **#411**).

Real example from `agrogame/soil/redox/module.py:41`:

```python
class RedoxModule:
    def daily_step(
        self,
        theta: list[float],
        saturation: list[float],
        root_fractions: list[float],
        temperature_c: float,
        o2_concentration_frac: list[float] | None = None,
    ) -> None: ...
```

The runtime calls `daily_step` from a `DayTick` handler. Modules don't
subscribe to events themselves — that's the runtime's job. Some modules
(e.g. `BioporeModule`) instead expose verb-named methods
(`apply_decay`, `apply_tillage`, `process_root_turnover`) that the
runtime dispatches to from different events; those modules don't have
a single `daily_step`.

## 4. Event tense

Past-tense for **state changes**: `WaterDrained`, `RootDepthChanged`,
`MineralizationOccurred`, `FrostDamageApplied`, `BioporeCreated`.

`*Computed` only for **derived diagnostics** with no state mutation:
`WaterStressComputed`, `NutrientStressComputed`, `MicrobialActivityComputed`.

Some legacy events still use the present tense (`PoreNetworkComputed`,
`LAIUpdated`, `AggregateStructureUpdated`, `SoilPHUpdated`). These are
flagged for renaming in **#283**; new events must follow this rule.

When in doubt: did the event signal a side-effect on a `*State` instance?
→ past tense (`*Updated`, `*Occurred`). Did the event carry a value derived
from current state? → `*Computed`.

Events are frozen `@dataclass` subclasses of `agrogame.events.BaseEvent`.
Payloads must be lightweight (lists/tuples of primitives, not whole state
objects).

## 5. Variable naming

- **`theta`** in code for volumetric water content (m³/m³). Used everywhere
  in water/nutrient/micronutrient modules.
- **`soil_moisture`** only in user-facing strings: dashboard labels, API
  documentation, log messages aimed at the player.
- `water_content` is **not** an internal name — kept only in user-docs prose.

This split keeps numerical code consistent (single name across thousands of
references) while still letting UX surface a friendlier label.

## 6. Test layout

```
tests/
  unit/test_*.py            # pure unit tests (no I/O, no orchestrator)
  integration/test_*.py     # multi-module simulation slices, realism
  e2e/*.spec.ts             # Playwright frontend tests
  conftest.py               # shared fixtures
```

Currently many unit tests live as **flat `tests/test_*.py` files**. Relocation
to `tests/unit/` is mechanical and tracked in **#287**. New unit tests should
go in `tests/unit/` directly.

Realism tests in `tests/integration/test_realism.py` must:
- Cite a literature range or source in a comment.
- Assert a numeric range, not just `> 0`.
- Run on the seed panel and declare a tier ([ADR-024](adr/ADR-024-realism-seed-panel.md)):
  - **Tier 1** (`_each_seed`) for invariants no weather year may break: no
    negative pools, mass balance, a stage reached, the sign of a response.
    They hold at every panel seed.
  - **Tier 2** (`_median_in`) for magnitudes: literature bands and
    climatological comparisons, judged on the panel median.
- Take `seed` as a keyword-only helper argument with no default; never pin
  `seed=42`.
- A failing assertion owned by another open issue gets a strict,
  issue-linked `xfail`; never skip it or widen its bound.

Use `tests/conftest.py` fixtures for anything cross-cutting. Local helpers
(like `_loam_profile()`) duplicated across test modules should be promoted —
extraction tracked in **#286**.

## 7. Coverage exclusions

`.coveragerc` currently excludes (verbatim):

- `agrogame/dashboard/*` — Streamlit/Plotly dashboard; heavy optional deps,
  imported locally inside guarded functions; requires `poetry install -E dashboard`.
- `agrogame/plots/*` — Matplotlib plotting helpers; same rationale.
- `agrogame/weather/cli.py` — single CLI bootstrap; exercised via smoke
  tests, not worth line-by-line coverage.

`game/` (Godot/GDScript) is not measured by `pytest --cov` at all — it has
its own GUT-based file-coverage check (`game/tests/check_coverage.sh`).

Criterion when proposing a new exclusion: is the code a thin wrapper around
an optional dep, or a CLI bootstrap that's exercised by smoke tests but not
worth full coverage? If yes, add to `.coveragerc` and note here.

The base coverage threshold is **92%** (was 97% before optional-extras
exclusions; current effective coverage hovers around 95%).

## 8. Knowledge-base pages

Every package directly under `agrogame/` (with the explicit allowlist below)
must have a `docs/<page>.md` whose YAML frontmatter binds it to the Python
module. The schema lives in
[`docs/knowledge-base-schema.json`](knowledge-base-schema.json) and is
enforced by `scripts/check_docs_coverage.py` in pre-commit (manual stage) and
the `Quality` CI job. See [Knowledge Base index](knowledge-base.md).

Each required package's `__init__.py` first paragraph must contain an
absolute GitHub URL to its docs page
(`https://github.com/gedejong/agrogame/blob/main/docs/<page>.md`) so the link
resolves whether rendered by mkdocstrings, read in source, or surfaced by
`help()`.

### Allowlist

Packages directly under `agrogame/` that are exempt from the docs-page gate
(declared in `PACKAGE_ALLOWLIST` in `scripts/check_docs_coverage.py`):

| Package | Reason |
|---------|--------|
| `agrogame.analysis` | Calibration / sensitivity analysis scripts — no science surface of its own |
| `agrogame.config` | Configuration loaders — covered by `agrogame.events` (ConfigReloaded) |
| `agrogame.dashboard` | Streamlit dashboard — optional dep, imported locally |
| `agrogame.params` | Parameter library / Pydantic schemas — referenced from each domain page |
| `agrogame.plots` | Matplotlib helpers — optional dep, imported locally |

The top-level `agrogame/cli.py` is a single CLI bootstrap and not a package;
the gate keys on directories with `__init__.py`.

The check is intentionally allowlist-driven (rather than opt-in) — the gate's
value is preventing drift, not enforcing heroics. Adding a new package
under `agrogame/` requires either a docs page or an allowlist entry.

## 9. Pre-commit and CI

Pre-commit (fast, ~5 s): `black`, `ruff`, `flake8`, `gdlint`, `gdformat`,
file-coverage check.

Manual stage (CI mirror): `mypy`, `xenon`, `importlinter`, `deptry`, full
`pytest`, GUT (Godot tests). Run with
`pre-commit run --hook-stage manual --all-files`.

`vulture --min-confidence 80` runs in CI (`quality.yml`) but **not** in
pre-commit by design — false positives on dataclass fields and event
payloads make the local hook noisy. Safe to add later if a config tightens
the false-positive rate.

## 10. Where things live

| You're looking for | Path |
|--------------------|------|
| Soil-water-balance day step | `agrogame/soil/water/models/cascading.py` |
| Per-layer pore size distribution | `agrogame/soil/pore_network/state.py` |
| Daily orchestration sequence | `agrogame/sim/orchestrator.py:FullSimulationOrchestrator` |
| YAML soil presets | `data/soils/presets.yaml` |
| Crop presets | `data/crops/presets.yaml` |
| Climate presets | `data/climate/presets.yaml` |
| Public events | `agrogame/<area>/<module>/events.py` |
| Architecture decisions | `docs/adr/ADR-*.md` |

When you find code that violates these conventions, first check the
exception table in §1. If it's not there, file an audit follow-up issue
labelled `audit:#280` with a clear "what / why / where".
