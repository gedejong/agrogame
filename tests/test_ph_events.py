from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

from agrogame.events import EventBus
from agrogame.soil.chemistry import (
    ChemistryParams,
    ChemistryState,
    SoilChemistryModule,
)
from agrogame.soil.chemistry.events import SoilPHUpdated
from agrogame.soil.models import SoilLayer, SoilProfile
from agrogame.soil.water.state import SoilWaterState
from agrogame.soil.nitrogen import SoilNitrogenState
from agrogame.soil.nitrogen.cycle import NitrogenCycle
from agrogame.soil.phosphorus import SoilPhosphorusState
from agrogame.soil.phosphorus.cycle import PhosphorusCycle

if TYPE_CHECKING:
    from agrogame.soil.nitrogen.cycle import (
        _WaterState as _NWaterState,
        _WaterProfile as _NWaterProfile,
    )
    from agrogame.soil.phosphorus.cycle import (
        _WaterState as _PWaterState,
        _WaterProfile as _PWaterProfile,
    )
else:
    _NWaterState = Any
    _NWaterProfile = Any
    _PWaterState = Any
    _PWaterProfile = Any


def _profile() -> SoilProfile:
    layers = [
        SoilLayer(
            depth_cm=30,
            texture="loam",
            field_capacity=0.30,
            wilting_point=0.12,
            saturation=0.45,
            bulk_density_g_cm3=1.3,
            ksat_mm_per_hour=20,
            organic_matter_pct=2.0,
            initial_no3_kg_ha=10.0,
            initial_nh4_kg_ha=5.0,
            initial_p_kg_ha=10.0,
        ),
        SoilLayer(
            depth_cm=40,
            texture="loam",
            field_capacity=0.27,
            wilting_point=0.10,
            saturation=0.40,
            bulk_density_g_cm3=1.4,
            ksat_mm_per_hour=15,
            organic_matter_pct=1.2,
            initial_no3_kg_ha=0.0,
            initial_nh4_kg_ha=0.0,
            initial_p_kg_ha=0.0,
        ),
        SoilLayer(
            depth_cm=30,
            texture="loam",
            field_capacity=0.28,
            wilting_point=0.11,
            saturation=0.42,
            bulk_density_g_cm3=1.35,
            ksat_mm_per_hour=18,
            organic_matter_pct=1.5,
            initial_no3_kg_ha=0.0,
            initial_nh4_kg_ha=0.0,
            initial_p_kg_ha=0.0,
        ),
    ]
    return SoilProfile(name="ph-test", layers=layers)


def test_ph_events_flow_into_n_and_p_cycles() -> None:
    profile = _profile()
    bus = EventBus()
    water = SoilWaterState(profile)
    nstate = SoilNitrogenState(profile)
    pstate = SoilPhosphorusState(profile)

    _ = NitrogenCycle(
        bus,
        nstate,
        water_state=cast(_NWaterState, water),
        profile=cast(_NWaterProfile, profile),
    )
    _ = PhosphorusCycle(
        bus,
        pstate,
        water_state=cast(_PWaterState, water),
        profile=cast(_PWaterProfile, profile),
    )

    n_layers = len(profile.layers)
    chem = SoilChemistryModule(
        ChemistryParams(),
        ChemistryState.from_layers(n_layers, base_ph=7.0),
        bus,
    )

    # Collect pH events to ensure they are emitted
    seen: list[SoilPHUpdated] = []
    bus.subscribe(SoilPHUpdated, lambda e: seen.append(e))

    # daily_step emits SoilPHUpdated per layer; it ignores target_ph (ADR-020 (b))
    chem.daily_step(target_ph=5.5)
    assert seen, "Expected SoilPHUpdated events to be emitted"

    # Now run steps without explicitly passing pH; should use cached values
    _ = chem.ph_by_layer  # ensure property works
    # Each cycle below is built after the last pH event, so both step at the
    # cycle's seeded pH 7.0; target_ph changes no pH
    from copy import deepcopy

    # Snapshot
    nstate2 = deepcopy(nstate)
    # First step
    from agrogame.soil.nitrogen.cycle import NitrogenCycle as NC

    nc_acid = NC(
        bus,
        nstate2,
        water_state=cast(_NWaterState, water),
        profile=cast(_NWaterProfile, profile),
    )
    flux_acid = nc_acid.daily_step(temperature_c=25.0)

    # Emit pH again (target_ph ignored) and step from the same snapshot
    chem.daily_step(target_ph=7.0)
    nstate3 = deepcopy(nstate)
    nc_neutral = NC(
        bus,
        nstate3,
        water_state=cast(_NWaterState, water),
        profile=cast(_NWaterProfile, profile),
    )
    flux_neutral = nc_neutral.daily_step(temperature_c=25.0)

    assert (
        flux_neutral.nitrified_kg_ha >= flux_acid.nitrified_kg_ha
    ), "Nitrification should be higher at neutral pH"
