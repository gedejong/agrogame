### Diagnostics & Plots

Plotting utilities live in the package `agrogame.plots`. This page describes
how to use and extend them.

#### Where to find things

- Module: `agrogame/plots/full_integration.py`
  - Generates `out/full_integration.png` and `out/full_integration_timeseries.csv`.
  - Automatically runs `scripts/check_expectations.py` to produce
    `out/expectations_full_integration.md` after plotting.
  - Subscribes to water and nutrient stress events for realistic overlays.
  - Uses event-aggregated evaporation/transpiration for flux panels.

- Script wrapper: `scripts/plot_full_integration.py`
  - Delegates to `agrogame.plots.full_integration.main()`.
  - Keeps existing CLI usage unchanged.

#### Key parameters

- `--days`: number of simulation days to plot.
- `--profile`: soil profile key (see `data/soils/presets.yaml`).
- `--n-demand` and `--p-demand`: base plant N/P demand; scaled by biomass increment.
- Weather:
  - Use local weather file via `scripts/_weather_cli.py` args, or
  - `--alt-weather` to synthesize sinusoidal weather for demos.

#### Expectations checks

The plot module writes a CSV and then runs `scripts/check_expectations.py` to
validate high-level expectations. The report is written to
`out/expectations_full_integration.md`. Current checks include:

- Stress bounds in [0, 1]
- Water coherence (low stress implies low actual/potential transpiration)
- P-stress correlates with available P (with robust fallbacks)
- ET exceedance diagnostics (E+T vs ET0)
- LAI shape and optional harvest diagnostics

#### Extending

- Add new plot entrypoints under `agrogame/plots/` and expose a small CLI `main()`.
- Keep script wrappers in `scripts/` minimal (import + call) for backwards
  compatibility.
- Prefer event subscriptions for time-series aggregation to avoid tight coupling.
