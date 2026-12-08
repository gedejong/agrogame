from __future__ import annotations

from pathlib import Path

from agrogame.sim.orchestrator import FullSimulationOrchestrator
from agrogame.soil.loader import load_soil_presets
from agrogame.soil.water.types import DailyDrivers


def test_colder_run_nitrifies_less() -> None:
    lib = load_soil_presets(Path("data/soils/presets.yaml"))
    profile = lib.soils["loam_temperate"]

    # Baseline orchestrator
    orch_a = FullSimulationOrchestrator(profile)
    # Same profile, second orchestrator with a high fungal fraction, run colder
    orch_b = FullSimulationOrchestrator(profile)
    for layer in orch_b.microbes.state.layers:
        layer.fungal_fraction = 0.9

    days = 60
    for _ in range(days):
        drivers = DailyDrivers(rainfall_mm=0.0, irrigation_mm=0.0, evaporation_mm=0.0)
        # Baseline
        orch_a.step_day(
            drivers=drivers, tmin_c=18, tmax_c=18, shortwave_mj_m2=10, target_ph=7.0
        )
        # Colder, dimmer run (10 vs 18 C, 5 vs 10 MJ/m2; target_ph has no effect).
        # Fungal share and fb_adjust_rate do not enter nitrification
        # (ADR-025, #745); temperature does.
        orch_b.microbes.params.fb_adjust_rate = 0.0
        orch_b.step_day(
            drivers=drivers, tmin_c=10, tmax_c=10, shortwave_mj_m2=5, target_ph=6.0
        )

    total_no3_a = sum(orch_a.n_state.no3)
    total_no3_b = sum(orch_b.n_state.no3)
    # The colder run nitrifies less, so it ends with no more nitrate
    assert total_no3_b <= total_no3_a
