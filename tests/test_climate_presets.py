from __future__ import annotations

import copy
import dataclasses
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
import yaml
from jsonschema.exceptions import ValidationError

from agrogame.weather.presets import (
    ClimatePreset,
    load_climate_presets,
    _load_climate_presets_cached,
)
from legacy_climate import LEGACY_NL


def test_load_four_presets() -> None:
    _load_climate_presets_cached.cache_clear()
    lib = load_climate_presets(Path("data/climate/presets.yaml"))
    assert len(lib.climates) == 4
    assert "netherlands_temperate" in lib.climates
    assert "kenya_highlands" in lib.climates
    assert "sahel_arid" in lib.climates
    assert "kenya_coast_lowland" in lib.climates


def test_preset_fields_populated() -> None:
    _load_climate_presets_cached.cache_clear()
    lib = load_climate_presets(Path("data/climate/presets.yaml"))
    nl = lib.climates["netherlands_temperate"]
    assert isinstance(nl, ClimatePreset)
    assert nl.latitude_deg == 52.0
    assert nl.annual_mean_tmin_c < nl.annual_mean_tmax_c
    assert 0.0 <= nl.heatwave_probability <= 1.0


def test_sahel_hotter_than_netherlands() -> None:
    _load_climate_presets_cached.cache_clear()
    lib = load_climate_presets(Path("data/climate/presets.yaml"))
    nl = lib.climates["netherlands_temperate"]
    sahel = lib.climates["sahel_arid"]
    assert sahel.annual_mean_tmax_c > nl.annual_mean_tmax_c


def test_missing_file_raises() -> None:
    _load_climate_presets_cached.cache_clear()
    with pytest.raises(FileNotFoundError):
        load_climate_presets(Path("nonexistent.yaml"))


def test_caching_returns_same_object() -> None:
    _load_climate_presets_cached.cache_clear()
    p = Path("data/climate/presets.yaml")
    a = load_climate_presets(p)
    b = load_climate_presets(p)
    assert a is b


# --- Optional monthly normals: loader checks (#500 AC1) ----------------------


def _sahel_raw() -> dict[str, Any]:
    raw = yaml.safe_load(Path("data/climate/presets.yaml").read_text("utf-8"))
    return copy.deepcopy(raw["climates"]["sahel_arid"])


def _load_single(tmp_path: Path, preset: dict[str, Any]) -> ClimatePreset:
    path = tmp_path / "climate.yaml"
    path.write_text(yaml.safe_dump({"climates": {"x": preset}}), "utf-8")
    return load_climate_presets(path).climates["x"]


def test_sahel_monthly_normals_loaded_and_consistent() -> None:
    """The shipped arrays load, and each annual mean is its array mean (2 dp)."""
    _load_climate_presets_cached.cache_clear()
    sahel = load_climate_presets(Path("data/climate/presets.yaml")).climates[
        "sahel_arid"
    ]
    assert len(sahel.monthly_mean_tmin_c) == 12
    assert len(sahel.monthly_mean_tmax_c) == 12
    assert len(sahel.monthly_mean_shortwave_mj_m2) == 12
    for values, annual in (
        (sahel.monthly_mean_tmin_c, sahel.annual_mean_tmin_c),
        (sahel.monthly_mean_tmax_c, sahel.annual_mean_tmax_c),
        (sahel.monthly_mean_shortwave_mj_m2, sahel.annual_mean_shortwave_mj_m2),
    ):
        assert round(sum(values) / 12.0, 2) == annual


def test_only_one_temperature_array_raises(tmp_path: Path) -> None:
    raw = _sahel_raw()
    del raw["monthly_mean_tmax_c"]
    with pytest.raises(ValueError, match="must be given together"):
        _load_single(tmp_path, raw)


def test_month_with_tmin_not_below_tmax_raises(tmp_path: Path) -> None:
    raw = _sahel_raw()
    raw["monthly_mean_tmin_c"], raw["monthly_mean_tmax_c"] = (
        raw["monthly_mean_tmax_c"],
        raw["monthly_mean_tmin_c"],
    )
    with pytest.raises(ValueError, match="month 1 has tmin"):
        _load_single(tmp_path, raw)


