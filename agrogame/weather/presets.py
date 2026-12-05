from __future__ import annotations

import calendar
import functools
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from agrogame.config.validation import validate_data


@dataclass(frozen=True)
class ClimatePreset:
    name: str
    latitude_deg: float
    longitude_deg: float
    annual_mean_tmin_c: float
    annual_mean_tmax_c: float
    annual_temp_amplitude_c: float
    annual_mean_precip_mm_day: float
    annual_mean_rh_pct: float
    annual_mean_wind_m_s: float
    annual_mean_shortwave_mj_m2: float
    # Monthly rainfall weights (12 values, normalized so mean=1.0).
    # E.g., [0.5, 0.5, 1.5, 2.0, 1.5, 0.3, ...] for bimodal pattern.
    # Empty list means uniform distribution.
    rainfall_monthly_weights: list[float] = field(default_factory=list)
    heatwave_probability: float = 0.0
    frost_probability: float = 0.0
    heavy_rain_probability: float = 0.0
    heatwave_intensity_c: float = 8.0
    frost_intensity_c: float = -5.0
    heavy_rain_intensity_mm: float = 40.0
    # Optional station monthly normals, 12 values Jan→Dec (#500 AC1, ADR-019).
    # When present, the generator takes the day's base value from the entry for
    # its calendar month instead of the legacy annual sinusoid. Empty means the
    # legacy formula. Tmin and Tmax come as a pair; shortwave stands alone.
    monthly_mean_tmin_c: list[float] = field(default_factory=list)
    monthly_mean_tmax_c: list[float] = field(default_factory=list)
    monthly_mean_shortwave_mj_m2: list[float] = field(default_factory=list)
    # Optional station rain normals, 12 values Jan→Dec, given as a pair
    # (#575, ADR-019 (f)): the monthly total and the count of days >= 1 mm.
    # When present, rain comes from a WGEN Markov chain with gamma amounts
    # and ``annual_mean_precip_mm_day`` / ``rainfall_monthly_weights`` are
    # informational. Empty means the legacy daily exponential.
    monthly_precip_mm: list[float] = field(default_factory=list)
    monthly_wet_days: list[float] = field(default_factory=list)
    # r = P(W|W) − P(W|D). Default 0.25 reproduces Geng, Penning de Vries &
    # Supit (1986), Agric. For. Meteorol. 36:363-376, P(W|D) = 0.75·f, as in
    # DSSAT SIMMETEO (Weather/WGEN.for, SIMMIN).
    precip_occurrence_persistence: float = 0.25
    # Gamma shape k of the wet-day amount above 1 mm (WGEN; Richardson &
    # Wright 1984, USDA-ARS ARS-8). Default 1.0 is Richardson's (1981)
    # exponential.
    precip_amount_gamma_shape: float = 1.0
    # Optional daily temperature anomaly statistics (#579, ADR-019 (g)), given
    # all together: monthly SDs (°C) and same-day Tmax-Tmin correlations,
    # 12 values Jan→Dec, plus one lag-1 autocorrelation per variable. When
    # present, Tmax and Tmin anomalies follow a bivariate AR(1) (WGEN) instead
    # of iid noise, and the heat and frost injectors must be off.
    monthly_sd_tmax_c: list[float] = field(default_factory=list)
    monthly_sd_tmin_c: list[float] = field(default_factory=list)
    monthly_tmax_tmin_correlation: list[float] = field(default_factory=list)
    tmax_lag1_autocorrelation: float | None = None
    tmin_lag1_autocorrelation: float | None = None

    def __post_init__(self) -> None:
        _check_monthly_normals(self)
        _check_rain_normals(self)
        _check_temperature_anomalies(self)


# Largest allowed gap between a monthly array's 12-month mean and its
# ``annual_mean_*`` field (#500 AC1 check iii). The YAML rounds both to 2 dp,
# so 0.05 leaves room for rounding and nothing more.
_ANNUAL_MEAN_TOLERANCE = 0.05


