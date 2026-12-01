"""Rice chilling as ORYZA2000 cold spikelet sterility, separate from frost (#495).

ORYZA2000 (Bouman et al. 2001; van Oort et al. 2015, PLoS ONE 10(3):
e0118114, Eqs 21-22): ``COLDTT = sum(max(0, 22 - Tav))`` over DVS 0.75-1.2,
``SFCOLD = clamp(1 - (4.6 + 0.054 * COLDTT**1.56) / 100, 0, 1)``, multiplying
grain number only.
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from agrogame.events import EventBus
from agrogame.game.field import FieldManager, PatchConfig
from agrogame.params.canopy import ColdSterilityParams
from agrogame.plant.presets import CropPreset, _build_canopy, load_crop_presets
from agrogame.sim.orchestrator import FullSimulationOrchestrator
from agrogame.soil.canopy.events import (
    ChillingSterilityApplied,
    FrostDamageApplied,
    Harvested,
)
from agrogame.soil.canopy.module import CanopyModule
from agrogame.soil.canopy.runtime import CanopyRuntime
from agrogame.soil.canopy.types import CanopyState
from agrogame.soil.loader import load_soil_presets
from agrogame.soil.water.types import DailyDrivers
from agrogame.weather.generator import SyntheticWeatherGenerator
from agrogame.weather.presets import load_climate_presets
from agrogame.weather.types import WeatherRecord

_CROPS = load_crop_presets(Path("data/crops/presets.yaml"))
_CLIMATES = load_climate_presets(Path("data/climate/presets.yaml"))
_SOILS = load_soil_presets(Path("data/soils/presets.yaml"))


# ---------------------------------------------------------------------------
# Unit level: a runtime with a stub DVS provider
# ---------------------------------------------------------------------------
def _runtime() -> tuple[CanopyRuntime, list[float], list[ChillingSterilityApplied]]:
    bus = EventBus()
    canopy = CanopyModule(_CROPS.get_preset("rice").canopy, event_bus=bus)
    dvs = [0.0]
    rt = CanopyRuntime(bus, canopy, dvs_provider=lambda: dvs[0])
    events: list[ChillingSterilityApplied] = []
    bus.subscribe(ChillingSterilityApplied, events.append)
    return rt, dvs, events


def test_rice_preset_carries_oryza2000_defaults() -> None:
    cs = _CROPS.get_preset("rice").canopy.cold_sterility
    assert cs == ColdSterilityParams(tav_threshold_c=22.0, dvs_start=0.75, dvs_end=1.2)


@pytest.mark.parametrize(
    ("tav", "days", "coldtt", "fertility"),
    [
        (22.0, 20, 0.0, 0.954),
        (17.0, 20, 100.0, 0.24214136117954),
        (17.0, 30, 150.0, 0.0),  # formula negative there, clamped
    ],
)
def test_oryza2000_fertility_formula(
    tav: float, days: int, coldtt: float, fertility: float
) -> None:
    rt, dvs, _ = _runtime()
    for d in range(days):
        dvs[0] = 0.75 + 0.45 * d / days
        rt._update_cold_sterility(tav)
    state = rt.canopy.state
    assert state.cold_tt_c_days == pytest.approx(coldtt, abs=1e-9)
    assert state.spikelet_fertility == pytest.approx(fertility, abs=1e-9)


def test_cold_days_outside_window_change_nothing() -> None:
    rt, dvs, events = _runtime()
    for d in (0.0, 0.5, 0.749):
        dvs[0] = d
        rt._update_cold_sterility(5.0)
    assert rt.canopy.state.cold_tt_c_days == 0.0
    assert rt.canopy.state.spikelet_fertility == 1.0
    dvs[0] = 1.0
    rt._update_cold_sterility(20.0)
    before = (rt.canopy.state.cold_tt_c_days, rt.canopy.state.spikelet_fertility)
    for d in (1.21, 1.5, 2.0):
        dvs[0] = d
        rt._update_cold_sterility(5.0)
    after = (rt.canopy.state.cold_tt_c_days, rt.canopy.state.spikelet_fertility)
    assert before == after == (2.0, pytest.approx(1 - (4.6 + 0.054 * 2**1.56) / 100))
    # Exactly one event, on the first day past dvs_end.
    assert len(events) == 1
    assert events[0].coldtt_c_days == 2.0
    assert events[0].fertility_fraction == after[1]


def test_harvest_resets_state_and_no_refire_on_mature_canopy() -> None:
    rt, dvs, events = _runtime()
    dvs[0] = 1.0
    rt._update_cold_sterility(12.0)
    dvs[0] = 1.3
    rt._update_cold_sterility(12.0)
    rt.event_bus.emit(Harvested(fraction_remaining=0.1))
    s = rt.canopy.state
    assert (s.cold_tt_c_days, s.spikelet_fertility, s.cold_sterility_closed) == (
        0.0,
        1.0,
        False,
    )
    # Phenology stays mature after a Harvested cut: no window, no second event.
    rt._update_cold_sterility(12.0)
    assert len(events) == 1


def test_canopy_state_round_trip_and_pre_495_defaults() -> None:
    s = CanopyState(lai=1.0, biomass_g_m2=100.0)
    s.cold_tt_c_days, s.spikelet_fertility, s.cold_sterility_closed = 50.0, 0.6, True
    assert CanopyState.from_dict(json.loads(json.dumps(s.to_dict()))) == s
    old = {k: v for k, v in s.to_dict().items() if "cold" not in k}
    old.pop("spikelet_fertility")
    loaded = CanopyState.from_dict(old)
    assert (loaded.cold_tt_c_days, loaded.spikelet_fertility) == (0.0, 1.0)
    assert loaded.cold_sterility_closed is False


# ---------------------------------------------------------------------------
# Loader validation (AC1)
# ---------------------------------------------------------------------------
_RAW = {
    "extinction_coefficient_k": 0.6,
    "rue_g_per_mj": 2.8,
    "sla_m2_per_g": 0.024,
    "lai_max": 8.0,
    "grains_per_g_source": 200.0,
    "cold_sterility": {"tav_threshold_c": 22.0, "dvs_start": 0.75, "dvs_end": 1.2},
}


def test_loader_builds_block_and_absent_block_is_none() -> None:
    assert _build_canopy({"canopy": _RAW}).cold_sterility == ColdSterilityParams()
    raw = {k: v for k, v in _RAW.items() if k != "cold_sterility"}
    assert _build_canopy({"canopy": raw}).cold_sterility is None


def test_loader_rejects_block_on_fixed_hi_path() -> None:
    with pytest.raises(ValueError, match="grains_per_g_source"):
        _build_canopy({"canopy": {**_RAW, "grains_per_g_source": 0.0}})


@pytest.mark.parametrize(("start", "end"), [(1.2, 1.2), (1.3, 1.2), (-0.1, 1.0)])
def test_params_reject_bad_window(start: float, end: float) -> None:
    with pytest.raises(ValueError, match="dvs_start"):
        _build_canopy(
            {
                "canopy": {
                    **_RAW,
                    "cold_sterility": {
                        "tav_threshold_c": 22.0,
                        "dvs_start": start,
                        "dvs_end": end,
                    },
                }
            }
        )
    with pytest.raises(ValueError):
        ColdSterilityParams(dvs_start=1.0, dvs_end=2.5)


# ---------------------------------------------------------------------------
# Whole-model behaviour
# ---------------------------------------------------------------------------
def _weather(climate: str, start: date, days: int, seed: int) -> list[WeatherRecord]:
    cl = _CLIMATES.climates[climate]
    return SyntheticWeatherGenerator(cl, seed=seed).generate(days, start).records


def _orch(crop: CropPreset, climate: str, soil: str) -> FullSimulationOrchestrator:
    return FullSimulationOrchestrator(
        _SOILS.soils[soil],
        crop=crop,
        latitude_deg=_CLIMATES.climates[climate].latitude_deg,
    )


def _step(o: FullSimulationOrchestrator, r: WeatherRecord) -> None:
    o.step_day(
        drivers=DailyDrivers(rainfall_mm=r.precip_mm or 0.0),
        tmin_c=r.tmin_c,
        tmax_c=r.tmax_c,
        shortwave_mj_m2=r.shortwave_mj_m2 or 12.0,
        sim_date=r.day,
    )


def _run(crop: CropPreset, seed: int = 42) -> dict[str, object]:
    o = _orch(crop, "kenya_highlands", "loam_temperate")
    o.apply_fertilizer("ammonium_nitrate", 200.0)
    chill: list[ChillingSterilityApplied] = []
    frost: list[FrostDamageApplied] = []
    o.event_bus.subscribe(ChillingSterilityApplied, chill.append)
    o.event_bus.subscribe(FrostDamageApplied, frost.append)
    biomass, lai = [], []
    for r in _weather("kenya_highlands", date(2024, 3, 1), 180, seed):
        _step(o, r)
        biomass.append(o.canopy.state.biomass_g_m2)
        lai.append(o.canopy.state.lai)
    return {
        "biomass": biomass,
        "lai": lai,
        "grain_number": o.canopy.state.grain_number,
        "fertility": o.canopy.state.spikelet_fertility,
        "chill": chill,
        "frost": frost,
    }


def test_sterility_moves_grain_number_only() -> None:
    """AC7d: biomass and LAI identical; frozen grain number x final fertility."""
    rice = _CROPS.get_preset("rice", "kenya_highlands")
    without = replace(rice, canopy=replace(rice.canopy, cold_sterility=None))
    a, b = _run(rice), _run(without)
    assert a["biomass"] == pytest.approx(b["biomass"], abs=1e-9)
    assert a["lai"] == pytest.approx(b["lai"], abs=1e-9)
    assert float(a["fertility"]) < 0.954  # Kenya highlands are cold at booting
    assert a["grain_number"] == pytest.approx(
        float(a["fertility"]) * float(b["grain_number"]), rel=1e-9
    )
    assert b["fertility"] == 1.0 and b["chill"] == []
    chill = a["chill"]
    assert isinstance(chill, list) and len(chill) == 1
    assert chill[0].fertility_fraction == a["fertility"]


def test_window_closes_before_grain_number_freezes() -> None:
    """AC7e: GDD at dvs_end <= flowering + grain_set_window, for every climate."""
    for crop_key in _CROPS.crops:
        for climate in (None, *_CLIMATES.climates):
            crop = _CROPS.get_preset(crop_key, climate)
            cs = crop.canopy.cold_sterility
            if cs is None:
                continue
            thr = crop.phenology.thresholds
            gdd_end = thr.flowering_gdd + (cs.dvs_end - 1.0) * (
                thr.maturity_gdd - thr.flowering_gdd
            )
            assert gdd_end <= thr.flowering_gdd + crop.canopy.grain_set_window_gdd


_NO_BLOCK = sorted(
    k for k, c in _CROPS.crops.items() if c.canopy.cold_sterility is None
)


def test_only_rice_carries_the_block() -> None:
    assert sorted(set(_CROPS.crops) - set(_NO_BLOCK)) == ["rice"]


@pytest.mark.parametrize("crop_key", _NO_BLOCK)
def test_crops_without_block_have_no_chilling(crop_key: str) -> None:
    """AC5a: 150 days in the coldest catalog climate, fertility stays 1.0."""
    o = _orch(_CROPS.get_preset(crop_key, "kenya_highlands"), "kenya_highlands",
              "loam_temperate")  # fmt: skip
    chill: list[ChillingSterilityApplied] = []
    o.event_bus.subscribe(ChillingSterilityApplied, chill.append)
    for r in _weather("kenya_highlands", date(2024, 3, 1), 150, 42):
        _step(o, r)
    assert o.canopy.state.spikelet_fertility == 1.0
    assert chill == []


@pytest.mark.parametrize("seed", [42, 43, 44, 45, 46])
@pytest.mark.parametrize(
    ("soil", "start", "days", "n_kg_ha"),
    [
        ("loam_temperate", date(2024, 3, 1), 180, 200.0),  # realism setup
        ("clay_temperate", date(2024, 4, 1), 200, 0.0),  # catalog "Kenya rice"
    ],
)
def test_kenya_rice_takes_no_frost_damage(
    seed: int, soil: str, start: date, days: int, n_kg_ha: float
) -> None:
    """AC7a: Kenya-highland nights chill rice but never freeze it."""
    o = _orch(_CROPS.get_preset("rice", "kenya_highlands"), "kenya_highlands", soil)
    if n_kg_ha > 0:
        o.apply_fertilizer("ammonium_nitrate", n_kg_ha)
    frost: list[FrostDamageApplied] = []
    chill: list[ChillingSterilityApplied] = []
    o.event_bus.subscribe(FrostDamageApplied, frost.append)
    o.event_bus.subscribe(ChillingSterilityApplied, chill.append)
    for r in _weather("kenya_highlands", start, days, seed):
        _step(o, r)
    assert frost == []
    assert len(chill) == 1


# ---------------------------------------------------------------------------
# Saves and two cycles (AC7f, AC7g)
# ---------------------------------------------------------------------------
def _fm() -> FieldManager:
    fm = FieldManager()
    fm.add_field(
        "f1",
        [
            PatchConfig(
                soil_profile_key="loam_temperate",
                crop_key="rice",
                climate_key="kenya_highlands",
                area_fraction=1.0,
            )
        ],
    )
    return fm


def _fm_step(fm: FieldManager, r: WeatherRecord) -> None:
    fm.step_day(
        drivers=DailyDrivers(rainfall_mm=r.precip_mm or 0.0),
        tmin_c=r.tmin_c,
        tmax_c=r.tmax_c,
        shortwave_mj_m2=r.shortwave_mj_m2 or 12.0,
        sim_date=r.day,
    )


def test_save_mid_window_continues_exactly() -> None:
    """AC7f: a save on the first day with DVS >= 1.0 carries the chilling state."""
    weather = _weather("kenya_highlands", date(2024, 3, 1), 180, 42)
    ref = _fm()
    save_idx = -1
    for idx, r in enumerate(weather):
        _fm_step(ref, r)
        orch = ref.fields["f1"].patches[0].orch
        if save_idx < 0 and orch.phenology.development_stage() >= 1.0:
            save_idx = idx
    assert save_idx > 0
    run = _fm()
    for r in weather[: save_idx + 1]:
        _fm_step(run, r)
    assert run.fields["f1"].patches[0].orch.canopy.state.cold_tt_c_days > 0.0
    run = FieldManager.from_dict(json.loads(json.dumps(run.to_dict())))
    for r in weather[save_idx + 1 :]:
        _fm_step(run, r)
    a = ref.fields["f1"].patches[0].orch.canopy.state
    b = run.fields["f1"].patches[0].orch.canopy.state
    assert b.cold_tt_c_days == pytest.approx(a.cold_tt_c_days, abs=1e-9)
    assert b.spikelet_fertility == pytest.approx(a.spikelet_fertility, abs=1e-9)
    assert a.cold_sterility_closed and b.cold_sterility_closed


def test_two_rice_cycles_each_fire_once() -> None:
    """AC7g: the second cycle's COLDTT starts at 0 and its event fires once."""
    rice = _CROPS.get_preset("rice", "kenya_highlands")
    o = _orch(rice, "kenya_highlands", "loam_temperate")
    weather = _weather("kenya_highlands", date(2024, 3, 1), 360, 42)
    fired: list[ChillingSterilityApplied] = []
    o.event_bus.subscribe(ChillingSterilityApplied, fired.append)
    for r in weather[:180]:
        _step(o, r)
    assert len(fired) == 1
    o.event_bus.emit(Harvested(fraction_remaining=0.1))
    o.harvest()
    o.reset_crop(rice)  # clears the bus; re-subscribe for cycle two
    assert o.canopy.state.cold_tt_c_days == 0.0
    assert o.canopy.state.spikelet_fertility == 1.0
    second: list[ChillingSterilityApplied] = []
    o.event_bus.subscribe(ChillingSterilityApplied, second.append)
    coldtt_at_window_start = None
    for r in weather[180:]:
        _step(o, r)
        if coldtt_at_window_start is None and o.canopy.state.cold_tt_c_days > 0:
            coldtt_at_window_start = o.canopy.state.cold_tt_c_days
    assert len(second) == 1
    assert coldtt_at_window_start is not None and coldtt_at_window_start < 22.0
    assert second[0].coldtt_c_days == o.canopy.state.cold_tt_c_days


@pytest.mark.parametrize("lag_growth", [0.0, 50.0])
def test_fertility_multiplies_floor_and_window_terms(lag_growth: float) -> None:
    """AC2: fertility scales the whole grain-number expression, floor included."""
    p = _CROPS.get_preset("rice").canopy
    canopy = CanopyModule(p)
    canopy.state.lag_start_biomass_g_m2 = 400.0
    canopy.state.biomass_g_m2 = 400.0 + lag_growth
    canopy.state.spikelet_fertility = 0.5
    canopy._update_grain_number()
    floor = p.grains_per_g_source * p.grain_set_floor_frac * 400.0
    expected = 0.5 * max(floor, p.grains_per_g_source * lag_growth)
    assert canopy.state.grain_number == pytest.approx(expected, rel=1e-12)
