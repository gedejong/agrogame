"""Root water uptake from FAO-56 root-zone Ks with compensation (#535, ADR-023).

Allen et al. (1998), FAO-56 ch. 8: TAW (Eq. 82), RAW = p·TAW (Eq. 83), Ks
(Eq. 84), p from Table 22 adjusted for ETc. Ta = min(Ks·Tp, water above WP in
rooted layers), extracted with compensation between layers (Jarvis 1989).
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

from agrogame.atmosphere.et import Evapotranspiration
from agrogame.atmosphere.et.events import EvapotranspirationComputed
from agrogame.atmosphere.et.runtime import ETRuntime
from agrogame.atmosphere.et.types import EtComponents
from agrogame.events import EventBus
from agrogame.events.calendar import DayTick
from agrogame.params.ports import CanopyView
from agrogame.plant.events import WaterStressComputed
from agrogame.plant.presets import load_crop_presets
from agrogame.plant.roots.types import RootState
from agrogame.plant.stress import (
    depletion_fraction_for_etc,
    root_zone_water_mm,
    water_stress_coefficient,
)
from agrogame.sim.orchestrator import FullSimulationOrchestrator
from agrogame.soil.loader import load_soil_presets
from agrogame.soil.models import SoilProfile
from agrogame.soil.water.events import TranspirationByLayer
from agrogame.soil.water.models.cascading import CascadingBucketWaterModel
from agrogame.soil.water.state import SoilWaterState
from agrogame.soil.water.types import DailyDrivers


def _loam() -> SoilProfile:
    return load_soil_presets(Path("soils/presets.yaml")).soils["loam_temperate"]


def _actual_et(
    theta: tuple[float, ...],
    fractions: tuple[float, ...] | None,
    root_depth_cm: float,
) -> tuple[float, list[float], list[TranspirationByLayer]]:
    """Run ``actual_et`` with Tp 5.0, no evaporation, ETc 5.0, p_table 0.55."""
    profile = _loam()
    bus = EventBus()
    events: list[TranspirationByLayer] = []
    bus.subscribe(TranspirationByLayer, events.append)
    state = SoilWaterState(profile)
    state.theta[:] = list(theta)
    comps = EtComponents(potential_evap_mm=0.0, potential_transp_mm=5.0, et0_mm=5.0)
    actual = Evapotranspiration().actual_et(
        profile,
        state,
        CascadingBucketWaterModel(event_bus=bus),
        comps,
        list(fractions or []),
        root_depth_cm=root_depth_cm,
        depletion_fraction_p=0.55,
    )
    return actual.transpiration_mm, list(state.theta), events


def test_one_layer_at_wp_does_not_cap_transpiration() -> None:
    """AC 3: layer 1 at WP, layer 0 wet. Ks = 32.5 / (0.45 x 74.5).

    The old split capped Ta/Tp at 1 − 0.36 = 0.64, layer 1's root share.
    """
    ta, theta, events = _actual_et((0.25, 0.12, 0.22), (0.64, 0.36, 0.0), 60.0)
    ks = ta / 5.0
    assert ks == pytest.approx(0.969426, abs=1e-6)
    assert ta == pytest.approx(4.847129, abs=1e-6)  # 5 x 32.5 / 33.525
    assert ks > 1.0 - 0.36
    assert events[-1].layer_indices == (0,)  # all from layer 0
    assert theta[1] == 0.12 and theta[2] == 0.22


def test_mirror_case_draws_everything_from_the_wet_layer() -> None:
    """AC 3 mirror: layer 0 at WP. ASW 42.0 > (1 − p) TAW, so Ks = 1."""
    ta, theta, events = _actual_et((0.12, 0.24, 0.22), (0.64, 0.36, 0.0), 60.0)
    assert ta == pytest.approx(5.0, abs=1e-9)  # the old split gave 0.36 x 5
    assert events[-1].layer_indices == (1,)
    assert theta[0] == 0.12


@pytest.mark.parametrize(
    "fractions,depth_cm",
    [((0.64, 0.36, 0.0), 0.0), (None, 60.0), ((0.0, 0.0, 0.0), 60.0)],
)
def test_no_roots_no_uptake(
    fractions: tuple[float, ...] | None, depth_cm: float
) -> None:
    """AC 4: no root depth, no fractions or all-zero fractions: no transpiration."""
    ta, theta, events = _actual_et((0.25, 0.24, 0.22), fractions, depth_cm)
    assert ta == 0.0
    assert events == []
    assert theta == [0.25, 0.24, 0.22]


def _runtime(
    theta: tuple[float, ...], roots: RootState, lai: float = 3.0
) -> tuple[ETRuntime, EventBus, SoilWaterState]:
    profile = _loam()
    bus = EventBus()
    state = SoilWaterState(profile)
    state.theta[:] = list(theta)
    canopy = SimpleNamespace(state=SimpleNamespace(lai=lai))
    runtime = ETRuntime(
        event_bus=bus,
        et=Evapotranspiration(),
        profile=profile,
        water_state=state,
        water_model=CascadingBucketWaterModel(event_bus=bus),
        roots_state=roots,
        canopy=cast(CanopyView, canopy),
        depletion_fraction_p=0.55,
    )
    return runtime, bus, state


def _dry_tick() -> DayTick:
    return DayTick(
        sim_date=date(2024, 7, 1),
        phase="et",
        drivers=DailyDrivers(rainfall_mm=0.0),
        tmin_c=18.0,
        tmax_c=32.0,
        shortwave_mj_m2=24.0,
    )


def test_runtime_emits_fao56_ks_from_the_post_evaporation_state() -> None:
    """AC 3: the emitted stress is Ta/Tp and Ks on the post-evaporation state.

    θ (0.17, 0.15, 0.22) over a 60 cm root zone is past RAW (Ks ~0.69), and
    Ks·Tp is far below the water roots can reach, so Ks·Tp is delivered.
    """
    roots = RootState(current_depth_cm=60.0, layer_fractions=[0.64, 0.36, 0.0])
    runtime, bus, state = _runtime((0.17, 0.15, 0.22), roots)
    stress: list[WaterStressComputed] = []
    et_days: list[EvapotranspirationComputed] = []
    by_layer: list[TranspirationByLayer] = []
    bus.subscribe(WaterStressComputed, stress.append)
    bus.subscribe(EvapotranspirationComputed, et_days.append)
    bus.subscribe(TranspirationByLayer, by_layer.append)

    bus.emit(_dry_tick())

    profile = runtime.profile
    # Post-evaporation, pre-transpiration θ: put the day's uptake back.
    theta = list(state.theta)
    for i, mm in zip(by_layer[-1].layer_indices, by_layer[-1].amounts_mm, strict=True):
        theta[i] += mm / (profile.layers[i].depth_cm * 10.0)
    layers = _loam().layers
    asw, taw = root_zone_water_mm(
        theta,
        [ly.depth_cm for ly in layers],
        [ly.field_capacity for ly in layers],
        [ly.wilting_point for ly in layers],
        60.0,
    )
    p = depletion_fraction_for_etc(0.55, et_days[-1].et0_mm)
    ks = water_stress_coefficient(asw, taw, p)
    ev = stress[-1]
    assert et_days[-1].evaporation_mm > 0.0  # evaporation ran first
    assert 0.0 < ks < 1.0
    assert ev.stress == pytest.approx(ev.supply_mm / ev.demand_mm, abs=1e-9)
    assert ev.stress == pytest.approx(ks, abs=1e-9)


def test_runtime_without_root_fractions_transpires_nothing() -> None:
    """AC 4: the uniform-fraction fallback is gone."""
    roots = RootState(current_depth_cm=60.0, layer_fractions=None)
    _runtime_, bus, _state = _runtime((0.25, 0.24, 0.22), roots)
    et_days: list[EvapotranspirationComputed] = []
    stress: list[WaterStressComputed] = []
    bus.subscribe(EvapotranspirationComputed, et_days.append)
    bus.subscribe(WaterStressComputed, stress.append)
    bus.emit(_dry_tick())
    assert et_days[-1].transpiration_mm == 0.0
    assert stress[-1].demand_mm > 0.0 and stress[-1].stress == 0.0


def test_crop_free_patch_transpires_nothing_for_30_days() -> None:
    """VP 6: a fallow patch (#542) has no roots, so 30 days without uptake."""
    orch = FullSimulationOrchestrator(_loam(), fallow=True)
    days: list[EvapotranspirationComputed] = []
    uptake: list[TranspirationByLayer] = []
    orch.event_bus.subscribe(EvapotranspirationComputed, days.append)
    orch.event_bus.subscribe(TranspirationByLayer, uptake.append)
    for d in range(30):
        orch.step_day(
            drivers=DailyDrivers(rainfall_mm=5.0 if d % 7 == 0 else 0.0),
            tmin_c=12.0,
            tmax_c=26.0,
            shortwave_mj_m2=20.0,
            sim_date=date(2024, 5, 1) + timedelta(days=d),
        )
    assert len(days) == 30
    assert all(day.transpiration_mm == 0.0 for day in days)
    assert uptake == []


def _p_handed_to_et(orch: FullSimulationOrchestrator) -> float:
    et_runtimes = [r for r in orch._runtimes if isinstance(r, ETRuntime)]
    assert len(et_runtimes) == 1
    return et_runtimes[0].depletion_fraction_p


def test_et_reads_the_crops_p_across_two_seasons() -> None:
    """The crop's Table 22 p reaches ET, and a crop change re-reads it.

    Season 1 maize (0.55) then season 2 rice (0.20, D3) on the same patch,
    each run long enough to transpire; then a fallow reset (generic 0.50).
    """
    crops = load_crop_presets(Path("data/crops/presets.yaml"))
    maize = crops.get_preset("maize", "netherlands_temperate")
    rice = crops.get_preset("rice", "kenya_highlands")
    orch = FullSimulationOrchestrator(_loam(), crop=maize)
    seasons: list[tuple[float, float]] = []
    for season, crop in enumerate((maize, rice)):
        if crop is rice:
            orch.harvest()
            orch.reset_crop(rice)
        days: list[EvapotranspirationComputed] = []
        orch.event_bus.subscribe(EvapotranspirationComputed, days.append)
        for d in range(40):
            orch.step_day(
                drivers=DailyDrivers(rainfall_mm=8.0 if d % 5 == 0 else 0.0),
                tmin_c=14.0,
                tmax_c=28.0,
                shortwave_mj_m2=22.0,
                sim_date=date(2024 + season, 5, 1) + timedelta(days=d),
            )
        seasons.append((_p_handed_to_et(orch), sum(x.transpiration_mm for x in days)))
    assert seasons[0][0] == 0.55
    assert seasons[1][0] == 0.20
    assert seasons[0][1] > 0.0 and seasons[1][1] > 0.0
    orch.harvest()
    orch.reset_crop(None, fallow=True)
    assert _p_handed_to_et(orch) == 0.5