@pytest.mark.parametrize(
    "array_key",
    ["monthly_mean_tmin_c", "monthly_mean_tmax_c", "monthly_mean_shortwave_mj_m2"],
)
def test_array_mean_off_its_annual_field_raises(tmp_path: Path, array_key: str) -> None:
    """Shift every month by +0.1 and leave ``annual_mean_*`` alone (tol 0.05)."""
    raw = _sahel_raw()
    raw[array_key] = [v + 0.1 for v in raw[array_key]]
    with pytest.raises(ValueError, match=f"{array_key} averages"):
        _load_single(tmp_path, raw)


@pytest.mark.parametrize(
    ("array_key", "values"),
    [
        ("monthly_mean_tmin_c", [20.0] * 11),
        ("monthly_mean_shortwave_mj_m2", [-1.0] + [20.0] * 11),
    ],
)
def test_schema_rejects_bad_monthly_arrays(
    tmp_path: Path, array_key: str, values: list[float]
) -> None:
    raw = _sahel_raw()
    raw[array_key] = values
    with pytest.raises(ValidationError, match=array_key):
        _load_single(tmp_path, raw)


def test_direct_construction_checks_array_length() -> None:
    """The dataclass guards its own arrays, not only the YAML schema does."""
    with pytest.raises(ValueError, match="needs 12 values"):
        ClimatePreset(
            name="short",
            latitude_deg=0.0,
            longitude_deg=0.0,
            annual_mean_tmin_c=20.0,
            annual_mean_tmax_c=30.0,
            annual_temp_amplitude_c=0.0,
            annual_mean_precip_mm_day=1.0,
            annual_mean_rh_pct=50.0,
            annual_mean_wind_m_s=2.0,
            annual_mean_shortwave_mj_m2=20.0,
            monthly_mean_shortwave_mj_m2=[20.0] * 11,
        )


# --- Optional rain normals: loader checks (#575 AC2) -------------------------


def test_sahel_rain_normals_loaded() -> None:
    """The shipped Sahel rain normals load, with the fitted r and k (#575 AC4)."""
    _load_climate_presets_cached.cache_clear()
    sahel = load_climate_presets(Path("data/climate/presets.yaml")).climates[
        "sahel_arid"
    ]
    assert round(sum(sahel.monthly_precip_mm), 1) == 554.2
    assert round(sum(sahel.monthly_wet_days), 1) == 40.1
    assert sahel.precip_occurrence_persistence == 0.028
    assert sahel.precip_amount_gamma_shape == 0.72
    assert sahel.heavy_rain_probability == 0.0
    assert sahel.rainfall_monthly_weights == []


def _legacy_nl_raw() -> dict[str, Any]:
    """The test-local legacy NL preset as YAML fields, without r and k (#587).

    The shipped NL preset carries rain normals and anomaly statistics since
    #587, so the legacy-path checks load the legacy copy through the loader.
    """
    raw = {
        k: v for k, v in dataclasses.asdict(LEGACY_NL).items() if v not in ([], None)
    }
    del raw["precip_occurrence_persistence"], raw["precip_amount_gamma_shape"]
    return raw


def test_rain_defaults_keep_the_legacy_path(tmp_path: Path) -> None:
    """Without rain normals, r and k take their cited defaults (#575 AC1)."""
    nl = _load_single(tmp_path, _legacy_nl_raw())
    assert nl.monthly_precip_mm == [] and nl.monthly_wet_days == []
    assert nl.precip_occurrence_persistence == 0.25
    assert nl.precip_amount_gamma_shape == 1.0


def test_only_one_rain_array_raises(tmp_path: Path) -> None:
    """AC2 (i)."""
    raw = _sahel_raw()
    del raw["monthly_wet_days"]
    with pytest.raises(ValueError, match="monthly_wet_days must be given together"):
        _load_single(tmp_path, raw)


