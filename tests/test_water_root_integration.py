from __future__ import annotations

from pathlib import Path

import pytest

from agrogame.events import EventBus
from agrogame.soil.loader import load_soil_presets
from agrogame.soil.models import SoilProfile
from agrogame.soil.water.models.cascading import CascadingBucketWaterModel
from agrogame.soil.water.events import TranspirationByLayer
from agrogame.soil.water.state import SoilWaterState


def _set_available(
    profile: SoilProfile, state: SoilWaterState, above_wp_mm: tuple[float, ...]
) -> None:
    """Set each layer's water above wilting point (mm)."""
    for i, extra in enumerate(above_wp_mm):
        layer = profile.layers[i]
        wp_mm = layer.wilting_point * layer.depth_cm * 10.0
        state.set_layer_storage_mm(profile, i, wp_mm + extra)


def _above_wp(profile: SoilProfile, state: SoilWaterState) -> list[float]:
    return [
        state.layer_storage_mm(profile, i) - layer.wilting_point * layer.depth_cm * 10.0
        for i, layer in enumerate(profile.layers)
    ]


def test_extract_transpiration_by_roots_respects_wilting_point() -> None:
    """Compensatory uptake (#535 AC 1): a dry layer's share goes to wet ones.

    Fractions (0.5, 0.3, 0.2), water above WP (10, 0, 1) mm. Demand 8: layer 1
    gives nothing and layer 2 only its 1 mm, so layer 0 supplies the rest
    (7.0, 0.0, 1.0). The old split capped supply at 4 + 0 + 1 = 5. Demand 20:
    only 11 mm sit above WP, and every layer ends at WP, never below.
    """
    lib = load_soil_presets(Path("soils/presets.yaml"))
    profile = lib.soils["loam_temperate"]
    fractions = (0.5, 0.3, 0.2)
    for demand, expected, takes in ((8.0, 8.0, (7.0, 0.0, 1.0)), (20.0, 11.0, None)):
        bus = EventBus()
        events: list[TranspirationByLayer] = []
        bus.subscribe(TranspirationByLayer, events.append)
        model = CascadingBucketWaterModel(event_bus=bus)
        state = SoilWaterState(profile)
        _set_available(profile, state, (10.0, 0.0, 1.0))
        before = _above_wp(profile, state)

        supplied = model.extract_transpiration_by_roots(
            profile, state, demand, fractions
        )

        after = _above_wp(profile, state)
        taken = tuple(b - a for b, a in zip(before, after, strict=True))
        assert supplied == pytest.approx(expected, abs=1e-9)
        assert sum(events[-1].amounts_mm) == pytest.approx(supplied, abs=1e-9)
        assert events[-1].total_mm == pytest.approx(supplied, abs=1e-9)
        assert all(a >= -1e-9 for a in after), after  # never below WP
        if takes is not None:
            assert taken == pytest.approx(takes, abs=1e-9)
        else:
            assert after == pytest.approx([0.0, 0.0, 0.0], abs=1e-9)


def test_unrooted_layer_supplies_nothing() -> None:
    """A layer without a positive root fraction is never drawn on (#535)."""
    lib = load_soil_presets(Path("soils/presets.yaml"))
    profile = lib.soils["loam_temperate"]
    state = SoilWaterState(profile)
    _set_available(profile, state, (2.0, 0.0, 30.0))
    model = CascadingBucketWaterModel()
    supplied = model.extract_transpiration_by_roots(
        profile, state, 5.0, (0.6, 0.4, 0.0)
    )
    assert supplied == pytest.approx(2.0, abs=1e-9)
    assert _above_wp(profile, state)[2] == pytest.approx(30.0, abs=1e-9)


def test_extract_transpiration_zero_demand_and_empty_fractions() -> None:
    lib = load_soil_presets(Path("soils/presets.yaml"))
    profile = lib.soils["loam_temperate"]
    state = SoilWaterState(profile)
    model = CascadingBucketWaterModel()

    # Zero demand returns 0
    assert (
        model.extract_transpiration_by_roots(profile, state, 0.0, (1.0, 0.0, 0.0))
        == 0.0
    )

    # Empty fractions returns 0
    assert model.extract_transpiration_by_roots(profile, state, 5.0, ()) == 0.0
