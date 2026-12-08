---
module: agrogame.atmosphere
doc_type: module
references:
  - "Priestley & Taylor 1972: reference ET in the simulation"
  - "FAO-56 (Allen et al. 1998): Penman-Monteith reference ET, dashboard, plots and two diagnostic scripts only"
key_classes: []
key_events: []
primary_tests:
  - tests/test_evapotranspiration.py
  - tests/test_root_zone_uptake.py
related_adrs: [ADR-002, ADR-014, ADR-023]
---

# Atmosphere

Atmospheric drivers and evapotranspiration. The package holds one sub-package,
`et/`.

## Sub-packages

- `agrogame.atmosphere.et`: `Evapotranspiration` (Priestley-Taylor reference
  ET, which the simulation uses; Penman-Monteith, which only the dashboard, the
  plots and two diagnostic scripts use; the potential E/T partition; Ritchie soil evaporation;
  water-stressed transpiration), `EtParams`, `EvapotranspirationComputed`, and
  `ETRuntime` (`et/runtime.py`), which wires it to the day tick.

See [Evapotranspiration](et.md) for the equations.

## Public API

The top-level package re-exports nothing; import from
`agrogame.atmosphere.et`.