def test_rain_array_length_raises() -> None:
    """AC2 (ii), on direct construction (the schema rejects it from YAML)."""
    with pytest.raises(ValueError, match="monthly_precip_mm needs 12 values"):
        replace(_rain_preset(), monthly_precip_mm=[10.0] * 11)


def test_wet_days_beyond_month_length_raises(tmp_path: Path) -> None:
    """AC2 (iii): February allows at most 28 wet days."""
    raw = _sahel_raw()
    raw["monthly_wet_days"][1] = 29.0
    raw["monthly_precip_mm"][1] = 30.0
    raw["annual_mean_precip_mm_day"] = round(sum(raw["monthly_precip_mm"]) / 365.25, 2)
    with pytest.raises(ValueError, match="monthly_wet_days month 2 is 29"):
        _load_single(tmp_path, raw)


def test_month_length_is_checked_before_depth(tmp_path: Path) -> None:
    """AC2 order: (iii) in February fires before (iv) in January."""
    raw = _sahel_raw()
    raw["monthly_wet_days"][0] = 5.0  # January: 0.0 mm on 5 days, a (iv) case
    raw["monthly_wet_days"][1] = 29.0
    raw["monthly_precip_mm"][1] = 30.0
    raw["annual_mean_precip_mm_day"] = round(sum(raw["monthly_precip_mm"]) / 365.25, 2)
    with pytest.raises(ValueError, match="monthly_wet_days month 2 is 29"):
        _load_single(tmp_path, raw)


def test_less_than_1mm_per_wet_day_raises(tmp_path: Path) -> None:
    """AC2 (iv): June 5.0 mm on 6.0 wet days cannot meet the 1 mm threshold."""
    raw = _sahel_raw()
    raw["monthly_precip_mm"][5] = 5.0
    raw["annual_mean_precip_mm_day"] = round(sum(raw["monthly_precip_mm"]) / 365.25, 2)
    with pytest.raises(ValueError, match="monthly_precip_mm month 6 is 5.0 mm"):
        _load_single(tmp_path, raw)


def test_annual_precip_off_the_array_sum_raises(tmp_path: Path) -> None:
    """AC2 (v): the informational annual mean must match sum / 365.25 (0.01)."""
    raw = _sahel_raw()
    raw["annual_mean_precip_mm_day"] = 1.2
    with pytest.raises(ValueError, match="annual_mean_precip_mm_day 1.2 differs"):
        _load_single(tmp_path, raw)


@pytest.mark.parametrize(
    ("field_name", "value"),
    [
        ("precip_occurrence_persistence", 1.0),
        ("precip_occurrence_persistence", -0.1),
        ("precip_amount_gamma_shape", 0.0),
    ],
)
def test_persistence_and_shape_out_of_range_raise(
    field_name: str, value: float
) -> None:
    """AC2 (vi): 0 <= r < 1 and k > 0, checked on the dataclass itself."""
    changes: dict[str, Any] = {field_name: value}
    with pytest.raises(ValueError, match=field_name):
        replace(_rain_preset(), **changes)


def _nl_raw() -> dict[str, Any]:
    raw = yaml.safe_load(Path("data/climate/presets.yaml").read_text("utf-8"))
    return copy.deepcopy(raw["climates"]["netherlands_temperate"])


def test_heavy_rain_injector_with_rain_normals_raises(tmp_path: Path) -> None:
    """Check (vii), #575 D4: rain normals bring no heavy-rain injection."""
    raw = _nl_raw()
    raw["heavy_rain_probability"] = 0.01
    with pytest.raises(ValueError, match="heavy_rain_probability must be 0.0"):
        _load_single(tmp_path, raw)


