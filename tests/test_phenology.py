from __future__ import annotations

import math
from datetime import date, timedelta
from pathlib import Path

import pytest

from agrogame.events import EventBus
from agrogame.plant.presets import _load_crop_presets_cached, load_crop_presets
from agrogame.sim.orchestrator import FullSimulationOrchestrator
from agrogame.soil.loader import load_soil_presets
from agrogame.soil.phenology import (
    GddAccumulated,
    CropPhenologyParams,
    GrowthStageThresholds,
    PhenologyModule,
    PhenologyStage,
    PhenologyState,
)
from agrogame.soil.phenology.module import vernalization_rate
from agrogame.soil.water.types import DailyDrivers


def _params() -> CropPhenologyParams:
    return CropPhenologyParams(
        base_temperature_c=10.0,
        max_temperature_c=35.0,
        thresholds=GrowthStageThresholds(
            emergence_gdd=100.0, flowering_gdd=900.0, maturity_gdd=1700.0
        ),
    )


def test_gdd_accumulation_and_stage_changes() -> None:
    params = CropPhenologyParams(
        base_temperature_c=10.0,
        max_temperature_c=35.0,
        thresholds=GrowthStageThresholds(
            emergence_gdd=100.0, flowering_gdd=900.0, maturity_gdd=1700.0
        ),
    )
    pheno = PhenologyModule(params)

    # 20 days at (tmin=8, tmax=22) -> mean=16 -> gdd/day = 6 -> 120 gdd
    for _ in range(20):
        state = pheno.daily_step(tmin_c=8.0, tmax_c=22.0)

    assert state.accumulated_gdd >= 120.0
    # Should have reached at least emerged/vegetative
    assert state.stage in (PhenologyStage.EMERGED, PhenologyStage.VEGETATIVE)

    # Run until flowering
    while state.accumulated_gdd < params.thresholds.flowering_gdd:
        state = pheno.daily_step(tmin_c=12.0, tmax_c=28.0)

    assert state.stage in (PhenologyStage.FLOWERING, PhenologyStage.GRAIN_FILL)


def test_development_stage_tracks_thermal_time() -> None:
    params = _params()
    pheno = PhenologyModule(params)
    assert pheno.development_stage() == 0.0

    previous = 0.0
    state = pheno.state
    while state.stage != PhenologyStage.MATURITY:
        state = pheno.daily_step(tmin_c=14.0, tmax_c=30.0)
        dvs = pheno.development_stage()
        assert dvs >= previous, "DVS never runs backwards"
        if state.stage in (PhenologyStage.EMERGED, PhenologyStage.VEGETATIVE):
            assert 0.0 < dvs < 1.0
        elif state.stage in (PhenologyStage.FLOWERING, PhenologyStage.GRAIN_FILL):
            assert 1.0 <= dvs < 2.0
        previous = dvs
    assert pheno.development_stage() == 2.0

    # Mid grain fill sits mid-way between the flowering and maturity thresholds.
    pheno = PhenologyModule(params)
    pheno.state = PhenologyState(
        accumulated_gdd=1300.0, stage=PhenologyStage.GRAIN_FILL
    )
    assert pheno.development_stage() == 1.5


# --- WOFOST vernalization (#576) ---
#
# PCSE pcse/crop/phenology.py @3b8dee7 (Vernalisation, DVS_Phenology) with
# wheat.yaml @31b217f: VERNRTB -4/3/10/17 degC, VERNDVS 0.3 (ecotype
# winterwheat), VERNBASE 9 and VERNSAT 44 (Winter_wheat_102).

WARM = (18.0, 30.0)  # T = 24 degC: VERNRTB 0, 24 GDD/day at base 0
COLD = (2.0, 8.0)  # T = 5 degC: VERNRTB 1, 5 GDD/day at base 0


def _vern_params(required: float | None = 44.0) -> CropPhenologyParams:
    return CropPhenologyParams(
        base_temperature_c=0.0,
        max_temperature_c=30.0,
        thresholds=GrowthStageThresholds(
            emergence_gdd=100.0, flowering_gdd=900.0, maturity_gdd=1800.0
        ),
        vernalization_required_units=required,
        vernalization_base_units=9.0 if required is not None else 0.0,
    )


def _recording(pheno_params: CropPhenologyParams) -> tuple[PhenologyModule, list]:
    """A module plus the list of every emitted GddAccumulated.daily_gdd."""
    bus = EventBus()
    emitted: list[float] = []
    bus.subscribe(GddAccumulated, lambda ev: emitted.append(ev.daily_gdd))
    return PhenologyModule(pheno_params, event_bus=bus), emitted


