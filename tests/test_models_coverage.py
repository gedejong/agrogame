"""Tests covering missing lines in soil/models.py."""

from __future__ import annotations

import pytest

from agrogame.soil.models import SoilLayer, SoilProfile


# ---------------------------------------------------------------------------
# SoilLayer validation (lines 52, 56)
# ---------------------------------------------------------------------------


def test_soil_layer_water_bounds_violation() -> None:
    """Cover line 52: wilting_point >= field_capacity."""
    with pytest.raises(ValueError, match="wilting_point"):
        SoilLayer(
            depth_cm=30.0,
            texture="loam",
            field_capacity=0.25,
            wilting_point=0.30,  # violation: wp >= fc
            saturation=0.45,
            bulk_density_g_cm3=1.3,
            ksat_mm_per_hour=10.0,
            organic_matter_pct=2.0,
            initial_no3_kg_ha=5.0,
            initial_nh4_kg_ha=2.0,
            initial_p_kg_ha=10.0,
        )


def test_soil_layer_negative_organic_matter() -> None:
    """Cover line 56: organic_matter_pct must be >= 0."""
    with pytest.raises(ValueError, match="organic_matter_pct"):
        SoilLayer(
            depth_cm=30.0,
            texture="loam",
            field_capacity=0.30,
            wilting_point=0.15,
            saturation=0.45,
            bulk_density_g_cm3=1.3,
            ksat_mm_per_hour=10.0,
            organic_matter_pct=-1.0,
            initial_no3_kg_ha=5.0,
            initial_nh4_kg_ha=2.0,
            initial_p_kg_ha=10.0,
        )


# ---------------------------------------------------------------------------
# SoilProfile validation (line 70)
# ---------------------------------------------------------------------------


def test_soil_profile_insufficient_depth() -> None:
    """Cover line 70: total depth must be at least 100 cm."""
    layers = [
        SoilLayer(
            depth_cm=10.0,
            texture="loam",
            field_capacity=0.30,
            wilting_point=0.15,
            saturation=0.45,
            bulk_density_g_cm3=1.3,
            ksat_mm_per_hour=10.0,
            organic_matter_pct=2.0,
            initial_no3_kg_ha=5.0,
            initial_nh4_kg_ha=2.0,
            initial_p_kg_ha=10.0,
        )
        for _ in range(3)
    ]
    with pytest.raises(ValueError, match="Total profile depth must be at least 100 cm"):
        SoilProfile(name="shallow", layers=layers)
