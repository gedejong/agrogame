from __future__ import annotations

from pathlib import Path

import pytest

from agrogame.plant.presets import (
    CropPreset,
    load_crop_presets,
    _load_crop_presets_cached,
)


def test_load_crops() -> None:
    _load_crop_presets_cached.cache_clear()
    lib = load_crop_presets(Path("data/crops/presets.yaml"))
    assert len(lib.crops) == 7
    for name in [
        "maize",
        "winter_wheat",
        "spring_wheat",
        "rice",
        "sorghum",
        "grape",
        "soybean",
    ]:
        assert name in lib.crops


def test_preset_types() -> None:
    _load_crop_presets_cached.cache_clear()
    lib = load_crop_presets(Path("data/crops/presets.yaml"))
    for crop in lib.crops.values():
        assert isinstance(crop, CropPreset)
        assert crop.phenology.base_temperature_c < crop.phenology.max_temperature_c
        assert crop.canopy.lai_max > 0
        assert crop.roots.max_depth_cm > 0


def test_winter_wheat_has_vernalization() -> None:
    _load_crop_presets_cached.cache_clear()
    lib = load_crop_presets(Path("data/crops/presets.yaml"))
    ww = lib.crops["winter_wheat"]
    assert ww.phenology.vernalization_required_units is not None
    assert ww.phenology.vernalization_required_units > 0


def test_winter_wheat_vernalization_is_winter_wheat_102() -> None:
    """#576: VERNSAT 44, VERNBASE 9 (wheat.yaml @31b217f, Winter_wheat_102)."""
    _load_crop_presets_cached.cache_clear()
    lib = load_crop_presets(Path("data/crops/presets.yaml"))
    ph = lib.crops["winter_wheat"].phenology
    assert ph.vernalization_required_units == 44.0
    assert ph.vernalization_base_units == 9.0
    assert ph.vernalization_critical_dvs == 0.3
    assert ph.vernalization_rate_table_c == (-4.0, 3.0, 10.0, 17.0)


def test_spring_wheat_no_vernalization() -> None:
    _load_crop_presets_cached.cache_clear()
    lib = load_crop_presets(Path("data/crops/presets.yaml"))
    sw = lib.crops["spring_wheat"]
    assert sw.phenology.vernalization_required_units is None
    assert sw.phenology.vernalization_base_units == 0.0


def test_spring_wheat_shorter_cycle_than_winter() -> None:
    _load_crop_presets_cached.cache_clear()
    lib = load_crop_presets(Path("data/crops/presets.yaml"))
    sw = lib.crops["spring_wheat"]
    ww = lib.crops["winter_wheat"]
    assert sw.phenology.thresholds.maturity_gdd < ww.phenology.thresholds.maturity_gdd


def test_grape_lower_rue_than_maize() -> None:
    _load_crop_presets_cached.cache_clear()
    lib = load_crop_presets(Path("data/crops/presets.yaml"))
    grape = lib.crops["grape"]
    maize = lib.crops["maize"]
    assert (
        grape.canopy.radiation_use_efficiency_g_per_mj
        < maize.canopy.radiation_use_efficiency_g_per_mj
    )


def test_sorghum_heat_tolerant() -> None:
    _load_crop_presets_cached.cache_clear()
    lib = load_crop_presets(Path("data/crops/presets.yaml"))
    sorghum = lib.crops["sorghum"]
    maize = lib.crops["maize"]
    assert sorghum.canopy.temp_max_c > maize.canopy.temp_max_c
    assert sorghum.canopy.temp_opt_c > maize.canopy.temp_opt_c


def test_missing_file_raises() -> None:
    _load_crop_presets_cached.cache_clear()
    with pytest.raises(FileNotFoundError):
        load_crop_presets(Path("nonexistent.yaml"))


def test_caching() -> None:
    _load_crop_presets_cached.cache_clear()
    p = Path("data/crops/presets.yaml")
    a = load_crop_presets(p)
    b = load_crop_presets(p)
    assert a is b


def test_different_phenology_timelines() -> None:
    """Different crops should have different GDD thresholds."""
    _load_crop_presets_cached.cache_clear()
    lib = load_crop_presets(Path("data/crops/presets.yaml"))
    maturity_gdds = {
        name: crop.phenology.thresholds.maturity_gdd for name, crop in lib.crops.items()
    }
    assert len(set(maturity_gdds.values())) >= 3