@pytest.mark.parametrize(
    ("temp_c", "expected"),
    [
        (-8.0, 0.0),
        (-4.0, 0.0),
        (-0.5, 0.5),
        (3.0, 1.0),
        (6.5, 1.0),
        (10.0, 1.0),
        (13.5, 0.5),
        (17.0, 0.0),
        (25.0, 0.0),
    ],
)
def test_vernalization_rate_pins_vernrtb(temp_c: float, expected: float) -> None:
    """AC1: r(T) interpolates (-4, 0), (3, 1), (10, 1), (17, 0) of T."""
    assert vernalization_rate(temp_c, temp_c) == pytest.approx(expected, abs=1e-12)


def test_vernalization_rate_uses_daily_mean_not_clipped_range() -> None:
    """AC1: tmin 9 / tmax 35 has T = 22 degC and vernalizes nothing.

    Main's count clipped tmax to 10 and scored this day a full unit.
    """
    assert vernalization_rate(9.0, 35.0) == pytest.approx(0.0, abs=1e-12)


def test_warm_unvernalized_crop_banks_no_thermal_time() -> None:
    """AC3 (i), replaces the 0.99-cap test: no development, nothing banked."""
    pheno = PhenologyModule(_vern_params())
    totals = []
    for _ in range(200):
        state = pheno.daily_step(*WARM)
        totals.append(state.accumulated_gdd)
    assert state.stage == PhenologyStage.VEGETATIVE
    emergence_day = next(
        i for i, gdd in enumerate(totals) if gdd >= 100.0
    )  # day 5: 120 GDD
    assert totals[emergence_day] == 120.0
    assert all(gdd == totals[emergence_day] for gdd in totals[emergence_day:])
    assert state.vernalization_units == 0.0
    assert pheno.development_stage() < 0.2


def test_partial_vernalization_scales_development_until_verndvs() -> None:
    """AC3 (ii): VERN 26.5 gives VERNFAC 0.5 until DVS_v reaches 0.30."""
    pheno, emitted = _recording(_vern_params())
    pheno.state = PhenologyState(
        accumulated_gdd=100.0,
        stage=PhenologyStage.VEGETATIVE,
        vernalization_units=26.5,
    )
    daily = pheno._daily_gdd(*WARM, None)
    assert daily == 24.0
    before = pheno.state.accumulated_gdd
    increments = []
    for _ in range(25):
        state = pheno.daily_step(*WARM)
        increments.append(state.accumulated_gdd - before)
        before = state.accumulated_gdd
    # DVS_v = (gdd - 100) / 800 reaches 0.30 at 340 GDD, after 20 half days.
    assert increments[:20] == [0.5 * daily] * 20
    assert increments[20:] == [1.0 * daily] * 5
    assert emitted == increments
    assert state.vernalization_units == 26.5  # r(24 degC) = 0


def test_vernalization_saturates_at_vernsat_and_stops() -> None:
    """AC3 (iii): VERN reaches 44 on the 44th EMERGED/VEGETATIVE day."""
    pheno, emitted = _recording(_vern_params())
    counted = 0
    saturation_day = None
    for day in range(1, 101):
        start_stage = pheno.state.stage
        state = pheno.daily_step(*COLD)
        if start_stage in (PhenologyStage.EMERGED, PhenologyStage.VEGETATIVE):
            counted += 1
        if saturation_day is None and state.vernalization_units >= 44.0:
            saturation_day = day
            assert counted == 44
            assert state.vernalization_units == pytest.approx(44.0, abs=1e-9)
    assert saturation_day == 64  # 20 PLANTED days to 100 GDD, then 44
    assert state.vernalization_units == pytest.approx(44.0, abs=1e-9)
    assert pheno._vernalization_factor() == 1.0
    assert emitted[saturation_day:] == [5.0] * (100 - saturation_day)


def test_late_vernalization_does_not_collapse_grain_fill() -> None:
    """AC3 (iv): #493's regression; no banked GDD fires the reproductive stages."""
    params = _vern_params()
    pheno = PhenologyModule(params)
    for _ in range(100):
        pheno.daily_step(*WARM)
    while pheno.state.vernalization_units < 44.0:
        pheno.daily_step(*COLD)
    stages = []
    for _ in range(200):
        stages.append(pheno.daily_step(*WARM).stage)
    first_fill = stages.index(PhenologyStage.GRAIN_FILL)
    first_mature = stages.index(PhenologyStage.MATURITY)
    thr = params.thresholds
    floor = math.floor((thr.maturity_gdd - thr.flowering_gdd) / 24.0) - 1
    assert first_mature - first_fill >= floor  # 37 >= 36