def _check_monthly_normals(p: ClimatePreset) -> None:
    """Raise ``ValueError`` if the optional monthly normals are inconsistent.

    The #500 AC1 loader checks, in order: (i) tmin and tmax come as a pair,
    (ii) tmin < tmax in every month, (iii) each array's 12-month mean matches
    its ``annual_mean_*`` field.
    """
    arrays = {
        "monthly_mean_tmin_c": (p.monthly_mean_tmin_c, p.annual_mean_tmin_c),
        "monthly_mean_tmax_c": (p.monthly_mean_tmax_c, p.annual_mean_tmax_c),
        "monthly_mean_shortwave_mj_m2": (
            p.monthly_mean_shortwave_mj_m2,
            p.annual_mean_shortwave_mj_m2,
        ),
    }
    for name, (values, _annual) in arrays.items():
        if values and len(values) != 12:
            raise ValueError(f"{p.name}: {name} needs 12 values, got {len(values)}")
    if bool(p.monthly_mean_tmin_c) != bool(p.monthly_mean_tmax_c):
        raise ValueError(
            f"{p.name}: monthly_mean_tmin_c and monthly_mean_tmax_c must be "
            "given together"
        )
    for month, (lo, hi) in enumerate(
        zip(p.monthly_mean_tmin_c, p.monthly_mean_tmax_c, strict=True), start=1
    ):
        if lo >= hi:
            raise ValueError(
                f"{p.name}: month {month} has tmin {lo} >= tmax {hi} in the "
                "monthly normals"
            )
    for name, (values, annual) in arrays.items():
        _check_annual_mean(p.name, name, values, annual)


def _check_annual_mean(
    preset_name: str, name: str, values: list[float], annual: float
) -> None:
    """Raise ``ValueError`` if a present array's mean misses its annual field."""
    if not values:
        return
    mean = sum(values) / 12.0
    if abs(mean - annual) > _ANNUAL_MEAN_TOLERANCE:
        raise ValueError(
            f"{preset_name}: {name} averages {mean:.3f}, but its annual mean "
            f"field is {annual}; they must agree within {_ANNUAL_MEAN_TOLERANCE}"
        )


# Largest allowed gap between ``annual_mean_precip_mm_day`` and the rain
# normals' sum / 365.25 (#575 AC2 v); the YAML rounds the field to 2 dp.
_ANNUAL_PRECIP_TOLERANCE = 0.01


def _check_rain_normals(p: ClimatePreset) -> None:
    """Raise ``ValueError`` if the optional rain normals are inconsistent.

    The #575 AC2 loader checks, in order: (i) the two arrays come as a pair,
    (ii) 12 values each, (iii) wet days fit the month (February: 28),
    (iv) every wet day carries at least 1 mm (the WMO threshold behind the
    counts), (v) ``annual_mean_precip_mm_day`` matches the array sum,
    (vi) 0 <= r < 1 and k > 0, and (vii) no heavy-rain injection on top of
    the normals: their fitted gamma tail supplies heavy days (#575 D4, #587).
    """
    precip, wet = p.monthly_precip_mm, p.monthly_wet_days
    if bool(precip) != bool(wet):
        raise ValueError(
            f"{p.name}: monthly_precip_mm and monthly_wet_days must be given "
            "together"
        )
    for name, values in (("monthly_precip_mm", precip), ("monthly_wet_days", wet)):
        if values and len(values) != 12:
            raise ValueError(f"{p.name}: {name} needs 12 values, got {len(values)}")
    _check_rain_months(p.name, precip, wet)
    if precip:
        annual = sum(precip) / 365.25
        if abs(p.annual_mean_precip_mm_day - annual) > _ANNUAL_PRECIP_TOLERANCE:
            raise ValueError(
                f"{p.name}: annual_mean_precip_mm_day {p.annual_mean_precip_mm_day} "
                f"differs from sum(monthly_precip_mm) / 365.25 = {annual:.3f} by "
                f"more than {_ANNUAL_PRECIP_TOLERANCE}"
            )
    if not 0.0 <= p.precip_occurrence_persistence < 1.0:
        raise ValueError(
            f"{p.name}: precip_occurrence_persistence must be in [0, 1), got "
            f"{p.precip_occurrence_persistence}"
        )
    if p.precip_amount_gamma_shape <= 0.0:
        raise ValueError(
            f"{p.name}: precip_amount_gamma_shape must be > 0, got "
            f"{p.precip_amount_gamma_shape}"
        )
    if precip and p.heavy_rain_probability != 0.0:
        raise ValueError(
            f"{p.name}: heavy_rain_probability must be 0.0 with rain normals, got "
            f"{p.heavy_rain_probability}"
        )


