---
module: agrogame.soil.nitrogen
doc_type: module
references:
  - "DSSAT CENTURY/CERES nitrogen submodels"
  - "DSSAT-CSM SOILNI.for — nitrification (Gilmour 1984)"
  - "FAO-56 — water/nitrogen interaction in canopy stress"
key_classes:
  - NitrogenCycle
  - SoilNitrogenState
  - NitrogenFluxes
key_events:
  - NitrificationOccurred
  - NutrientLeached
  - VolatilizationOccurred
  - MassFlowNSupplyComputed
  - ProtonLoadOccurred
primary_tests:
  - tests/test_soil_nitrogen.py
  - tests/test_nitrogen_volatilization_massflow.py
  - tests/unit/test_proton_budget.py
  - tests/unit/test_nitrification_dssat.py
  - tests/integration/test_realism.py
related_adrs: [ADR-002, ADR-006, ADR-013, ADR-020, ADR-025]
---

Nitrogen module summary

- Core: `NitrogenCycle` processes (mineralization, nitrification, denitrification, volatilization, uptake)
- Mineralization: in the game, SOM mineral N arrives as `SOMDecomposed` and goes to NH4. The game builds the cycle with `enable_self_mineralization=False` (#351), so the cycle's own `organic_n` mineralization, and its `MineralizationOccurred` event, run only in a standalone cycle; see [microbial.md](microbial.md#som-coupling)
- Subscribes to water events to move NO3 with drainage
- Emits: `MineralizationOccurred` (standalone only), `NitrificationOccurred`, `DenitrificationOccurred`, `N2OEmitted`, `VolatilizationOccurred`, `NutrientLeached`, `MassFlowNSupplyComputed`, `ProtonLoadOccurred`
- Proton budget (#492, ADR-020): each transformation adds its stoichiometric H+ per N to a per-layer budget, released at `DayTick(day_end)` as `ProtonLoadOccurred` (urea hydrolysis at application); soil chemistry turns it into pH through the buffer capacity. See `docs/soil.md`.

Daily step inputs
- temperature, plant demand, root fractions, optional per-layer pH

### Nitrification

`_nitrify_layer` takes DSSAT-CSM `Soil/Inorganic_N/SOILNI.for:620-679` whole
(#730, ADR-025). The day's nitrified fraction of a layer's NH4 is
`NFAC = clamp(TFACTOR x WF2 x PHFACT, 0, 1)`, with no residual:

- temperature: `TFACTOR = exp(-6572 / (T + 273.0) + 21.4)`, 0.069 at 0 °C,
  0.357 at 20 °C, 1 at 34.1 °C. DSSAT's source says "based on Gilmour";
  Gilmour 1984 (SSSAJ 48:1262-1266) fits an Arrhenius rate over 16-28 °C. T is
  the daily mean air temperature, the soil-temperature proxy (#462);
- water: `WF2`, with WFPS = theta / theta_sat: `3.15 WFPS - 0.1` up to WFPS 0.4,
  1 from there to field capacity, `-2.5 WFPS + 2.55` above it (0.05 at
  saturation). The wet limb is nitrification's only wet-side response;
- pH: `PHFACT = max(0, min(1, 0.33 pH - 1.36))`, 0 at pH 4.12 and 1 from 7.15
  (#558). Field data keep nitrification pH-sensitive above 6: ~89 % of
  fall-applied NH3 nitrified by mid-April above pH 7.5, ~39 % below 6.0
  (Kyveryga et al. 2004, SSSAJ 68:545-551).

Nitrification reads no microbial activity index, fungal:bacterial weight or
aeration factor (ADR-025). DSSAT's flood branch, bund lag, nitrification
inhibitor and nitrifier N2O/NO split are not ported (#619 owns N2O).
Nitrification adds 2 mol H+ per mol N to the proton budget (ADR-020).

### NH3 volatilisation

Uptake and nitrification remove the exposed-fertiliser tag in proportion to
NH4 removed from the mixed surface pool. Complete removal clears the tag
before mineralisation or another application can replenish NH4. Subsoil
removal leaves the surface tag unchanged.

Only the surface layer volatilises. Surface-applied urea hydrolyses in a band whose pH
rises to about 9, where roughly a third of the ammoniacal N is dissolved NH3.
`SoilNitrogenState.surface_fertilizer_nh4_kg_ha` tracks that exposed share of the
layer-0 NH4; it loses `volatilization_base_rate` (5 %/day at 20 °C, Q10 = 2, capped at
`volatilization_max_rate`) until dissolution, rain and diffusion incorporate it at
`fertilizer_incorporation_rate_per_day` (15 %/day). Without nitrification (as at pH 4)
the cumulative loss from a surface urea dressing is ~25 % of the applied N, inside the
10–30 % field range (Bouwman, Boumans & Batjes 2002, Global Biogeochem. Cycles 16: 1024).
In play nitrification drains the exposed NH4 within one to two weeks, and the loss on NL
loam maize is about 8 % of the applied N, below that range (issue 743). Native and
incorporated NH4 sits at the bulk soil pH, where the NH3 fraction is ~1 % of the band
value (Henderson–Hasselbalch, pKa 9.25), and loses that fraction of the base rate: a few
kg N/ha per season at most on unfertilised soil (Sommer, Schjoerring & Denmead 2004,
Adv. Agron. 82). `apply_urea` on layer 0 feeds the exposed pool; deeper placements and
`apply_ammonium_nitrate` (an acid-forming salt, 1–3 % field loss) do not. The exposed
pool is part of the soil snapshot.

### Mass flow

`TranspirationByLayer` triggers a per-layer estimate of the nitrate the transpiration
stream could carry to the roots (layer NO3 concentration × water extracted, bounded by
the pool). It is published as `MassFlowNSupplyComputed(total_kg_ha, by_layer)` and
exposed as `NitrogenCycle.massflow_supply_kg_ha`; it debits nothing. Plant uptake in
`daily_step` is demand-driven and capped by the mineral N in each rooted layer
(ADR-013), so the mass-flow figure says whether convection alone could meet the crop's
demand or diffusion must contribute.

### Uptake residual

Roots cannot extract a layer's last mineral N (#694). Uptake stops at 0.25 mg/kg
NO3-N and 0.5 mg/kg NH4-N, the CERES `XMIN` (DSSAT-CSM v4.8.6.0
`MZ_NUPTAK.for:211-214`, shared by CERES-Sorghum and CROPGRO; Jones et al. 2003,
Eur. J. Agron. 18:235-265). Per layer that is `0.25 × BD × depth_cm / 10` and
`0.5 × BD × depth_cm / 10` kg N/ha, about 11–14 kg N/ha over a 1 m profile. A layer
at or below its residual gives nothing, and its shortfall is not passed to other
layers. Only uptake is floored: leaching, denitrification, nitrification and
volatilisation can still take a layer below it, as in DSSAT. When #694 merged,
unfertilised maize held about 10 kg N/ha in the profile through the season.

### Stress signal

After daily uptake, a nutrient stress factor `stress_N = uptake/demand` (clamped to [0, 1]) is emitted via `NutrientStressComputed(nutrient="N")`.

