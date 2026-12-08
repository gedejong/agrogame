"""Nitrification is DSSAT-CSM ``SOILNI``, each condition once (#730, #558, ADR-025).

``NFAC = clamp(TFACTOR x WF2 x PHFACT, 0, 1)`` is the day's nitrified fraction
of NH4 (DSSAT-CSM ``develop`` ``Soil/Inorganic_N/SOILNI.for:620-679``). The
microbial activity index, the fungal:bacterial weight and the aeration factor
no longer reach nitrification, and the N self-mineralisation path no longer
reads the index either.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from agrogame.events import EventBus
from agrogame.soil.loader import load_soil_presets
from agrogame.soil.microbes.events import MicrobialActivityComputed, MicrobialFBUpdated
from agrogame.soil.models import SoilProfile
from agrogame.soil.nitrogen import NitrogenCycle, SoilNitrogenState
from agrogame.soil.nitrogen.params import NitrogenRateParams
from agrogame.soil.water.state import SoilWaterState

# AC2: TFACTOR = exp(-6572 / (T + 273.0) + 21.4), SOILNI.for:621-622.
TFACTOR_TABLE = [(0.0, 0.0690), (10.0, 0.1616), (20.0, 0.3570), (30.0, 0.7484)]
# AC2: WF2 with theta_fc = 0.30, theta_sat = 0.45, SOILNI.for:624-635.
WF2_TABLE = [
    (0.01, 0.0),
    (0.09, 0.53),
    (0.18, 1.0),
    (0.30, 1.0),
    (0.36, 0.55),
    (0.45, 0.05),
]
# AC2 (#558 AC1): PHFACT = max(0, min(1, 0.33 pH - 1.36)), SOILNI.for:637.
PHFACT_TABLE = [
    (4.0, 0.0),
    (4.12, 0.0),
    (4.5, 0.125),
    (5.0, 0.29),
    (6.0, 0.62),
    (6.8, 0.884),
    (7.5, 1.0),
    (9.0, 1.0),
]
NH4_KG_HA = 50.0


def _loam() -> SoilProfile:
    return load_soil_presets(Path("soils/presets.yaml")).soils["loam_temperate"]


def _cycle(
    *,
    self_mineralization: bool = False,
    wet: bool = False,
    params: NitrogenRateParams | None = None,
) -> NitrogenCycle:
    """A loam cycle with ``NH4_KG_HA`` NH4 and 20 kg NO3 in layer 0 only.

    Without ``wet`` it has no water state, so theta = field capacity in every
    layer. With ``wet`` layer 0 sits halfway between field capacity and
    saturation, where both nitrification and denitrification run.
    """
    profile = _loam()
    state = SoilNitrogenState(profile)
    n = len(state.nh4)
    state.nh4 = [NH4_KG_HA] + [0.0] * (n - 1)
    state.no3 = [20.0] + [0.0] * (n - 1)
    water = None
    if wet:
        water = SoilWaterState(profile)
        top = profile.layers[0]
        water.theta[0] = 0.5 * (top.field_capacity + top.saturation)
    if params is None:
        params = NitrogenRateParams(enable_self_mineralization=self_mineralization)
    return NitrogenCycle(
        EventBus(), state, water_state=water, profile=profile, params=params
    )


def _neutral(cycle: NitrogenCycle) -> list[float]:
    return [7.5] * len(cycle.state.nh4)


# --- AC2: the three factors and the rate ------------------------------------


@pytest.mark.parametrize(("temperature_c", "expected"), TFACTOR_TABLE)
def test_tfactor_is_the_gilmour_arrhenius_line(
    temperature_c: float, expected: float
) -> None:
    """At theta = FC and pH 7.5, WF2 = PHFACT = 1, so NFAC is TFACTOR."""
    cycle = _cycle()
    flux = cycle.daily_step(temperature_c=temperature_c, ph_by_layer=_neutral(cycle))
    assert flux.nitrified_kg_ha / NH4_KG_HA == pytest.approx(expected, abs=1e-4)


def test_nfac_clamps_at_one_above_34_degrees() -> None:
    """TFACTOR passes 1 at 34.1 degC; at 35 degC all of layer 0's NH4 goes."""
    cycle = _cycle()
    flux = cycle.daily_step(temperature_c=35.0, ph_by_layer=_neutral(cycle))
    assert flux.nitrified_kg_ha == pytest.approx(NH4_KG_HA, rel=1e-12)
    assert cycle.state.nh4[0] == 0.0


@pytest.mark.parametrize(("theta", "expected"), WF2_TABLE)
def test_water_factor_is_the_dssat_wf2(theta: float, expected: float) -> None:
    assert NitrogenCycle._nitrification_water_factor(
        theta, 0.30, 0.45
    ) == pytest.approx(expected, abs=1e-9)


