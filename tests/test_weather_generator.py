from __future__ import annotations

import calendar
from collections import defaultdict
from dataclasses import replace
from datetime import date
from itertools import pairwise
from pathlib import Path

import pytest

from agrogame.weather.generator import SyntheticWeatherGenerator
from agrogame.weather.types import WeatherRecord
from agrogame.weather.presets import (
    ClimatePreset,
    load_climate_presets,
    _load_climate_presets_cached,
)

_PRESETS_YAML = Path(__file__).resolve().parents[1] / "data/climate/presets.yaml"


@pytest.fixture()
def nl_preset() -> ClimatePreset:
    _load_climate_presets_cached.cache_clear()
    lib = load_climate_presets(Path("data/climate/presets.yaml"))
    return lib.climates["netherlands_temperate"]


def test_normal_scenario_physical_bounds(
    nl_preset: ClimatePreset,
) -> None:
    gen = SyntheticWeatherGenerator(nl_preset, seed=42)
    series = gen.generate(90, date(2024, 3, 1))
    assert len(series.records) == 90
    for r in series.records:
        assert -60.0 <= r.tmin_c <= 60.0
        assert r.tmax_c >= r.tmin_c
        assert r.precip_mm is None or r.precip_mm >= 0.0


def test_drought_less_precip_than_normal(
    nl_preset: ClimatePreset,
) -> None:
    gen = SyntheticWeatherGenerator(nl_preset, seed=42)
    normal = gen.generate(180, date(2024, 1, 1), "normal")
    gen_d = SyntheticWeatherGenerator(nl_preset, seed=42)
    drought = gen_d.generate(180, date(2024, 1, 1), "drought")
    normal_total = sum(r.precip_mm or 0.0 for r in normal.records)
    drought_total = sum(r.precip_mm or 0.0 for r in drought.records)
    assert drought_total < normal_total


def test_hot_scenario_warmer(
    nl_preset: ClimatePreset,
) -> None:
    gen_n = SyntheticWeatherGenerator(nl_preset, seed=42)
    normal = gen_n.generate(90, date(2024, 6, 1), "normal")
    gen_h = SyntheticWeatherGenerator(nl_preset, seed=42)
    hot = gen_h.generate(90, date(2024, 6, 1), "hot")
    avg_normal = sum(r.tmax_c for r in normal.records) / len(normal.records)
    avg_hot = sum(r.tmax_c for r in hot.records) / len(hot.records)
    assert avg_hot > avg_normal


def test_seed_reproducibility(
    nl_preset: ClimatePreset,
) -> None:
    gen1 = SyntheticWeatherGenerator(nl_preset, seed=123)
    gen2 = SyntheticWeatherGenerator(nl_preset, seed=123)
    s1 = gen1.generate(30, date(2024, 1, 1))
    s2 = gen2.generate(30, date(2024, 1, 1))
    for r1, r2 in zip(s1.records, s2.records, strict=False):
        assert r1.tmin_c == r2.tmin_c
        assert r1.tmax_c == r2.tmax_c


def test_all_scenarios_run(
    nl_preset: ClimatePreset,
) -> None:
    for scenario in ["normal", "drought", "wet", "hot", "cold"]:
        gen = SyntheticWeatherGenerator(nl_preset, seed=1)
        series = gen.generate(30, date(2024, 1, 1), scenario)
        assert len(series.records) == 30


def test_unknown_scenario_raises(
    nl_preset: ClimatePreset,
) -> None:
    gen = SyntheticWeatherGenerator(nl_preset, seed=1)
    with pytest.raises(ValueError, match="Unknown scenario"):
        gen.generate(10, date(2024, 1, 1), "apocalypse")