def test_shipped_rain_normals_presets_inject_no_heavy_rain() -> None:
    """Check (vii) on the shipped presets: NL (#587) and the Sahel load at 0.0.

    ``kenya_coast_lowland`` has no rain normals, so (vii) does not apply.
    """
    _load_climate_presets_cached.cache_clear()
    lib = load_climate_presets(Path("data/climate/presets.yaml"))
    nl = lib.climates["netherlands_temperate"]
    assert nl.monthly_precip_mm and nl.heavy_rain_probability == 0.0
    assert lib.climates["sahel_arid"].heavy_rain_probability == 0.0
    assert lib.climates["kenya_coast_lowland"].monthly_precip_mm == []


def test_netherlands_ships_on_de_bilt_normals() -> None:
    """#587 AC1: the KNMI De Bilt 1991-2020 values load as fitted."""
    _load_climate_presets_cached.cache_clear()
    nl = load_climate_presets(Path("data/climate/presets.yaml")).climates[
        "netherlands_temperate"
    ]
    assert (nl.annual_mean_tmin_c, nl.annual_mean_tmax_c) == (6.28, 14.55)
    assert nl.annual_mean_shortwave_mj_m2 == 9.96
    assert round(sum(nl.monthly_precip_mm), 1) == 854.7
    assert round(sum(nl.monthly_wet_days), 2) == 131.97
    assert nl.annual_mean_precip_mm_day == 2.34
    assert nl.precip_occurrence_persistence == 0.31
    assert nl.precip_amount_gamma_shape == 0.88
    assert (nl.tmax_lag1_autocorrelation, nl.tmin_lag1_autocorrelation) == (
        0.75,
        0.69,
    )
    assert nl.heatwave_probability == nl.frost_probability == 0.0
    assert nl.rainfall_monthly_weights == []


@pytest.mark.parametrize(
    ("field_name", "value"),
    [
        ("precip_occurrence_persistence", 1.0),
        ("precip_amount_gamma_shape", 0.0),
        ("monthly_wet_days", [1.0] * 11),
    ],
)
def test_schema_rejects_bad_rain_fields(
    tmp_path: Path, field_name: str, value: Any
) -> None:
    raw = _sahel_raw()
    raw[field_name] = value
    with pytest.raises(ValidationError, match=field_name):
        _load_single(tmp_path, raw)


def _rain_preset() -> ClimatePreset:
    _load_climate_presets_cached.cache_clear()
    return load_climate_presets(Path("data/climate/presets.yaml")).climates[
        "sahel_arid"
    ]


# --- Optional temperature anomaly statistics: loader checks (#579 AC1) -------

_ANOMALY_FIELDS = (
    "monthly_sd_tmax_c",
    "monthly_sd_tmin_c",
    "monthly_tmax_tmin_correlation",
    "tmax_lag1_autocorrelation",
    "tmin_lag1_autocorrelation",
)


def test_sahel_anomaly_statistics_loaded() -> None:
    """AC3: the GHCN-Daily Niamey values load, and the injectors are off."""
    sahel = _rain_preset()
    assert sahel.monthly_sd_tmax_c[3:5] == [2.17, 2.36]
    assert sahel.monthly_sd_tmin_c[0] == 2.29
    assert sahel.monthly_tmax_tmin_correlation[3:5] == [0.20, 0.61]
    assert sahel.tmax_lag1_autocorrelation == 0.62
    assert sahel.tmin_lag1_autocorrelation == 0.52
    assert sahel.heatwave_probability == 0.0
    assert sahel.frost_probability == 0.0


def test_anomaly_defaults_are_empty(tmp_path: Path) -> None:
    """Presets without the fields (legacy and coast) keep the iid noise path.

    NL is the test-local legacy copy, loaded through the loader: the shipped
    NL preset carries anomaly statistics since #587.
    """
    _load_climate_presets_cached.cache_clear()
    lib = load_climate_presets(Path("data/climate/presets.yaml"))
    legacy_nl = _load_single(tmp_path, _legacy_nl_raw())
    for preset in (
        legacy_nl,
        lib.climates["kenya_highlands"],
        lib.climates["kenya_coast_lowland"],
    ):
        assert preset.monthly_sd_tmax_c == []
        assert preset.tmax_lag1_autocorrelation is None


