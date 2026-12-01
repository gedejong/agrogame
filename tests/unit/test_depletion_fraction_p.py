"""Per-crop depletion fraction p (#660, #639; engine since #535).

FAO-56 Table 22 (Allen et al. 1998), soil water depletion fraction for no
stress: maize, sorghum, spring and winter wheat 0.55; soybeans 0.50; rice 0.20
(footnote 4, "of saturation", applied to TAW on the free-draining bucket);
grapes, wine 0.45. The API reports it for the root-zone water gauge, and the
ET module reads the same YAML key, through ``RootParams``, for the FAO-56
root-zone Ks (#535, ADR-023).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from agrogame.plant.presets import load_crop_presets

FAO56_TABLE_22_P = {
    "maize": 0.55,
    "sorghum": 0.55,
    "spring_wheat": 0.55,
    "winter_wheat": 0.55,
    "soybean": 0.50,
    "rice": 0.20,
    "grape": 0.45,
}


def test_every_crop_carries_its_table_22_p() -> None:
    crops = load_crop_presets(Path("data/crops/presets.yaml"))
    assert {k: c.depletion_fraction_p for k, c in crops.crops.items()} == (
        FAO56_TABLE_22_P
    )


@pytest.mark.parametrize("crop", sorted(FAO56_TABLE_22_P))
def test_each_value_cites_table_22(crop: str) -> None:
    text = Path("data/crops/presets.yaml").read_text(encoding="utf-8")
    block = text.split(f"\n  {crop}:\n", 1)[1]
    assert "FAO-56 Table 22" in block.split("depletion_fraction_p:", 1)[0], crop


def test_climate_overrides_keep_p() -> None:
    lib = load_crop_presets(Path("data/crops/presets.yaml"))
    for crop, by_climate in lib.climate_overrides.items():
        for preset in by_climate.values():
            assert preset.depletion_fraction_p == FAO56_TABLE_22_P[crop]


def test_root_params_carry_the_same_p() -> None:
    """AC 5: ``RootParams.depletion_fraction_p`` is the crop's YAML value."""
    lib = load_crop_presets(Path("data/crops/presets.yaml"))
    for key, crop in lib.crops.items():
        assert crop.roots.depletion_fraction_p == FAO56_TABLE_22_P[key], key
    for crop, by_climate in lib.climate_overrides.items():
        for preset in by_climate.values():
            assert preset.roots.depletion_fraction_p == FAO56_TABLE_22_P[crop]


@pytest.mark.parametrize("crop,climate", [("maize", None), ("rice", "sahel_arid")])
def test_the_et_path_reads_the_crops_p(crop: str, climate: str | None) -> None:
    """The engine reads p (replaces the #660 "no engine module reads p" pin).

    An orchestrator built from a preset hands its ET runtime the crop's Table
    22 p: maize 0.55, rice 0.20 (D3, #535).
    """
    from agrogame.atmosphere.et.runtime import ETRuntime
    from agrogame.sim.orchestrator import FullSimulationOrchestrator
    from agrogame.soil.loader import load_soil_presets

    lib = load_crop_presets(Path("data/crops/presets.yaml"))
    preset = lib.get_preset(crop, climate) if climate else lib.crops[crop]
    profile = load_soil_presets(Path("soils/presets.yaml")).soils["loam_temperate"]
    orch = FullSimulationOrchestrator(profile, crop=preset)
    et = [rt for rt in orch._runtimes if isinstance(rt, ETRuntime)]
    assert [rt.depletion_fraction_p for rt in et] == [FAO56_TABLE_22_P[crop]]