def test_extreme_events_can_be_injected() -> None:
    """Use a preset with high extreme probabilities to ensure injection happens."""
    from agrogame.weather.presets import ClimatePreset

    extreme_preset = ClimatePreset(
        name="test_extreme",
        latitude_deg=52.0,
        longitude_deg=5.0,
        annual_mean_tmin_c=5.0,
        annual_mean_tmax_c=15.0,
        annual_temp_amplitude_c=8.0,
        annual_mean_precip_mm_day=2.0,
        annual_mean_rh_pct=70.0,
        annual_mean_wind_m_s=3.0,
        annual_mean_shortwave_mj_m2=12.0,
        heatwave_probability=0.3,
        frost_probability=0.3,
        heavy_rain_probability=0.3,
        heatwave_intensity_c=10.0,
        frost_intensity_c=-8.0,
        heavy_rain_intensity_mm=50.0,
    )
    gen = SyntheticWeatherGenerator(extreme_preset, seed=42)
    series = gen.generate(100, date(2024, 1, 1))
    temps = [r.tmax_c for r in series.records]
    precips = [r.precip_mm or 0.0 for r in series.records]
    # With 30% probabilities over 100 days, extremes should appear
    assert max(temps) > 20.0 or min(r.tmin_c for r in series.records) < -5.0
    assert max(precips) >= 40.0


def test_sahel_scenario() -> None:
    _load_climate_presets_cached.cache_clear()
    lib = load_climate_presets(Path("data/climate/presets.yaml"))
    sahel = lib.climates["sahel_arid"]
    gen = SyntheticWeatherGenerator(sahel, seed=99)
    series = gen.generate(90, date(2024, 6, 1))
    avg_tmax = sum(r.tmax_c for r in series.records) / len(series.records)
    assert avg_tmax > 30.0  # Sahel should be hot


# --- Legacy sinusoid path, pinned (#500 AC2, #560 AC2) -----------------------

# Test-local copies of the three parameter sets in main 6e7919e's
# data/climate/presets.yaml. The shipped presets move onto station normals
# (ADR-019), so these literals are what keeps the legacy sinusoid path guarded.
_LEGACY_PRESETS: dict[str, ClimatePreset] = {
    "netherlands_temperate": ClimatePreset(
        name="Netherlands - Temperate Maritime",
        latitude_deg=52.0,
        longitude_deg=5.5,
        annual_mean_tmin_c=4.0,
        annual_mean_tmax_c=14.0,
        annual_temp_amplitude_c=10.0,
        annual_mean_precip_mm_day=2.3,
        annual_mean_rh_pct=82.0,
        annual_mean_wind_m_s=4.5,
        annual_mean_shortwave_mj_m2=14.0,
        rainfall_monthly_weights=[
            0.9,
            0.7,
            0.8,
            0.8,
            0.9,
            1.0,
            1.1,
            1.0,
            1.1,
            1.3,
            1.2,
            1.0,
        ],
        heatwave_probability=0.005,
        frost_probability=0.02,
        heavy_rain_probability=0.01,
        heatwave_intensity_c=8.0,
        frost_intensity_c=-5.0,
        heavy_rain_intensity_mm=35.0,
    ),
    "kenya_highlands": ClimatePreset(
        name="Kenya Highlands - Tropical Highland",
        latitude_deg=-0.4,
        longitude_deg=36.9,
        annual_mean_tmin_c=10.0,
        annual_mean_tmax_c=24.0,
        annual_temp_amplitude_c=2.0,
        annual_mean_precip_mm_day=3.5,
        annual_mean_rh_pct=65.0,
        annual_mean_wind_m_s=2.0,
        annual_mean_shortwave_mj_m2=18.0,
        rainfall_monthly_weights=[
            0.4,
            0.5,
            1.5,
            2.5,
            2.0,
            0.3,
            0.2,
            0.2,
            0.3,
            1.2,
            1.5,
            1.0,
        ],
        heatwave_probability=0.002,
        frost_probability=0.005,
        heavy_rain_probability=0.02,
        heatwave_intensity_c=6.0,
        frost_intensity_c=-2.0,
        heavy_rain_intensity_mm=50.0,
    ),
    "sahel_arid": ClimatePreset(
        name="Sahel - Semi-Arid",
        latitude_deg=14.0,
        longitude_deg=2.0,
        annual_mean_tmin_c=20.0,
        annual_mean_tmax_c=36.0,
        annual_temp_amplitude_c=6.0,
        annual_mean_precip_mm_day=1.2,
        annual_mean_rh_pct=30.0,
        annual_mean_wind_m_s=3.0,
        annual_mean_shortwave_mj_m2=24.0,
        rainfall_monthly_weights=[
            0.0,
            0.0,
            0.1,
            0.2,
            0.5,
            1.5,
            3.0,
            3.5,
            2.0,
            0.5,
            0.1,
            0.0,
        ],
        heatwave_probability=0.02,
        frost_probability=0.0,
        heavy_rain_probability=0.005,
        heatwave_intensity_c=10.0,
        frost_intensity_c=-3.0,
        heavy_rain_intensity_mm=40.0,
    ),
}

