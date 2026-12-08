"""Organic P and S released with the SOM C flux by C:P and C:S (#738, ADR-025).

Each SOM decomposition releases ``organic_E x c_loss_fraction`` per layer and
element, where ``c_loss_fraction`` is (CO2 + microbial C) over the layer's
pool C before decomposition (DayCent ``esched.f:54``, ``respir.f:86-87``;
DSSAT-CSM ``SOMDEC_C.for``).
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest

from agrogame.events import EventBus
from agrogame.plant.presets import CropPreset, load_crop_presets
from agrogame.sim.orchestrator import FullSimulationOrchestrator
from agrogame.soil.loader import load_soil_presets
from agrogame.soil.microbes.events import MicrobialActivityComputed, MicrobialFBUpdated
from agrogame.soil.models import SoilProfile
from agrogame.soil.phosphorus import PhosphorusCycle, SoilPhosphorusState
from agrogame.soil.som.events import SOMDecomposed
from agrogame.soil.som.pools import SOMPoolParams, ThreePoolSOM
from agrogame.soil.sulfur import SoilSulfurState, SulfurCycle, SulfurMineralized
from agrogame.soil.water.types import DailyDrivers

_DAY0 = date(2024, 5, 1)


def _loam() -> SoilProfile:
    return load_soil_presets(Path("soils/presets.yaml")).soils["loam_temperate"]


def _maize() -> CropPreset:
    return load_crop_presets(Path("data/crops/presets.yaml")).get_preset(
        "maize", "netherlands_temperate"
    )


def _maize_orch(profile: SoilProfile | None = None) -> FullSimulationOrchestrator:
    return FullSimulationOrchestrator(profile or _loam(), crop=_maize())


def _step(orch: FullSimulationOrchestrator, day: int, temp_c: float = 18.0) -> None:
    orch.step_day(
        drivers=DailyDrivers(rainfall_mm=0.0),
        tmin_c=temp_c - 5.0,
        tmax_c=temp_c + 5.0,
        shortwave_mj_m2=18.0,
        sim_date=_DAY0 + timedelta(days=day),
    )


def _event(layer: int = 0, fraction: float = 4e-4) -> SOMDecomposed:
    return SOMDecomposed(
        layer=layer,
        pool="all",
        decomposed_c_kg_ha=1.0,
        mineralized_n_kg_ha=0.0,
        c_loss_fraction=fraction,
    )


def _assert_release_follows_c_loss(orch: FullSimulationOrchestrator, day: int) -> None:
    """One step: each layer releases organic P and S at its c_loss_fraction."""
    losses: dict[int, float] = {}
    orch.event_bus.subscribe(
        SOMDecomposed, lambda e: losses.__setitem__(e.layer, e.c_loss_fraction)
    )
    p0, s0 = list(orch.p_state.organic_p), list(orch.s_state.organic_s)
    _step(orch, day)
    assert losses, "SOM decomposed in no layer"
    for i in range(len(p0)):
        loss = losses.get(i, 0.0)
        p_share = (p0[i] - orch.p_state.organic_p[i]) / p0[i]
        s_share = (s0[i] - orch.s_state.organic_s[i]) / s0[i]
        assert p_share == pytest.approx(loss, abs=1e-12), i
        assert s_share == pytest.approx(loss, abs=1e-12), i
    assert any(v > 0.0 for v in losses.values())


def test_release_share_equals_c_loss_fraction_in_every_layer() -> None:
    orch = _maize_orch()
    _assert_release_follows_c_loss(orch, 0)


def test_release_share_holds_across_a_crop_reset_and_on_a_fallow() -> None:
    """Two full 180-day maize seasons on one orchestrator, then a bare fallow.

    The identity is checked on the first day of each season, at the end of the
    second and on the fallow (#542), and the organic pools keep falling.
    """
    orch = _maize_orch()
    season = 180
    _assert_release_follows_c_loss(orch, 0)
    for day in range(1, season):
        _step(orch, day)
    p_end1, s_end1 = sum(orch.p_state.organic_p), sum(orch.s_state.organic_s)
    orch.reset_crop(_maize())
    _assert_release_follows_c_loss(orch, season)
    for day in range(season + 1, 2 * season - 1):
        _step(orch, day)
    _assert_release_follows_c_loss(orch, 2 * season - 1)
    assert sum(orch.p_state.organic_p) < p_end1
    assert sum(orch.s_state.organic_s) < s_end1
    orch.reset_crop(None, fallow=True)
    _assert_release_follows_c_loss(orch, 2 * season)


def test_som_daily_step_reports_co2_plus_microbial_share() -> None:
    som = ThreePoolSOM(SOMPoolParams(), 3)
    som.initialize_from_profile(_loam())
    before = som.state.layers[0].total_c
    flux = som.daily_step(layer_idx=0, temp_c=20.0, wfps=0.6)
    want = (flux.co2_c_kg_ha + flux.microbial_c_kg_ha) / before
    assert flux.c_loss_fraction == pytest.approx(want, rel=1e-15)
    assert 0.0 < flux.c_loss_fraction < 1.0


def test_p_release_conserves_total_p() -> None:
    profile = _loam()
    bus = EventBus()
    state = SoilPhosphorusState(profile)
    state.fixed_p = [3.0, 2.0, 1.0]
    PhosphorusCycle(bus, state, profile=profile)
    totals = [
        state.organic_p[i] + state.available_p[i] + state.fixed_p[i] for i in range(3)
    ]
    for layer in range(3):
        bus.emit(_event(layer, 2e-3))
    for i in range(3):
        after = state.organic_p[i] + state.available_p[i] + state.fixed_p[i]
        assert after == pytest.approx(totals[i], abs=1e-9)
    assert state.available_p[0] > profile.layers[0].initial_p_kg_ha


def test_s_release_conserves_total_s_and_emits_sulfur_mineralized() -> None:
    profile = _loam()
    bus = EventBus()
    state = SoilSulfurState(profile)
    SulfurCycle(bus, state, profile=profile)
    seen: list[SulfurMineralized] = []
    bus.subscribe(SulfurMineralized, seen.append)
    totals = [
        state.organic_s[i] + state.available_s[i] + state.adsorbed_s[i]
        for i in range(3)
    ]
    organic0 = list(state.organic_s)
    for layer in range(3):
        bus.emit(_event(layer, 2e-3))
    for i in range(3):
        after = state.organic_s[i] + state.available_s[i] + state.adsorbed_s[i]
        assert after == pytest.approx(totals[i], abs=1e-9)
    assert [e.layer for e in seen] == [0, 1, 2]
    for e in seen:
        assert e.amount_kg_ha == pytest.approx(organic0[e.layer] * 2e-3, rel=1e-12)


def test_warmer_soil_releases_more_p_and_s() -> None:
    """10 against 25 C for 5 days: temperature reaches P and S through SOM."""

    def released(temp_c: float) -> tuple[float, float]:
        orch = _maize_orch()
        p0, s0 = sum(orch.p_state.organic_p), sum(orch.s_state.organic_s)
        for day in range(5):
            _step(orch, day, temp_c=temp_c)
        return p0 - sum(orch.p_state.organic_p), s0 - sum(orch.s_state.organic_s)

    cold_p, cold_s = released(10.0)
    warm_p, warm_s = released(25.0)
    assert 0.0 < cold_p < warm_p
    assert 0.0 < cold_s < warm_s


@pytest.mark.parametrize("element", ["P", "S"])
def test_microbial_activity_and_fb_share_change_nothing(element: str) -> None:
    """ADR-025 clause 2: neither release nor uptake reads the microbe signals."""

    def run(activity: float, fungal: float) -> tuple[list[float], list[float]]:
        profile = _loam()
        bus = EventBus()
        if element == "P":
            p_state = SoilPhosphorusState(profile)
            p_cycle = PhosphorusCycle(bus, p_state, profile=profile)
            pools, step = p_state.organic_p, p_cycle.daily_step
        else:
            s_state = SoilSulfurState(profile)
            s_cycle = SulfurCycle(bus, s_state, profile=profile)
            pools, step = s_state.organic_s, s_cycle.daily_step
        released, uptake = [], []
        for _ in range(3):
            for layer in range(3):
                bus.emit(
                    MicrobialActivityComputed(
                        layer=layer,
                        activity_index=activity,
                        wfps=0.5,
                        ph=6.0,
                        temperature_c=15.0,
                    )
                )
                bus.emit(MicrobialFBUpdated(layer=layer, fungal_fraction=fungal))
            before = sum(pools)
            for layer in range(3):
                bus.emit(_event(layer, 1e-3))
            released.append(before - sum(pools))
            # Demand above the available stock, so availability limits uptake
            # and any factor on availability changes the amount taken up.
            flux = step(plant_demand_kg_ha=500.0, root_fractions=[0.6, 0.3, 0.1])
            uptake.append(flux.plant_uptake_kg_ha)
        return released, uptake

    assert run(1.0, 0.0) == run(0.1, 0.9)


def test_a_layer_without_som_c_releases_nothing() -> None:
    profile = _loam()
    layers = list(profile.layers)
    layers[2] = layers[2].model_copy(update={"organic_matter_pct": 0.0})
    bare = profile.model_copy(update={"layers": layers})
    orch = _maize_orch(bare)
    assert orch.som.state.layers[2].total_c == 0.0
    p2, s2 = orch.p_state.organic_p[2], orch.s_state.organic_s[2]
    released: list[float] = []
    orch.event_bus.subscribe(
        SOMDecomposed,
        lambda e: released.append(e.c_loss_fraction) if e.layer == 2 else None,
    )
    for day in range(10):
        _step(orch, day)
    assert released == []
    assert (orch.p_state.organic_p[2], orch.s_state.organic_s[2]) == (p2, s2)
    som = ThreePoolSOM(SOMPoolParams(), 3)
    som.initialize_from_profile(bare)
    assert som.daily_step(layer_idx=2, temp_c=25.0, wfps=0.6).c_loss_fraction == 0.0


def test_fresh_orchestrator_holds_the_profile_s_and_p() -> None:
    """AC4: the ADR-015 conditioning fallow releases no P or S."""
    profile = _loam()
    orch = _maize_orch(profile)
    assert orch.s_state.available_s == [35.0, 25.0, 15.0]
    assert orch.s_state.available_s == [ly.initial_s_kg_ha for ly in profile.layers]
    assert orch.p_state.available_p == [ly.initial_p_kg_ha for ly in profile.layers]
    assert orch.p_state.organic_p == SoilPhosphorusState(profile).organic_p
    assert orch.s_state.organic_s == SoilSulfurState(profile).organic_s
