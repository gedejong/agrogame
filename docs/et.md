# Evapotranspiration (ET)

## In the simulation

Each day, on the `et` phase, `ETRuntime` (`agrogame/atmosphere/et/runtime.py`)
runs these steps:

1. **Inputs.** Mean air temperature T = (Tmin + Tmax) / 2, and net radiation
   Rn = 0.6·Rs from the day's incoming shortwave Rs (`NET_RAD_FRACTION`,
   `agrogame/weather/constants.py`). The 0.6 is a lumped fraction in the FAO-56
   green-crop range Rn ≈ 0.5-0.6·Rs (Allen et al. 1998, Eqs. 38-40) that stands
   in for albedo and net longwave; see
   [ADR-014](adr/ADR-014-radiation-convention.md). Without temperatures T is
   18 °C; without shortwave Rn is 12 MJ m⁻² d⁻¹.
2. **Reference ET: Priestley-Taylor** (Priestley & Taylor 1972):
   ET0 = α · Δ / (Δ + γ) · Rn / λ,
   with α = 1.26 (`EtParams.pt_alpha`), Δ the slope of the saturation vapour
   pressure curve at T (FAO-56 Eq. 13), γ = 0.067 kPa/°C and λ = 2.45 MJ/kg.
   It has no wind or vapour-pressure-deficit term, so it is not the FAO-56
   Penman-Monteith ET0.
3. **Partition.** Canopy cover f = 1 − exp(−k·LAI) with k = 0.6
   (`EtParams.extinction_coefficient_k`, not the crop's canopy k); potential
   transpiration Tp = ET0·f and potential soil evaporation Ep = ET0 − Tp
   (`Evapotranspiration.potential_components`).
4. **Actual ET** (`Evapotranspiration.actual_et`). Soil evaporation is Ritchie's
   two-stage model with residue cover ([Evaporation & Residue](evaporation-residue.md)).
   Then the FAO-56 root-zone Ks (Eq. 82-84, the crop's Table 22 p adjusted for
   ET0) gives Ta = min(Ks·Tp, water above wilting point in rooted layers),
   extracted with compensation between layers
   ([ADR-023](adr/ADR-023-root-zone-water-uptake.md), [Plant](plant.md)). No
   root zone, no transpiration.
5. **Events.** `EvapotranspirationComputed` carries ET0, E and T. When a crop
   is present, `WaterStressComputed` carries Ta/Tp. The water model applies the
   evaporation and transpiration through the `WaterActuator` port and emits the
   water events ([API Events Reference](api-events.md)).

The `/forecast` projection uses the same Priestley-Taylor ET0 on 0.6·Rs
(`agrogame/api/forecast.py`).

## Penman-Monteith (dashboard, plots and diagnostic scripts only)

`Evapotranspiration.penman_monteith` implements the FAO-56 daily
reference-crop equation (Eq. 6) with aerodynamic resistance ra = 208/u2,
surface resistance rs = 70 s/m (`EtParams.rs_min_s_m`), γ from elevation
(Eqs. 7-8) and actual vapour pressure ea = es(T)·RH. It departs from FAO-56
in two ways:

- es is taken at the mean temperature T, not as the mean of es(Tmax) and
  es(Tmin) (FAO-56 Eq. 12).
- rs rises with VPD above `EtParams.vpd_ref_kpa`,
  rs = `rs_min_s_m` / max(0.2, 1 − `vpd_sensitivity`·max(0, VPD − `vpd_ref_kpa`)),
  so on dry days it returns less than with the fixed 70 s/m.

`Evapotranspiration.potential_components_with_vpd` scales Tp by the same
stomatal factor, max(0.2, 1 − `vpd_sensitivity`·max(0, VPD − `vpd_ref_kpa`)).

The simulation calls neither. Their callers:

- The Streamlit dashboard (`agrogame/api/dashboard_facade.py`,
  `compute_reference_et` and `calc_stress`) shows a Penman-Monteith ET0 beside
  the Priestley-Taylor ET0, and a water-stress and stomatal proxy from the VPD
  partition. The simulation it drives uses Priestley-Taylor.
- `scripts/plot_et_timeseries.py` (`agrogame/plots/et.py`) runs the ET module
  in its own daily loop, without the orchestrator, and compares Priestley-Taylor
  with Penman-Monteith ET0, with VPD and the stomatal factor.
- `scripts/plot_full_integration.py` (`agrogame/plots/full_integration.py`)
  runs `FullSimulationOrchestrator` and plots a Penman-Monteith ET0 computed
  beside the run.
- `scripts/diagnose_benchmarks.py` and `scripts/run_scenario.py` compute a
  Penman-Monteith ET0 each day for their diagnostic output.

## Constants and tests

- Constants (FAO-56) are in `agrogame/weather/constants.py` with citations;
  parameters in `agrogame/atmosphere/et/params.py`.
- Tests: `tests/test_evapotranspiration.py`, `tests/test_root_zone_uptake.py`.

## References

- Allen, R. G., Pereira, L. S., Raes, D., & Smith, M. (1998). Crop
  evapotranspiration: guidelines for computing crop water requirements. FAO
  Irrigation and Drainage Paper 56.
- Priestley, C. H. B., & Taylor, R. J. (1972). On the assessment of surface
  heat flux and evaporation using large-scale parameters. Monthly Weather
  Review 100:81-92.