# (preset, record index) -> (tmin_c, tmax_c, shortwave_mj_m2, precip_mm), captured
# on main 3e85226 (generator identical to 6e7919e) before the monthly path
# landed: SyntheticWeatherGenerator(preset, seed=42).generate(400, 2024-03-01).
_LEGACY_GOLDEN: dict[tuple[str, int], tuple[float, float, float, float]] = {
    ("netherlands_temperate", 0): (
        0.5711678887094631,
        10.527947982579077,
        12.459284995217738,
        4.167671291363939,
    ),
    ("netherlands_temperate", 100): (
        15.9003426744077,
        25.07112952889772,
        17.34681039085279,
        1.5787113747388746,
    ),
    ("netherlands_temperate", 399): (
        6.015680421463724,
        14.860172936322552,
        17.369833980071,
        1.7975883403179391,
    ),
    ("kenya_highlands", 0): (
        9.14132518224838,
        23.098105276117995,
        16.0737614011869,
        12.096478471701465,
    ),
    ("kenya_highlands", 100): (
        14.024552140390961,
        27.195338994880984,
        22.528178970955306,
        0.7331422013873561,
    ),
    ("kenya_highlands", 399): (
        10.106298293416124,
        22.950790808274952,
        21.656241299278143,
        8.695698844538382,
    ),
    ("sahel_arid", 0): (
        17.85624653547892,
        33.813026629348535,
        21.495476010140646,
        0.28134165468017436,
    ),
    ("sahel_arid", 100): (
        27.96244740739933,
        43.13323426188935,
        30.30023184110907,
        1.2788645918937336,
    ),
    ("sahel_arid", 399): (
        19.435432902538007,
        41.533469325659546,
        25.91595789694936,
        0.17847428198272766,
    ),
}


@pytest.mark.parametrize("key", sorted(_LEGACY_PRESETS))
def test_legacy_sinusoid_path_is_bit_identical(key: str) -> None:
    """Presets without monthly normals reproduce main's generator to 1e-12.

    Pins the draw order (tmin, tmax, RH, wind, shortwave, precipitation) and
    the legacy arithmetic, so the optional monthly path cannot drift the
    sinusoid presets (#500 AC2).
    """
    records = (
        SyntheticWeatherGenerator(_LEGACY_PRESETS[key], seed=42)
        .generate(400, date(2024, 3, 1))
        .records
    )
    for idx in (0, 100, 399):
        r = records[idx]
        got = (r.tmin_c, r.tmax_c, r.shortwave_mj_m2, r.precip_mm)
        for field_name, value, golden in zip(
            ("tmin_c", "tmax_c", "shortwave_mj_m2", "precip_mm"),
            got,
            _LEGACY_GOLDEN[(key, idx)],
            strict=True,
        ):
            assert value is not None
            assert (
                abs(value - golden) <= 1e-12
            ), f"{key} record {idx} {field_name}: {value!r} != golden {golden!r}"


