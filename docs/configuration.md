# Configuration

AgroGame provides versioned JSON Schemas and a small CLI to validate and compose
configuration files. This page is the human-readable reference for every
configuration type: one parameter table per schema, with units, ranges, defaults,
and cross-links to the model docs that consume each parameter.

!!! note "Schemas are the source of truth"
    The JSON Schemas under
    [`agrogame/config/schemas/`](https://github.com/gedejong/agrogame/tree/main/agrogame/config/schemas)
    define units (via field names) and ranges (`minimum` / `maximum` / `enum`).
    The tables below are a **mirror** maintained by hand. If a table and its
    schema ever disagree, the schema wins — please open an issue (or a PR fixing
    the table). Where a field is unbounded in the schema, the table gives an
    **agronomically sensible recommended range, explicitly marked `guidance`**;
    those bounds are advisory, not enforced by validation.

## Schemas and tools

- Schemas live under `agrogame/config/schemas/` and cover: crop parameters, crop
  presets, soil, weather series (JSON), climate presets, management events, and
  the economy price table.
- The CLI validates against the `crop`, `soil`, `weather` and `management`
  schemas. The crop-preset, soil and climate loaders validate their files on
  load; the JSON weather loader runs the `weather` schema but ignores a
  failure. No CLI command or loader validates against the economy schema.
- Validate a file against a schema:
  ```bash
  poetry run agrogame validate crop data/samples/crops.yaml
  poetry run agrogame validate soil data/soils/presets.yaml
  ```
- Compose multiple layers into a final YAML (later files override earlier):
  ```bash
  poetry run agrogame build crop out.yaml base.yaml override.yaml
  ```
- Watch files and emit a `ConfigReloaded` event on changes (for UIs/integration):
  ```bash
  poetry run agrogame watch crop data/samples/crops.yaml
  ```

Defaults listed below are the values applied by the preset loaders
(`agrogame/plant/presets.py`, `agrogame/weather/presets.py`) when an optional
field is omitted; required fields have no default and must be supplied.

### Config wizard

`agrogame wizard` scaffolds a new crop or soil configuration interactively. It
seeds defaults from bundled templates (maize, loam), shows an inline unit +
range hint on every prompt, validates each value as you type (re-prompting on
out-of-range or non-numeric input), and runs a full-document validation before
writing. Press Enter to accept a default.

```bash
poetry run agrogame wizard
```

Example transcript (soil path, accepting defaults):

```text
Scaffold which config? (crop/soil) [crop]: soil
Soil key [default loam]:
Display name [default Loam - Custom]:
field_capacity [0-0.8 m3/m3, default 0.25]:
wilting_point [0-0.8 m3/m3, default 0.12]:
saturation [0-0.8 m3/m3, default 0.45]:
bulk_density_g_cm3 [0.5-2 g/cm3, default 1.45]:
ksat_mm_per_hour [0-500 mm/h, default 15.0]:
organic_matter_pct [0-100 %, default 2.0]:
initial_no3_kg_ha [0-500 kg/ha, default 10.0]:
initial_nh4_kg_ha [0-500 kg/ha, default 4.0]:
initial_p_kg_ha [0-500 kg/ha, default 20.0]:
Output path (YAML): my_soil.yaml
Wrote my_soil.yaml
```

The wizard writes the runtime shapes:

- **crop** emits `crops.<key>.{phenology,canopy,roots}` — the shape
  `load_crop_presets` consumes (validated against the `crop_preset` schema).
- **soil** emits the `data/soils/presets.yaml` shape (validated against the
  `soil` schema and the `SoilLibrary` model).

If the chosen output path already exists, the wizard asks for confirmation
before overwriting; declining leaves the original file untouched. The input
source is injectable (`run_wizard(in_stream, out_stream)`), so the flow is
unit-testable without a TTY.

---

## Crop parameters — `crop.json`

The minimal thermal-time / roots / biomass parameter set used by the core
growth engine (distinct from the richer [crop preset](#crop-preset-crop_presetjson)).
A file is `{ "crops": { "<key>": { …cropParameters… } } }`.

- **Schema:** [`crop.json`](https://github.com/gedejong/agrogame/blob/main/agrogame/config/schemas/crop.json)
  (with [`common.json`](https://github.com/gedejong/agrogame/blob/main/agrogame/config/schemas/common.json))
- **Model docs:** [Phenology](phenology.md) · [Canopy](canopy.md) · [Plant](plant.md)

| Field | Type | Unit | Range / enum | Default | Description |
|---|---|---|---|---|---|
| `name` | string | — | — | *(required)* | Crop identifier or human-readable name. |
| `thermal_time.base_temp_c` | number | °C | 0–15 | *(required)* | Base temperature below which no thermal time accrues. |
| `thermal_time.emergence_dd` | number | °C·day (GDD) | > 0 | *(required)* | Growing-degree-days from sowing to emergence. |
| `thermal_time.flowering_dd` | number | °C·day (GDD) | > 0 | *(required)* | GDD from sowing to flowering. |
| `thermal_time.maturity_dd` | number | °C·day (GDD) | > 0 | *(required)* | GDD from sowing to physiological maturity. |
| `roots.max_depth_cm` | number | cm | > 0 (guidance: 30–300) | *(required)* | Maximum rooting depth. The root front is also capped at the soil profile's total depth (DSSAT, APSIM). |
| `roots.growth_rate_cm_per_day` | number | cm/day | > 0 (guidance: 0.5–4) | *(required)* | Downward root-front extension rate. |
| `roots.distribution` | array[number] | fraction per layer | ≥ 3 items, each ≥ 0 | *(required)* | Relative root density by layer (top→bottom). |
| `biomass.rue_g_per_mj` | number | g DM / MJ | > 0 (guidance: 1–4) | *(required)* | Radiation-use efficiency (biomass per MJ intercepted PAR). |
| `biomass.harvest_index` | number | fraction | 0 < HI ≤ 1 | *(required)* | Fraction of above-ground biomass in harvested organ. |
| `biomass.partition_vegetative` | object[string→number] | fraction | each ≥ 0 | *(required)* | Vegetative-stage dry-matter partitioning by organ. |
| `biomass.partition_reproductive` | object[string→number] | fraction | each ≥ 0 | *(required)* | Reproductive-stage dry-matter partitioning by organ. |

`thermal_time` allows additional properties, so crop-specific extras can be
attached without a schema change.

---

## Crop preset — `crop_preset.json`

The richer preset consumed by `CropLibrary.get_preset(crop_key, climate_key)`:
phenology, canopy dynamics, roots, and optional per-climate overrides. A file is
`{ "crops": { "<key>": { …cropPreset… } } }`.

- **Schema:** [`crop_preset.json`](https://github.com/gedejong/agrogame/blob/main/agrogame/config/schemas/crop_preset.json)
- **Model docs:** [Phenology](phenology.md) · [Canopy](canopy.md) · [Plant](plant.md)

### Preset top level

| Field | Type | Unit | Range / enum | Default | Description |
|---|---|---|---|---|---|
| `name` | string | — | — | *(required)* | Human-readable crop name. |
| `phenology` | object | — | see below | *(required)* | Thermal-time development parameters. |
| `canopy` | object | — | see below | *(required)* | Light interception, RUE, LAI and stress dynamics. |
| `roots` | object | — | see below | *(optional)* | Root growth parameters. |
| `n_fixation_credit_kg_ha` | number | kg N/ha | ≥ 0 | 0.0 | Symbiotic N credited to the soil (legumes). |
| `tissue_n_conc_kg_kg` | number | kg N/kg DM | ≥ 0 | 0.03 | Read by the loader; the simulation does not use it. N demand comes from the critical-N curve ([ADR-013](adr/ADR-013-plant-nitrogen-stock.md)). |
| `tissue_p_conc_kg_kg` | number | kg P/kg DM | ≥ 0 | 0.003 | P demand is the daily biomass increment × this × 0.5 (DSSAT CERES), with a small floor. |
| `tissue_s_conc_kg_kg` | number | kg S/kg DM | ≥ 0 | 0.002 | S demand, by the same formula as P. |
| `n_crit_a` | number | % N at 1 t/ha | > 0 | none → 5.70 | Coefficient a of the critical-N dilution curve N_crit% = a·W^−b, W in t/ha shoot DM. The fallback is the generic C3 curve of Greenwood et al. (1990). |
| `n_crit_b` | number | dimensionless | > 0 | none → 0.50 | Dilution exponent b of the same curve. |
| `n_crit_reference_biomass_t_ha` | number | t DM/ha | > 0 | none → 1.0 | Shoot DM below which the curve is held flat. |
| `depletion_fraction_p` | number | fraction | 0 < p < 1 | none → 0.50 | FAO-56 Table 22 depletion fraction p for no stress (RAW = p·TAW). The ET module adjusts it for ETc and reads Ks from it ([Plant](plant.md)). |
| `harvest_product` | object | none | `name` (non-empty string) and `dry_matter_fraction` (0 < f ≤ 1), both required | grain, 1.0 | What the crop sells. Sold mass = harvested dry mass / `dry_matter_fraction`. |
| `climate_overrides` | object | — | — | *(none)* | Per-climate parameter overrides (e.g. calibrated posteriors). |

### `phenology`

- **Model doc:** [Phenology](phenology.md)

| Field | Type | Unit | Range / enum | Default | Description |
|---|---|---|---|---|---|
| `base_temperature_c` | number | °C | guidance: 0–15 | *(required)* | Base temperature for GDD accrual. |
| `max_temperature_c` | number | °C | guidance: 25–45 | *(required)* | Upper cutoff temperature for GDD accrual. |
| `emergence_gdd` | number | °C·day (GDD) | ≥ 0 | *(required)* | GDD from sowing to emergence. |
| `flowering_gdd` | number | °C·day (GDD) | ≥ 0 | *(required)* | GDD from sowing to flowering. |
| `maturity_gdd` | number | °C·day (GDD) | ≥ 0 | *(required)* | GDD from sowing to maturity. |
| `photoperiod_sensitivity` | number \| null | 0–1 multiplier | guidance: 0–1 | null (disabled) | Day-length sensitivity of development. |
| `vernalization_required_units` | number \| null | vernalization days | guidance: 0–70 | null (disabled) | WOFOST VERNSAT: saturated vernalization requirement. Below it, pre-anthesis development is slowed by VERNFAC; it no longer gates flowering ([Phenology](phenology.md), #576). |
| `vernalization_base_units` | number \| null | vernalization days | ≥ 0, < `vernalization_required_units` | 0 | WOFOST VERNBASE: below it, pre-anthesis development stops (winter wheat 9 d, `Winter_wheat_102`). |

### `canopy`

- **Model doc:** [Canopy](canopy.md)

| Field | Type | Unit | Range / enum | Default | Description |
|---|---|---|---|---|---|
| `extinction_coefficient_k` | number | unitless (Beer–Lambert) | 0–1 | *(required)* | Canopy light-extinction coefficient. |
| `rue_g_per_mj` | number | g DM / MJ | ≥ 0 (guidance: 1–4) | *(required)* | Radiation-use efficiency. |
| `sla_m2_per_g` | number | m²/g | ≥ 0 (guidance: 0.01–0.04) | *(required)* | Specific leaf area (leaf area per g leaf DM). |
| `lai_max` | number | m²/m² | ≥ 0 (guidance: 1–8) | *(required)* | Maximum leaf area index. |
| `senescence_rate_per_day` | number | /day | ≥ 0 | 0.01 | Baseline LAI senescence rate. |
| `temp_base_c` | number | °C | guidance: 0–15 | 8.0 | Cardinal base temp for RUE scaling. |
| `temp_opt_c` | number | °C | guidance: 20–35 | 30.0 | Cardinal optimum temp (RUE factor = 1). |
| `temp_max_c` | number | °C | guidance: 35–48 | 42.0 | Cardinal max temp (RUE factor = 0). |
| `initial_lai_at_emergence` | number | m²/m² | ≥ 0 | 0.1 | LAI bootstrap value at emergence. |
| `senescence_vegetative_fraction` | number | fraction | 0–1 | 0.1 | Senescence-rate multiplier during vegetative stage. |
| `leaf_fraction_vegetative` | number | fraction | 0–1 | 0.7 | Daily biomass allocated to leaf, vegetative stage. |
| `leaf_fraction_flowering` | number | fraction | 0–1 | 0.4 | Daily biomass allocated to leaf, flowering stage. |
| `leaf_fraction_grain_fill` | number | fraction | 0–1 | 0.15 | Daily biomass allocated to leaf, grain-fill stage. |
| `senescence_flowering_fraction` | number | multiplier | ≥ 0 | 0.5 | Senescence multiplier at flowering. |
| `senescence_grain_fill_max` | number | multiplier | ≥ 0 | 2.0 | Peak senescence multiplier at end of grain fill. |
| `grain_fill_duration_gdd` | number | °C·day (GDD) | ≥ 0 | 900.0 | GDD span over which senescence ramps. |
| `green_leaf_dies_at_maturity` | boolean | none | true or false | true | A determinate crop senesces all green leaf at its first MATURITY step; grape sets false ([Canopy](canopy.md)). |
| `stress_memory_days` | integer | days | ≥ 1 | 7 | Window for running-average water stress. |
| `wilt_stress_threshold` | number | fraction (Ta/Tp) | 0–1 | 0.3 | Water-stress onset: Ta/Tp below this triggers drought senescence. |
| `wilt_days_for_damage` | integer | days | ≥ 1 | 5 | Tolerance lag: consecutive sub-threshold days before daily senescence begins (one-time lag, not a repeating cycle). |
| `wilt_lai_loss_fraction` | number | fraction/day | 0–1 | 0.1 | Max daily LAI fraction lost at full severity. Each day past the lag, LAI loss = LAI × `wilt_lai_loss_fraction` × severity × depth-factor, where severity = (threshold − Ta/Tp) / threshold. A daily per-unit-leaf rate, not a discrete per-event step. |
| `drought_senescence_ref_depth_cm` | number | cm | ≥ 1 | 40.0 | Reference rooting depth for the depth modifier (FAO-56 TAW ∝ Zr). |
| `drought_senescence_depth_factor_min` | number | multiplier | ≥ 0 | 0.25 | Lower clamp on `ref_depth / current_depth`; deep-rooted floor (deeper roots senesce more slowly). |
| `drought_senescence_depth_factor_max` | number | multiplier | ≥ 0 | 2.0 | Upper clamp on `ref_depth / current_depth`; shallow-rooted/seedling cap (faster senescence). |
| `harvest_index` | number | fraction | 0–1 | 0.45 | Fixed HI (legacy path; used when `grains_per_g_source` = 0). |
| `grains_per_g_source` | number | grains·m⁻² per g·m⁻² | ≥ 0 | 0.0 | Grain number per unit peri-anthesis assimilate (0 = fixed-HI). |
| `grain_set_window_gdd` | number | °C·day (GDD) | ≥ 0 | 200.0 | Peri-anthesis critical window for grain set. |
| `grain_set_floor_frac` | number | fraction | not in the schema | 0.02 | Grain-set floor: `grain_number` ≥ `grains_per_g_source` × this × biomass at window start (grains initiated on pre-anthesis spike/ear structures). |
| `potential_kernel_weight_mg` | number | mg | ≥ 0 (guidance: 20–450) | 40.0 | Potential single-kernel weight; total grain sink = grain number × this (in CERES, `G3` × fill duration). |
| `kernel_fill_rate_mg_per_grain_day` | number | mg/grain/day | ≥ 0 | 1.0 | Potential single-kernel daily fill rate. |
| `hi_max` | number | fraction | 0–1 | 0.55 | Emergent-HI cap (cereal ceiling). |
| `remobilization_fraction` | number | fraction/day | 0–1 | 0.0 | Daily stem biomass remobilised to grain. |
| `leaf_remob_fraction` | number | fraction/day | 0–1 | 0.0 | Daily leaf pool remobilised to grain. |
| `frost_threshold_c` | number | °C | guidance: −5–2 | 0.0 | Tmin below which frost damages LAI. |
| `frost_damage_fraction` | number | fraction | 0–1 | 0.3 | LAI lost per frost event. |
| `cold_sterility` | object | — | optional | absent | Chilling as cold spikelet sterility on grain number (ORYZA2000; #495). Needs `grains_per_g_source > 0`. Absent: no chilling response. |
| `cold_sterility.tav_threshold_c` | number | °C | required | — | Daily mean below which cold degree-days accrue (rice 22.0). |
| `cold_sterility.dvs_start` | number | DVS | 0–2, < `dvs_end` | — | Sensitive window opens (rice 0.75). |
| `cold_sterility.dvs_end` | number | DVS | 0–2 | — | Sensitive window closes; `ChillingSterilityApplied` fires the next day (rice 1.2). |
| `heat_damage_threshold_c` | number | °C | guidance: 30–40 | 35.0 | Tmax above which a flowering or grain-fill day counts as heat exposure (`HeatDamageApplied`); no effect on growth. |
| `waterlog_days_for_damage` | integer | days | ≥ 1 | 3 | Consecutive saturated days before LAI loss. |
| `waterlog_lai_loss_fraction` | number | fraction | 0–1 | 0.15 | LAI lost per waterlogging-damage event. |

### `roots`

- **Model doc:** [Plant](plant.md)

| Field | Type | Unit | Range / enum | Default | Description |
|---|---|---|---|---|---|
| `max_depth_cm` | number | cm | ≥ 0 (guidance: 30–300) | 120.0 | Maximum rooting depth. The root front is also capped at the soil profile's total depth (DSSAT, APSIM). |
| `growth_rate_cm_per_day` | number | cm/day | ≥ 0 (guidance: 0.5–4) | 1.5 | Downward root-front extension rate. |
| `distribution` | string | — | `exponential`, `uniform`, `taproot` | `exponential` | Root density profile shape. |
| `root_allocation_fraction` | number | fraction | not in the schema | 0.2 | Below-ground share of the day's assimilate. |

---

## Soil — `soil.json`

Layered soil profiles used by the water balance and biogeochemistry modules. A
file is `{ "soils": { "<key>": { "name": …, "layers": [ …soilLayer… ] } } }`;
each profile needs **at least 3 layers**.

- **Schema:** [`soil.json`](https://github.com/gedejong/agrogame/blob/main/agrogame/config/schemas/soil.json)
  (texture enum from [`common.json`](https://github.com/gedejong/agrogame/blob/main/agrogame/config/schemas/common.json))
- **Model docs:** [Water balance](water.md) · [Nitrogen](nitrogen.md) · [Soil](soil.md)

### Profile

| Field | Type | Unit | Range / enum | Default | Description |
|---|---|---|---|---|---|
| `name` | string | — | — | *(required)* | Human-readable profile name. |
| `layers` | array[object] | — | ≥ 3 items | *(required)* | Ordered soil layers (top→bottom). |

### Layer (`layers[]`)

| Field | Type | Unit | Range / enum | Default | Description |
|---|---|---|---|---|---|
| `depth_cm` | number | cm | > 0 (guidance: 5–100) | *(required)* | Layer thickness. |
| `texture` | string | — | `sand`, `sandy_loam`, `loam`, `clay_loam`, `clay`, `peat` | *(required)* | USDA-style texture class. |
| `field_capacity` | number | m³/m³ (vol. water) | 0–0.8 | *(required)* | Water content at field capacity (θ_fc). |
| `wilting_point` | number | m³/m³ (vol. water) | 0–0.8 | *(required)* | Water content at permanent wilting point (θ_wp). |
| `saturation` | number | m³/m³ (vol. water) | 0–0.8 | *(required)* | Saturated water content (θ_sat, ≈ porosity). |
| `bulk_density_g_cm3` | number | g/cm³ | > 0 (guidance: 1.0–1.8) | *(required)* | Dry bulk density. |
| `ksat_mm_per_hour` | number | mm/hr | > 0 (guidance: 1–200) | *(required)* | Saturated hydraulic conductivity. |
| `organic_matter_pct` | number | % (mass) | ≥ 0 (guidance: 0–15) | *(required)* | Soil organic matter content. |
| `initial_no3_kg_ha` | number | kg N/ha | guidance: 0–100 | *(required)* | Initial nitrate-N in the layer. |
| `initial_nh4_kg_ha` | number | kg N/ha | guidance: 0–50 | *(required)* | Initial ammonium-N in the layer. |
| `initial_p_kg_ha` | number | kg P/ha | guidance: 0–100 | *(required)* | Initial plant-available phosphorus in the layer. |
| `initial_s_kg_ha` | number | kg S/ha | no bound in the schema | 12.0 | Initial plant-available sulfate S in the layer. |
| `clay_pct` | number | % (mass) | not in the schema | from texture | Clay content. When absent the loader takes it from the texture class (`TEXTURE_TO_CLAY`, `agrogame/soil/models.py`). |
| `initial_fe_ppm` | number | ppm (DTPA) | not in the schema | 10.0 | Initial DTPA-extractable Fe (Sims & Johnson 1991). |
| `initial_zn_ppm` | number | ppm (DTPA) | not in the schema | 1.2 | Initial DTPA-extractable Zn. |
| `initial_mn_ppm` | number | ppm (DTPA) | not in the schema | 18.0 | Initial DTPA-extractable Mn. |

The schema does not check physical consistency. The loader (`SoilLayer` and
`SoilProfile` in `agrogame/soil/models.py`) requires
`0 ≤ wilting_point < field_capacity < saturation ≤ 0.8` in every layer and a
total profile depth of at least 100 cm.

---

## Weather series — `weather.json`

A daily driver time series: a JSON **array** of per-day records. `date`,
`tmin_c`, `tmax_c` are required; the remaining fields may be `null` (or omitted),
in which case the ET / weather engine estimates them.

- **Schema:** [`weather.json`](https://github.com/gedejong/agrogame/blob/main/agrogame/config/schemas/weather.json)
- **Model docs:** [Weather](weather.md) · [Evapotranspiration](et.md)

| Field | Type | Unit | Range / enum | Default | Description |
|---|---|---|---|---|---|
| `date` | string | ISO date | `YYYY-MM-DD` | *(required)* | Calendar date of the record. |
| `tmin_c` | number | °C | guidance: −40–40 | *(required)* | Daily minimum air temperature. |
| `tmax_c` | number | °C | guidance: −30–55 | *(required)* | Daily maximum air temperature. |
| `rh_pct` | number \| null | % | guidance: 0–100 | null (estimated) | Mean relative humidity. |
| `wind_m_s` | number \| null | m/s | guidance: 0–20 | null (estimated) | Mean wind speed (typically at 2 m). |
| `rs_mj_m2` | number \| null | MJ/m²/day | guidance: 0–35 | null (estimated) | Incoming shortwave (solar) radiation. |
| `rn_mj_m2` | number \| null | MJ/m²/day | guidance: −5–30 | null (estimated) | Net radiation. |
| `albedo` | number \| null | fraction | guidance: 0–1 | null (estimated) | Surface albedo. |
| `precip_mm` | number \| null | mm | guidance: 0–200 | null (0) | Daily precipitation. |

---

## Climate preset — `climate.json`

Statistical climate descriptors used by the stochastic weather generator to
synthesise a `weather.json` series. A file is
`{ "climates": { "<key>": { …climatePreset… } } }`.

- **Schema:** [`climate.json`](https://github.com/gedejong/agrogame/blob/main/agrogame/config/schemas/climate.json)
- **Model docs:** [Weather](weather.md) · [Evapotranspiration](et.md)

One row per field. How the generator uses the monthly normals, rain normals and
temperature anomalies is described in [Weather](weather.md#monthly-normals-adr-019).

| Field | Type | Unit | Range / enum | Default | Description |
|---|---|---|---|---|---|
| `name` | string | — | — | *(required)* | Human-readable climate name. |
| `latitude_deg` | number | ° | −90–90 | *(required)* | Latitude (drives day length / extraterrestrial radiation). |
| `longitude_deg` | number | ° | −180–180 | *(required)* | Longitude. |
| `annual_mean_tmin_c` | number | °C | guidance: −20–30 | *(required)* | Annual mean daily minimum temperature. |
| `annual_mean_tmax_c` | number | °C | guidance: −10–45 | *(required)* | Annual mean daily maximum temperature. |
| `annual_temp_amplitude_c` | number | °C | ≥ 0 (guidance: 0–25) | *(required)* | Seasonal (summer–winter) temperature amplitude. Informational when the monthly temperature arrays are present. |
| `annual_mean_precip_mm_day` | number | mm/day | ≥ 0 (guidance: 0–15) | *(required)* | Annual mean daily precipitation. Informational when the rain normals are present, and then within 0.01 of `sum(monthly_precip_mm) / 365.25`. |
| `annual_mean_rh_pct` | number | % | 0–100 | *(required)* | Annual mean relative humidity. |
| `annual_mean_wind_m_s` | number | m/s | ≥ 0 (guidance: 0–10) | *(required)* | Annual mean wind speed. |
| `annual_mean_shortwave_mj_m2` | number | MJ/m²/day | ≥ 0 (guidance: 5–30) | *(required)* | Annual mean shortwave radiation. |
| `rainfall_monthly_weights` | array[number] | relative weight | exactly 12 items, each ≥ 0 | *(none → uniform)* | Monthly rainfall distribution weights (Jan→Dec), legacy path only; ignored when the rain normals are present. |
| `heatwave_probability` | number | probability | 0–1; must be 0 when the temperature anomaly fields are present | 0.0 | Daily probability of a heatwave onset. |
| `frost_probability` | number | probability | 0–1; must be 0 when the temperature anomaly fields are present | 0.0 | Daily probability of a frost event. |
| `heavy_rain_probability` | number | probability | 0–1; must be 0 when the rain normals are present | 0.0 | Daily probability of a heavy-rain event. On rain normals the fitted gamma tail supplies heavy days instead (#575 D4). |
| `heatwave_intensity_c` | number | °C | ≥ 0 | 8.0 | Temperature anomaly added during a heatwave. |
| `frost_intensity_c` | number | °C | guidance: −15–0 | −5.0 | Temperature applied during a frost event. |
| `heavy_rain_intensity_mm` | number | mm | ≥ 0 | 40.0 | Rainfall added during a heavy-rain event. |
| `monthly_mean_tmin_c` | array[number] | °C | exactly 12 items (Jan→Dec); only with `monthly_mean_tmax_c`; mean within 0.05 of `annual_mean_tmin_c` | *(none → sinusoid)* | Station monthly mean daily minimum temperature. When present, the day's base Tmin is its calendar month's entry instead of the annual sinusoid (ADR-019). |
| `monthly_mean_tmax_c` | array[number] | °C | exactly 12 items; only with `monthly_mean_tmin_c`; each month above its Tmin; mean within 0.05 of `annual_mean_tmax_c` | *(none → sinusoid)* | Station monthly mean daily maximum temperature, used as for Tmin. |
| `monthly_mean_shortwave_mj_m2` | array[number] | MJ/m²/day | exactly 12 items, each ≥ 0; mean within 0.05 of `annual_mean_shortwave_mj_m2` | *(none → sinusoid)* | Monthly mean incoming shortwave. When present it replaces `annual_mean · (1 + 0.3 · seasonal)`. |
| `monthly_precip_mm` | array[number] | mm/month | exactly 12 items (Jan→Dec), each ≥ 0; only with `monthly_wet_days`; each month ≥ 1 mm × its wet days | *(none → legacy exponential)* | Station monthly rain total. With `monthly_wet_days`, rain comes from a WGEN Markov chain with gamma amounts (ADR-019 (f), #575). |
| `monthly_wet_days` | array[number] | days | exactly 12 items, each ≥ 0 and ≤ the month's length (February 28); only with `monthly_precip_mm` | *(none → legacy exponential)* | Station mean count of days with ≥ 1 mm. Sets each month's wet-day fraction π. |
| `precip_occurrence_persistence` | number | — | 0 ≤ r < 1 | 0.25 | r = P(W\|W) − P(W\|D) of the rain chain. The default reproduces Geng et al. (1986), as DSSAT SIMMETEO uses. |
| `precip_amount_gamma_shape` | number | — | > 0 | 1.0 | Gamma shape k of the wet-day amount above 1 mm (WGEN). 1.0 is Richardson's (1981) exponential. |
| `monthly_sd_tmax_c` | array[number] | °C | exactly 12 items (Jan→Dec), each > 0; only with the other four anomaly fields and the monthly temperature normals | *(none → iid noise)* | Station SD of daily Tmax about its calendar-month mean. With the other anomaly fields, Tmax and Tmin anomalies follow a bivariate AR(1) (WGEN; ADR-019 (g), #579) instead of iid noise of SD 1.5 °C. |
| `monthly_sd_tmin_c` | array[number] | °C | exactly 12 items, each > 0; as `monthly_sd_tmax_c` | *(none → iid noise)* | Station SD of daily Tmin about its calendar-month mean. |
| `monthly_tmax_tmin_correlation` | array[number] | — | exactly 12 items, each in (−1, 1); as `monthly_sd_tmax_c` | *(none → iid noise)* | Same-day correlation of Tmax and Tmin, per month. |
| `tmax_lag1_autocorrelation` | number | — | 0 ≤ ρ < 1; as `monthly_sd_tmax_c` | *(none → iid noise)* | Day-to-day autocorrelation of the standardised Tmax anomaly. |
| `tmin_lag1_autocorrelation` | number | — | 0 ≤ ρ < 1; as `monthly_sd_tmax_c` | *(none → iid noise)* | Day-to-day autocorrelation of the standardised Tmin anomaly. |

---

## Management events — `management.json`

Scheduled agronomic operations for a season. All three sections are optional;
`additionalProperties` is `false`, so only the keys below are allowed.

- **Schema:** [`management.json`](https://github.com/gedejong/agrogame/blob/main/agrogame/config/schemas/management.json)
- **Model docs:** [Plant](plant.md) · [Nitrogen](nitrogen.md) · [Phosphorus](phosphorus.md) · [Water balance](water.md)

### `planting` (object)

| Field | Type | Unit | Range / enum | Default | Description |
|---|---|---|---|---|---|
| `date` | string | ISO date | `YYYY-MM-DD` | *(required)* | Sowing date. |
| `crop` | string | — | — | *(required)* | Crop key (must match a crop/preset). |
| `density_plants_m2` | number | plants/m² | ≥ 0 (guidance: 1–400) | *(optional)* | Sowing density. |

### `irrigation` (array of events)

| Field | Type | Unit | Range / enum | Default | Description |
|---|---|---|---|---|---|
| `date` | string | ISO date | `YYYY-MM-DD` | *(required)* | Irrigation date. |
| `mm` | number | mm | ≥ 0 (guidance: 0–100) | *(required)* | Applied water depth. |

### `fertilization` (array of events)

| Field | Type | Unit | Range / enum | Default | Description |
|---|---|---|---|---|---|
| `date` | string | ISO date | `YYYY-MM-DD` | *(required)* | Application date. |
| `n_kg_ha` | number | kg N/ha | ≥ 0 (guidance: 0–300) | *(optional)* | Nitrogen applied. |
| `p_kg_ha` | number | kg P/ha | ≥ 0 (guidance: 0–150) | *(optional)* | Phosphorus applied. |

---

## Economy — `economy.json`

Input costs and crop price table for the economic ledger. See
[ADR-003: Economic Model](adr/ADR-003-economic-model.md) for scope (credits,
price table, ledger).

- **Schema:** [`economy.json`](https://github.com/gedejong/agrogame/blob/main/agrogame/config/schemas/economy.json)
- **Design doc:** [ADR-003 — Economic Model](adr/ADR-003-economic-model.md)

### Top level

| Field | Type | Unit | Range / enum | Default | Description |
|---|---|---|---|---|---|
| `input_costs` | object[string→number] | credits per input unit | each ≥ 0 | *(required)* | Cost per unit of each input (e.g. N, P, water, seed). |
| `crop_prices` | object[string→object] | — | — | *(required)* | Per-crop price entry (keyed by crop). |

### `crop_prices[<crop>]`

| Field | Type | Unit | Range / enum | Default | Description |
|---|---|---|---|---|---|
| `base_credits_per_kg` | number | credits/kg | ≥ 0 | *(required)* | Base sale price per kg of harvested product. |
| `seasonal_multipliers` | array[number] | multiplier | exactly 4 items, each ≥ 0 | [1, 1, 1, 1] | Price multipliers by calendar quarter of the sale (Q1 to Q4). |
