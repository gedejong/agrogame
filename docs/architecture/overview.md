# Architecture Overview

AgroGame is a soil-plant-atmosphere simulation engine that advances on a daily timestep. The orchestrator coordinates domain modules via an event bus, enforcing clean dependency boundaries.

## Packages

Directly under `agrogame/`:

| Package | Contents |
|---------|----------|
| `events` | `EventBus`, `BaseEvent`, `DayTick` ([Events](../events.md)) |
| `weather` | climate presets and daily weather series ([Weather](../weather.md)) |
| `atmosphere` | `et`, reference and actual evapotranspiration ([Atmosphere](../atmosphere.md)) |
| `soil` | `water`, `nitrogen`, `phosphorus`, `sulfur`, `micronutrients`, `nutrients`, `som`, `microbes`, `chemistry`, `redox`, `gas_diffusion`, `pore_network`, `aggregation`, `biopores`, `phenology`, `canopy` ([Soil](../soil.md)) |
| `plant` | `roots`, `biomass`, `nitrogen`, `stress.py` ([Plant](../plant.md)) |
| `sim` | orchestrator, calendar, engine, builder, management plan ([Simulation](../sim.md)) |
| `game` | economy, fields and patches, turns, saves ([Game](../game.md)) |
| `api` | FastAPI app and the dashboard façade ([API](../api.md)) |
| `dashboard`, `plots` | optional Streamlit dashboard and Matplotlib plots ([Dashboard](../dashboard.md), [Diagnostics & Plots](../plots.md)) |
| `config`, `params`, `analysis` | configuration loaders and schemas; parameter models, ports and runtime memory; goodness-of-fit statistics (RMSE, NSE, ...) |

## Dependency rules

Import-linter enforces the layering. The contracts are listed in
[Quality bar: import-linter contracts](../quality-bar.md#import-linter-contracts);
the decision and its rationale are in
[ADR-008](../adr/ADR-008-import-layering.md).

## Events

Cross-module communication is event-driven via `agrogame.events.EventBus`.
Every event type and its payload are in the
[API Events Reference](../api-events.md). Rules for event handlers are in
[Conventions §4](../conventions.md#4-event-tense).

## Daily step

The phase order of a day and the runtimes that act in each phase are in
[Simulation: daily phase order](../sim.md#daily-phase-order).
