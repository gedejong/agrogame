"""Without saturation, 0 and 500 biopores/m² give identical outputs (#524).

This test pins the **absence** of a coupling, deliberately. Biopores form,
decay and donate volume into the reported macropore pool (ADR-009, ADR-010).
Gas diffusion uses total porosity, which the donation conserves, and the Ksat
factor follows aggregation, not the pore network (ADR-016). The one simulated
reader is the water balance's effective-porosity cap (total - crypto), which
the donation raises by <= 0.0016 m³/m³. It binds only when a layer saturates,
which never happens in this scenario; its bound is in ADR-010's #524
amendment. So this pins every coupling except that cap: a failure means a new
coupling was wired, or the scenario began to saturate a layer. Any future
coupling, such as root penetration through biopores or #485's preferential
flow, must replace this test with a test of that coupling, not loosen it.

Scenario (#524 refinement): maize x netherlands_temperate (on the test-local
legacy NL weather, #587 D3; see ``_climate``) on loam_temperate
and clay_temperate, two 150-day seasons (seeds 42 and 43) joined by
``reset_crop``, 150 kg N/ha ammonium nitrate at each sowing. Biopore density
is pinned on every layer before every ``step_day``, at 0 and at the
``BioporeParams.max_density_per_m2`` cap of 500 /m² (Pierret et al. 2007).
"""

from __future__ import annotations

from datetime import date
from functools import cache
from pathlib import Path

import pytest

from agrogame.plant.presets import load_crop_presets
from agrogame.sim.orchestrator import FullSimulationOrchestrator as Orch
from agrogame.soil.aggregation.dynamic_state import effective_porosity
from agrogame.soil.biopores.params import BioporeParams
from agrogame.soil.loader import load_soil_presets
from agrogame.soil.nitrogen.events import NutrientLeached
from agrogame.soil.water.events import RunoffGenerated, WaterDrained, WaterInfiltrated
from agrogame.soil.water.types import DailyDrivers
from agrogame.weather.generator import SyntheticWeatherGenerator
from agrogame.weather.presets import ClimatePreset
from legacy_climate import LEGACY_NL

_CLIMATE = "netherlands_temperate"
_SEASONS = ((42, 2024), (43, 2025))  # (weather seed, sowing year)
_SEASON_DAYS = 150
_N_KG_HA = 150.0
_PINNED = (0.0, BioporeParams().max_density_per_m2)
_ABS_TOL = 1e-9
_REL_TOL_GAS = 1e-12
_MIN_MACRO_SHIFT = 1e-3  # 500 /m² x π (1 mm)² = 0.00157 m³/m³ donated
_MAX_CAP_RATIO = 0.95  # θ stays this far below the effective-porosity cap
_EXACT = (
    "theta no3 nh4 eh microsite root_depth root_biomass biomass grain "
    "drainage runoff no3_leached"
).split()

Trace = dict[str, list[float]]


def _pin(orch: Orch, density: float) -> None:
    state = orch.biopore_state
    state.density_per_m2[:] = [density] * len(state.density_per_m2)
    state.recompute_volume_fraction()


def _record_day(orch: Orch, trace: Trace) -> None:
    gas, roots, canopy = orch.gas_state, orch.root_state, orch.canopy.state
    trace["theta"] += orch.water_state.theta
    trace["no3"] += orch.n_state.no3
    trace["nh4"] += orch.n_state.nh4
    trace["eh"] += orch.redox_state.eh_mv
    trace["microsite"] += gas.anaerobic_microsite_frac
    trace["o2"] += gas.o2_frac
    trace["co2"] += gas.co2_frac
    trace["root_depth"].append(roots.current_depth_cm)
    trace["root_biomass"].append(roots.biomass_g_m2)
    trace["biomass"].append(canopy.biomass_g_m2)
    trace["grain"].append(canopy.grain_biomass_g_m2)
    trace["macro0"].append(orch.pore_state.macro[0])


def _theta_over_cap(orch: Orch) -> float:
    """Highest θ / effective-porosity cap over layers, as WaterRuntime sets the cap."""
    macro, layers = orch.agg_state.macro, orch.profile.layers
    caps = [
        effective_porosity(ly.saturation, macro[i], pore_state=orch.pore_state, layer=i)
        for i, ly in enumerate(layers)
    ]
    return max(t / c for t, c in zip(orch.water_state.theta, caps, strict=True))