def test_orchestrator_accepts_crop_preset() -> None:
    from agrogame.soil.loader import load_soil_presets
    from agrogame.sim.orchestrator import FullSimulationOrchestrator
    from agrogame.soil.water.types import DailyDrivers
    from datetime import date

    _load_crop_presets_cached.cache_clear()
    lib = load_crop_presets(Path("data/crops/presets.yaml"))
    soil_lib = load_soil_presets(Path("data/soils/presets.yaml"))
    profile = soil_lib.soils["loam_temperate"]

    for crop_name in ["maize", "winter_wheat", "spring_wheat", "grape"]:
        crop = lib.crops[crop_name]
        orch = FullSimulationOrchestrator(profile, crop=crop)
        orch.step_day(
            drivers=DailyDrivers(rainfall_mm=5.0),
            tmin_c=15.0,
            tmax_c=25.0,
            shortwave_mj_m2=12.0,
            sim_date=date(2024, 6, 1),
        )
        assert orch.canopy.state.biomass_g_m2 >= 0.0


def test_grape_harvest_product_is_cited_fruit_and_grain_is_default() -> None:
    """#448/#506: grape sells fruit at a wine-grape fraction; grains default.

    García de Cortázar-Atauri et al. 2009 (J. Int. Sci. Vigne Vin 43:83-97),
    Eq. 3 (p. 89) at the paper's 24 °Brix harvest point (p. 86).
    """
    from agrogame.plant.presets import GRAIN_PRODUCT, load_crop_presets

    lib = load_crop_presets()
    grape = lib.get_preset("grape", "kenya_highlands")  # override keeps product
    assert grape.harvest_product.name == "fruit"
    assert grape.harvest_product.dry_matter_fraction == 0.2528
    # Eq. 3: Wc = -0.82 Cs + 94.40 (%), DMF = 1 - Wc/100 at Cs = 24 °Brix.
    assert 0.2528 == pytest.approx(1 - (94.40 - 0.82 * 24) / 100, abs=1e-12)
    assert lib.crops["maize"].harvest_product == GRAIN_PRODUCT


@pytest.mark.parametrize("dmf", [0.0, 1.5])
def test_harvest_product_rejects_out_of_range_fraction(dmf: float) -> None:
    from agrogame.config.validation import ValidationError, validate_data
    from agrogame.plant.presets import HarvestProduct

    with pytest.raises(ValueError, match="dry_matter_fraction"):
        HarvestProduct(name="fruit", dry_matter_fraction=dmf)
    crop = {
        "name": "x",
        "phenology": {
            "base_temperature_c": 10,
            "max_temperature_c": 35,
            "emergence_gdd": 50,
            "flowering_gdd": 400,
            "maturity_gdd": 1800,
        },
        "canopy": {
            "extinction_coefficient_k": 0.5,
            "rue_g_per_mj": 1.5,
            "sla_m2_per_g": 0.02,
            "lai_max": 4,
        },
        "harvest_product": {"name": "fruit", "dry_matter_fraction": dmf},
    }
    with pytest.raises(ValidationError):
        validate_data({"crops": {"x": crop}}, "crop_preset")


def test_only_grape_keeps_green_leaf_after_maturity() -> None:
    """#623 AC4: every determinate crop drops its leaf; grape, cited, does not.

    FAO-56 grape rows: Kc_end 0.45 (Table 12) and Kcb_end 0.40 (Table 17),
    above Kc_min 0.15-0.20 (Eq. 76), so the vine still transpires at the
    season's end. Climate overrides inherit the flag from the base preset.
    """
    _load_crop_presets_cached.cache_clear()
    lib = load_crop_presets(Path("data/crops/presets.yaml"))
    for key, crop in lib.crops.items():
        presets = [crop, *lib.climate_overrides.get(key, {}).values()]
        for preset in presets:
            assert preset.canopy.green_leaf_dies_at_maturity is (key != "grape")


def test_schema_rejects_a_non_boolean_maturity_leaf_flag() -> None:
    """#623: ``green_leaf_dies_at_maturity`` is a boolean in the preset schema."""
    from agrogame.config.validation import ValidationError, validate_data

    canopy = {
        "extinction_coefficient_k": 0.5,
        "rue_g_per_mj": 1.5,
        "sla_m2_per_g": 0.02,
        "lai_max": 4,
    }
    crop = {
        "name": "x",
        "phenology": {
            "base_temperature_c": 10,
            "max_temperature_c": 35,
            "emergence_gdd": 50,
            "flowering_gdd": 400,
            "maturity_gdd": 1800,
        },
        "canopy": {**canopy, "green_leaf_dies_at_maturity": False},
    }
    validate_data({"crops": {"x": crop}}, "crop_preset")
    crop["canopy"] = {**canopy, "green_leaf_dies_at_maturity": "no"}
    with pytest.raises(ValidationError):
        validate_data({"crops": {"x": crop}}, "crop_preset")