@pytest.mark.parametrize("key", sorted(_LEGACY_PRESETS))
def test_annual_rainfall_within_10pct_of_expected(key: str) -> None:
    """After normalization, legacy-path base precip matches annual_mean * 365.

    Runs on the test-local legacy parameter sets (#575 AC9): shipped presets on
    rain normals take the Markov path, whose annual totals are held to ±5% over
    50 seed-years by ``test_rain_normals_fidelity`` instead. Extremes off to
    isolate the normalization (heavy-rain injection adds precipitation).
    """
    source = _LEGACY_PRESETS[key]
    no_extremes = replace(
        source,
        heatwave_probability=0.0,
        frost_probability=0.0,
        heavy_rain_probability=0.0,
    )
    expected_annual = source.annual_mean_precip_mm_day * 365.0

    totals: list[float] = []
    for seed in range(10):
        gen = SyntheticWeatherGenerator(no_extremes, seed=seed)
        series = gen.generate(365, date(2024, 1, 1))
        total = sum(r.precip_mm or 0.0 for r in series.records)
        totals.append(total)

    mean_total = sum(totals) / len(totals)
    assert abs(mean_total - expected_annual) / expected_annual < 0.10, (
        f"{key}: mean annual {mean_total:.0f} mm vs "
        f"expected {expected_annual:.0f} mm"
    )


# --- Station monthly normals: fidelity across years (#560 AC4) -------------


def _shipped_presets_with_normals() -> list[str]:
    _load_climate_presets_cached.cache_clear()
    lib = load_climate_presets(_PRESETS_YAML)
    return sorted(k for k, p in lib.climates.items() if p.monthly_mean_tmin_c)


def test_sahel_ships_on_station_normals() -> None:
    """The Sahel leg (#586) moved ``sahel_arid``; AC4 must never run empty."""
    assert "sahel_arid" in _shipped_presets_with_normals()


@pytest.mark.parametrize("key", _shipped_presets_with_normals())
def test_monthly_normals_fidelity_across_years(key: str) -> None:
    """Every (year, month) mean tracks the station normals over three years.

    Extremes disabled (the heatwave injector biases the means, #579); seeds
    42-46 pooled; 1,096 days from 2024-01-01 cross 29 Feb 2024 and two
    31 Dec -> 1 Jan seams (#531). Tolerances: 0.4 C for tmin and tmax, and
    max(3%, 0.3 MJ/m2) for shortwave, where the max(0, .) clip on the daily
    noise lifts a low-radiation month. Prototype worst: 0.33 C, SW 1.6%.
    """
    _load_climate_presets_cached.cache_clear()
    shipped = load_climate_presets(_PRESETS_YAML).climates[key]
    preset = replace(
        shipped,
        heatwave_probability=0.0,
        frost_probability=0.0,
        heavy_rain_probability=0.0,
    )
    sums: dict[tuple[int, int], list[float]] = defaultdict(lambda: [0.0] * 4)
    for seed in range(42, 47):
        series = SyntheticWeatherGenerator(preset, seed=seed).generate(
            1096, date(2024, 1, 1)
        )
        for r in series.records:
            acc = sums[(r.day.year, r.day.month)]
            acc[0] += r.tmin_c
            acc[1] += r.tmax_c
            acc[2] += r.shortwave_mj_m2 or 0.0
            acc[3] += 1.0
    assert sorted(sums) == [(y, m) for y in (2024, 2025, 2026) for m in range(1, 13)]
    for (year, month), (tmin, tmax, sw, n) in sorted(sums.items()):
        i = month - 1
        ref_sw = preset.monthly_mean_shortwave_mj_m2[i]
        where = f"{key} {year}-{month:02d}"
        assert abs(tmin / n - preset.monthly_mean_tmin_c[i]) <= 0.4, where
        assert abs(tmax / n - preset.monthly_mean_tmax_c[i]) <= 0.4, where
        assert abs(sw / n - ref_sw) <= max(0.03 * ref_sw, 0.3), where