@pytest.mark.parametrize(("ph", "expected"), PHFACT_TABLE)
def test_ph_factor_is_the_dssat_line(ph: float, expected: float) -> None:
    assert _cycle()._nitrification_ph_factor(ph) == pytest.approx(expected, abs=1e-9)


@pytest.mark.parametrize("ph", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_ph_raises(ph: float) -> None:
    cycle = _cycle()
    with pytest.raises(ValueError, match="finite"):
        cycle._nitrification_ph_factor(ph)
    with pytest.raises(ValueError, match="finite"):
        cycle.daily_step(temperature_c=20.0, ph_by_layer=[ph] * len(cycle.state.nh4))


def test_ph_factor_reads_its_params() -> None:
    params = NitrogenRateParams(
        nitrification_ph_slope=0.5, nitrification_ph_intercept=-2.0
    )
    assert _cycle(params=params)._nitrification_ph_factor(5.0) == pytest.approx(
        0.5, abs=1e-12
    )


def test_one_day_at_20_degrees_nitrifies_tfactor_times_nh4() -> None:
    """20 degC, theta = FC, pH 7.5, 50 kg NH4 in layer 0: exp(-6572/293 + 21.4) x 50."""
    cycle = _cycle()
    flux = cycle.daily_step(temperature_c=20.0, ph_by_layer=_neutral(cycle))
    expected = math.exp(-6572.0 / 293.0 + 21.4) * NH4_KG_HA
    assert expected == pytest.approx(17.85, abs=0.005)
    assert flux.nitrified_kg_ha == pytest.approx(expected, rel=1e-9)
    assert cycle.state.no3[0] == pytest.approx(20.0 + expected, rel=1e-9)


def test_no_nitrification_at_ph_4() -> None:
    cycle = _cycle()
    flux = cycle.daily_step(
        temperature_c=20.0, ph_by_layer=[4.0] * len(cycle.state.nh4)
    )
    assert flux.nitrified_kg_ha == 0.0
    assert cycle.state.no3[0] == 20.0


def test_wet_limb_slows_nitrification() -> None:
    """Halfway from FC to saturation WF2 < 1, with no separate aeration term."""
    dry, wet = _cycle(), _cycle(wet=True)
    top = _loam().layers[0]
    theta = 0.5 * (top.field_capacity + top.saturation)
    wf2 = NitrogenCycle._nitrification_water_factor(
        theta, top.field_capacity, top.saturation
    )
    assert 0.0 < wf2 < 1.0
    at_fc = dry.daily_step(temperature_c=20.0, ph_by_layer=_neutral(dry))
    damp = wet.daily_step(temperature_c=20.0, ph_by_layer=_neutral(wet))
    assert damp.nitrified_kg_ha == pytest.approx(at_fc.nitrified_kg_ha * wf2, rel=1e-9)


# --- AC3: ADR-025 independence ----------------------------------------------


def _emit_microbe_signals(cycle: NitrogenCycle) -> None:
    """Low activity and fungal dominance in every layer, on the cycle's bus.

    Since #738 no nutrient cycle subscribes to either event (ADR-025 clause 2),
    so they must leave every N rate unchanged.
    """
    for layer in range(len(cycle.state.nh4)):
        cycle.event_bus.emit(
            MicrobialActivityComputed(
                layer=layer, activity_index=0.1, wfps=0.5, ph=6.0, temperature_c=15.0
            )
        )
        cycle.event_bus.emit(MicrobialFBUpdated(layer=layer, fungal_fraction=0.9))


def test_nitrification_reads_no_activity_fungal_share_or_aeration() -> None:
    reference, changed = _cycle(wet=True), _cycle(wet=True)
    _emit_microbe_signals(changed)
    changed.set_aerobic_fraction_override([0.2] * len(changed.state.nh4))
    denitrified = []
    for _ in range(5):
        a = reference.daily_step(temperature_c=18.0, ph_by_layer=_neutral(reference))
        b = changed.daily_step(temperature_c=18.0, ph_by_layer=_neutral(changed))
        assert a.nitrified_kg_ha > 0.0
        assert a.nitrified_kg_ha == b.nitrified_kg_ha
        denitrified.append((a.denitrified_kg_ha, b.denitrified_kg_ha))
    # The override still reaches denitrification on the wet layer.
    assert denitrified[0][0] != denitrified[0][1]


def test_self_mineralisation_reads_no_activity() -> None:
    reference = _cycle(self_mineralization=True)
    changed = _cycle(self_mineralization=True)
    _emit_microbe_signals(changed)
    for _ in range(5):
        a = reference.daily_step(temperature_c=18.0, ph_by_layer=_neutral(reference))
        b = changed.daily_step(temperature_c=18.0, ph_by_layer=_neutral(changed))
        assert a.mineralized_kg_ha > 0.0
        assert a.mineralized_kg_ha == b.mineralized_kg_ha
