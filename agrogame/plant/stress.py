"""Plant stress factors, and FAO-56 root-zone water stress (#535, ADR-023).

The root-zone helpers and Ks below are the single implementation shared by the
engine (``Evapotranspiration.actual_et``) and the ``/forecast`` projection
(``agrogame.api.forecast``). Allen, Pereira, Raes & Smith (1998), FAO
Irrigation and Drainage Paper 56, ch. 8: TAW (Eq. 82), RAW = p·TAW (Eq. 83),
Ks (Eq. 84), p per crop from Table 22 with its ETc adjustment.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

# FAO-56 depletion fraction p for a caller with no crop: "a value of 0.50 for p
# is commonly used for many crops" (Allen et al. 1998, ch. 8, readily available
# water). Crops carry their own Table 22 value (``RootParams``).
DEFAULT_DEPLETION_FRACTION_P = 0.5

# FAO-56 ch. 8, the adjustment stated with Table 22: "p = pTable22 + 0.04 (5 −
# ETc)", ETc in mm/day, "limited to 0.1 ≤ p ≤ 0.8".
_P_ETC_REFERENCE_MM = 5.0
_P_ETC_SLOPE_PER_MM = 0.04
_P_MIN = 0.1
_P_MAX = 0.8

# theta (m³/m³) over a layer of thickness d (cm) is theta·d·10 mm of water.
_THETA_CM_TO_MM = 10.0


def root_zone_layer_fractions(
    layer_depths_cm: Sequence[float], root_depth_cm: float
) -> list[float]:
    """Fraction of each layer that lies within the root zone (0..1).

    1 above the root depth, the fractional part in the layer holding it, 0
    below (APSIM's ``RootProportion``): a shallow root system does not
    over-count deep water or N.
    """
    fractions: list[float] = []
    top_cm = 0.0
    for depth in layer_depths_cm:
        bottom_cm = top_cm + depth
        if root_depth_cm <= top_cm:
            fractions.append(0.0)
        elif root_depth_cm >= bottom_cm:
            fractions.append(1.0)
        else:
            fractions.append((root_depth_cm - top_cm) / depth if depth > 0 else 0.0)
        top_cm = bottom_cm
    return fractions


def root_zone_water_mm(
    theta: Sequence[float],
    layer_depths_cm: Sequence[float],
    field_capacity: Sequence[float],
    wilting_point: Sequence[float],
    root_depth_cm: float,
) -> tuple[float, float]:
    """Return (available_water_mm, total_available_water_mm) in the root zone.

    TAW = Σ r_i·(FC_i − WP_i)·Δz_i (FAO-56 Eq. 82) and the available water
    Σ r_i·max(0, θ_i − WP_i)·Δz_i (TAW − Dr), over the rooted proportion r_i of
    each layer (:func:`root_zone_layer_fractions`).
    """
    fractions = root_zone_layer_fractions(layer_depths_cm, root_depth_cm)
    available = 0.0
    taw = 0.0
    for i, frac in enumerate(fractions):
        if frac <= 0.0:
            continue
        depth_mm = layer_depths_cm[i] * _THETA_CM_TO_MM * frac
        aw_theta = max(0.0, theta[i] - wilting_point[i])
        taw_theta = max(0.0, field_capacity[i] - wilting_point[i])
        available += aw_theta * depth_mm
        taw += taw_theta * depth_mm
    return available, taw


def depletion_fraction_for_etc(p_table: float, etc_mm: float) -> float:
    """FAO-56 depletion fraction p adjusted for the day's crop ET (mm/day).

    p = p_Table22 + 0.04·(5 − ETc), clamped to [0.1, 0.8] (Allen et al. 1998,
    ch. 8, with Table 22): a crop under high evaporative demand is stressed at
    a smaller depletion.
    """
    p = p_table + _P_ETC_SLOPE_PER_MM * (_P_ETC_REFERENCE_MM - etc_mm)
    return max(_P_MIN, min(_P_MAX, p))


def water_stress_coefficient(
    available_water_mm: float,
    total_available_water_mm: float,
    depletion_fraction_p: float = DEFAULT_DEPLETION_FRACTION_P,
) -> float:
    """FAO-56 transpiration stress coefficient Ks (Allen et al. 1998, Eq. 84).

    Ks = (TAW − Dr) / ((1 − p)·TAW): 1 while root-zone depletion stays within
    the readily-available water (RAW = p·TAW, Eq. 83); below that it declines
    linearly to 0 at wilting point. Returned on the app's convention (1 = no
    stress, 0 = severe). A zero TAW (no root zone) returns 1; the caller caps
    transpiration by the water roots can reach.
    """
    if total_available_water_mm <= 0.0:
        return 1.0
    readily_available = (1.0 - depletion_fraction_p) * total_available_water_mm
    if readily_available <= 0.0:
        return 1.0 if available_water_mm > 0.0 else 0.0
    ks = available_water_mm / readily_available
    return max(0.0, min(1.0, ks))


@dataclass(frozen=True)
class StressFactors:
    """Shared stress factors for modules that react to water/N stress.

    Values are in 0..1, where lower means more stress.
    """

    water: float = 1.0
    nitrogen: float = 1.0
    phosphorus: float = 1.0
    sulfur: float = 1.0


def compute_water_stress(
    actual_transpiration_mm: float, potential_transpiration_mm: float
) -> float:
    """Return 0..1 water stress based on supply/demand of transpiration.

    - If demand is zero, returns 1.0 (no stress by definition).
    - Otherwise, returns clamp(actual / demand, 0..1).
    """
    demand = max(0.0, potential_transpiration_mm)
    if demand <= 0.0:
        return 1.0
    supply = max(0.0, actual_transpiration_mm)
    return max(0.0, min(1.0, supply / demand))


class StressCalculator:
    """Utilities to compute and combine plant stress factors.

    This class centralizes stress computations so different modules can use a
    consistent policy. Factors are always clamped to [0, 1], where 1 means no
    stress and 0 means full limitation.
    """

    def __init__(self, combine_method: Literal["liebig", "multiplicative"] = "liebig"):
        self.combine_method: Literal["liebig", "multiplicative"] = combine_method

    @staticmethod
    def water_from_supply_demand(actual_mm: float, potential_mm: float) -> float:
        """Compute water stress from supply/demand ratio (actual/potential)."""
        return compute_water_stress(actual_mm, potential_mm)

    @staticmethod
    def nutrient_from_uptake_demand(uptake_kg_ha: float, demand_kg_ha: float) -> float:
        """Proxy nutrient stress from uptake vs demand.

        If demand is zero or negative, returns 1.0 (no stress). Otherwise returns
        clamp(uptake / demand, 0..1).
        """
        demand = max(0.0, float(demand_kg_ha))
        if demand <= 0.0:
            return 1.0
        uptake = max(0.0, float(uptake_kg_ha))
        return max(0.0, min(1.0, uptake / demand))

    @staticmethod
    def nutrient_from_concentration(
        tissue_conc: float, optimal_conc: float, critical_conc: float
    ) -> float:
        """Compute nutrient stress from tissue concentration thresholds.

        Piecewise-linear response:
        - tissue >= optimal -> 1.0
        - tissue <= critical -> 0.0
        - linear between critical and optimal
        """
        opt = max(0.0, float(optimal_conc))
        crit = max(0.0, float(critical_conc))
        val = max(0.0, float(tissue_conc))
        if opt <= crit:
            # Degenerate thresholds: treat as step around opt
            return 1.0 if val >= opt else 0.0
        if val >= opt:
            return 1.0
        if val <= crit:
            return 0.0
        # Linear interpolation between [crit, opt]
        return (val - crit) / (opt - crit)

    def combine(
        self,
        water: float,
        nitrogen: float,
        phosphorus: float,
        sulfur: float = 1.0,
    ) -> float:
        """Combine stress factors according to configured method.

        - liebig: minimum of the individual factors
        - multiplicative: product of the individual factors

        ``sulfur`` defaults to 1.0 (no limitation) so existing callers that
        pass only water/N/P are unaffected.
        """
        w = max(0.0, min(1.0, float(water)))
        n = max(0.0, min(1.0, float(nitrogen)))
        p = max(0.0, min(1.0, float(phosphorus)))
        s = max(0.0, min(1.0, float(sulfur)))
        if self.combine_method == "multiplicative":
            return w * n * p * s
        # Default Liebig's law (most limiting factor)
        return min(w, n, p, s)