@pytest.mark.parametrize("missing", _ANOMALY_FIELDS)
def test_partial_anomaly_fields_raise(tmp_path: Path, missing: str) -> None:
    """Check (i): four of the five fields is an error, whichever is missing."""
    raw = _sahel_raw()
    del raw[missing]
    with pytest.raises(ValueError, match="give all five"):
        _load_single(tmp_path, raw)


def test_anomaly_fields_without_monthly_normals_raise() -> None:
    """Check (ii): the anomalies are about monthly normals, so they need them."""
    sahel = _rain_preset()
    with pytest.raises(ValueError, match="need monthly normals"):
        replace(
            sahel,
            monthly_mean_tmin_c=[],
            monthly_mean_tmax_c=[],
            monthly_mean_shortwave_mj_m2=[],
        )


@pytest.mark.parametrize("field_name", ["heatwave_probability", "frost_probability"])
def test_anomaly_fields_with_an_injector_raise(tmp_path: Path, field_name: str) -> None:
    """Check (iii): the anomalies replace the heat and frost injectors."""
    raw = _sahel_raw()
    raw[field_name] = 0.02
    with pytest.raises(ValueError, match="heat/frost probability 0"):
        _load_single(tmp_path, raw)


def test_anomaly_checks_run_in_order() -> None:
    """(i) before (ii) before (iii): a preset failing all three reports (i)."""
    sahel = _rain_preset()
    with pytest.raises(ValueError, match="give all five"):
        replace(
            sahel,
            tmin_lag1_autocorrelation=None,
            monthly_mean_tmin_c=[],
            monthly_mean_tmax_c=[],
            monthly_mean_shortwave_mj_m2=[],
            heatwave_probability=0.02,
        )
    with pytest.raises(ValueError, match="need monthly normals"):
        replace(
            sahel,
            monthly_mean_tmin_c=[],
            monthly_mean_tmax_c=[],
            monthly_mean_shortwave_mj_m2=[],
            heatwave_probability=0.02,
        )


@pytest.mark.parametrize(
    ("field_name", "value", "match"),
    [
        ("monthly_sd_tmax_c", [2.0] * 11, "needs 12 values"),
        ("monthly_sd_tmin_c", [0.0] + [2.0] * 11, "SD must be > 0"),
        ("monthly_tmax_tmin_correlation", [1.0] + [0.5] * 11, "correlations must lie"),
        ("tmax_lag1_autocorrelation", 1.0, "tmax_lag1_autocorrelation"),
        ("tmin_lag1_autocorrelation", -0.1, "tmin_lag1_autocorrelation"),
    ],
)
def test_anomaly_ranges_checked_on_the_dataclass(
    field_name: str, value: Any, match: str
) -> None:
    """The ranges hold for presets built in code too (ρ = 1 divides by 0)."""
    changes: dict[str, Any] = {field_name: value}
    with pytest.raises(ValueError, match=match):
        replace(_rain_preset(), **changes)


def test_zero_lag1_is_a_legal_value() -> None:
    """ρ = 0 is present (white-noise anomalies), not missing."""
    preset = replace(_rain_preset(), tmax_lag1_autocorrelation=0.0)
    assert preset.tmax_lag1_autocorrelation == 0.0


@pytest.mark.parametrize(
    ("field_name", "value"),
    [
        ("monthly_sd_tmax_c", [2.0] * 13),
        ("monthly_sd_tmin_c", [0.0] + [2.0] * 11),
        ("monthly_tmax_tmin_correlation", [-1.0] + [0.5] * 11),
        ("tmax_lag1_autocorrelation", 1.0),
        ("tmin_lag1_autocorrelation", -0.01),
    ],
)
def test_schema_rejects_bad_anomaly_fields(
    tmp_path: Path, field_name: str, value: Any
) -> None:
    raw = _sahel_raw()
    raw[field_name] = value
    with pytest.raises(ValidationError, match=field_name):
        _load_single(tmp_path, raw)