def _check_rain_months(name: str, precip: list[float], wet: list[float]) -> None:
    """AC2 checks (iii), then (iv), over the months of the rain normals."""
    for month, n_wet in enumerate(wet, start=1):
        if n_wet > calendar.monthrange(2023, month)[1]:  # a non-leap year
            raise ValueError(
                f"{name}: monthly_wet_days month {month} is {n_wet}, more than "
                "the days in that month"
            )
    for month, (total, n_wet) in enumerate(zip(precip, wet, strict=True), start=1):
        if n_wet > 0 and total < 1.0 * n_wet:
            raise ValueError(
                f"{name}: monthly_precip_mm month {month} is {total} mm, below "
                f"1 mm on each of its {n_wet} monthly_wet_days"
            )


def _check_temperature_anomalies(p: ClimatePreset) -> None:
    """Raise ``ValueError`` if the optional anomaly statistics are inconsistent.

    The #579 AC1 loader checks, in order: (i) the five fields come together,
    (ii) only on top of monthly normals, (iii) never alongside the heat or
    frost injector, which the anomalies replace; then the schema's ranges, so
    a preset built in code cannot reach the generator with ρ = 1.
    """
    arrays = {
        "monthly_sd_tmax_c": p.monthly_sd_tmax_c,
        "monthly_sd_tmin_c": p.monthly_sd_tmin_c,
        "monthly_tmax_tmin_correlation": p.monthly_tmax_tmin_correlation,
    }
    lags = {
        "tmax_lag1_autocorrelation": p.tmax_lag1_autocorrelation,
        "tmin_lag1_autocorrelation": p.tmin_lag1_autocorrelation,
    }
    present = [bool(v) for v in arrays.values()]
    present += [v is not None for v in lags.values()]
    if not any(present):
        return
    if not all(present):
        raise ValueError(f"{p.name}: give all five temperature anomaly fields")
    if not p.monthly_mean_tmin_c:
        raise ValueError(f"{p.name}: temperature anomalies need monthly normals")
    if p.heatwave_probability != 0.0 or p.frost_probability != 0.0:
        # The anomalies replace the heat and frost injectors (#579 AC1 iii).
        raise ValueError(f"{p.name}: anomalies need heat/frost probability 0")
    _check_anomaly_ranges(p.name, arrays, lags)


def _check_anomaly_ranges(
    name: str, arrays: dict[str, list[float]], lags: dict[str, float | None]
) -> None:
    """12 values per array, SDs > 0, correlations in (−1, 1), lag-1 in [0, 1)."""
    for key, values in arrays.items():
        if len(values) != 12:
            raise ValueError(f"{name}: {key} needs 12 values, got {len(values)}")
    sds = arrays["monthly_sd_tmax_c"] + arrays["monthly_sd_tmin_c"]
    if any(v <= 0.0 for v in sds):
        raise ValueError(f"{name}: every monthly temperature SD must be > 0")
    if any(not -1.0 < v < 1.0 for v in arrays["monthly_tmax_tmin_correlation"]):
        raise ValueError(f"{name}: Tmax-Tmin correlations must lie in (-1, 1)")
    for key, rho in lags.items():
        if rho is None or not 0.0 <= rho < 1.0:
            raise ValueError(f"{name}: {key} must be in [0, 1), got {rho}")


