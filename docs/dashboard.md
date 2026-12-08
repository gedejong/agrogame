### Dashboard (Experimental)

The Streamlit dashboard provides an interactive view of simulation outputs:

- Soil tab: per-layer volumetric water content (θ), NO3 and NH4 time series
- Crop tab: biomass over time, root depth, current phenology stage, water stress
- Management: summary of irrigation and fertilizer actions applied this run
- Weather: Tmin/Tmax, rainfall and ET0 (Penman–Monteith)

Install with the `dashboard` extra and run `poetry run dashboard`; see
[Getting started](getting-started.md).

Notes:
- The dashboard uses lightweight display heuristics for some indicators. Core simulation logic is unchanged.
- Nutrient traffic light: N status is read from the profile's mineral N (NO3 + NH4); thresholds are documented below.
- Yield projection: simple harvest-index estimate with a ±20% band interpreted as a rough CI for visualization.
- High-contrast mode: toggle in the sidebar to improve accessibility and readability.
- Root animation: use the "Play root animation" button in Crop tab; playback scrubs to the current global day.

Preview:

![Dashboard Screenshot](images/dashboard.png)

Runtime: the dashboard runs the simulation only through `agrogame.api.dashboard_facade` ([ADR-011](adr/ADR-011-dashboard-facade.md)), which wraps `FullSimulationOrchestrator` and steps it one day at a time. ET components are captured from events (`EvaporationTaken`, `TranspirationByLayer`).

#### Indicator details

- Growth stage progress bar: computed from GDD versus stage thresholds from the phenology module.
- Nutrient traffic light (N): profile mineral N (NO3 + NH4) ≥ 120 kg/ha is sufficient, 60–120 kg/ha moderate, below 60 kg/ha low.
- P stress and the plant N nutrition index (NNI, actual over critical whole-shoot N; 1.0 is sufficient) are shown as metrics next to N stress.
- Yield projection: yield_t_ha = (biomass_kg_ha / 1000) × HI; defaults HI=0.5; CI shown as 80–120% of point estimate.

#### Exports

- CSV exports available for weather, soil moisture by layer, biomass, and root depth from their respective tabs.

#### Accessibility

- High-contrast mode affects color palette for soil moisture and templates for charts to improve contrast.