def test_kenya_coast_lowland_monthly_fidelity() -> None:
    """#500 AC4: one calendar year on ``kenya_coast_lowland`` tracks its normals.

    The shipped preset (it injects no extremes; frost probability is 0), seeds
    42-46 pooled over 2024. Monthly Tmin/Tmax within 0.3 C of the KMD/WWIS
    Malindi arrays and shortwave within 3% of NASA POWER's (refinement measured
    0.15 C and 1%); the 5-seed mean annual rain within 10% of the KMD total of
    1,059 mm (measured 1,067).
    """
    _load_climate_presets_cached.cache_clear()
    preset = load_climate_presets(_PRESETS_YAML).climates["kenya_coast_lowland"]
    sums: dict[int, list[float]] = defaultdict(lambda: [0.0] * 4)
    rain_totals: list[float] = []
    for seed in range(42, 47):
        series = SyntheticWeatherGenerator(preset, seed=seed).generate(
            366, date(2024, 1, 1)
        )
        rain_totals.append(sum(r.precip_mm or 0.0 for r in series.records))
        for r in series.records:
            acc = sums[r.day.month]
            acc[0] += r.tmin_c
            acc[1] += r.tmax_c
            acc[2] += r.shortwave_mj_m2 or 0.0
            acc[3] += 1.0
    assert sorted(sums) == list(range(1, 13))
    for month, (tmin, tmax, sw, n) in sorted(sums.items()):
        i = month - 1
        ref_sw = preset.monthly_mean_shortwave_mj_m2[i]
        assert abs(tmin / n - preset.monthly_mean_tmin_c[i]) <= 0.3, month
        assert abs(tmax / n - preset.monthly_mean_tmax_c[i]) <= 0.3, month
        assert abs(sw / n - ref_sw) <= 0.03 * ref_sw, month
    mean_rain = sum(rain_totals) / len(rain_totals)
    assert abs(mean_rain - 1059.0) / 1059.0 <= 0.10, mean_rain


# --- Station rain normals: WGEN Markov chain (#575, ADR-019 (f)) -------------


def _shipped_presets_with_rain_normals() -> list[str]:
    _load_climate_presets_cached.cache_clear()
    lib = load_climate_presets(_PRESETS_YAML)
    return sorted(k for k, p in lib.climates.items() if p.monthly_wet_days)


def _no_extremes(preset: ClimatePreset) -> ClimatePreset:
    return replace(
        preset,
        heatwave_probability=0.0,
        frost_probability=0.0,
        heavy_rain_probability=0.0,
    )


def _shipped(key: str) -> ClimatePreset:
    _load_climate_presets_cached.cache_clear()
    return load_climate_presets(_PRESETS_YAML).climates[key]


def test_sahel_ships_on_rain_normals() -> None:
    """The Sahel leg (#575) moved ``sahel_arid``; AC5 must never run empty."""
    assert "sahel_arid" in _shipped_presets_with_rain_normals()


@pytest.mark.parametrize("key", _shipped_presets_with_rain_normals())
def test_rain_normals_fidelity(key: str) -> None:
    """#575 AC5: totals and rain-day counts track the station over 50 years.

    Extremes off (the heatwave zeroes rain, #579); seeds 42-46 pooled over
    3,653 days, so 50 samples per calendar month. Sahel measured (r = 0.028):
    annual -0.5%, rain days +1.4%, worst month total -3.4% (July), worst
    month count +0.62 d (June).
    """
    preset = _no_extremes(_shipped(key))
    month_mm: dict[int, float] = defaultdict(float)
    month_wet: dict[int, int] = defaultdict(int)
    month_n: dict[int, int] = defaultdict(int)
    days = 3653
    for seed in range(42, 47):
        for r in (
            SyntheticWeatherGenerator(preset, seed=seed)
            .generate(days, date(2024, 1, 1))
            .records
        ):
            mm = r.precip_mm or 0.0
            month_mm[r.day.month] += mm
            month_wet[r.day.month] += mm >= 1.0
            month_n[r.day.month] += r.day.day == 1
    years = 5 * days / 365.25
    annual_mm = sum(month_mm.values()) / years
    annual_wet = sum(month_wet.values()) / years
    station_mm = sum(preset.monthly_precip_mm)
    station_wet = sum(preset.monthly_wet_days)
    assert abs(annual_mm - station_mm) <= 0.05 * station_mm, annual_mm
    assert abs(annual_wet - station_wet) <= 0.05 * station_wet, annual_wet
    for m in range(1, 13):
        ref_mm = preset.monthly_precip_mm[m - 1]
        mean_mm = month_mm[m] / month_n[m]
        mean_wet = month_wet[m] / month_n[m]
        if ref_mm >= 50.0:
            assert abs(mean_mm - ref_mm) <= 0.15 * ref_mm, (key, m, mean_mm)
        assert abs(mean_wet - preset.monthly_wet_days[m - 1]) <= 1.5, (
            key,
            m,
            mean_wet,
        )


