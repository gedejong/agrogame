# Water Model Abstraction and Events

- Interface: `SoilWaterModel.daily_step(profile, state, drivers) -> WaterFluxes`
- Default impl: `CascadingBucketWaterModel`
- Water-only events via `EventBus`, listed with the other water-cycle events in [API Events Reference: water cycle](../api-events.md#water-cycle)
- Orchestrator owns state; other modules subscribe to water events
- ET integration uses ports (see Ports & Events) instead of direct soil imports