def _climate() -> ClimatePreset:
    """The test-local legacy NL weather, not the shipped preset (#587 D3).

    The non-vacuity premise ``sum(drainage) > 0`` needs water to leave the
    profile. On the shipped De Bilt weather (#587) the April-August summer
    deficit drains nothing in either season, so the coupling check is never
    reached. This test pins the absence of a coupling, not a climate, so it
    keeps the legacy NL weather it was written on (Edwin, D3, 2026-12-05).
    """
    return LEGACY_NL


def _run_season(orch: Orch, seed: int, year: int, density: float, trace: Trace) -> None:
    totals = {"drainage": 0.0, "runoff": 0.0, "no3_leached": 0.0}

    def _peak(_: object) -> None:
        # Water just landed in a layer: θ is at that layer's intra-day peak.
        trace["cap_ratio"].append(_theta_over_cap(orch))

    def _drained(ev: WaterDrained) -> None:
        _peak(ev)
        if ev.to_layer == -1:
            totals["drainage"] += ev.amount_mm

    def _runoff(ev: RunoffGenerated) -> None:
        totals["runoff"] += ev.amount_mm

    def _leached(ev: NutrientLeached) -> None:
        if ev.nutrient == "NO3":
            totals["no3_leached"] += ev.amount_kg_ha

    # reset_crop clears every subscription, so subscribe once per season.
    orch.event_bus.subscribe(WaterDrained, _drained)
    orch.event_bus.subscribe(RunoffGenerated, _runoff)
    orch.event_bus.subscribe(NutrientLeached, _leached)
    orch.event_bus.subscribe(WaterInfiltrated, _peak)
    orch.apply_fertilizer("ammonium_nitrate", _N_KG_HA)
    weather = SyntheticWeatherGenerator(_climate(), seed=seed)
    for rec in weather.generate(_SEASON_DAYS, date(year, 4, 1)).records:
        _pin(orch, density)
        orch.step_day(
            drivers=DailyDrivers(rainfall_mm=rec.precip_mm or 0.0),
            tmin_c=rec.tmin_c,
            tmax_c=rec.tmax_c,
            shortwave_mj_m2=rec.shortwave_mj_m2 or 12.0,
            sim_date=rec.day,
        )
        _record_day(orch, trace)
    for key, value in totals.items():
        trace[key].append(value)


@cache
def _two_seasons(soil_key: str, density: float) -> Trace:
    crop = load_crop_presets(Path("data/crops/presets.yaml")).get_preset(
        "maize", _CLIMATE
    )
    profile = load_soil_presets(Path("data/soils/presets.yaml")).soils[soil_key]
    orch = Orch(profile, crop=crop, latitude_deg=_climate().latitude_deg)
    trace: Trace = {k: [] for k in [*_EXACT, "o2", "co2", "macro0", "cap_ratio"]}
    for i, (seed, year) in enumerate(_SEASONS):
        if i:
            orch.reset_crop(crop)
        _run_season(orch, seed, year, density, trace)
    return trace


_SOILS = pytest.mark.parametrize("soil_key", ["loam_temperate", "clay_temperate"])


@_SOILS
def test_pinned_biopores_reach_the_reported_macropore_pool(soil_key: str) -> None:
    """Non-vacuity: 500 /m² visibly enlarges ``pore_state.macro[0]`` every day."""
    bare, dense = (_two_seasons(soil_key, d)["macro0"] for d in _PINNED)
    assert len(bare) == len(_SEASONS) * _SEASON_DAYS
    shifts = [b - a for a, b in zip(bare, dense, strict=True)]
    assert min(shifts) >= _MIN_MACRO_SHIFT, min(shifts)


@_SOILS
def test_biopore_density_leaves_simulated_outputs_unchanged(soil_key: str) -> None:
    """Every simulated output is identical at 0 and 500 /m² across two seasons."""
    bare, dense = (_two_seasons(soil_key, d) for d in _PINNED)
    assert bare["root_depth"][-1] > 0.0 and sum(bare["drainage"]) > 0.0
    peak = max(bare["cap_ratio"] + dense["cap_ratio"])
    assert peak <= _MAX_CAP_RATIO, (
        f"a layer reached {peak:.3f} of its effective-porosity cap, so the cap "
        "coupling (ADR-016, #532) can bind and this comparison is no longer pure"
    )
    for key in _EXACT:
        assert dense[key] == pytest.approx(bare[key], rel=0.0, abs=_ABS_TOL), key
    for key in ("o2", "co2"):
        assert dense[key] == pytest.approx(bare[key], rel=_REL_TOL_GAS, abs=0.0), key
