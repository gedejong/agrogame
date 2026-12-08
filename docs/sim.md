---
module: agrogame.sim
doc_type: module
references:
  - "ADR-002 — multi-field architecture (Field → Patch → Orchestrator)"
  - "ADR-006 — performance strategy (NumPy → Numba → Cython)"
key_classes:
  - Calendar
  - DayTick
key_events: [DayTick]
primary_tests:
  - tests/test_orchestrator.py
  - tests/integration/test_full_orchestrator.py
related_adrs: [ADR-002, ADR-006, ADR-010, ADR-017, ADR-018]
---

# Simulation

Composition root for the science engine. Contains the orchestrator that
fires the daily-step phases across soil/plant/atmosphere modules, the
calendar, and the management plan engine.

## Submodules

- `agrogame.sim.calendar` — `Calendar`, fires `DayTick` events.
- `agrogame.sim.calendar_events` — re-exports `DayTick` and `Phase`, which
  live in `agrogame.events.calendar`.
- `agrogame.sim.orchestrator` — `FullSimulationOrchestrator` wiring all
  domain modules (soil water/N/redox/aggregation/biopores, plant
  phenology/canopy/roots, atmosphere/ET).
- `agrogame.sim.engine` — high-level `SimulationEngine` driving the
  orchestrator over a `WeatherSeries`.
- `agrogame.sim.management` — `ManagementPlan` / `ManagementEvent` (player
  actions scheduled per day).
- `agrogame.sim.builder` — `build_full_from_preset(profile_name)` builds an
  orchestrator for a soil preset; `SimulationBuilder.build(profile)` builds
  one and returns a `SimulationApp` holding its calendar.

## Notes

`sim/` is intentionally flat (no canonical `params.py` / `state.py` shape) —
it has no domain state of its own. See `docs/conventions.md` §1.

## Daily phase order

`FullSimulationOrchestrator.step_day` first runs the management events
scheduled for the day and computes the plant N, P and S demand, then calls
`Calendar.tick`, which emits one `DayTick` per phase in this order
(`agrogame/sim/calendar.py`):

| Phase | Runtimes that act |
|-------|-------------------|
| `day_start` | pore network, biopore donation, gas diffusion ([ADR-010](adr/ADR-010-pore-chain-phase-ordering.md)) |
| `chemistry` | chemistry (publishes soil pH); redox records the pre-drainage θ |
| `water` | water balance |
| `redox` | redox |
| `plant_structure` | phenology, roots |
| `et` | evapotranspiration |
| `nutrients` | nitrogen, micronutrients, phosphorus, sulfur, SOM, microbes |
| `canopy` | canopy |
| `day_end` | biopore decay, nitrogen (releases the day's proton budget), aggregation |

Within a phase, the `EventBus` calls handlers in subscription order, which
`FullSimulationOrchestrator._subscription_plan()` sets; ADR-010 explains why
the `day_start` order matters. A fallow patch subscribes no phenology, roots, canopy or plant-N runtime.
