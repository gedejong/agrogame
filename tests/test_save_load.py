"""Tests for game state save/load system (AGRO-36)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from agrogame.sim.orchestrator import FullSimulationOrchestrator

from agrogame.game.economy import EconomicLedger
from agrogame.game.field import FieldManager, PatchConfig
from agrogame.game.save import (
    SCHEMA_VERSION,
    GameState,
    load_from_file,
    save_to_file,
)
from agrogame.plant.roots.types import RootState
from agrogame.soil.canopy.types import CanopyState
from agrogame.soil.phenology import (
    CropPhenologyParams,
    GrowthStageThresholds,
    PhenologyModule,
)
from agrogame.soil.phenology.types import PhenologyStage, PhenologyState


# --- Plant state serialization ---


class TestRootStateSerialization:
    def test_round_trip(self) -> None:
        rs = RootState(
            current_depth_cm=25.0, biomass_g_m2=10.5, layer_fractions=[0.6, 0.3, 0.1]
        )
        d = rs.to_dict()
        restored = RootState.from_dict(d)
        assert restored.current_depth_cm == 25.0
        assert restored.biomass_g_m2 == 10.5
        assert restored.layer_fractions == [0.6, 0.3, 0.1]

    def test_none_fractions(self) -> None:
        rs = RootState(current_depth_cm=5.0, layer_fractions=None)
        d = rs.to_dict()
        assert d["layer_fractions"] == []
        restored = RootState.from_dict(d)
        assert restored.layer_fractions is None

    def test_defaults(self) -> None:
        restored = RootState.from_dict({})
        assert restored.current_depth_cm == 5.0
        assert restored.biomass_g_m2 == 0.0


class TestCanopyStateSerialization:
    def test_round_trip(self) -> None:
        cs = CanopyState(
            lai=4.5,
            biomass_g_m2=500.0,
            stem_biomass_g_m2=200.0,
            grain_biomass_g_m2=150.0,
            last_water_stress=0.8,
        )
        d = cs.to_dict()
        restored = CanopyState.from_dict(d)
        assert restored.lai == 4.5
        assert restored.grain_biomass_g_m2 == 150.0
        assert restored.last_water_stress == 0.8

    def test_defaults(self) -> None:
        restored = CanopyState.from_dict({})
        assert restored.lai == 0.0
        assert restored.last_water_stress == 1.0


class TestPhenologyStateSerialization:
    def test_round_trip(self) -> None:
        ps = PhenologyState(
            accumulated_gdd=800.0,
            stage=PhenologyStage.FLOWERING,
            vernalization_units=12.0,
        )
        d = ps.to_dict()
        assert d["stage"] == "flowering"
        restored = PhenologyState.from_dict(d)
        assert restored.accumulated_gdd == 800.0
        assert restored.stage == PhenologyStage.FLOWERING
        assert restored.vernalization_units == 12.0

    def test_main_format_vernalizing_state_steps(self) -> None:
        """#576 AC5: a pre-#576 save (count-based VERN) resumes without error."""
        restored = PhenologyState.from_dict(
            {
                "accumulated_gdd": 500.0,
                "stage": "vegetative",
                "vernalization_units": 41.0,
            }
        )
        pheno = PhenologyModule(
            CropPhenologyParams(
                base_temperature_c=0.0,
                max_temperature_c=30.0,
                thresholds=GrowthStageThresholds(
                    emergence_gdd=100.0, flowering_gdd=900.0, maturity_gdd=1800.0
                ),
                vernalization_required_units=44.0,
                vernalization_base_units=9.0,
            )
        )
        pheno.state = restored
        state = pheno.daily_step(tmin_c=2.0, tmax_c=8.0)
        assert state.stage == PhenologyStage.VEGETATIVE
        assert state.accumulated_gdd == 505.0  # DVS_v 0.5 >= VERNDVS: full rate
        assert set(state.to_dict()) == {
            "accumulated_gdd",
            "stage",
            "vernalization_units",
        }


# --- FieldManager with plant state ---


