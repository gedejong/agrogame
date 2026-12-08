# Ports and Events Integration Pattern

This project uses a ports-and-events pattern to decouple domain modules while keeping integrations explicit and testable.

## ET ⇄ Water via Ports
- Ports live in `agrogame/params/ports.py` — a dependency-free leaf shared across the engine (relocated from `agrogame/atmosphere/et/ports.py` in #310):
  - `WaterProfile`, `WaterState` (read/write water storage)
  - `TranspirationExtractor` and `EvaporationApplier` capabilities
  - `WaterActuator` combines the capabilities used by ET
  - `SoilProfileView` / `SoilLayerView` — the broader soil-profile views the soil/plant runtimes and the N/P cycles read (extend `WaterProfile`/`SoilLayer`; declare collection members as covariant read-only properties so the concrete `SoilProfile` satisfies them without a cast)
- `Evapotranspiration.actual_et(...)` depends on the ports instead of concrete soil types and calls:
  - `water_model.apply_evaporation(...)` to remove topsoil water
  - `water_model.extract_transpiration_by_roots(...)` for plant uptake

## Water emits Events
- `CascadingBucketWaterModel` emits water-only events via `EventBus`, listed with the other water-cycle events in
  [API Events Reference: water cycle](../api-events.md#water-cycle).
- Downstream modules (e.g., nutrients) subscribe to these events instead of reading state directly.

## Architectural Rules
- Import-linter contracts enforce the layering, for example `agrogame.atmosphere`
  must not import `agrogame.soil` and uses the ports instead. The full list is in
  [Quality bar: import-linter contracts](../quality-bar.md#import-linter-contracts).

## Migration Notes
- Existing code using concrete soil types can remain; ports are duck-typed by those types.
- Prefer emitting/consuming events for cross-module coordination.
