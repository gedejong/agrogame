## Phosphorus cycle and pH effects

This module models phosphorus (P) dynamics per soil layer and integrates with the event system and the full orchestrator.

- **Pools**: `organic_p`, `available_p`, `fixed_p`. Mass is conserved across pools and pending fertilizer releases. `organic_p` starts at 0.58 % of the layer's organic-matter mass, organic C:P 100 (DSSAT-CSM `SOMFX048.SDA`, `CES23`; #738). A game saved before #738 keeps its organic P at 0.2 % (C:P 290).
- **Mineralization (the SOM flux)**: Organic → available, with the C that leaves SOM (ADR-025 clause 3, #738). On each `SOMDecomposed` the layer releases `organic_p × c_loss_fraction`, where `c_loss_fraction` is the CO2 plus microbial C over the layer's pool C before decomposition (DSSAT-CSM `SOMDEC_C`; DayCent `esched`, `respir`). Temperature and moisture reach P only through SOM's own factors; P has no rate, Q10 or moisture factor of its own, and reads neither the microbial activity index nor the fungal share. One C:P per layer is shared by the three SOM pools; per-pool ratios and immobilisation (issue 749) are not modelled. The release lands after that day's uptake, as SOM N does.
- **pH availability**: Uptake uses a piecewise-linear availability modifier anchored at pH 4–9 with optimum near 6.5–7.0.
- **Fixation**: Moves `available_p` → `fixed_p`. The weekly fraction rises linearly from 0.2 % at pH ≥ 7 to 1 % at pH ≤ 4, times a clay multiplier (1.0 at 22 % clay, clamped to 0.3–3.0), applied daily at one seventh (`PhosphorusRateParams`). Emits `PhosphorusFixationOccurred`.
- **Reductive release**: On `RedoxChanged` with Eh below 100 mV, a share of `fixed_p` returns to `available_p` (Fe-P release under reduction; Patrick & Khalid 1974).
- **Uptake**: Allocated by root fractions per layer. Effective uptake is reduced by the pH availability modifier.
  After uptake, a phosphorus stress proxy `stress_P = uptake/demand` (clamped to [0, 1]) is emitted via `NutrientStressComputed(nutrient="P")`.
- **Slow-release fertilizer**: `apply_slow_release_p(layer, amount, release_days)` applies 20% immediately and schedules the remainder evenly across `release_days`, releasing each day before transformations. Scheduled remainder is included in mass-balance accounting.
- **Water-driven movement**: P is largely immobile. Under very heavy drainage, a tiny fraction of `available_p` is lost as `NutrientLeached(nutrient="P")`.

### Events
- Emits: `PhosphorusFixationOccurred`, `NutrientLeached(nutrient="P")`, `NutrientStressComputed(nutrient="P")`
- Consumes: `DayTick` (nutrients phase), `RootDistributionUpdated`, `SoilPHUpdated`, `WaterDrained`, `SOMDecomposed`, `RedoxChanged`

### Visualization
Time-series scripts include profile-sum P pools and P-stress in the full integration plot. pH over time is plotted from the Chemistry module.

### Notes and assumptions
- Parameters are intentionally simple and documented in code constants. Replace with calibrated process rates as data becomes available.