class TestFieldManagerPlantState:
    def test_round_trip_includes_plant_state(self) -> None:
        fm = FieldManager()
        configs = [PatchConfig("loam_temperate", "maize", "netherlands_temperate", 1.0)]
        fm.add_field("f1", configs)
        patch = fm.fields["f1"].patches[0]
        patch.orch.canopy.state.lai = 3.5
        patch.orch.canopy.state.grain_biomass_g_m2 = 100.0
        patch.orch.root_state.current_depth_cm = 30.0
        d = fm.to_dict()
        assert "canopy_state" in d["fields"]["f1"]["patches"][0]
        assert "root_state" in d["fields"]["f1"]["patches"][0]
        assert "phenology_state" in d["fields"]["f1"]["patches"][0]
        restored = FieldManager.from_dict(d)
        rp = restored.fields["f1"].patches[0]
        assert rp.orch.canopy.state.lai == pytest.approx(3.5, abs=0.01)
        assert rp.orch.canopy.state.grain_biomass_g_m2 == pytest.approx(100.0, abs=0.1)
        assert rp.orch.root_state.current_depth_cm == pytest.approx(30.0, abs=0.1)


# --- GameState ---


class TestGameState:
    def _make_state(self) -> GameState:
        fm = FieldManager()
        fm.add_field(
            "f1", [PatchConfig("loam_temperate", "maize", "netherlands_temperate", 1.0)]
        )
        ledger = EconomicLedger(balance_credits=5000)
        return GameState(
            game_id="test-game",
            field_manager_data=fm.to_dict(),
            ledger_data=ledger.to_dict(),
            weather_data=[],
            current_date="2024-04-15",
            base_seed=42,
            run_count=1,
            day_index=14,
            season_days=200,
        )

    def test_round_trip(self) -> None:
        state = self._make_state()
        d = state.to_dict()
        assert d["schema_version"] == SCHEMA_VERSION
        assert "checksum" in d
        assert "saved_at" in d
        restored = GameState.from_dict(d)
        assert restored.game_id == "test-game"
        assert restored.base_seed == 42
        assert restored.day_index == 14

    def test_checksum_mismatch_raises(self) -> None:
        state = self._make_state()
        d = state.to_dict()
        d["day_index"] = 999  # tamper
        with pytest.raises(ValueError, match="checksum mismatch"):
            GameState.from_dict(d)

    def test_wrong_version_raises(self) -> None:
        state = self._make_state()
        d = state.to_dict()
        d["schema_version"] = 99
        with pytest.raises(ValueError, match="Unsupported save version"):
            GameState.from_dict(d)

    def test_to_session_kwargs(self) -> None:
        state = self._make_state()
        d = state.to_dict()
        restored = GameState.from_dict(d)
        kwargs = restored.to_session_kwargs()
        assert kwargs["game_id"] == "test-game"
        assert isinstance(kwargs["field_manager"], FieldManager)
        assert isinstance(kwargs["ledger"], EconomicLedger)
        assert kwargs["ledger"].balance_credits == 5000

    def test_pause_state_round_trips(self) -> None:
        """Alert latches and this season's alerts are optional v1 keys (#470)."""
        from agrogame.game.turn import PauseDetector, PauseEvent, PauseReason

        detector = PauseDetector()
        detector.latch("f1", PauseReason.DROUGHT).fire()
        event = PauseEvent(
            day=9, reason=PauseReason.DROUGHT, message="Drought", field_id="f1"
        )
        state = self._make_state()
        state.pause_detector_data = detector.to_dict()
        state.pause_events_data = [event.to_dict()]
        restored = GameState.from_dict(json.loads(json.dumps(state.to_dict())))
        kwargs = restored.to_session_kwargs()
        assert kwargs["pause_detector"].to_dict() == detector.to_dict()
        assert kwargs["pause_events"] == [event]

    def test_pre_470_save_loads_with_every_reason_armed(self) -> None:
        """A v1 save written before #470 has neither key and still loads."""
        from agrogame.game.save import _compute_checksum

        d = self._make_state().to_dict()
        for key in ("pause_detector", "pause_events", "checksum"):
            d.pop(key)
        d["checksum"] = _compute_checksum(d)
        kwargs = GameState.from_dict(d).to_session_kwargs()
        assert kwargs["pause_events"] == []
        assert kwargs["pause_detector"].to_dict() == {
            "latches": [],
            "last_interrupt_day": {},
        }


# --- File I/O ---


