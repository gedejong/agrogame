---
module: agrogame.soil.phenology
doc_type: module
references:
  - "DSSAT v4.8 — GDD-based phenology with photoperiod gates"
  - "WOFOST — vernalization-modulated thermal time"
key_classes:
  - PhenologyModule
  - PhenologyState
  - PhenologyStage
  - CropPhenologyParams
  - GrowthStageThresholds
key_events:
  - GddAccumulated
  - StageChanged
primary_tests:
  - tests/test_phenology.py
related_adrs: [ADR-002]
---

Phenology summary

- GDD accumulation with base/max temperature caps
- Optional photoperiod multiplier; optional WOFOST vernalization factor
- Stages: PLANTED → EMERGED → VEGETATIVE → FLOWERING → GRAIN_FILL → MATURITY
- Events: `GddAccumulated`, `StageChanged`

## Vernalization (#576)

WOFOST vernalisation as implemented in PCSE (`pcse/crop/phenology.py`
@3b8dee7, classes `Vernalisation` and `DVS_Phenology`; its docstring credits
Van Bussel 2011, Wageningen PhD thesis, and Wang & Engel 1998, *Agric. Syst.*
58:1-24). From emergence to anthesis (stages EMERGED and VEGETATIVE):

- VERN (`PhenologyState.vernalization_units`) gains VERNRTB(T) per day, with
  T = (tmin + tmax) / 2, until the crop is vernalised. It never decreases (no
  devernalization).
- The crop is vernalised once VERN ≥ VERNSAT, or (forced) once
  DVS_v = (GDD − emergence) / (flowering − emergence) reaches VERNDVS.
- Until then the day's GDD is multiplied by
  VERNFAC = limit(0, 1, (VERN − VERNBASE) / (VERNSAT − VERNBASE)), using the
  start-of-day VERN. Nothing gates a stage, so no thermal time is banked.

For a crop with a requirement, `accumulated_gdd` between emergence and
anthesis is therefore vernalization-weighted development thermal time, as are
`GddAccumulated.daily_gdd` and the DVS shown before anthesis. Crops without a
requirement are unchanged.

| Parameter | Field | Winter wheat | Source |
|---|---|---|---|
| VERNRTB | `vernalization_rate_table_c` | 0 at ≤ −4 °C, 1 from 3 to 10 °C, 0 at ≥ 17 °C, linear between | `wheat.yaml` @31b217f, ecotype `winterwheat` |
| VERNBASE | `vernalization_base_units` | 9 d | `wheat.yaml` @31b217f, `Winter_wheat_102` |
| VERNSAT | `vernalization_required_units` | 44 d | `wheat.yaml` @31b217f, `Winter_wheat_102` |
| VERNDVS | `vernalization_critical_dvs` | 0.30 | `wheat.yaml` @31b217f, ecotype `winterwheat` |

`wheat.yaml` is the WOFOST crop-parameter file
(github.com/ajwdewit/WOFOST_crop_parameters); `Winter_wheat_102` covers
Ireland, central and southern UK, the Netherlands and northern Germany, and
its listed source is Ceglar et al. 2019, *Agric. Syst.* 168:168-180,
doi:10.1016/j.agsy.2018.05.002. Spring wheat has no requirement (DSSAT CSCER
`CER_Integrate.for`: `VF = 1.0` unless `P1V > 0`; PCSE runs vernalisation only
for `IDSL >= 2`).

Winter wheat has no photoperiod response yet, so autumn-sown anthesis is
early under cool-spring weather; WOFOST's `DVRED` is a follow-up (F-pp).

Factory: `build_from_crop_params` maps `CropParameters.thermal_time` to phenology params.


