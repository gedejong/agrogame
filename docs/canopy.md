---
module: agrogame.soil.canopy
doc_type: module
references:
  - "Beer–Lambert canopy light interception (Monsi & Saeki 1953)"
  - "WOFOST/SUCROS RUE-based biomass accumulation"
  - "DSSAT phenology-coupled senescence"
key_classes:
  - CanopyModule
  - CanopyParams
  - CanopyState
  - CanopyFluxes
key_events:
  - LightIntercepted
  - BiomassAccumulated
  - LAIUpdated
  - CanopyIntercepted
  - CanopyEvaporated
  - GrainNumberSet
primary_tests:
  - tests/test_canopy.py
  - tests/integration/test_realism.py
related_adrs: [ADR-002, ADR-014]
---

Canopy summary

- Interception: Beer–Lambert `fraction = 1 - exp(-k * LAI)`
- Biomass: `biomass = intercepted_PAR * RUE * temp_factor * min(water, nutrient)`
  (see [Stress integration](#stress-integration))

### Radiation convention (ADR-014)

The day-tick radiation field is **incoming shortwave Rs** (raw), not PAR. The
canopy derives incident PAR *inside* this module as `PAR = PAR_FRACTION * Rs`
(`PAR_FRACTION = 0.48`; `agrogame/weather/constants.py`) before Beer–Lambert
interception, so `RUE` (`rue_g_per_mj`) multiplies intercepted **PAR** and its
presets carry true vs-intercepted-PAR literature values (C4 maize ~3.3–4.0; C3
cereals ~2.7–3.0). Never feed shortwave directly to RUE. See
[ADR-014](adr/ADR-014-radiation-convention.md).
- LAI: `ΔLAI = SLA * new_leaf_biomass * (1 - LAI/LAImax) - LAI * sen_rate`
- Phenology: higher senescence in grain fill
- Maturity growth stop (#433): net canopy assimilation is gated to zero once the
  crop reaches `MATURITY` (`_growth_multiplier` → 0), matching the DSSAT/APSIM
  physiological-maturity convention — a senescing canopy no longer accretes
  biomass.
- No green leaf after maturity (#623): a determinate crop (maize, wheat,
  sorghum, rice, soybean) senesces all green leaf at its first `MATURITY`
  canopy step, so LAI is 0.0 from that day and the crop transpires nothing
  while it stands. The canopy phase runs after `et` (ADR-010), so the
  maturity day's own ET, and the whole season to maturity, are unchanged.
  The reference models end the crop at maturity by default: WOFOST
  `crop_finish` at DVSEND (PCSE `phenology.py:473-476`, `engine.py:330-333`,
  `classic_waterbalance.py:421-422`) and DSSAT-CSM harvest at maturity,
  `IHARI = 'M'` (`AUTHAR.for:152-154`, `IPSIM.for:155`). A standing crop
  reaches the same state within days: CERES-Wheat senesces the last green
  leaf to zero at LSPHE 6.3, 60 °C·d after maturity (`CER_Growth.for:818-822`,
  `WHCER048.ECO`/`.SPE`), and FAO-56 puts Kcb_end for field-dried grain maize
  at 0.15, which is Kc_min for dry bare soil (Allen et al. 1998, Tables 12 and
  17). The preset flag `green_leaf_dies_at_maturity` (default `true`) is
  `false` for grape, so it keeps the peak grain-fill senescence rate. Its
  MATURITY is fruit ripeness on a vine that still transpires: the FAO-56
  grape rows (table/raisin and wine) end the season at Kc_end 0.45 (Table 12)
  and Kcb_end 0.40 (Table 17), above Kc_min 0.15–0.20 for dry bare soil
  (Eq. 76). By analogy only, Table 12 footnote 18, which sits on the
  deciduous fruit- and nut-tree rows (almond, apple/cherry/pear,
  apricot/peach, walnut) and not on grapes, gives those trees' Kc_end as the
  value prior to leaf drop.
- Events: `LightIntercepted`, `BiomassAccumulated`, `LAIUpdated`

### Stress integration

The day's biomass increment is intercepted PAR × RUE × temp_factor ×
min(water, nutrient) (`CanopyModule.calculate_biomass_growth`).

- **water** is the mean of Ta/Tp (`WaterStressComputed`) over the last
  `stress_memory_days` days (default 7), multiplied by a factor that lowers
  RUE under high vapour-pressure deficit (`CanopyRuntime._vpd_rue_factor`).
- **nutrient** is the Liebig minimum of the N, P, S, Fe, Zn and Mn factors
  from `NutrientStressComputed`. N comes from the nitrogen nutrition index,
  NNI = actual / critical shoot N% (`PlantNitrogenModule.stress_from_nni`,
  [ADR-013](adr/ADR-013-plant-nitrogen-stock.md)). P and S are uptake /
  demand. Fe, Zn and Mn are the lower of uptake / demand and a response to
  the topsoil concentration (`MicronutrientCycle`).

The factors scale growth with the same weight at every stage; there is no
stage-dependent sensitivity. Water and nutrient stress lower grain number
only through lower growth in the grain-set window (below). Drought senescence reads the day's
Ta/Tp directly (`wilt_stress_threshold`, see
[Configuration](configuration.md#canopy)).

### Grain sink-source model (#321)

Grain is no longer a fixed harvest-index fraction of daily biomass. When a
crop preset sets `grains_per_g_source > 0`, the canopy uses a two-stage
CERES-style model so harvest index becomes an *emergent*, bounded outcome:

1. **Grain number (floret fertility).** Entering `GRAIN_FILL` snapshots
   canopy biomass. Over a peri-anthesis critical window
   (`grain_set_window_gdd`), potential grain number is set to
   `grains_per_g_source * (biomass growth in the window)`, then frozen and
   announced via `GrainNumberSet`. Because that window growth already
   integrates temperature (cold), water and N stress through the RUE source
   term, all three stresses in the window lower grain number (Andrade et al.
   1999; Fischer 1985; DSSAT CERES `G1`). A floor of
   `grains_per_g_source * grain_set_floor_frac * (biomass at window start)`
   stands for the grains initiated on spike/ear structures built before
   anthesis, so a window with no net growth still sets a small population
   from pre-anthesis reserves rather than none (CERES-Wheat scales grain
   number with stem mass at anthesis; Ritchie & Otter 1985).
2. **Grain filling (kernel weight).** Each day a fill *demand* =
   `grain_number * kernel_fill_rate_mg_per_grain_day` (bounded by the
   remaining total sink `grain_number * potential_kernel_weight_mg`; in CERES
   this is `G3` × fill duration) is met from current assimilate first, then
   topped up from remobilised stem (`remobilization_fraction`) and
   senescing-leaf (`leaf_remob_fraction`) reserves (Gebbing & Schnyder 1999;
   Blum 1998). There is no
   per-day heat term in this split: a cap on the current-assimilate share was
   refilled from the stem reserve and never changed yield, so it was retired
   (#664). Realised kernel weight (`grain / grain_number`) still drops under stress —
   via lower current assimilate and a finite reserve pool — just not to zero.
   The sink cap normally binds before grain fill ends: at 9 mg/kernel/d a
   290 mg maize kernel is full about 42 days into a 94-111-day Kenya fill,
   after which assimilate goes to stem. `kenya_highlands` maize therefore
   carries a highland-hybrid potential of 403 mg (#432; Cooper 1979: constant
   kernel growth rate, fill 69 → 96 d from 1268 to 2250 m), while temperate
   presets keep 290 mg (Tollenaar & Bruulsema 1988).
3. **Emergent, bounded HI.** Cumulative grain is capped at
   `hi_max * total_biomass` (physiological ceiling ~0.50-0.55 for cereals,
   0.45 for soybean). Grain number, not the cap, is the dominant yield lever
   in unstressed runs.

Remobilisation and the cap are internal transfers, so total biomass is
unchanged. `grains_per_g_source == 0` keeps the legacy fixed-`harvest_index`
allocation; among the shipped presets only grape (`grains_per_g_source` 0)
uses it. The `hi_max`
cap applies on both paths: on the legacy path the daily stem remobilisation
(`remobilization_fraction`) would otherwise compound grain past the crop's
ceiling. Soybean runs on the sink-source path with seed-crop parameters
(seeds per g of pod-set assimilate, a 250-GDD pod-set window, 160 mg
potential seed weight, 5 mg/seed/day fill; Egli 1998; CROPGRO pod
addition). State (`grain_number`) resets on `Harvested` and round-trips
through `to_dict`/`from_dict`.

### Rainfall interception

Canopy rainfall interception is wired only into the legacy water balance
(`agrogame/soil/water/legacy.py`), not into the simulation's cascading water
model. See [Interception](interception.md).