def test_no_requirement_accumulates_plain_gdd() -> None:
    """AC3 (v): without a requirement every day adds exactly _daily_gdd."""
    pheno, emitted = _recording(_vern_params(required=None))
    running = 0.0
    for day in range(150):
        tmin = 4.0 + 8.0 * math.sin(day / 11.0)
        tmax = tmin + 6.0 + 4.0 * math.cos(day / 7.0)
        daily = pheno._daily_gdd(tmin, tmax, None)
        running += daily
        state = pheno.daily_step(tmin, tmax)
        assert state.accumulated_gdd == running
        assert emitted[-1] == daily
        assert state.vernalization_units == 0.0


def test_mid_vernalization_save_resumes_with_scaled_increments() -> None:
    """A save at VERN 41, DVS_v 0.125 resumes: 32/35, 33/35, 34/35, then 1."""
    pheno, emitted = _recording(_vern_params())
    pheno.state = PhenologyState.from_dict(
        {"accumulated_gdd": 200.0, "stage": "vegetative", "vernalization_units": 41.0}
    )
    for _ in range(5):
        pheno.daily_step(*COLD)
    assert emitted[:3] == pytest.approx([5.0 * 32 / 35, 5.0 * 33 / 35, 5.0 * 34 / 35])
    assert emitted[3:] == [5.0, 5.0]
    assert pheno.state.vernalization_units == 44.0


def test_past_verndvs_is_forced_vernalized() -> None:
    """DVS_v 0.5 >= VERNDVS 0.3: VERN frozen at 41, full increments."""
    pheno, emitted = _recording(_vern_params())
    pheno.state = PhenologyState.from_dict(
        {"accumulated_gdd": 500.0, "stage": "vegetative", "vernalization_units": 41.0}
    )
    for _ in range(3):
        pheno.daily_step(*COLD)
    assert emitted == [5.0, 5.0, 5.0]
    assert pheno.state.vernalization_units == 41.0


@pytest.mark.parametrize(
    "overrides",
    [
        {"vernalization_base_units": 44.0},
        {"vernalization_base_units": -1.0},
        {"vernalization_critical_dvs": 0.0},
        {"vernalization_critical_dvs": 1.5},
        {"vernalization_rate_table_c": (3.0, -4.0, 10.0, 17.0)},
        {"vernalization_rate_table_c": (-4.0, 3.0, 3.0, 17.0)},
    ],
)
def test_vernalization_params_reject_invalid_values(overrides: dict) -> None:
    """AC4: __post_init__ raises ValueError for an inconsistent requirement."""
    thresholds = GrowthStageThresholds(
        emergence_gdd=100.0, flowering_gdd=900.0, maturity_gdd=1800.0
    )
    kwargs = {"vernalization_base_units": 9.0} | overrides
    with pytest.raises(ValueError):
        CropPhenologyParams(
            base_temperature_c=0.0,
            max_temperature_c=30.0,
            thresholds=thresholds,
            vernalization_required_units=44.0,
            **kwargs,
        )


def test_vernalization_restarts_each_season() -> None:
    """Two full seasons through the orchestrator: VERN resets with the crop.

    Season 2, after reset_crop, repeats season 1's phenology day for day.
    """
    _load_crop_presets_cached.cache_clear()
    crop = load_crop_presets(Path("data/crops/presets.yaml")).get_preset(
        "winter_wheat", "netherlands_temperate"
    )
    profile = load_soil_presets(Path("soils/presets.yaml")).soils["loam_temperate"]
    orch = FullSimulationOrchestrator(profile, crop=crop, latitude_deg=52.0)

    def season(start: date) -> list[tuple[PhenologyStage, float]]:
        trace = []
        for day in range(400):
            tmin, tmax = COLD if day < 80 else (8.0, 18.0)
            orch.step_day(
                drivers=DailyDrivers(rainfall_mm=2.0),
                tmin_c=tmin,
                tmax_c=tmax,
                shortwave_mj_m2=12.0,
                sim_date=start + timedelta(days=day),
            )
            state = orch.phenology.state
            trace.append((state.stage, state.vernalization_units))
            if state.stage == PhenologyStage.MATURITY:
                break
        return trace

    first = season(date(2023, 10, 15))
    assert first[-1][0] == PhenologyStage.MATURITY
    assert max(vern for _stage, vern in first) == pytest.approx(44.0, abs=1e-9)
    orch.reset_crop(crop)
    assert orch.phenology.state.vernalization_units == 0.0
    second = season(date(2024, 10, 15))
    assert [stage for stage, _ in second] == [stage for stage, _ in first]
    assert [v for _, v in second] == pytest.approx([v for _, v in first])