def test_sahel_persistence_matches_fitted_r() -> None:
    """#575 AC6a: the generated lag-1 persistence is the preset's r (0.028).

    Transitions are counted into the calendar month of the second day; months
    with >= 300 transitions out of a wet day are weighted by that count
    (measured 0.0266 over June-September: 325/465/607/341).
    """
    preset = _no_extremes(_shipped("sahel_arid"))
    counts: dict[int, list[int]] = defaultdict(lambda: [0, 0, 0, 0])
    for seed in range(42, 47):
        recs = (
            SyntheticWeatherGenerator(preset, seed=seed)
            .generate(3653, date(2024, 1, 1))
            .records
        )
        for a, b in pairwise(recs):
            c = counts[b.day.month]
            wet_b = (b.precip_mm or 0.0) >= 1.0
            if (a.precip_mm or 0.0) >= 1.0:
                c[0] += 1
                c[1] += wet_b
            else:
                c[2] += 1
                c[3] += wet_b
    weighted = total = 0.0
    for c in counts.values():
        if c[0] >= 300:
            weighted += (c[1] / c[0] - c[3] / c[2]) * c[0]
            total += c[0]
    assert total > 0.0
    r = weighted / total
    assert abs(r - preset.precip_occurrence_persistence) <= 0.03, r


def _chain_preset(wet_frac: list[float], r: float | None = None) -> ClimatePreset:
    """#575 AC6 fixture: extremes off, k = 1, 5 mm per wet day, non-leap months."""
    wet = [f * calendar.monthrange(2023, m)[1] for m, f in enumerate(wet_frac, 1)]
    precip = [5.0 * w for w in wet]
    preset = ClimatePreset(
        name="chain_fixture",
        latitude_deg=0.0,
        longitude_deg=0.0,
        annual_mean_tmin_c=10.0,
        annual_mean_tmax_c=20.0,
        annual_temp_amplitude_c=0.0,
        annual_mean_precip_mm_day=sum(precip) / 365.25,
        annual_mean_rh_pct=50.0,
        annual_mean_wind_m_s=2.0,
        annual_mean_shortwave_mj_m2=15.0,
        monthly_precip_mm=precip,
        monthly_wet_days=wet,
        precip_amount_gamma_shape=1.0,
    )
    # r left at its default (Geng) unless the test sets it.
    return preset if r is None else replace(preset, precip_occurrence_persistence=r)


def _wet(r: WeatherRecord) -> bool:
    return (r.precip_mm or 0.0) >= 1.0


def test_default_persistence_reproduces_geng() -> None:
    """#575 AC6b: r = 0.25 gives P(W|D) = 0.75 f (Geng et al. 1986), f = 0.3.

    Expected P(W|D) = 0.225 and P(W|W) = 0.475; measured 0.2234 / 0.4800.
    """
    preset = _chain_preset([0.3] * 12)
    wd = wn = dd = dn = 0
    for seed in range(20):
        recs = (
            SyntheticWeatherGenerator(preset, seed=seed)
            .generate(3653, date(2024, 1, 1))
            .records
        )
        for a, b in pairwise(recs):
            if _wet(a):
                wn += 1
                wd += _wet(b)
            else:
                dn += 1
                dd += _wet(b)
    assert abs(dd / dn - 0.225) <= 0.01, dd / dn
    assert abs(wd / wn - 0.475) <= 0.015, wd / wn


