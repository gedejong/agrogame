---
module: agrogame.plant
doc_type: module
references:
  - "WOFOST/SUCROS — RUE-driven biomass partitioning"
  - "DSSAT — root depth and water-uptake submodels"
key_classes: []
key_events: []
primary_tests:
  - tests/test_roots.py
  - tests/test_biomass_partitioning.py
  - tests/test_root_zone_uptake.py
related_adrs: [ADR-002, ADR-013, ADR-023]
---

# Plant

Plant-side modules that do not live under `agrogame.soil`. Canopy and
phenology sit under `agrogame.soil` (`agrogame.soil.canopy`,
`agrogame.soil.phenology`).

## Submodules

- `agrogame.plant.roots`: `RootModule`, root depth and per-layer root
  fractions.
- `agrogame.plant.nitrogen`: `PlantNitrogenModule` and `PlantNitrogenRuntime`,
  the whole-shoot N stock, critical-N dilution curve, NNI and N stress
  ([ADR-013](adr/ADR-013-plant-nitrogen-stock.md)).
- `agrogame.plant.stress`: the FAO-56 root-zone water stress functions (below)
  and `StressCalculator`, which turns supply and demand into 0-1 stress
  factors.
- `agrogame.plant.biomass`: `BiomassPartitioner`, stage-based partitioning
  with `BiomassPools`. The simulation does not use it; the canopy partitions
  the shoot share itself ([Canopy](canopy.md)).
- `agrogame.plant.presets`: `CropLibrary.get_preset(crop, climate)` loader
  for `data/crops/presets.yaml`.

## Root water uptake and water stress (Ks)

Transpiration follows FAO-56 root-zone water stress, with compensatory
extraction between layers (#535, [ADR-023](adr/ADR-023-root-zone-water-uptake.md)).
Each day, after soil evaporation and before transpiration,
`Evapotranspiration.actual_et`:

1. takes the rooted proportion r_i of each layer: 1 above the root depth, the
   fractional part in the layer holding it, 0 below (APSIM's `RootProportion`);
2. sums TAW = Σ r_i·(FC_i − WP_i)·Δz_i (FAO-56 Eq. 82) and the available water
   ASW = Σ r_i·max(0, θ_i − WP_i)·Δz_i, in mm;
3. adjusts the crop's Table 22 p for the day's ETc (the engine's ET0):
   p = p_table + 0.04·(5 − ETc), clamped to [0.1, 0.8];
4. computes Ks = clamp(ASW / ((1 − p)·TAW), 0, 1) (Eq. 84, with RAW = p·TAW,
   Eq. 83), so Ks is 1 until depletion passes RAW and falls linearly to 0 at
   wilting point;
5. extracts Ta = min(Ks·Tp, water above WP in layers with a positive root
   fraction). The demand is split by root fraction, and any layer's share
   beyond its water above WP is reassigned to the other rooted layers in
   proportion to their fractions, until met or exhausted (Jarvis 1989).

Root depth sets how much water the crop can count on (TAW grows with depth);
root fractions set where it comes from. No rooted layer means no
transpiration. `WaterStressComputed.stress` stays Ta/Tp, which equals Ks
whenever the rooted layers can deliver Ks·Tp.

The crop's p is the top-level `depletion_fraction_p` in
`data/crops/presets.yaml` (FAO-56 Table 22; read into
`RootParams.depletion_fraction_p`, default 0.50): maize, sorghum and both
wheats 0.55, soybean 0.50, rice 0.20 (Table 22's "of saturation" value applied
to TAW), grape 0.45. The pure functions live in `agrogame.plant.stress`
(`root_zone_water_mm`, `depletion_fraction_for_etc`,
`water_stress_coefficient`), shared with the `/forecast` projection, which
keeps the unadjusted p.

## Roots after maturity

The root front stops at physiological maturity (#539).
`RootModule._stage_multiplier` returns 0.0 at MATURITY, ahead of any crop
override in `RootParams.stage_multipliers`, so the depth and the per-layer
root fractions hold their maturity values. This follows CERES-Maize, where the
front advances only on days with new root growth (DSSAT-CSM `MZ_ROOTS.for`;
Jones et al. 2003), APSIM Next Generation, whose `RootFrontVelocity` is 0 by
maturity (Holzworth et al. 2014), and WOFOST, which stops the front once root
partitioning reaches 0 (de Wit et al. 2019). APSIM and WOFOST stop it earlier,
around anthesis; aligning the pre-maturity stage table is a calibration
question outside #539.

Root turnover continues at `turnover_rate_per_day` while the crop stands, as
in APSIM's daily root senescence, and still emits `RootTurnoverOccurred`.
N, P, S and micronutrient uptake stop at maturity as well
([ADR-013](adr/ADR-013-plant-nitrogen-stock.md), amendment 2026-11-24).
Water uptake stops too, through the canopy: a determinate crop has no green
leaf from its first MATURITY step, so it transpires nothing while it stands;
grape keeps a transpiring canopy, as the FAO-56 grape rows end the season
above Kc_min (#623, ADR-013 amendment 2026-11-25, [Canopy](canopy.md)).

## Related

- [Canopy](canopy.md) — `agrogame.soil.canopy`
- [Phenology](phenology.md) — `agrogame.soil.phenology`
