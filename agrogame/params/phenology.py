"""Shared phenology types — stages, thresholds, crop parameters.

Lives under ``agrogame.params`` (not ``agrogame.soil.phenology``) so that
the plant package can import these types without violating the
``plant_vs_soil`` and ``domain_layers`` import-linter contracts (#300,
ADR-008). The soil-side phenology runtime re-exports the same names for
back-compat.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from itertools import pairwise


class PhenologyStage(Enum):
    """Crop development stage, ordered from planting to maturity."""

    PLANTED = "planted"
    EMERGED = "emerged"
    VEGETATIVE = "vegetative"
    FLOWERING = "flowering"
    GRAIN_FILL = "grain_fill"
    MATURITY = "maturity"


@dataclass(frozen=True)
class GrowthStageThresholds:
    """GDD thresholds that gate transitions between development stages."""

    emergence_gdd: float
    flowering_gdd: float
    maturity_gdd: float


@dataclass(frozen=True)
class CropPhenologyParams:
    """Frozen phenology params: GDD base/max, stages, photoperiod, vernalization.

    Vernalization follows WOFOST as implemented in PCSE
    (``pcse/crop/phenology.py`` @3b8dee7, class ``Vernalisation``), with
    parameter names from the WOFOST crop parameters ``wheat.yaml``
    (github.com/ajwdewit/WOFOST_crop_parameters @31b217f) (#576):

    - ``vernalization_required_units``: VERNSAT, the saturated requirement in
      vernalization days; ``None`` disables vernalization (spring crops).
    - ``vernalization_base_units``: VERNBASE, the base requirement in
      vernalization days; below it pre-anthesis development is zero.
    - ``vernalization_critical_dvs``: VERNDVS, the emergence-to-anthesis
      development stage (0 at emergence, 1 at anthesis) after which
      vernalization is forced complete; ``wheat.yaml`` ecotype
      ``winterwheat``: 0.30.
    - ``vernalization_rate_table_c``: the VERNRTB break points (degC) of the
      daily rate: 0 below the first, rising linearly to 1 at the second, 1 to
      the third, falling linearly to 0 at the fourth; ``wheat.yaml`` ecotype
      ``winterwheat``: -4, 3, 10, 17.
    """

    base_temperature_c: float
    max_temperature_c: float
    thresholds: GrowthStageThresholds
    photoperiod_sensitivity: float | None = None  # 0..1 multiplier; None to disable
    vernalization_required_units: float | None = None  # VERNSAT (d); None: none
    vernalization_base_units: float = 0.0  # VERNBASE (d)
    vernalization_critical_dvs: float = 0.3  # VERNDVS, wheat.yaml winterwheat
    vernalization_rate_table_c: tuple[float, float, float, float] = (
        -4.0,
        3.0,
        10.0,
        17.0,
    )  # VERNRTB break points, wheat.yaml ecotype winterwheat @31b217f

    def __post_init__(self) -> None:
        required = self.vernalization_required_units
        if required is None:
            return
        base = self.vernalization_base_units
        if base < 0.0 or base >= required:
            raise ValueError(
                "vernalization_base_units must satisfy 0 <= base < "
                f"vernalization_required_units, got {base} and {required}"
            )
        if not 0.0 < self.vernalization_critical_dvs <= 1.0:
            raise ValueError(
                "vernalization_critical_dvs must lie in (0, 1], got "
                f"{self.vernalization_critical_dvs}"
            )
        table = self.vernalization_rate_table_c
        if len(table) != 4 or any(a >= b for a, b in pairwise(table)):
            raise ValueError(
                "vernalization_rate_table_c must be four strictly ascending "
                f"break points, got {table}"
            )
