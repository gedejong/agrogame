"""Rice on the Kenyan coast is not cold-limited (#500 AC5).

Checked without #495's code: a test-side ORYZA2000 cold-sterility oracle
accumulates cooling degree-days over the sterility-sensitive window and turns
them into spikelet fertility.

- COLDTT: sum of ``max(0, 22 - Tav)`` over DVS 0.75-1.2 (van Oort et al. 2015,
  *PLoS ONE* 10(3): e0118114, Eq. 21; Bouman et al. 2001, ORYZA2000, IRRI).
- Fertility: ``1 - (4.6 + 0.054 * COLDTT**1.56) / 100`` (van Oort et al. 2015,
  Eq. 22; ORYZA2000 SPGF cold sterility).

Setup is the realism one (``loam_temperate``, 200 kg N ammonium nitrate on day
0, sown 2024-04-01, 180 d), seeds 42-46. Refinement measured COLDTT 0.0,
fertility 0.954 and MATURITY on day 84-86 for every seed.
"""

from __future__ import annotations

import math
from datetime import date
from pathlib import Path

import pytest

from agrogame.plant.presets import _load_crop_presets_cached, load_crop_presets
from agrogame.sim.orchestrator import FullSimulationOrchestrator
from agrogame.soil.canopy.events import FrostDamageApplied
from agrogame.soil.loader import load_soil_presets
from agrogame.soil.phenology import PhenologyStage
from agrogame.soil.water.types import DailyDrivers
from agrogame.weather.generator import SyntheticWeatherGenerator
from agrogame.weather.presets import (
    _load_climate_presets_cached,
    load_climate_presets,
)

# ORYZA2000 cold-sterility threshold, window and coefficients (Bouman et al.
# 2001; van Oort et al. 2015, Eqs 21-22).
_COLD_THRESHOLD_C = 22.0
_DVS_WINDOW = (0.75, 1.2)


def _fertility(coldtt: float) -> float:
    """ORYZA2000 spikelet fertility after cold sterility (van Oort 2015, Eq. 22)."""
    return 1.0 - (4.6 + 0.054 * math.pow(coldtt, 1.56)) / 100.0


@pytest.mark.parametrize("seed", range(42, 47))
def test_kenya_coast_rice_is_not_cold_limited(seed: int) -> None:
    """COLDTT stays near zero, fertility high, no frost, MATURITY by day 100."""
    _load_crop_presets_cached.cache_clear()
    _load_climate_presets_cached.cache_clear()
    crop = load_crop_presets(Path("data/crops/presets.yaml")).get_preset(
        "rice", "kenya_coast_lowland"
    )
    climate = load_climate_presets(Path("data/climate/presets.yaml")).climates[
        "kenya_coast_lowland"
    ]
    profile = load_soil_presets(Path("soils/presets.yaml")).soils["loam_temperate"]
    series = SyntheticWeatherGenerator(climate, seed=seed).generate(
        180, date(2024, 4, 1)
    )
    orch = FullSimulationOrchestrator(
        profile, crop=crop, latitude_deg=climate.latitude_deg
    )
    frosts: list[FrostDamageApplied] = []
    orch.event_bus.subscribe(FrostDamageApplied, frosts.append)
    orch.apply_fertilizer("ammonium_nitrate", 200.0)

    coldtt = 0.0
    maturity_day: int | None = None
    for day, rec in enumerate(series.records, start=1):
        orch.step_day(
            drivers=DailyDrivers(rainfall_mm=rec.precip_mm or 0.0),
            tmin_c=rec.tmin_c,
            tmax_c=rec.tmax_c,
            shortwave_mj_m2=rec.shortwave_mj_m2 or 12.0,
            sim_date=rec.day,
        )
        dvs = orch.phenology.development_stage()
        if _DVS_WINDOW[0] <= dvs <= _DVS_WINDOW[1]:
            coldtt += max(0.0, _COLD_THRESHOLD_C - (rec.tmin_c + rec.tmax_c) / 2.0)
        if (
            maturity_day is None
            and orch.phenology.state.stage == PhenologyStage.MATURITY
        ):
            maturity_day = day

    assert coldtt <= 5.0, coldtt
    assert _fertility(coldtt) >= 0.94
    assert frosts == []
    assert maturity_day is not None and maturity_day <= 100, maturity_day
