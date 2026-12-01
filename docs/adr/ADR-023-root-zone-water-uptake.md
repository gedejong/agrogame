# ADR-023: Root water uptake from FAO-56 root-zone water stress, with compensatory extraction

## Status

Accepted. Edwin ruled on 2026-11-18 (#535): D1, the FAO-56 root-zone Ks with
compensatory extraction, and D3, rice p = 0.20, both as recommended. D2, which
re-anchored two Sahel realism bounds, was withdrawn on 2026-12-01: once the
issue 586 station normals (ADR-019) had landed, neither bound failed, so no
realism bound changed.

## Context

Uptake split the transpiration demand across layers by root fraction in
advance and never redistributed it. Two failures followed:

- A rooted layer at wilting point capped Ta/Tp at 1 − its root share, however
  wet the other layers were. NL × loam maize, day 90: 0.639 = 1 − 0.361.
- A root zone 75 to 92 % depleted reported no stress whenever no layer sat
  exactly at wilting point (Sahel maize, seed 42).

Ta/Tp drives growth, drought senescence, grain number and ADR-017's drought
alert. The defect was found in #526, where it set the sign of the season-1
tillage effect, and in #524 (W3), where deeper roots cost grain.

The engine's per-layer state is θ, FC, WP, root depth and root fractions. It has
no root length density, and its soil profiles end at 100 to 110 cm.

## Decision

1. **Ks follows FAO-56 Eq. 84** over the rooted zone (Allen et al. 1998, FAO
   Irrigation and Drainage Paper 56, ch. 8):
   - TAW and the available water come from Eq. 82, over the rooted proportion
     of each layer.
   - p is the crop's Table 22 value, adjusted for ETc: p + 0.04·(5 − ETc),
     clamped to 0.1 to 0.8. ETc is the day's engine ET0.
   - Ks is computed after the day's soil evaporation and before transpiration.
2. **Ta = min(Ks·Tp, water above WP in rooted layers).** Extraction follows the
   root fractions. A dry layer's share is reassigned to the wetter rooted
   layers in proportion to their fractions (Jarvis 1989, J. Hydrol.
   107:57-72), and no layer goes below WP.
3. **`WaterStressComputed.stress` stays Ta/Tp,** and now equals FAO-56 Ks
   whenever Ks·Tp is deliverable. ADR-017's drought alert reads it unchanged:
   Ks < 0.4 means depletion beyond p + 0.6·(1 − p) of TAW, about 82 % for maize
   at ETc 5 mm/d.
4. **No rooted layer, no transpiration.** The uniform-fraction fallback in
   `ETRuntime` is removed.
5. **Engine and forecast share one implementation:** `root_zone_water_mm`,
   `depletion_fraction_for_etc` and `water_stress_coefficient` in
   `agrogame.plant.stress`.
   - The forecast (#383, #689) imports these functions and keeps the crop's
     unadjusted p. Mirroring the ETc adjustment is issue 704.
   - p is read from the crop's top-level `depletion_fraction_p` in
     `data/crops/presets.yaml` (FAO-56 Table 22, #660) into
     `RootParams.depletion_fraction_p`, which defaults to 0.50, FAO-56's
     generic value.
   - Table 22 values: maize, sorghum and both wheats 0.55; soybean 0.50; grape
     (wine) 0.45; rice 0.20 (D3). For rice, Table 22's "0.20 of saturation"
     (paddy) is applied to TAW, as the only cited value.

## Consequences

**Realism:** `tests/integration/test_realism.py` passes 57/57 with no change to
the file. Seeds 42 to 51 (#615 policy d), shown as seed 42 / median, from main
`8b376e55` to this change:

| quantity | main | ADR-023 | bound (seed 42 asserted) |
|---|---|---|---|
| Sahel maize HI | 0.239 / 0.1995 | 0.214 / 0.1983 | 0.20 to 0.40 |
| Sahel maize AGB, g/m² | 725.0 / 750.6 | 724.7 / 750.4 | 400 to 1000 |
| Sahel maize grain, g/m² | 173.1 / 156.7 | 155.1 / 153.6 | |
| Sahel rice AGB, g/m² | 468.2 / 563.2 | 358.0 / 468.3 | 200 to 900 |
| Kenya rice AGB, 180 d, g/m² | 1038.1 / 1050.5 | 1090.5 / 1084.0 | 650 to 1100 |

- The same five Sahel maize seeds sit at or below HI 0.20 with and without this
  change, so the median below the floor predates it (#615).
- Kenya rice keeps 4 of 10 seeds above 1100 before and after.
- Under the pre-586 climate the same change had moved Sahel maize HI to 0.170
  and Sahel rice to 154, which is why D2 was first proposed.

**Mechanism:**
- Root fractions decide where water comes from; root depth decides how much,
  since TAW grows with the root depth.
- NL × loam maize day-90 Ks: 0.639 → 0.864.
- Sahel maize, seed 42: pre-maturity days with Ks ≥ 0.999 at depletion > 0.70
  go from 13 to 0.

**Catalog scenarios** (one season, seeds 42 to 46, through the API):
- Grain changes by at most ±2 %, except Sahel sorghum: 13.2 → 25.8 g/m².
- Drought alerts:
  - NL spring wheat 0.6 → 0 and NL winter wheat 0.4 → 0 per season. These were
    step artefacts (one layer at WP), not depletion.
  - Sahel sorghum unchanged at 1.0.
  - Kenya-highland maize: days with Ks < 0.4 rise 46.8 → 63.8.
- No field exceeds ADR-017's cap of 4 interrupts at any seed 42 to 51.

**#526:** the NL × loam season-1 tillage sign is corrected (+15.5 → −13.4 %).
The magnitudes need #526 B (PR #608), with which every arm is within ±1 %.

**Forecast:** the C5 measure of `test_forecast_agreement.py` (median
|W − Ks| at row 5, in gauge points, bound 6.0) moves both ways:

| field | before | after |
|---|---|---|
| kenya_maize | 4.83 | 1.35 |
| nl_maize | 0.00 | 0.42 |
| sahel_sorghum | 0.00 | 2.86 |
| kenya_wheat | 0.00 | 0.00 |

The forecast keeps the unadjusted p; mirroring the ETc adjustment is issue 704.

**New crops:** a new crop preset must cite its FAO-56 Table 22 p.

## Alternatives Considered

- **CERES** (Ritchie 1998; DSSAT `ROOTWU`/`XTRACT`). It needs root length
  density. Derived from the engine's uncalibrated root biomass, it starved
  seedlings (−39 % early biomass), killed Sahel winter wheat and raised NL maize
  drought alerts twelvefold, breaking ADR-017's cap.
- **APSIM** (kl·(SW − LL)·RootProportion). It needs kl calibrated together with
  profile depth. On profiles of about 1 m, kl·TAW stayed below demand even at
  FC: irrigated Sahel maize lost 46 % of its AGB.
- **Redistribution with no supply limit** (the #526 prototype). It shows no
  stress until every rooted layer reaches WP, then falls off a cliff, and it
  produced more drought alerts.
- **Path back to a lineage supply model.** Once root length density is a
  state and the profiles reach rooting depth, revisit APSIM kl.

## References

- Allen, R.G., Pereira, L.S., Raes, D., Smith, M. (1998). *Crop
  evapotranspiration*. FAO Irrigation and Drainage Paper 56, ch. 8, Eq. 82-84,
  Table 22.
- Jarvis, N.J. (1989). A simple empirical model of root water uptake. J.
  Hydrol. 107:57-72.
- Ritchie, J.T. (1998). Soil water balance and plant water stress. In
  *Understanding Options for Agricultural Production*, 41-54.
- #535: the refinement (measured comparison of the formulations), the
  re-refinement of 2026-12-01 and the rulings. ADR-017 (alerts) and ADR-019
  (climate normals).