@dataclass
class ClimateLibrary:
    climates: dict[str, ClimatePreset]


_DEFAULT_PATH = Path("data/climate/presets.yaml")


def _floats(raw: dict[str, Any], key: str) -> list[float]:
    """An optional numeric array from a raw preset mapping (empty if absent)."""
    return [float(v) for v in raw.get(key, [])]


def _optional_float(raw: dict[str, Any], key: str) -> float | None:
    """An optional scalar from a raw preset mapping (None if absent)."""
    return None if raw.get(key) is None else float(raw[key])


@functools.lru_cache(maxsize=4)
def _load_climate_presets_cached(p: Path) -> ClimateLibrary:
    """Load and cache climate presets (internal, expects resolved path)."""
    with p.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    validate_data(data, "climate")
    climates: dict[str, ClimatePreset] = {}
    for key, raw in data.get("climates", {}).items():
        climates[key] = ClimatePreset(
            name=raw["name"],
            latitude_deg=float(raw["latitude_deg"]),
            longitude_deg=float(raw["longitude_deg"]),
            annual_mean_tmin_c=float(raw["annual_mean_tmin_c"]),
            annual_mean_tmax_c=float(raw["annual_mean_tmax_c"]),
            annual_temp_amplitude_c=float(raw["annual_temp_amplitude_c"]),
            annual_mean_precip_mm_day=float(raw["annual_mean_precip_mm_day"]),
            annual_mean_rh_pct=float(raw["annual_mean_rh_pct"]),
            annual_mean_wind_m_s=float(raw["annual_mean_wind_m_s"]),
            annual_mean_shortwave_mj_m2=float(raw["annual_mean_shortwave_mj_m2"]),
            rainfall_monthly_weights=[
                float(w) for w in raw.get("rainfall_monthly_weights", [])
            ],
            heatwave_probability=float(raw.get("heatwave_probability", 0.0)),
            frost_probability=float(raw.get("frost_probability", 0.0)),
            heavy_rain_probability=float(raw.get("heavy_rain_probability", 0.0)),
            heatwave_intensity_c=float(raw.get("heatwave_intensity_c", 8.0)),
            frost_intensity_c=float(raw.get("frost_intensity_c", -5.0)),
            heavy_rain_intensity_mm=float(raw.get("heavy_rain_intensity_mm", 40.0)),
            monthly_mean_tmin_c=_floats(raw, "monthly_mean_tmin_c"),
            monthly_mean_tmax_c=_floats(raw, "monthly_mean_tmax_c"),
            monthly_mean_shortwave_mj_m2=_floats(raw, "monthly_mean_shortwave_mj_m2"),
            monthly_precip_mm=_floats(raw, "monthly_precip_mm"),
            monthly_wet_days=_floats(raw, "monthly_wet_days"),
            precip_occurrence_persistence=float(
                raw.get("precip_occurrence_persistence", 0.25)
            ),
            precip_amount_gamma_shape=float(raw.get("precip_amount_gamma_shape", 1.0)),
            monthly_sd_tmax_c=_floats(raw, "monthly_sd_tmax_c"),
            monthly_sd_tmin_c=_floats(raw, "monthly_sd_tmin_c"),
            monthly_tmax_tmin_correlation=_floats(raw, "monthly_tmax_tmin_correlation"),
            tmax_lag1_autocorrelation=_optional_float(raw, "tmax_lag1_autocorrelation"),
            tmin_lag1_autocorrelation=_optional_float(raw, "tmin_lag1_autocorrelation"),
        )
    return ClimateLibrary(climates=climates)


def load_climate_presets(path: Path | None = None) -> ClimateLibrary:
    """Load climate presets from YAML, validated against JSON Schema."""
    p = (path or _DEFAULT_PATH).resolve()
    return _load_climate_presets_cached(p)