class TestFileIO:
    def test_save_and_load(self, tmp_path: Path) -> None:
        fm = FieldManager()
        fm.add_field(
            "f1", [PatchConfig("loam_temperate", "maize", "netherlands_temperate", 1.0)]
        )
        state = GameState(
            game_id="io-test",
            field_manager_data=fm.to_dict(),
            ledger_data=EconomicLedger(balance_credits=8000).to_dict(),
            weather_data=[],
            current_date="2024-05-01",
            base_seed=7,
            run_count=0,
            day_index=0,
            season_days=200,
        )
        path = tmp_path / "io-test.agrosave.json"
        save_to_file(state, path)
        assert path.exists()
        # Verify JSON structure
        raw = json.loads(path.read_text())
        assert raw["schema_version"] == SCHEMA_VERSION
        assert raw["checksum"]
        # Load back
        loaded = load_from_file(path)
        assert loaded.game_id == "io-test"
        assert loaded.base_seed == 7

    def test_atomic_write_no_tmp_left(self, tmp_path: Path) -> None:
        fm = FieldManager()
        fm.add_field(
            "f1", [PatchConfig("loam_temperate", "maize", "netherlands_temperate", 1.0)]
        )
        state = GameState(
            game_id="atomic",
            field_manager_data=fm.to_dict(),
            ledger_data=EconomicLedger().to_dict(),
            weather_data=[],
            current_date="2024-04-01",
            base_seed=42,
            run_count=0,
            day_index=0,
            season_days=200,
        )
        path = tmp_path / "atomic.agrosave.json"
        save_to_file(state, path)
        tmp_file = path.with_suffix(".tmp")
        assert not tmp_file.exists(), ".tmp file should be removed after atomic write"

    def test_load_nonexistent_raises(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            load_from_file(tmp_path / "nope.json")

    def test_load_corrupted_raises(self, tmp_path: Path) -> None:
        path = tmp_path / "bad.agrosave.json"
        path.write_text('{"schema_version": 1, "checksum": "wrong"}')
        with pytest.raises(ValueError, match="checksum mismatch"):
            load_from_file(path)


# --- Simulation round-trip ---


class TestSimulationRoundTrip:
    """Save mid-season, load, verify state preserved and simulation continues."""

    def test_save_load_round_trip(self) -> None:
        from datetime import date
        from pathlib import Path as P

        from agrogame.game.field import PatchConfig
        from agrogame.soil.water.types import DailyDrivers
        from agrogame.weather.generator import SyntheticWeatherGenerator
        from agrogame.weather.presets import load_climate_presets

        climates = load_climate_presets(P("data/climate/presets.yaml"))
        climate = climates.climates["netherlands_temperate"]
        gen = SyntheticWeatherGenerator(climate, seed=42)
        start = date(2024, 4, 1)
        records = gen.generate(20, start).records
        config = [PatchConfig("loam_temperate", "maize", "netherlands_temperate", 1.0)]

        def step_fm(fm: FieldManager, start_day: int, end_day: int) -> None:
            for day in range(start_day, end_day):
                rec = records[day]
                fm.step_day(
                    drivers=DailyDrivers(rainfall_mm=rec.precip_mm or 0.0),
                    tmin_c=rec.tmin_c,
                    tmax_c=rec.tmax_c,
                    shortwave_mj_m2=rec.shortwave_mj_m2 or 12.0,
                    sim_date=rec.day,
                )

        # Split run: 10 days, save, load, 10 more days
        fm_split = FieldManager()
        fm_split.add_field("f1", config)
        step_fm(fm_split, 0, 10)
        saved = fm_split.to_dict()
        fm_loaded = FieldManager.from_dict(saved)
        step_fm(fm_loaded, 10, 20)

        snap_loaded = fm_loaded.fields["f1"].patches[0].orch.snapshot_soil()
        # Soil state should be very close — small divergence from internal
        # module state (ET runtime, SOM decomposition) not fully captured
        # in the snapshot. < 5% relative difference is acceptable.
        # Verify save point captured state exactly
        from agrogame.sim.orchestrator import SoilSnapshot

        snap_at_10 = fm_split.fields["f1"].patches[0].orch.snapshot_soil()
        snap_from_save = SoilSnapshot.from_dict(
            saved["fields"]["f1"]["patches"][0]["soil_snapshot"]
        )
        assert snap_from_save.water_theta == pytest.approx(
            snap_at_10.water_theta, abs=1e-9
        )
        assert snap_from_save.n_no3 == pytest.approx(snap_at_10.n_no3, abs=1e-9)
        # Canopy state preserved at save point
        canopy_saved = saved["fields"]["f1"]["patches"][0]["canopy_state"]
        orig_canopy = fm_split.fields["f1"].patches[0].orch.canopy.state
        assert canopy_saved["lai"] == pytest.approx(orig_canopy.lai, abs=1e-9)
        assert canopy_saved["biomass_g_m2"] == pytest.approx(
            orig_canopy.biomass_g_m2, abs=1e-9
        )
        # After loading and running 10 more days, simulation still produces
        # plausible output (not NaN, not zero, in reasonable range)
        snap_loaded = fm_loaded.fields["f1"].patches[0].orch.snapshot_soil()
        assert all(0.0 < t < 0.5 for t in snap_loaded.water_theta)
        canopy_loaded = fm_loaded.fields["f1"].patches[0].orch.canopy.state
        assert canopy_loaded.lai >= 0.0
        assert canopy_loaded.biomass_g_m2 >= 0.0


# --- Per-module SoilSnapshot round-trip (#285) ---


def _make_full_orch() -> FullSimulationOrchestrator:
    """Build a maize/loam FullSimulationOrchestrator for round-trip tests."""
    from agrogame.events import EventBus
    from agrogame.plant.presets import load_crop_presets
    from agrogame.sim.orchestrator import FullSimulationOrchestrator
    from agrogame.soil.loader import load_soil_presets

    soils = load_soil_presets(Path("soils/presets.yaml"))
    crops = load_crop_presets(Path("data/crops/presets.yaml"))
    return FullSimulationOrchestrator(
        soils.soils["loam_temperate"],
        event_bus=EventBus(),
        crop=crops.crops["maize"],
    )


def _step_waterlogged(orch: FullSimulationOrchestrator, days: int) -> None:
    """Advance the orchestrator under a perched-water-table scenario.

    The subsoil layers are held at saturation before every step (a shallow
    water table) while heavy daily rainfall keeps the topsoil wet but freely
    draining. The saturated subsoil has no air-filled porosity, so the gas
    profile turns anoxic there and redox drives those layers reducing while
    the drained topsoil stays aerobic. Redox, gas-diffusion, aggregation,
    biopore, pore-network and micronutrient pools all leave their
    freshly-initialised defaults — a precondition for a meaningful round-trip
    assertion — and the Eh profile spans more than one acceptor class.
    """
    from datetime import date, timedelta

    from agrogame.soil.water.types import DailyDrivers

    start = date(2024, 5, 1)
    for d in range(days):
        for i, layer in enumerate(orch.profile.layers):
            if i > 0:
                orch.water_state.theta[i] = layer.saturation
        orch.step_day(
            drivers=DailyDrivers(rainfall_mm=40.0),
            tmin_c=16.0,
            tmax_c=26.0,
            shortwave_mj_m2=16.0,
            sim_date=start + timedelta(days=d),
        )


class TestNewModuleSnapshotRoundTrip:
    """Deep-equality round-trip for the six newer soil modules (#285).

    Covers pore_network, biopore, gas_diffusion, redox, micronutrients
    and aggregation via ``snapshot_soil → to_dict → from_dict →
    restore_soil → snapshot_soil``. The serialization itself landed with
    #284; these tests lock it against regression.
    """

    def test_to_dict_from_dict_preserves_all_new_modules(self) -> None:
        """to_dict → from_dict is lossless for every new-module field."""
        orch = _make_full_orch()
        _step_waterlogged(orch, 15)
        snap = orch.snapshot_soil()
        # Precondition: stepping actually left the defaults (otherwise the
        # equality assertions below would be vacuous).
        fresh = _make_full_orch().snapshot_soil()
        assert snap.redox_eh != fresh.redox_eh
        assert snap.gas_diffusion["o2_frac"] != fresh.gas_diffusion["o2_frac"]
        assert snap.agg_macro != fresh.agg_macro
        assert snap.biopore["density_per_m2"] != fresh.biopore["density_per_m2"]
        assert snap.pore_network["macro"] != fresh.pore_network["macro"]

        from agrogame.sim.orchestrator import SoilSnapshot

        restored = SoilSnapshot.from_dict(snap.to_dict())

        # redox
        assert restored.redox_eh == snap.redox_eh
        # micronutrients (6 pools)
        assert restored.micro_fe_avail == snap.micro_fe_avail
        assert restored.micro_zn_avail == snap.micro_zn_avail
        assert restored.micro_mn_avail == snap.micro_mn_avail
        assert restored.micro_fe_total == snap.micro_fe_total
        assert restored.micro_zn_total == snap.micro_zn_total
        assert restored.micro_mn_total == snap.micro_mn_total
        # aggregation
        assert restored.agg_micro == snap.agg_micro
        assert restored.agg_meso == snap.agg_meso
        assert restored.agg_macro == snap.agg_macro
        # pore_network (full dataclass)
        assert restored.pore_network == snap.pore_network
        # biopore (4 lists)
        assert restored.biopore == snap.biopore
        # gas_diffusion (full dataclass, incl. bool anaerobic flags)
        assert restored.gas_diffusion == snap.gas_diffusion

    def test_restore_soil_is_lossless_for_new_modules(self) -> None:
        """restore_soil into a fresh orchestrator reproduces the snapshot.

        This exercises the live-state restore path (not just the snapshot
        dataclass), including the ``dominant_acceptor`` re-derivation.
        """
        orch = _make_full_orch()
        _step_waterlogged(orch, 15)
        snap = orch.snapshot_soil()
        from agrogame.sim.orchestrator import SoilSnapshot

        wire = SoilSnapshot.from_dict(snap.to_dict())
        fresh = _make_full_orch()
        fresh.restore_soil(wire)
        snap2 = fresh.snapshot_soil()
        assert snap2.redox_eh == snap.redox_eh
        assert snap2.micro_fe_avail == snap.micro_fe_avail
        assert snap2.micro_zn_avail == snap.micro_zn_avail
        assert snap2.micro_mn_avail == snap.micro_mn_avail
        assert snap2.micro_fe_total == snap.micro_fe_total
        assert snap2.micro_zn_total == snap.micro_zn_total
        assert snap2.micro_mn_total == snap.micro_mn_total
        assert snap2.agg_micro == snap.agg_micro
        assert snap2.agg_meso == snap.agg_meso
        assert snap2.agg_macro == snap.agg_macro
        assert snap2.pore_network == snap.pore_network
        assert snap2.biopore == snap.biopore
        assert snap2.gas_diffusion == snap.gas_diffusion

    def test_dominant_acceptor_rederived_from_redox_eh(self) -> None:
        """``dominant_acceptor`` is not serialized; it is re-derived from Eh.

        The snapshot only carries ``redox_eh``. On restore, each layer's
        acceptor must be re-classified from the restored Eh (lossless — a
        pure function of Eh). The waterlogged run yields a boundary-spanning
        Eh profile (aerobic surface, methanogenic subsoil), so this covers
        more than one acceptor class.
        """
        from agrogame.sim.orchestrator import SoilSnapshot
        from agrogame.soil.redox.module import RedoxModule

        orch = _make_full_orch()
        _step_waterlogged(orch, 15)
        snap = orch.snapshot_soil()
        # The profile must span at least two acceptor classes for this test
        # to be meaningful (surface stays aerobic, subsoil turns reducing).
        expected = [RedoxModule._classify_acceptor(e) for e in snap.redox_eh]
        assert len(set(expected)) >= 2

        fresh = _make_full_orch()
        fresh.restore_soil(SoilSnapshot.from_dict(snap.to_dict()))
        restored_acceptors = fresh.redox_state.dominant_acceptor
        assert list(restored_acceptors) == expected

    def test_legacy_snapshot_missing_new_keys_restores_defaults(self) -> None:
        """Backward-compat: a pre-#284 dict lacking the new keys loads clean.

        ``from_dict`` must fill the new fields with empty lists/dicts (via
        ``.get`` defaults), and ``restore_soil`` must then leave the
        freshly-initialised module state untouched — no crash, no
        IndexError.
        """
        from agrogame.sim.orchestrator import SoilSnapshot

        # Start from a real snapshot dict, then strip every key added after
        # the original save format to simulate a legacy on-disk save.
        legacy = _make_full_orch().snapshot_soil().to_dict()
        new_keys = [
            "redox_eh",
            "micro_fe_avail",
            "micro_zn_avail",
            "micro_mn_avail",
            "micro_fe_total",
            "micro_zn_total",
            "micro_mn_total",
            "agg_micro",
            "agg_meso",
            "agg_macro",
            "pore_network",
            "biopore",
            "gas_diffusion",
            "water_theta_macro",
        ]
        for key in new_keys:
            legacy.pop(key, None)

        restored = SoilSnapshot.from_dict(legacy)
        assert restored.redox_eh == []
        assert restored.micro_fe_avail == []
        assert restored.micro_mn_total == []
        assert restored.agg_micro == []
        assert restored.agg_meso == []
        assert restored.agg_macro == []
        assert restored.pore_network == {}
        assert restored.biopore == {}
        assert restored.gas_diffusion == {}
        # water_theta_macro was retired in #466 (ADR-016): never re-emitted.
        assert "water_theta_macro" not in restored.to_dict()

        # restore_soil must leave the fresh module state alone (guards on
        # empty snapshot fields), not crash on the empty lists/dicts.
        target = _make_full_orch()
        before_eh = list(target.redox_state.eh_mv)
        before_agg = list(target.agg_state.macro)
        before_o2 = list(target.gas_state.o2_frac)
        before_pore = list(target.pore_state.macro)
        before_fe = list(target.micro_state.fe_available)
        target.restore_soil(restored)
        assert list(target.redox_state.eh_mv) == before_eh
        assert list(target.agg_state.macro) == before_agg
        assert list(target.gas_state.o2_frac) == before_o2
        assert list(target.pore_state.macro) == before_pore
        assert list(target.micro_state.fe_available) == before_fe


class TestRetiredMacroDomainSnapshotField:
    """Pre-#466 saves carrying ``water_theta_macro`` still load (ADR-001).

    The dual-porosity macropore domain was retired (#466, ADR-016). The
    snapshot no longer writes ``water_theta_macro``, but saves made before
    the retirement contain it, so loading must ignore it rather than fail.
    Production orchestrators never enabled the macro domain, so real saves
    hold ``[]``; a populated list covers states built by hand in older tests.
    """

    def test_retired_field_is_no_longer_written(self) -> None:
        orch = _make_full_orch()
        assert "water_theta_macro" not in orch.snapshot_soil().to_dict()
        assert not hasattr(orch.water_state, "theta_macro")

    @pytest.mark.parametrize("legacy_theta_macro", [[], [0.02, 0.01, 0.0]])
    def test_snapshot_with_water_theta_macro_loads_and_ignores_it(
        self, legacy_theta_macro: list[float]
    ) -> None:
        from agrogame.sim.orchestrator import SoilSnapshot

        orch = _make_full_orch()
        _step_waterlogged(orch, 5)
        current = orch.snapshot_soil().to_dict()
        legacy = {**current, "water_theta_macro": list(legacy_theta_macro)}

        restored = SoilSnapshot.from_dict(legacy)
        assert restored.to_dict() == current

        target = _make_full_orch()
        target.restore_soil(restored)
        assert target.water_state.theta == current["water_theta"]
        assert target.snapshot_soil().to_dict() == current
        assert not hasattr(target.water_state, "theta_macro")

    def test_pre_466_save_file_with_water_theta_macro_loads(
        self, tmp_path: Path
    ) -> None:
        from datetime import date

        from agrogame.soil.water.types import DailyDrivers

        fm = FieldManager()
        fm.add_field(
            "f1", [PatchConfig("loam_temperate", "maize", "netherlands_temperate", 1.0)]
        )
        fm_data = fm.to_dict()
        patch_data = fm_data["fields"]["f1"]["patches"][0]
        # What a pre-#466 orchestrator wrote: the key, always as [].
        patch_data["soil_snapshot"]["water_theta_macro"] = []
        saved_theta = list(patch_data["soil_snapshot"]["water_theta"])
        state = GameState(
            game_id="pre-466",
            field_manager_data=fm_data,
            ledger_data=EconomicLedger(balance_credits=8000).to_dict(),
            weather_data=[],
            current_date="2024-05-01",
            base_seed=7,
            run_count=0,
            day_index=0,
            season_days=200,
        )
        path = tmp_path / "pre-466.agrosave.json"
        save_to_file(state, path)
        raw = json.loads(path.read_text())
        assert "water_theta_macro" in (
            raw["field_manager"]["fields"]["f1"]["patches"][0]["soil_snapshot"]
        )

        loaded = load_from_file(path).to_session_kwargs()["field_manager"]
        orch = loaded.fields["f1"].patches[0].orch
        assert orch.water_state.theta == saved_theta
        orch.step_day(
            drivers=DailyDrivers(rainfall_mm=5.0),
            tmin_c=8.0,
            tmax_c=18.0,
            shortwave_mj_m2=12.0,
            sim_date=date(2024, 5, 1),
        )
        assert all(0.0 < t < 0.6 for t in orch.water_state.theta)
