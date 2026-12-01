Evapotranspiration (ET)

Overview

- Methods: Priestley–Taylor (PT) and Penman–Monteith (PM, FAO-56 style)
- Partitioning: ET0 is split into potential evaporation and transpiration using Beer–Lambert canopy cover.
- VPD response: Transpiration is reduced under high vapour pressure deficit (VPD) to represent stomatal closure.

Key Equations

- PT: \(ET_0 = \alpha \cdot \frac{\Delta}{\Delta + \gamma} \cdot R_n / \lambda\)
- PM (daily): FAO-56 reference crop with aerodynamic and surface resistance (see code for constants and units).
- Saturation vapour pressure: \(e_s(T) = 0.6108 \cdot e^{\frac{17.27T}{T+237.3}}\) [kPa]
- VPD: \(VPD = e_s - e_a\), with \(e_a = e_s \cdot RH\)

Implementation Notes

- **Net radiation convention (ADR-014):** the day-tick radiation field is raw
  incoming shortwave `Rs`. `ETRuntime` derives net radiation as
  `Rn = NET_RAD_FRACTION * Rs` (`NET_RAD_FRACTION = 0.6`;
  `agrogame/weather/constants.py`), a lumped FAO-56 fraction (`Rn ≈ 0.5–0.6·Rs`)
  that bakes in albedo and typical net longwave — shared with the forecast path
  so the two agree. Net radiation is always `≤ Rs`; the previous `Rs/0.48`
  (`≈ 2.08·Rs`) inflated ET0 ~3–4×. See [ADR-014](adr/ADR-014-radiation-convention.md).
- Constants (FAO-56): collected in `agrogame/weather/constants.py` with citations.
- VPD-aware partitioning: `Evapotranspiration.potential_components_with_vpd(et0_mm, lai, vpd_kpa)` scales potential transpiration by a stomatal factor:
  - `stomatal = max(0.2, 1 - vpd_sensitivity * max(0, VPD - vpd_ref))`
  - Parameters live in `agrogame/atmosphere/et/params.py`.
- PM pathway already uses VPD in the aerodynamic term via psychrometric scaling; the above partitioning additionally reduces canopy demand under high VPD.
- Integration: ET calls water ports (`WaterActuator`) to apply evaporation and extract transpiration; the water model emits events. See Architecture → Ports & Events.
- Water stress (#535, [ADR-023](adr/ADR-023-root-zone-water-uptake.md)): after evaporation, `actual_et` computes the FAO-56 root-zone Ks (Eq. 82-84, the crop's Table 22 p adjusted for ET0) and extracts Ta = min(Ks·Tp, water above WP in rooted layers), compensating between layers. No root zone, no transpiration. Details in [Plant](plant.md).

Visualizations

- `scripts/plot_et_timeseries.py`: compares PT vs PM and overlays VPD (kPa) and the stomatal factor. Supports `--calendar` path via the `Calendar` and `DayTick` orchestrator.
- `scripts/plot_full_integration.py`: overlays VPD and stomatal factor in the ET panel for integrated runs, driven by `Calendar`/`DayTick` in the integrated orchestrator.

Acceptance Behaviours

- Higher VPD lowers potential (and typically actual) transpiration holding other drivers constant.
- Evaporation is unaffected by the stomatal factor; it responds to available energy and topsoil water.

References

- FAO-56: Allen, R. G., Pereira, L. S., Raes, D., & Smith, M. (1998). Crop evapotranspiration – Guidelines for computing crop water requirements.