def test_chain_runs_across_the_year_seam() -> None:
    """#575 AC6c: an all-wet December carries into 1 January (r = 0.9).

    P(1 Jan wet | 31 Dec wet) = 0.1 * 0.1 + 0.9 = 0.91; a reset at New Year
    would give 0.1. Measured 87.5%.
    """
    preset = _chain_preset([0.1] * 11 + [1.0], r=0.9)
    wet_jan1 = 0
    for seed in range(200):
        recs = (
            SyntheticWeatherGenerator(preset, seed=seed)
            .generate(400, date(2024, 12, 1))
            .records
        )
        assert recs[31].day == date(2025, 1, 1)
        wet_jan1 += _wet(recs[31])
    assert wet_jan1 / 200 >= 0.80, wet_jan1


def test_first_day_draws_the_stationary_fraction() -> None:
    """#575 AC6d: the first day of a call is wet with probability π (0.1)."""
    preset = _chain_preset([0.1] * 12, r=0.9)
    wet_first = sum(
        _wet(
            SyntheticWeatherGenerator(preset, seed=seed)
            .generate(400, date(2024, 12, 1))
            .records[0]
        )
        for seed in range(1000)
    )
    assert abs(wet_first / 1000 - 0.10) <= 0.03, wet_first


def test_markov_path_is_deterministic() -> None:
    """#575 AC6e: same preset and seed give an identical series."""
    preset = _chain_preset([0.3] * 12)
    a = SyntheticWeatherGenerator(preset, seed=7).generate(400, date(2024, 1, 1))
    b = SyntheticWeatherGenerator(preset, seed=7).generate(400, date(2024, 1, 1))
    assert a.records == b.records


def test_scenario_scales_markov_amount_only() -> None:
    """#575 AC7: precip_mult scales amounts; occurrence is unchanged."""
    sahel = _shipped("sahel_arid")

    def precip(scenario: str) -> list[float]:
        gen = SyntheticWeatherGenerator(sahel, seed=42)
        return [
            r.precip_mm or 0.0
            for r in gen.generate(400, date(2024, 1, 1), scenario).records
        ]

    normal, drought, hot = precip("normal"), precip("drought"), precip("hot")
    assert sum(normal) > 0.0
    for n, d in zip(normal, drought, strict=True):
        assert abs(d - 0.2 * n) <= 1e-9
    assert hot == normal


def test_wet_day_at_the_threshold_depth_draws_no_amount() -> None:
    """#575 AC3: a month whose mean wet-day depth is 1 mm rains exactly 1 mm.

    With μ <= 1 no gamma draw is made and the amount is 1.0 × precip_mult.
    """
    preset = _chain_preset([0.3] * 12)
    preset = replace(
        preset,
        monthly_precip_mm=list(preset.monthly_wet_days),
        annual_mean_precip_mm_day=sum(preset.monthly_wet_days) / 365.25,
    )
    for scenario, depth in (("normal", 1.0), ("drought", 0.2)):
        gen = SyntheticWeatherGenerator(preset, seed=3)
        amounts = {
            r.precip_mm or 0.0
            for r in gen.generate(400, date(2024, 1, 1), scenario).records
        }
        assert amounts == {0.0, depth}, (scenario, amounts)


