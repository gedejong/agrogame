# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import math

from agrogame.plant.stress import StressCalculator, compute_water_stress


def test_compute_water_stress_basic() -> None:
    assert compute_water_stress(0.0, 0.0) == 1.0
    assert compute_water_stress(0.0, 1.0) == 0.0
    assert math.isclose(compute_water_stress(0.5, 1.0), 0.5)
    assert compute_water_stress(2.0, 1.0) == 1.0


def test_stress_calculator_combine_methods() -> None:
    calc = StressCalculator("liebig")
    assert calc.combine(0.7, 0.9, 0.8) == 0.7
    calc2 = StressCalculator("multiplicative")
    assert math.isclose(calc2.combine(0.7, 0.9, 0.8), 0.7 * 0.9 * 0.8)


def test_nutrient_from_uptake_demand() -> None:
    calc = StressCalculator()
    assert calc.nutrient_from_uptake_demand(0.0, 0.0) == 1.0
    assert calc.nutrient_from_uptake_demand(0.0, 2.0) == 0.0
    assert math.isclose(calc.nutrient_from_uptake_demand(1.0, 2.0), 0.5)
    assert calc.nutrient_from_uptake_demand(3.0, 2.0) == 1.0


def test_nutrient_from_concentration_piecewise() -> None:
    calc = StressCalculator()
    # Below critical -> 0
    assert (
        calc.nutrient_from_concentration(1.0, optimal_conc=3.0, critical_conc=2.0)
        == 0.0
    )
    # Above optimal -> 1
    assert (
        calc.nutrient_from_concentration(4.0, optimal_conc=3.0, critical_conc=2.0)
        == 1.0
    )
    # Linear between 2 and 3
    assert math.isclose(calc.nutrient_from_concentration(2.5, 3.0, 2.0), 0.5)


# --- FAO-56 root-zone water stress (#535, ADR-023) ---------------------------


def test_depletion_fraction_etc_adjustment() -> None:
    """FAO-56 ch. 8 with Table 22: p = p_table + 0.04 (5 − ETc), in [0.1, 0.8]."""
    import pytest

    from agrogame.plant.stress import depletion_fraction_for_etc as p_adj

    assert p_adj(0.55, 5.0) == pytest.approx(0.55)
    assert p_adj(0.55, 7.0) == pytest.approx(0.47)
    assert p_adj(0.55, 0.0) == pytest.approx(0.75)
    assert p_adj(0.20, 8.0) == pytest.approx(0.10)  # raw 0.08, clamped
    assert p_adj(0.80, 0.0) == pytest.approx(0.80)  # raw 1.00, clamped


def test_root_zone_water_over_the_rooted_proportion() -> None:
    """Eq. 82 over r_i: whole layers above the root depth, part of the next."""
    import pytest

    from agrogame.plant.stress import root_zone_layer_fractions, root_zone_water_mm

    depths = [25.0, 35.0, 40.0]
    assert root_zone_layer_fractions(depths, 0.0) == [0.0, 0.0, 0.0]
    assert root_zone_layer_fractions(depths, 42.5) == [1.0, 0.5, 0.0]
    asw, taw = root_zone_water_mm(
        [0.25, 0.12, 0.22], depths, [0.25, 0.24, 0.22], [0.12, 0.12, 0.11], 60.0
    )
    assert asw == pytest.approx(32.5)  # 0.13 x 250 mm; layer 1 is at WP
    assert taw == pytest.approx(74.5)  # 0.13 x 250 + 0.12 x 350


def test_water_stress_coefficient_eq_84() -> None:
    """Ks = ASW / ((1 − p) TAW), 1 within RAW, 0 at wilting point."""
    import pytest

    from agrogame.plant.stress import water_stress_coefficient

    assert water_stress_coefficient(32.5, 74.5, 0.55) == pytest.approx(
        32.5 / (0.45 * 74.5)
    )
    assert water_stress_coefficient(40.0, 74.5, 0.55) == 1.0  # depletion < RAW
    assert water_stress_coefficient(0.0, 74.5, 0.55) == 0.0