def test_amount_shape_follows_k() -> None:
    """#575 AC3/D3: the excess over 1 mm has CV = 1/sqrt(k), the gamma's own.

    A fixture with k = 0.5 (CV 1.414) against k = 1 (the exponential, CV 1):
    about 22,000 wet days each, so the sampling error of the CV is about 0.01.
    """
    for k in (0.5, 1.0):
        preset = replace(_chain_preset([0.3] * 12), precip_amount_gamma_shape=k)
        preset = replace(
            preset,
            monthly_precip_mm=[11.0 * w for w in preset.monthly_wet_days],
            annual_mean_precip_mm_day=sum(11.0 * w for w in preset.monthly_wet_days)
            / 365.25,
        )
        excess = [
            (r.precip_mm or 0.0) - 1.0
            for seed in range(20)
            for r in SyntheticWeatherGenerator(preset, seed=seed)
            .generate(3653, date(2024, 1, 1))
            .records
            if _wet(r)
        ]
        mean = sum(excess) / len(excess)
        sd = (sum((x - mean) ** 2 for x in excess) / (len(excess) - 1)) ** 0.5
        assert abs(mean - 10.0) <= 0.3, (k, mean)
        assert abs(sd / mean - k**-0.5) <= 0.05, (k, sd / mean)


def test_sahel_heavy_rain_days_come_from_the_fitted_tail() -> None:
    """#575 D3/D4: days >= 40 mm at about the observed rate, with no injector.

    AC5 panel (extremes off, seeds 42-46 x 3,653 days): k = 0.72 gives 2.84
    days/yr; the exponential (k = 1) would give 1.78. Observed 3.3 (GHCN-Daily
    NG000001052, 1961-1990, the record k was fitted on). The band's lower edge
    sits two sampling SDs (~0.24/yr over ~140 events) under 2.84, the upper
    edge at the observed rate.
    """
    preset = _no_extremes(_shipped("sahel_arid"))
    heavy = sum(
        (r.precip_mm or 0.0) >= 40.0
        for seed in range(42, 47)
        for r in SyntheticWeatherGenerator(preset, seed=seed)
        .generate(3653, date(2024, 1, 1))
        .records
    )
    rate = heavy / (5 * 3653 / 365.25)
    assert 2.4 <= rate <= 3.3, rate


def test_rain_draws_leave_the_main_stream_untouched() -> None:
    """#575 AC3 Stream: rain parameters never move the other weather.

    All rain draws come from the dedicated precip stream, so changing r, k or
    the wet-day counts must leave Tmin, Tmax, shortwave, RH and wind ``==``
    (shipped Sahel, extremes on). Were rain drawn from the main stream, a
    different k changes ``gammavariate``'s draw count and everything after it.
    """
    sahel = _shipped("sahel_arid")
    variants = [
        replace(sahel, precip_amount_gamma_shape=1.0),
        replace(sahel, precip_occurrence_persistence=0.5),
        replace(
            sahel,
            monthly_wet_days=[min(2.0 * w, 28.0) for w in sahel.monthly_wet_days],
        ),
    ]
    # A dry month gains a wet day: the only variant that changes how many
    # occurrence draws are made, so it catches occurrence alone drawn from the
    # main stream (round-two review). January 0 -> 1 wet day of 2 mm moves the
    # annual mean by 0.005 mm/d, inside the loader's 0.01.
    wet, mm = list(sahel.monthly_wet_days), list(sahel.monthly_precip_mm)
    wet[0], mm[0] = 1.0, 2.0
    variants.append(replace(sahel, monthly_wet_days=wet, monthly_precip_mm=mm))

    def others(preset: ClimatePreset) -> list[tuple[object, ...]]:
        recs = SyntheticWeatherGenerator(preset, seed=42).generate(
            730, date(2024, 1, 1)
        )
        return [
            (r.tmin_c, r.tmax_c, r.shortwave_mj_m2, r.relative_humidity_pct, r.wind_m_s)
            for r in recs.records
        ]

    def rain(preset: ClimatePreset) -> list[float]:
        recs = SyntheticWeatherGenerator(preset, seed=42).generate(
            730, date(2024, 1, 1)
        )
        return [r.precip_mm or 0.0 for r in recs.records]

    base = others(sahel)
    for variant in variants:
        assert rain(variant) != rain(sahel)
        assert others(variant) == base
