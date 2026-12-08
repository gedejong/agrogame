"""FastAPI routes for the game API (ADR-005, AGRO-111)."""

from __future__ import annotations

import json
import os
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, HTTPException

if TYPE_CHECKING:
    from agrogame.sim.orchestrator import SoilSnapshot

from agrogame.api.models import (
    ActionPreviewResponse,
    ActionRequest,
    ActionResponse,
    CostBreakdown,
    CreateGameRequest,
    DailySnapshot,
    DayResultResponse,
    DayWeatherResponse,
    FieldConfigRequest,
    HarvestSettlement,
    ForecastDayResponse,
    ForecastResponse,
    GameCreatedResponse,
    GameStatusResponse,
    HarvestReportResponse,
    PatchConfigRequest,
    PatchDayResponse,
    PatchLayoutResponse,
    PatchResultResponse,
    PatchYieldReport,
    PauseEventResponse,
    PlanRequest,
    ReviseRequest,
    SeasonResultResponse,
    SeasonStartedResponse,
    SoilStateResponse,
)
from agrogame.api.forecast import (
    SoilForecastPoint,
    project_soil_forecast,
    root_zone_mineral_n_kg_ha,
    root_zone_sum,
    stage_depth_multiplier,
)
from agrogame.api.state import GameSession, games
from agrogame.game.economy import EconomicLedger, PriceTable
from agrogame.game.field import (
    AREA_FRACTION_SUM_TOLERANCE,
    Field,
    FieldManager,
    Patch,
    PatchConfig,
)
from agrogame.game.turn import (
    GameTurnManager,
    PauseEvent,
    SeasonPhase,
    interrupt_count,
)
from agrogame.params.phenology import PhenologyStage
from agrogame.sim.management import ManagementEvent, ManagementPlan
from agrogame.soil.loader import load_soil_presets
from agrogame.weather.generator import SyntheticWeatherGenerator
from agrogame.weather.presets import load_climate_presets
from agrogame.weather.types import WeatherRecord

from agrogame.plant.presets import GRAIN_PRODUCT, HarvestProduct, load_crop_presets
from agrogame.plant.stress import root_zone_water_mm

router = APIRouter(prefix="/api/v1")


def _reset_all_crops(s: GameSession) -> None:
    """Reset crops on all patches, preserving soil state for next run.

    A per-patch harvest leaves the harvested patch bare (``crop_key=""``); such
    a patch holds no standing crop, so it is reset crop-free (``reset_crop(None)``)
    rather than looked up via ``get_preset("")`` — which would ``KeyError`` (#392).
    Mirrors the load-path handling in ``Patch.__init__`` (#371).
    """
    crops = load_crop_presets(Path("data/crops/presets.yaml"))
    for field in s.field_manager.fields.values():
        for patch in field.patches:
            crop_key = patch.config.crop_key
            preset = (
                crops.get_preset(crop_key, patch.config.climate_key)
                if crop_key
                else None
            )
            # Patch.reset_crop re-subscribes the recorder to the rebuilt event
            # bus so new-season events are captured (#402).
            patch.reset_crop(preset)


def _charge_seed(s: GameSession, day: int = 0) -> None:
    """Charge seed for every planted patch at the start of a season (#508).

    Catalog games start pre-planted — ``POST /games`` assigns each patch a
    ``crop_key`` — and every subsequent season replants via ``_reset_all_crops``.
    Neither path goes through the manual ``plant`` action, so seed was never
    charged and was a free input. Charged once per planted patch, scaled by its
    ``area_fraction`` (the field is modelled as 1 ha), under ledger category
    ``seed``. A bare patch (``crop_key == ""``) is skipped.

    Must be called *after* ``EconomicLedger.reset_season`` so the charge lands in
    the new season's costs rather than being cleared by the reset.
    """
    prices = PriceTable.load()
    for field in s.field_manager.fields.values():
        for patch in field.patches:
            crop_key = patch.config.crop_key
            if not crop_key:
                continue
            amount = _seed_charge(crop_key, patch.config.area_fraction, prices)
            s.ledger.record_cost(day, "seed", f"seed {crop_key}", amount)


def _quarter_of(day: date) -> int:
    """Calendar quarter (1-4) of ``day``.

    The harvest quarter selects the crop's seasonal price multiplier (ADR-003).
    Settlement used to hard-code the ``quarter=3`` default, leaving the Q1/Q2/Q4
    multipliers inert (#508).
    """
    return (day.month - 1) // 3 + 1


def _dynamic_soil_properties(patch: Patch) -> tuple[list[float], list[float]]:
    """Compute per-layer dynamic ksat (mm/day) and porosity from aggregation (#253).

    Mirrors the derivation used by ``WaterRuntime``: the aggregation
    macroaggregate fraction scales base ksat, and effective porosity is
    delegated to the detailed pore-network breakdown when available,
    falling back to the aggregation-shifted scalar otherwise (#289). Base
    ksat is stored per layer as ``ksat_mm_per_hour``; we return mm/day.
    """
    from agrogame.soil.aggregation.dynamic_state import (
        effective_ksat_factor,
        effective_porosity,
    )

    layers = patch.orch.profile.layers
    macro = list(patch.orch.agg_state.macro)
    pore_state = getattr(patch.orch, "pore_state", None)
    ksat_mm_day: list[float] = []
    porosity: list[float] = []
    for i, layer in enumerate(layers):
        macro_frac = macro[i] if i < len(macro) else 0.0
        base_ksat_day = layer.ksat_mm_per_hour * 24.0
        ksat_mm_day.append(round(base_ksat_day * effective_ksat_factor(macro_frac), 2))
        # Delegate to the detailed pore breakdown when available (#289);
        # falls back to the scalar approximation otherwise.
        porosity.append(
            round(
                effective_porosity(
                    layer.saturation, macro_frac, pore_state=pore_state, layer=i
                ),
                4,
            )
        )
    return ksat_mm_day, porosity


def _dynamic_ksat_mm_day(patch: Patch) -> list[float]:
    """Per-layer dynamic ksat (mm/day) only — avoids computing porosity when unused."""
    from agrogame.soil.aggregation.dynamic_state import effective_ksat_factor

    macro = list(patch.orch.agg_state.macro)
    ksat_mm_day: list[float] = []
    for i, layer in enumerate(patch.orch.profile.layers):
        macro_frac = macro[i] if i < len(macro) else 0.0
        base_ksat_day = layer.ksat_mm_per_hour * 24.0
        ksat_mm_day.append(round(base_ksat_day * effective_ksat_factor(macro_frac), 2))
    return ksat_mm_day


def _profile_fields(patch: Patch, snap: SoilSnapshot) -> dict:
    """Per-layer profile layout and SOC % for the diorama slab's faces (#646).

    SOC % by mass is the pools' total C over the layer's soil mass,
    bulk density (g/cm³) × thickness (cm) × 1e5 kg/ha: the inverse of the
    OM % to kg C/ha conversion in ``SOMPools.initialize_from_profile``.
    """
    layers = patch.orch.profile.layers
    pools = zip(
        snap.som_labile_c, snap.som_intermediate_c, snap.som_stable_c, strict=True
    )
    soc_pct = [
        round(100.0 * sum(c) / (ly.bulk_density_g_cm3 * ly.depth_cm * 1.0e5), 4)
        for c, ly in zip(pools, layers, strict=True)
    ]
    return {
        "layer_thickness_cm": [ly.depth_cm for ly in layers],
        "field_capacity": [ly.field_capacity for ly in layers],
        "wilting_point": [ly.wilting_point for ly in layers],
        "texture": [ly.texture for ly in layers],
        "soc_pct": soc_pct,
    }


def _micronutrient_fields(snap: SoilSnapshot) -> dict:
    """Per-layer micronutrient availability (#274)."""
    return {
        "fe_available": (
            [round(v, 2) for v in snap.micro_fe_avail] if snap.micro_fe_avail else []
        ),
        "zn_available": (
            [round(v, 3) for v in snap.micro_zn_avail] if snap.micro_zn_avail else []
        ),
        "mn_available": (
            [round(v, 2) for v in snap.micro_mn_avail] if snap.micro_mn_avail else []
        ),
    }


def _aggregate_fields(snap: SoilSnapshot) -> dict:
    """Per-layer aggregate fractions + mean weight diameter (#253)."""
    return {
        "agg_macro": [round(v, 4) for v in snap.agg_macro] if snap.agg_macro else [],
        "agg_meso": [round(v, 4) for v in snap.agg_meso] if snap.agg_meso else [],
        "agg_micro": [round(v, 4) for v in snap.agg_micro] if snap.agg_micro else [],
        "agg_mwd": (
            [
                round(
                    snap.agg_micro[i] * 0.01
                    + snap.agg_meso[i] * 0.135
                    + snap.agg_macro[i] * 2.0,
                    3,
                )
                for i in range(len(snap.agg_macro))
            ]
            if snap.agg_macro
            else []
        ),
    }


def _biology_fields(snap: SoilSnapshot) -> dict:
    """Per-layer microbial N + fungal fraction (#317)."""
    return {
        "microbe_n": [round(v, 3) for v in snap.microbe_n] if snap.microbe_n else [],
        "fungal_fraction": (
            [round(v, 4) for v in snap.microbe_fungal_fraction]
            if snap.microbe_fungal_fraction
            else []
        ),
    }


def _pore_fields(pore: dict) -> dict:
    """Per-layer pore-network volume fractions + connectivity index (#274)."""
    return {
        "pore_macro_frac": [round(v, 4) for v in pore.get("macro", [])],
        "pore_meso_frac": [round(v, 4) for v in pore.get("meso", [])],
        "pore_micro_frac": [round(v, 4) for v in pore.get("micro", [])],
        "pore_crypto_frac": [round(v, 4) for v in pore.get("crypto", [])],
        "pore_connectivity": [round(v, 4) for v in pore.get("connectivity", [])],
    }


_KG_HA_TO_G_M2 = 0.1  # 1 kg/ha = 1000 g / 10 000 m² = 0.1 g/m²


def _som_total_g_m2(snap: SoilSnapshot) -> float:
    """Whole-profile SOM carbon in g C/m².

    The pool arrays are kg C/ha (``SOMPool.c_kg_ha``), so the sum is converted
    here; the field is named for the unit it must carry (#629).
    """
    kg_ha = (
        sum(snap.som_labile_c) + sum(snap.som_intermediate_c) + sum(snap.som_stable_c)
    )
    return float(kg_ha * _KG_HA_TO_G_M2)


def _build_soil_state(patch: Patch) -> SoilStateResponse:
    """Build SoilStateResponse from a patch's current soil snapshot."""
    snap = patch.orch.snapshot_soil()
    som_total = _som_total_g_m2(snap)
    redox_eh = list(snap.redox_eh) if snap.redox_eh else []
    ksat_mm_day, porosity = _dynamic_soil_properties(patch)
    root_state = patch.orch.root_state
    root_fracs = list(root_state.layer_fractions) if root_state.layer_fractions else []
    # redox_state is always present on FullSimulationOrchestrator (AGRO-73)
    redox_acceptors = [a.value for a in patch.orch.redox_state.dominant_acceptor]
    return SoilStateResponse(
        water_theta=list(snap.water_theta),
        n_no3=list(snap.n_no3),
        n_nh4=list(snap.n_nh4),
        n_organic=list(snap.n_organic),
        p_available=list(snap.p_available),
        s_available=list(snap.s_available),
        ph=list(snap.ph),
        som_labile_c=list(snap.som_labile_c),
        som_intermediate_c=list(snap.som_intermediate_c),
        som_stable_c=list(snap.som_stable_c),
        microbe_c=list(snap.microbe_c),
        redox_eh=[round(e, 1) for e in redox_eh],
        dominant_acceptor=redox_acceptors,
        **_micronutrient_fields(snap),
        **_aggregate_fields(snap),
        **_biology_fields(snap),
        **_pore_fields(snap.pore_network or {}),
        **_profile_fields(patch, snap),
        ksat_mm_day=ksat_mm_day,
        porosity=porosity,
        root_biomass_g_m2=round(root_state.biomass_g_m2, 2),
        root_layer_fractions=[round(v, 4) for v in root_fracs],
        stem_biomass_g_m2=round(patch.orch.canopy.state.stem_biomass_g_m2, 2),
        plant_n_nni=round(patch.orch.plant_n_nni, 2),
        plant_n_stock_kg_ha=round(patch.orch.plant_n_stock_kg_ha, 1),
        som_total_c_g_m2=round(som_total, 2),
        theta_surface=round(snap.water_theta[0], 4) if snap.water_theta else 0.0,
    )


def _event_value_json(value: object) -> object:
    """JSON form of an event payload value ``json`` cannot encode itself (#562).

    Dates become ISO strings and enums their value (``"flowering"``, as in
    ``crop_stage``). Anything else is an error naming the type: the old
    ``default=str`` fallback put Python reprs, memory addresses included, on
    the wire.
    """
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, date):
        return value.isoformat()
    raise TypeError(
        f"event payload value of type {type(value).__qualname__} has no JSON form"
    )


def _serialize_events(patch: Patch) -> list[dict]:
    """Serialize recorded events for a patch into deterministic JSON-safe dicts.

    The wall-clock ``timestamp`` every ``BaseEvent`` carries is left out, so
    two identical runs give byte-identical ``/step`` responses; simulated time
    is in the response's ``date`` (#562).
    """
    out: list[dict] = []
    for e in patch.recorder.events:
        payload = {k: v for k, v in e.data.items() if k != "timestamp"}
        safe = json.loads(json.dumps(payload, default=_event_value_json))
        out.append({"event_type": e.event_type, "module": e.module_name, "data": safe})
    return out


def _get_session(game_id: str) -> GameSession:
    if game_id not in games:
        raise HTTPException(status_code=404, detail=f"Game {game_id} not found")
    return games[game_id]


def _pause_event_responses(events: list[PauseEvent]) -> list[PauseEventResponse]:
    return [
        PauseEventResponse(
            day=pe.day,
            reason=pe.reason.value,
            message=pe.message,
            field_id=pe.field_id,
            interrupt=pe.interrupt,
        )
        for pe in events
    ]


def _reset_pause_state(s: GameSession) -> None:
    """Start a new season's alerts: clear the log and re-arm every latch (#470)."""
    s.pause_events = []
    if s.pause_detector is not None:
        s.pause_detector.reset()


def _field_layouts(s: GameSession) -> dict[str, list[PatchLayoutResponse]]:
    """Every field's patches with their current config, in patch order (#516).

    The client lays out its tiles from this, so a one-patch scenario renders as
    one band instead of the three hard-coded soil bands.
    """
    soils = load_soil_presets(Path("soils/presets.yaml")).soils
    return {
        fid: [
            _patch_layout(i, p, soils[p.config.soil_profile_key].name)
            for i, p in enumerate(field.patches)
        ]
        for fid, field in s.field_manager.fields.items()
    }


def _patch_layout(i: int, p: Patch, soil_name: str) -> PatchLayoutResponse:
    """One patch's config plus everything a ``/step`` patch carries (#688, #701).

    Built by ``_patch_day_fields``, as the ``/step`` patch is, so the client can
    draw a loaded day, at day 0 or mid-season, as it draws a step.
    """
    return PatchLayoutResponse(
        **_patch_day_fields(i, p),
        soil_profile_key=p.config.soil_profile_key,
        soil_name=soil_name,
        climate_key=p.config.climate_key,
        area_fraction=p.config.area_fraction,
    )


@dataclass(frozen=True)
class _PresetKeys:
    """The preset keys a create request may name, each sorted for the 422 detail.

    Loaded from the same files ``Patch`` builds from (#552), so a key passes
    here exactly when ``Patch`` can look it up.
    """

    climate: list[str]
    crop: list[str]
    soil: list[str]

    @classmethod
    def load(cls) -> _PresetKeys:
        return cls(
            climate=sorted(
                load_climate_presets(Path("data/climate/presets.yaml")).climates
            ),
            crop=sorted(load_crop_presets(Path("data/crops/presets.yaml")).crops),
            soil=sorted(load_soil_presets(Path("soils/presets.yaml")).soils),
        )


def _require_preset(where: str, member: str, value: str, valid: list[str]) -> None:
    if value not in valid:
        raise HTTPException(
            422, f"{where}: unknown {member} {value!r}; valid keys are {valid}"
        )


def _validate_patch(where: str, p: PatchConfigRequest, keys: _PresetKeys) -> None:
    """Reject one patch ``Patch`` could not build, or an out-of-range area (#552)."""
    _require_preset(where, "climate_key", p.climate_key, keys.climate)
    _require_preset(where, "soil_profile_key", p.soil_profile_key, keys.soil)
    # An empty crop_key is a bare (fallow) patch (#542), not a lookup.
    if p.crop_key:
        _require_preset(where, "crop_key", p.crop_key, keys.crop)
    if not 0.0 < p.area_fraction <= 1.0:
        raise HTTPException(
            422, f"{where}: area_fraction {p.area_fraction} is outside (0, 1]"
        )


def _validate_field_patches(fc: FieldConfigRequest, keys: _PresetKeys) -> None:
    """Reject one field whose patches ``FieldManager`` could not build (#547, #552).

    The area sum is held to ``FieldManager``'s own bound,
    ``AREA_FRACTION_SUM_TOLERANCE``.
    """
    if not fc.patches:
        raise HTTPException(422, f"Field {fc.field_id!r} has no patches")
    for i, p in enumerate(fc.patches):
        _validate_patch(f"Field {fc.field_id!r} patch {i}", p, keys)
    total = sum(p.area_fraction for p in fc.patches)
    if abs(total - 1.0) > AREA_FRACTION_SUM_TOLERANCE:
        raise HTTPException(
            422,
            f"Field {fc.field_id!r}: patch area_fraction values sum to "
            f"{total:.3f}; they must sum to 1.0 ± {AREA_FRACTION_SUM_TOLERANCE}",
        )


def _validate_create_request(req: CreateGameRequest) -> None:
    """Reject a ``POST /games`` body the session could not hold (#547, #552).

    A repeated ``field_id``, a field with no patches, patch area fractions that
    do not sum to 1, and an unknown ``climate_key``, ``crop_key`` or
    ``soil_profile_key`` used to reach ``FieldManager`` and surface as a 500.
    An empty ``fields`` list used to create a session that ``/forecast`` then
    failed on, and a patch area outside (0, 1] was accepted whenever the field
    still summed to 1. Weather is farm-level (ADR-002 note, 2026-11-18): one
    series is generated from the first patch's climate, so a second
    ``climate_key`` was accepted and then silently ignored.

    Raises:
        HTTPException: 422 naming the offending field id, request member, or
            the valid keys or range, before any session state is built.
    """
    if not req.fields:
        raise HTTPException(422, "fields is empty; a game needs at least one field")
    keys = _PresetKeys.load()
    seen: set[str] = set()
    for fc in req.fields:
        if fc.field_id in seen:
            raise HTTPException(422, f"Duplicate field_id {fc.field_id!r}")
        seen.add(fc.field_id)
        _validate_field_patches(fc, keys)
    climates = sorted({p.climate_key for fc in req.fields for p in fc.patches})
    if len(climates) > 1:
        raise HTTPException(
            422, f"Weather is farm-level, so a game has one climate_key; got {climates}"
        )


@router.post("/games", response_model=GameCreatedResponse)
def create_game(req: CreateGameRequest) -> GameCreatedResponse:
    """Create a new game session."""
    _validate_create_request(req)
    game_id = str(uuid.uuid4())[:8]
    fm = FieldManager()
    for fc in req.fields:
        patches = [
            PatchConfig(
                soil_profile_key=p.soil_profile_key,
                crop_key=p.crop_key,
                climate_key=p.climate_key,
                area_fraction=p.area_fraction,
            )
            for p in fc.patches
        ]
        fm.add_field(fc.field_id, patches)

    ledger = EconomicLedger(balance_credits=req.starting_credits)
    session = GameSession(game_id=game_id, field_manager=fm, ledger=ledger)
    # Catalog games arrive pre-planted, so season 1's seed is charged here —
    # the manual `plant` action is never taken on that crop (#508).
    try:
        _charge_seed(session)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    games[game_id] = session
    return GameCreatedResponse(
        game_id=game_id,
        phase="planning",
        balance_credits=ledger.balance_credits,
        field_count=len(fm.fields),
    )


@router.get("/games/{game_id}", response_model=GameStatusResponse)
def get_game(game_id: str) -> GameStatusResponse:
    """Get current game state."""
    s = _get_session(game_id)
    phase = "planning"
    if s.turn_manager:
        phase = s.turn_manager.phase.value
    return GameStatusResponse(
        game_id=game_id,
        phase=phase,
        current_day=s.day_index,
        date=s.current_date.isoformat(),
        weather=_last_weather(s),
        balance_credits=s.ledger.balance_credits,
        pause_events=_pause_event_responses(s.pause_events),
        fields=_field_layouts(s),
        forecast=_first_field_outlook(s),
        action_costs=_bar_quotes(s),
    )


@router.post("/games/{game_id}/plan")
def submit_plan(game_id: str, req: PlanRequest) -> dict:
    """Submit a management plan for a field."""
    s = _get_session(game_id)
    if req.field_id not in s.field_manager.fields:
        raise HTTPException(404, f"Field {req.field_id} not found")
    plan = ManagementPlan(
        events=[
            ManagementEvent(day=e.day, action=e.action, params=e.params)
            for e in req.events
        ]
    )
    field = s.field_manager.fields[req.field_id]
    for patch in field.patches:
        patch.orch.management_plan = plan
    return {"status": "plan_accepted", "event_count": len(plan.events)}


@router.post("/games/{game_id}/start-season", response_model=SeasonStartedResponse)
def start_season(
    game_id: str, days: int = 150, seed: int = 42
) -> SeasonStartedResponse:
    """Set up a season and return without stepping (#487).

    From the second season on, crops and season economics are reset (soil state
    is preserved, so management compounds across seasons). Weather for ``days``
    days is generated from the session's current date with seed
    ``base_seed + run_count``. Days are then driven through ``/step``, which is
    the single day loop and the single interrupt path.
    """
    s = _get_session(game_id)
    if not s.field_manager.fields:
        raise HTTPException(400, "No fields configured")

    # On first call, store the base seed; subsequent calls vary by run_count.
    if s.run_count == 0:
        s.base_seed = seed
    effective_seed = s.base_seed + s.run_count

    # Reset crops and economics between runs (preserves soil state).
    if s.run_count > 0:
        _reset_all_crops(s)
        s.season_settled = False
        s.ledger.reset_season()
        # Seed for the replanted crop, charged after the ledger reset so it
        # lands in the new season's costs (#508). Season 1's seed was charged
        # at game creation.
        _charge_seed(s)

    # Generate weather starting from the session's current date. /step consumes
    # it from index 0, so the session date and the weather index agree.
    first_field = next(iter(s.field_manager.fields.values()))
    climate_key = first_field.patches[0].config.climate_key
    climates = load_climate_presets(Path("data/climate/presets.yaml"))
    climate = climates.climates[climate_key]
    gen = SyntheticWeatherGenerator(climate, seed=effective_seed)
    s.weather = gen.generate(days, s.current_date).records
    s.day_index = 0
    s.season_active = True

    first_patch = first_field.patches[0]
    tm = GameTurnManager(
        orch=first_patch.orch,
        plan=first_patch.orch.management_plan,
        crop_key=first_patch.config.crop_key,
    )
    tm.phase = SeasonPhase.EXECUTING
    _replace_turn_manager(s, tm)
    _reset_pause_state(s)

    return SeasonStartedResponse(
        season_number=s.run_count + 1,
        start_date=s.current_date.isoformat(),
        season_days=len(s.weather),
        day_number=s.day_index,
    )


@router.get("/games/{game_id}/status", response_model=GameStatusResponse)
def get_status(game_id: str) -> GameStatusResponse:
    """Get current phase, pause events, or season result."""
    s = _get_session(game_id)
    phase = "planning"
    season_result = None

    if s.turn_manager:
        phase = s.turn_manager.phase.value
        if s.turn_manager.result:
            r = s.turn_manager.result
            field_results: dict[str, list[PatchResultResponse]] = {}
            for fid, field in s.field_manager.fields.items():
                field_results[fid] = [
                    PatchResultResponse(
                        patch_idx=i,
                        crop_key=p.config.crop_key,
                        grain_g_m2=p.orch.canopy.state.grain_biomass_g_m2,
                        grain_kg_ha=p.orch.canopy.state.grain_biomass_g_m2 * 10,
                        soil_state=_build_soil_state(p),
                    )
                    for i, p in enumerate(field.patches)
                ]
            from datetime import timedelta

            end = s.current_date
            start = end - timedelta(days=r.total_days)
            season_result = SeasonResultResponse(
                total_days=r.total_days,
                start_date=start.isoformat(),
                end_date=end.isoformat(),
                season_number=s.run_count,
                # Live season count: the result may be recorded at a harvest or
                # at first-patch maturity, before a later alert on another patch.
                pause_count=interrupt_count(s.pause_events),
                field_results=field_results,
            )

    return GameStatusResponse(
        game_id=game_id,
        phase=phase,
        current_day=s.day_index,
        date=s.current_date.isoformat(),
        weather=_last_weather(s),
        balance_credits=s.ledger.balance_credits,
        pause_events=_pause_event_responses(s.pause_events),
        season_result=season_result,
        fields=_field_layouts(s),
        forecast=_first_field_outlook(s),
        action_costs=_bar_quotes(s),
    )


@router.post("/games/{game_id}/revise")
def revise_plan(game_id: str, req: ReviseRequest) -> dict:
    """Mid-season plan adjustment."""
    s = _get_session(game_id)
    if not s.turn_manager:
        raise HTTPException(400, "No active season")
    new_events = [
        ManagementEvent(day=e.day, action=e.action, params=e.params) for e in req.events
    ]
    s.turn_manager.revise_plan(req.from_day, new_events)
    return {"status": "revised", "from_day": req.from_day}


# ---------------------------------------------------------------------------
# Day-by-day game loop (#125)
# ---------------------------------------------------------------------------

_VALID_ACTIONS = {"irrigate", "fertilize", "lime", "plant", "harvest", "tillage"}


# Nutrient element each fertiliser product supplies, mirroring
# ``FullSimulationOrchestrator.apply_fertilizer``: the engine takes the
# application rate as kg of *element* per ha (kg N, kg P or kg S), never kg of
# product, so the price must be per kg of element too (#508).
_FERTILIZER_NUTRIENT: dict[str, str] = {
    "urea": "N",
    "ammonium_nitrate": "N",
    "tsp": "P",
    "gypsum": "S",
    "elemental_s": "S",
}


def fertilizer_price_key(fert_type: str) -> str:
    """Price-table key for a fertiliser type, in credits per kg of nutrient.

    Raises:
        ValueError: If the fertiliser type supplies no known nutrient.
    """
    nutrient = _FERTILIZER_NUTRIENT.get(fert_type)
    if nutrient is None:
        raise ValueError(
            f"Unknown fertilizer type {fert_type!r}; "
            f"choose from {sorted(_FERTILIZER_NUTRIENT)}"
        )
    return f"fertilizer_{fert_type}_per_kg_{nutrient}"


def _seed_cost_per_ha(crop_key: str, prices: PriceTable) -> float:
    """Seed cost in credits per hectare for ``crop_key``.

    Raises:
        ValueError: If the crop has no ``seed_<crop>`` entry. An unpriced input
            is a configuration error, not a free one (#508).
    """
    per_ha = prices.input_costs.get(f"seed_{crop_key}")
    if per_ha is None:
        raise ValueError(
            f"No seed price for crop {crop_key!r} "
            f"(missing input_costs.seed_{crop_key} in data/economy/prices.yaml)"
        )
    return per_ha


def _seed_charge(crop_key: str, area_fraction: float, prices: PriceTable) -> int:
    """Seed credits for sowing ``crop_key`` on one patch (#525).

    Seed is priced per ha (ADR-003) and the field is modelled as 1 ha, so a
    patch sows ``area_fraction`` ha, rounded per patch (``round``, half-even).
    The creation-time charge and the ``plant`` action share it, so cannot drift.
    """
    return int(round(_seed_cost_per_ha(crop_key, prices) * area_fraction))


def _compute_action_cost(
    action: str,
    params: dict,
    prices: PriceTable,
    area_fractions: Sequence[float] = (1.0,),
) -> int:
    """Compute action cost from PriceTable (data/economy/prices.yaml).

    ``area_fractions`` are the targeted patches' shares of the 1 ha field. Only
    ``plant`` reads them, charging ``_seed_charge`` per patch sown (#525); the
    other inputs always act field-wide, so they price per ha × 1 ha.

    Raises:
        ValueError: If a fertiliser type or crop has no price entry. There is no
            fallback price: an unpriced input used to cost 1 cr/kg, which made
            sulfur effectively free (#508).
    """
    if action == "irrigate":
        per_mm = prices.input_costs.get("irrigation_per_mm", 2)
        return int(per_mm * params.get("amount_mm", 20))
    if action == "fertilize":
        labor = prices.input_costs.get("labor_per_action", 50)
        fert_type = str(params.get("type", "urea"))
        key = fertilizer_price_key(fert_type)
        if key not in prices.input_costs:
            raise ValueError(
                f"No price for fertilizer type {fert_type!r} "
                f"(missing input_costs.{key} in data/economy/prices.yaml)"
            )
        # `amount` is kg of nutrient element per ha, matching the engine.
        amount = params.get("amount_kg_ha", 50)
        return int(labor + prices.input_costs[key] * amount)
    if action == "lime":
        # Lime is the first input priced below 1 credit/kg, so the per-kg
        # price and the product must stay float until the final rounding —
        # an int cast on ``per_kg`` would silently zero the amendment (#465).
        amount_lime = float(params.get("amount_kg_ha", 0.0))
        if amount_lime <= 0.0:
            return 0
        labor_lime = float(prices.input_costs.get("labor_per_action", 50))
        per_kg_lime = float(prices.input_costs.get("amendment_lime_per_kg", 0.075))
        # Round half up, matching LimePicker.cost_for in the Godot client.
        return int(labor_lime + per_kg_lime * amount_lime + 0.5)
    if action == "plant":
        crop_key = str(params.get("crop_key", "maize"))
        return sum(_seed_charge(crop_key, a, prices) for a in area_fractions)
    if action == "harvest":
        return int(prices.input_costs.get("labor_per_action", 50))
    if action == "tillage":
        return int(prices.input_costs.get("labor_per_action", 50))
    return 0


def _action_cost_or_400(
    action: str, params: dict, prices: PriceTable, targets: Sequence[Patch]
) -> int:
    """``_compute_action_cost`` for an API route, with pricing errors as a 400.

    An unpriced fertiliser or crop raises rather than silently costing 1 cr/kg;
    surface it as a 400 rather than a 500 (#508). Shared by ``/action`` and
    ``/action/preview`` so the two cannot drift; both pass the patches the
    action targets, which a ``plant`` is priced by (#525).

    Raises:
        HTTPException: 400 naming the missing price key.
    """
    area_fractions = [p.config.area_fraction for p in targets]
    try:
        return _compute_action_cost(action, params, prices, area_fractions)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


def _validate_lime_params(field: Field, params: dict) -> int:
    """Validate a lime request's target layer and return it (#465).

    Raises:
        HTTPException: 422 when ``layer`` is not an integer inside the
            profile's layer range, naming the valid range.
    """
    raw_layer = params.get("layer", 0)
    try:
        layer = int(raw_layer)
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            422, f"layer must be an integer, got {raw_layer!r}"
        ) from exc
    n_layers = min(len(p.orch.profile.layers) for p in field.patches)
    if not (0 <= layer < n_layers):
        raise HTTPException(
            422, f"layer {layer} out of range; valid range is [0, {n_layers})"
        )
    return layer


def _target_patches(field: Field, patch_idx: int) -> list[Patch]:
    """Patches a plant or harvest targets (#359, #525).

    A ``patch_idx >= 0`` that is in range targets that single patch; a negative
    index (the default when the request omits ``patch_idx``) targets every patch
    in the field. An out-of-range index targets nothing, so the caller's
    standing-crop guard turns the action into a no-op rather than harvesting the
    wrong patch.
    """
    if patch_idx < 0:
        return list(field.patches)
    if patch_idx < len(field.patches):
        return [field.patches[patch_idx]]
    return []


def _field_has_standing_crop(field: Field, patch_idx: int = -1) -> bool:
    """True if any targeted patch still has a crop planted (non-empty ``crop_key``).

    Harvest clears ``crop_key`` to ``""`` on the targeted patch(es), so a bare
    (already harvested or never planted) target has no standing crop and
    re-harvesting it must be a no-op (#341). When ``patch_idx`` is given, only
    that patch is considered, so harvesting patch B never fires on the crop
    still standing on patch A (#359).
    """
    return any(patch.config.crop_key for patch in _target_patches(field, patch_idx))


def _harvest_product(crop_key: str, climate_key: str) -> HarvestProduct:
    """Sold product and its dry-matter fraction for ``crop_key`` (#448).

    Looked up by key because harvest clears the orchestrator's current crop
    before settlement. Grain crops carry the default (grain, 1.0).
    """
    if not crop_key:
        return GRAIN_PRODUCT
    crops = load_crop_presets(Path("data/crops/presets.yaml"))
    return crops.get_preset(crop_key, climate_key).harvest_product


def _sold_kg_ha(dry_g_m2: float, product: HarvestProduct) -> float:
    """Sold (fresh) kg/ha from harvested dry g/m² (ADR-003, #448)."""
    return dry_g_m2 * 10.0 / product.dry_matter_fraction


def _harvest_action(
    s: GameSession, field: Field, prices: PriceTable, patch_idx: int = -1
) -> tuple[float, int, int, HarvestProduct, HarvestSettlement]:
    """Harvest the targeted patch(es) and settle season economics.

    ``patch_idx`` selects a single patch; the default (-1) harvests the whole
    field (#359). Finalizes each targeted crop via the domain layer
    (``Patch.harvest`` → ``orch.harvest``: appends crop history, applies any
    legume N credit, resets ``_current_crop``), settles revenue against the
    harvested grain (``EconomicLedger.settle_season``), records a
    ``SeasonResult`` so ``GET /report`` succeeds mid-season, and leaves the
    targeted patch(es) bare: each is reset crop-free exactly as
    ``harvest(); Patch.reset_crop(None)`` would (#538). Non-targeted patches are
    left standing.

    Returns ``(grain_g_m2, revenue_credits, profit_credits, product,
    settlement)``; the settlement is built from the very values passed to
    ``settle_season`` and its revenue is the ledger delta (#631).
    """
    from agrogame.game.turn import SeasonResult

    # The no-op guard rejects an empty/bare target before we are called, so
    # `targets` is guaranteed non-empty here.
    targets = _target_patches(field, patch_idx)

    # Area actually harvested. The field is modelled as 1 ha with patch
    # `area_fraction`s summing to 1.0, so a full-field harvest settles 1.0 ha
    # while a single patch settles only its fractional share. Without this, a
    # single patch's grain *density* was settled as a full hectare, so one patch
    # could out-earn the whole field (#359 review).
    area_ha = sum(p.config.area_fraction for p in targets)

    # Area-weighted mean grain, captured before harvest resets state. Weighting
    # by area_fraction makes a full-field harvest settle exactly the sum of the
    # per-patch harvests for *any* area distribution — not just equal-area
    # patches (ADR-003): grain_g_m2 * area_ha == Σ(grain_i * area_fraction_i).
    # For a single patch this reduces to that patch's grain density.
    grain_g_m2 = (
        sum(
            p.orch.canopy.state.grain_biomass_g_m2 * p.config.area_fraction
            for p in targets
        )
        / area_ha
    )
    crop_key = targets[0].config.crop_key
    product = _harvest_product(crop_key, targets[0].config.climate_key)

    # Finalize each targeted crop in the domain layer (history + N fixation
    # credit + _current_crop reset). Only the requested patch(es) are finalized,
    # so a multi-patch field leaves the non-targeted patches standing (#359).
    for patch in targets:
        patch.harvest()

    # Accrue season economics for this harvest — revenue from the harvested
    # grain, scaled to the harvested area (ADR-003 per-patch accrual). Settlement
    # is additive, and "settle exactly once per patch" is enforced by the
    # cleared-crop guard below (a harvested patch has crop_key="" so it cannot be
    # re-harvested and is skipped by the end-of-season standing-grain settle),
    # not by a per-season boolean. Staggered per-patch harvests therefore each
    # credit their own share; full-field harvest (patch_idx=-1) settles the whole
    # field in one call.
    revenue_before = s.ledger.season_revenue
    profit = s.ledger.settle_season(
        grain_g_m2,
        crop_key,
        prices,
        quarter=_quarter_of(s.current_date),
        area_ha=area_ha,
        dry_matter_fraction=product.dry_matter_fraction,
    )
    revenue = s.ledger.season_revenue - revenue_before
    s.season_settled = True
    quarter = _quarter_of(s.current_date)
    # An unpriced (e.g. bare targets[0]) crop settles at 0, as get_crop_price does.
    cp = prices.crop_prices.get(crop_key)
    base_price = cp.base_credits_per_kg if cp is not None else 0.0
    multiplier = prices.seasonal_multiplier(crop_key, quarter)
    sold_ha = _sold_kg_ha(grain_g_m2, product)
    settlement = HarvestSettlement(
        crop_key=crop_key,
        product=product.name,
        patch_indices=[
            i for i, p in enumerate(field.patches) if any(p is t for t in targets)
        ],
        area_ha=round(area_ha, 3),
        dry_kg_ha=round(grain_g_m2 * 10.0, 1),
        dry_matter_fraction=round(product.dry_matter_fraction, 4),
        sold_kg_ha=round(sold_ha, 1),
        sold_kg=round(sold_ha * area_ha, 1),
        quarter=quarter,
        base_credits_per_kg=base_price,
        seasonal_multiplier=multiplier,
        price_credits_per_kg=round(base_price * multiplier, 4),
        revenue_credits=revenue,
    )

    # Record a SeasonResult so GET /report works in the day-by-day loop.
    if not s.turn_manager:
        s.turn_manager = GameTurnManager(orch=targets[0].orch, crop_key=crop_key)
    s.turn_manager.current_day = s.day_index
    s.turn_manager.result = SeasonResult(
        total_days=s.day_index,
        grain_g_m2=grain_g_m2,
        grain_kg_ha=grain_g_m2 * 10.0,
        pause_count=interrupt_count(s.pause_events),
        crop_key=crop_key,
    )

    # Leave the harvested patch bare. Capture per-patch grain + crop first so
    # GET /report keeps the per-patch/GYGA breakdown after harvest (#341). Then
    # reset the plant graph crop-free through the engine's canonical path, as
    # the season reset does for a bare patch (#392): zeroing grain and LAI left
    # the harvested crop's roots, phenology and uptake running (#538).
    # Patch.reset_crop re-wires the recorder to the rebuilt bus (#402), and
    # with None leaves the patch fallow with crop_key "" (#542).
    for patch in targets:
        patch.harvested_grain_g_m2 = patch.orch.canopy.state.grain_biomass_g_m2
        patch.harvested_crop_key = patch.config.crop_key
        patch.reset_crop(None)

    return grain_g_m2, revenue, profit, product, settlement


def _settle_standing_grain(
    s: GameSession, field: Field, prices: PriceTable, crop_key: str
) -> None:
    """Settle any still-standing (un-harvested) grain on ``field`` exactly once.

    End-of-season path (called from ``GET /report``). Patches already harvested
    per-patch carry ``crop_key=""`` and were settled at harvest time, so they are
    skipped here — no double counting (ADR-003). Settlement is area-weighted and
    accrues onto the ledger's running season total. Grain is zeroed after
    settling (harvested off), so a repeated ``/report`` settles nothing — this
    gives idempotency off standing-crop state rather than a per-season boolean.
    """
    standing = [p for p in field.patches if p.config.crop_key]
    if not standing:
        return
    total_area = sum(p.config.area_fraction for p in standing)
    grain_g_m2 = (
        sum(
            p.orch.canopy.state.grain_biomass_g_m2 * p.config.area_fraction
            for p in standing
        )
        / total_area
    )
    product = _harvest_product(crop_key, standing[0].config.climate_key)
    s.ledger.settle_season(
        grain_g_m2,
        crop_key,
        prices,
        quarter=_quarter_of(s.current_date),
        area_ha=total_area,
        dry_matter_fraction=product.dry_matter_fraction,
    )
    s.season_settled = True
    for p in standing:
        # Capture harvested grain so the per-patch report survives the grain
        # being zeroed (#341); keep crop_key so the next season's crop reset
        # still has a preset to plant.
        p.harvested_grain_g_m2 = p.orch.canopy.state.grain_biomass_g_m2
        p.harvested_crop_key = p.config.crop_key
        p.orch.canopy.state.grain_biomass_g_m2 = 0.0


def _ensure_weather(s: GameSession, seed: int = 42) -> None:
    """Generate weather for the session if not yet generated.

    An exhausted series is left alone: only ``/step`` may turn a finished season
    into a new one (``_reset_session_for_new_season`` empties the series first).
    Refilling it here let the read-only ``/forecast`` leave ``day_index`` deep
    inside a fresh series whose length differed from the finished one, so the
    next ``/step`` played a record months ahead of the session date (#487).
    """
    if s.weather:
        return
    s.weather = _generated_weather(s, seed)
    s.season_active = True
    _maybe_inject_stress_weather(s)


def _generated_weather(s: GameSession, seed: int = 42) -> list[WeatherRecord]:
    """The season series ``_ensure_weather`` stores, without storing it (#714).

    Pure: it reads the session and returns a new list, so a read-only route can
    preview the season before the game's first ``/step`` without pinning its
    seed. The generator owns its ``random.Random`` instances, so no global RNG
    stream is consumed. The debug stress injection is left to
    ``_ensure_weather``: it starts at day 10, beyond a day-0 preview's 5 days.
    """
    first_field = next(iter(s.field_manager.fields.values()))
    climate_key = first_field.patches[0].config.climate_key
    climates = load_climate_presets(Path("data/climate/presets.yaml"))
    climate = climates.climates[climate_key]
    effective_seed = seed + s.run_count
    gen = SyntheticWeatherGenerator(climate, seed=effective_seed)
    return gen.generate(s.season_days, s.current_date).records


def _maybe_force_saturation(s: GameSession, rec: WeatherRecord) -> None:
    """Force soil saturation on heavy-rain stress days for redox validation.

    Only active when AGROGAME_STRESS_WEATHER is set. Sets theta to
    saturation so the redox phase computes low Eh values.
    """
    import os

    if not os.environ.get("AGROGAME_STRESS_WEATHER"):
        return
    # Force saturation on all stress weather days (precip >= 50mm)
    if (rec.precip_mm or 0.0) < 40.0:
        return
    for fld in s.field_manager.fields.values():
        for p in fld.patches:
            for i, ly in enumerate(p.orch.profile.layers):
                p.orch.water_state.theta[i] = ly.saturation


def _maybe_inject_stress_weather(s: GameSession) -> None:
    """Inject extreme weather for debug stress testing.

    When debug/stress_weather is enabled, overwrite specific days with
    frost, heat wave, and heavy rain events for visual validation.
    """
    import os
    from dataclasses import replace

    if not os.environ.get("AGROGAME_STRESS_WEATHER"):
        return
    for i, rec in enumerate(s.weather):
        if i < 10:
            continue
        # Cycle: frost, heat, heavy rain (waterlogging)
        phase = i % 3
        if phase == 0:
            s.weather[i] = replace(rec, tmin_c=-5.0, tmax_c=2.0, precip_mm=80.0)
        elif phase == 1:
            s.weather[i] = replace(rec, tmin_c=25.0, tmax_c=40.0, precip_mm=80.0)
        else:
            # All remaining days: heavy rain for persistent waterlogging
            s.weather[i] = replace(rec, precip_mm=80.0)


def _reported_stage(p: Patch) -> tuple[str, float]:
    """Phenology stage name and DVS reported to the client for ``p``.

    A bare patch has no plant, so no stage: ``""`` and DVS 0.0, read from the
    engine's ``is_fallow`` (#542). The client maps an unknown stage to 0 (bare).
    """
    if p.orch.is_fallow:
        return "", 0.0
    phen = p.orch.phenology
    return phen.state.stage.value, round(phen.development_stage(), 3)


def _growth_vs_potential(p: Patch) -> float | None:
    """Actual over potential shoot biomass (#660); None if fallow or no potential."""
    potential = p.orch.potential_canopy
    if potential is None or potential.state.biomass_g_m2 <= 0.0:
        return None
    return round(p.orch.canopy.state.biomass_g_m2 / potential.state.biomass_g_m2, 3)


def _root_zone_water_fraction(p: Patch, theta: list[float]) -> float:
    """Available over total available water in the root zone (#660, FAO-56 Eq. 82).

    The root depth is floored at the top layer's thickness, so a bare or
    seedling patch reads its topsoil. Uncapped: a profile wetter than field
    capacity reads above 1.
    """
    layers = p.orch.profile.layers
    depths = [ly.depth_cm for ly in layers]
    available, taw = root_zone_water_mm(
        theta,
        depths,
        [ly.field_capacity for ly in layers],
        [ly.wilting_point for ly in layers],
        max(p.orch.root_state.current_depth_cm, depths[0]),
    )
    return round(available / taw, 3) if taw > 0.0 else 0.0


def _depletion_fraction_p(p: Patch) -> float | None:
    """The crop's FAO-56 Table 22 p (#660); None on a fallow patch."""
    if p.orch.is_fallow:
        return None
    crops = load_crop_presets(Path("data/crops/presets.yaml"))
    preset = crops.get_preset(p.config.crop_key, p.config.climate_key)
    return preset.depletion_fraction_p


def _day_weather(s: GameSession, rec: WeatherRecord) -> DayWeatherResponse:
    """A stepped day's weather as ``/step`` and ``GET /games`` report it."""
    return DayWeatherResponse(
        date=rec.day.isoformat() if rec.day else s.current_date.isoformat(),
        tmin_c=round(rec.tmin_c, 1),
        tmax_c=round(rec.tmax_c, 1),
        rain_mm=round(rec.precip_mm or 0.0, 1),
    )


def _last_weather(s: GameSession) -> DayWeatherResponse | None:
    """The last stepped day's weather; None before a season's first step (#701)."""
    if 0 < s.day_index <= len(s.weather):
        return _day_weather(s, s.weather[s.day_index - 1])
    return None


def _patch_day_fields(i: int, p: Patch) -> dict[str, Any]:
    """One patch's ``PatchDayResponse`` members, for ``/step`` and the layout (#701)."""
    snap = p.orch.snapshot_soil()
    theta_top = snap.water_theta[0] if snap.water_theta else 0.0
    crop_stage, dev_stage = _reported_stage(p)
    return {
        "patch_idx": i,
        "crop_key": p.config.crop_key,
        "crop_stage": crop_stage,
        "dev_stage": dev_stage,
        "grain_g_m2": round(p.orch.canopy.state.grain_biomass_g_m2, 1),
        "root_depth_cm": round(p.orch.root_state.current_depth_cm, 1),
        "lai": round(p.orch.canopy.state.lai, 2),
        "soil_theta_surface": round(theta_top, 4),
        "som_total_c_g_m2": round(_som_total_g_m2(snap), 1),
        # Growth water factor (running-mean Ta/Tp x VPD RUE factor), not Ks
        "water_stress": round(p.orch.canopy.state.last_water_stress, 2),
        "growth_vs_potential": _growth_vs_potential(p),
        "root_zone_water_fraction": _root_zone_water_fraction(
            p, list(snap.water_theta)
        ),
        "depletion_fraction_p": _depletion_fraction_p(p),
        "soil_state": _build_soil_state(p),
        "events": _serialize_events(p),
    }


def _build_day_result(s: GameSession, rec: WeatherRecord) -> DayResultResponse:
    """Build the per-day response with weather, crop, and soil state."""

    patches = {
        fid: [
            PatchDayResponse(**_patch_day_fields(i, p))
            for i, p in enumerate(fld.patches)
        ]
        for fid, fld in s.field_manager.fields.items()
    }
    # Check if crop reached maturity
    first_field = next(iter(s.field_manager.fields.values()))
    from agrogame.soil.phenology.types import PhenologyStage

    mature = (
        first_field.patches[0].orch.phenology.state.stage == PhenologyStage.MATURITY
    )
    season_done = mature or s.day_index >= len(s.weather)

    return DayResultResponse(
        day_number=s.day_index,
        date=s.current_date.isoformat(),
        weather=_day_weather(s, rec),
        patches=patches,
        season_complete=season_done,
        balance_credits=s.ledger.balance_credits,
    )


def _replace_turn_manager(s: GameSession, tm: GameTurnManager | None) -> None:
    """Retire the session's current turn manager, then install ``tm`` (#486).

    Since #470 the manager holds no bus subscription, so ``close()`` releases
    nothing; every replacement still goes through this one retirement point.
    """
    if s.turn_manager is not None and s.turn_manager is not tm:
        s.turn_manager.close()
    s.turn_manager = tm


def _reset_session_for_new_season(s: GameSession) -> None:
    """Reset session state when /step is called after a finished season."""
    s.weather = []
    s.day_index = 0
    _reset_all_crops(s)
    s.run_count += 1
    s.season_settled = False
    s.ledger.reset_season()
    # Seed for the replanted crop, after the reset so it lands in the new
    # season's costs (#508).
    _charge_seed(s)
    _replace_turn_manager(s, None)
    _reset_pause_state(s)


def _build_daily_snapshot(
    fid: str,
    pi: int,
    p: Patch,
    rec: WeatherRecord,
    day_num: int,
    day_date: str,
) -> DailySnapshot:
    """Build one DailySnapshot for a patch from its current orchestrator state."""
    snap = p.orch.snapshot_soil()
    n_total = sum(snap.n_no3) + sum(snap.n_nh4)
    theta_top = snap.water_theta[0] if snap.water_theta else 0.0
    pore_macro = (snap.pore_network or {}).get("macro", [])
    ksat_day = _dynamic_ksat_mm_day(p)
    crop_stage, dev_stage = _reported_stage(p)
    return DailySnapshot(
        day_number=day_num,
        date=day_date,
        field_id=fid,
        patch_idx=pi,
        crop_stage=crop_stage,
        dev_stage=dev_stage,
        root_depth_cm=round(p.orch.root_state.current_depth_cm, 1),
        lai=round(p.orch.canopy.state.lai, 2),
        grain_g_m2=round(p.orch.canopy.state.grain_biomass_g_m2, 1),
        water_stress=round(p.orch.canopy.state.last_water_stress, 2),
        soil_theta_surface=round(theta_top, 4),
        root_zone_water_fraction=_root_zone_water_fraction(p, list(snap.water_theta)),
        n_available_total=round(n_total, 1),
        plant_n_nni=round(p.orch.plant_n_nni, 2),
        plant_n_stock_kg_ha=round(p.orch.plant_n_stock_kg_ha, 1),
        redox_eh_surface=(round(snap.redox_eh[0], 1) if snap.redox_eh else 400.0),
        fe_available_surface=(
            round(snap.micro_fe_avail[0], 2) if snap.micro_fe_avail else 10.0
        ),
        zn_available_surface=(
            round(snap.micro_zn_avail[0], 3) if snap.micro_zn_avail else 1.2
        ),
        mn_available_surface=(
            round(snap.micro_mn_avail[0], 2) if snap.micro_mn_avail else 18.0
        ),
        agg_mwd_surface=(
            round(
                snap.agg_micro[0] * 0.01
                + snap.agg_meso[0] * 0.135
                + snap.agg_macro[0] * 2.0,
                3,
            )
            if snap.agg_macro
            else 0.55
        ),
        pore_macro_frac_surface=(round(pore_macro[0], 4) if pore_macro else 0.0),
        ksat_surface=(ksat_day[0] if ksat_day else 0.0),
        rain_mm=round(rec.precip_mm or 0.0, 1),
        events=_serialize_events(p),
    )


def _run_day_step(
    s: GameSession, idx: int, rec: WeatherRecord
) -> tuple[list[DailySnapshot], list[PauseEvent]]:
    """Run one day's simulation step; return per-patch snapshots and new alerts.

    Pause detection runs here, after the day, over every field and patch
    (#470). It only reads each patch's day record, so it cannot alter the
    simulation. Frost looks at tomorrow's minimum temperature, when there is
    a tomorrow in this season's weather.
    """
    from agrogame.soil.water.types import DailyDrivers as _DD

    for fld in s.field_manager.fields.values():
        for p in fld.patches:
            p.recorder.clear()
            p.recorder.set_day(idx)
    drivers = _DD(rainfall_mm=rec.precip_mm or 0.0)
    # Debug: force saturation before step so redox sees high WFPS
    _maybe_force_saturation(s, rec)
    s.field_manager.step_day(
        drivers=drivers,
        tmin_c=rec.tmin_c,
        tmax_c=rec.tmax_c,
        shortwave_mj_m2=rec.shortwave_mj_m2 or 12.0,
        sim_date=rec.day,
    )
    day_num = idx + 1
    day_date = str(rec.day) if rec.day else ""
    snapshots = []
    for fid, fld in s.field_manager.fields.items():
        for pi, p in enumerate(fld.patches):
            snapshots.append(_build_daily_snapshot(fid, pi, p, rec, day_num, day_date))
    return snapshots, _detect_pauses(s, idx, day_num)


def _detect_pauses(s: GameSession, idx: int, day_num: int) -> list[PauseEvent]:
    """Run the session's detector after day ``idx``; log and return new alerts."""
    if s.pause_detector is None:
        return []
    tomorrow = s.weather[idx + 1].tmin_c if idx + 1 < len(s.weather) else None
    fired = s.pause_detector.observe_fields(day_num, s.field_manager.fields, tomorrow)
    s.pause_events.extend(fired)
    return fired


def _finalize_season(s: GameSession) -> None:
    """Create SeasonResult so /report works after season completion."""
    from agrogame.game.turn import SeasonResult

    first_field = next(iter(s.field_manager.fields.values()))
    first_patch = first_field.patches[0]
    grain = first_patch.orch.canopy.state.grain_biomass_g_m2
    if not s.turn_manager:
        s.turn_manager = GameTurnManager(
            orch=first_patch.orch, crop_key=first_patch.config.crop_key
        )
    s.turn_manager.current_day = s.day_index
    s.turn_manager.phase = SeasonPhase.SETTLING
    s.turn_manager.result = SeasonResult(
        total_days=s.day_index,
        grain_g_m2=grain,
        grain_kg_ha=grain * 10.0,
        pause_count=interrupt_count(s.pause_events),
        crop_key=first_patch.config.crop_key,
    )
    s.run_count += 1


@dataclass
class _StepRun:
    """Outcome of one ``/step`` call's day loop."""

    last_rec: WeatherRecord
    snapshots: list[DailySnapshot]
    fired: list[PauseEvent]
    stepped: int = 0
    stopped: bool = False


def _step_days_loop(s: GameSession, steps: int, stop_on_pause: bool) -> _StepRun:
    """Step up to ``steps`` days from ``s.day_index``, stopping on an interrupt
    after the day it fires when ``stop_on_pause`` is set (#470)."""
    run = _StepRun(last_rec=s.weather[s.day_index], snapshots=[], fired=[])
    for idx in range(s.day_index, s.day_index + steps):
        run.last_rec = s.weather[idx]
        day_snapshots, day_fired = _run_day_step(s, idx, run.last_rec)
        run.snapshots.extend(day_snapshots)
        run.fired.extend(day_fired)
        run.stepped += 1
        if stop_on_pause and any(e.interrupt for e in day_fired):
            run.stopped = True
            break
    return run


@router.post("/games/{game_id}/step", response_model=DayResultResponse)
def step_days(
    game_id: str, days: int = 1, seed: int = 42, stop_on_pause: bool = False
) -> DayResultResponse:
    """Advance the simulation by N days.

    Alerts raised on the stepped days are returned in ``pause_events``. With
    ``stop_on_pause=true`` the call stops after the first day on which an
    interrupting pause fires and reports the unstepped remainder in
    ``days_remaining`` (#470). Without it, all N days are stepped as before.
    """
    from datetime import timedelta

    s = _get_session(game_id)
    if not s.field_manager.fields:
        raise HTTPException(400, "No fields configured")
    # A finished season's weather is exhausted: start a new season.
    if s.weather and s.day_index >= len(s.weather):
        _reset_session_for_new_season(s)
    _ensure_weather(s, seed)

    steps = min(days, len(s.weather) - s.day_index)
    if steps <= 0:
        raise HTTPException(400, "Season complete — no more days to simulate")

    run = _step_days_loop(s, steps, stop_on_pause)
    s.day_index += run.stepped
    s.current_date = s.current_date + timedelta(days=run.stepped)

    result = _build_day_result(s, run.last_rec)
    result.daily_snapshots = run.snapshots
    result.pause_events = _pause_event_responses(run.fired)
    result.days_stepped = run.stepped
    result.days_remaining = steps - run.stepped
    result.stopped_on_pause = run.stopped

    if result.season_complete and (not s.turn_manager or not s.turn_manager.result):
        _finalize_season(s)

    return result


def _validated_patch_idx(field: Field, req: ActionRequest) -> int:
    """The action's ``patch_idx``, validated at the API boundary.

    A malformed value is a clean 422 rather than an unhandled
    ValueError/TypeError (500). A ``plant`` or ``harvest`` aimed past the
    field's last patch is a 400, raised before any cost is recorded: plant used
    to charge seed and plant nothing (#516). A negative index, the default,
    still means every patch.
    """
    raw_patch_idx = req.params.get("patch_idx", -1)
    try:
        patch_idx = int(raw_patch_idx)
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            422, f"patch_idx must be an integer, got {raw_patch_idx!r}"
        ) from exc
    n_patches = len(field.patches)
    if req.action in ("plant", "harvest") and patch_idx >= n_patches:
        raise HTTPException(
            400,
            f"patch_idx {patch_idx} out of range; field "
            f"{req.field_id!r} has {n_patches} patch(es)",
        )
    return patch_idx


@router.post("/games/{game_id}/action", response_model=ActionResponse)
def execute_action(game_id: str, req: ActionRequest) -> ActionResponse:
    """Execute an immediate management action on the current day."""
    s = _get_session(game_id)
    if req.field_id not in s.field_manager.fields:
        raise HTTPException(404, f"Field {req.field_id} not found")
    if req.action not in _VALID_ACTIONS:
        raise HTTPException(400, f"Unknown action: {req.action}")

    field = s.field_manager.fields[req.field_id]

    # Plant and harvest target one patch (or the whole field if no patch_idx);
    # plant is priced by the same targets it sows (#525).
    patch_idx = _validated_patch_idx(field, req)
    targets = _target_patches(field, patch_idx)

    # Lime: validate the target layer before charging, and treat a
    # non-positive rate as a free no-op (#465).
    lime_layer: int = 0
    if req.action == "lime":
        lime_layer = _validate_lime_params(field, req.params)
        if float(req.params.get("amount_kg_ha", 0.0)) <= 0.0:
            return ActionResponse(
                status="no-op",
                action=req.action,
                cost_credits=0,
                balance_credits=s.ledger.balance_credits,
                day_number=s.day_index,
            )

    # Guard: harvesting a bare target is a no-op — no charge,
    # no result clobber (#341). The frontend gates the UI path, but the backend
    # must be safe too. Scoped to the requested patch so a multi-patch field
    # only no-ops when that patch is bare (#359).
    if req.action == "harvest" and not _field_has_standing_crop(field, patch_idx):
        return ActionResponse(
            status="no-op",
            action=req.action,
            cost_credits=0,
            balance_credits=s.ledger.balance_credits,
            day_number=s.day_index,
            date=s.current_date.isoformat(),
        )

    from agrogame.game.economy import PriceTable

    prices = PriceTable.load()
    cost = _action_cost_or_400(req.action, req.params, prices, targets)

    if s.ledger.balance_credits < cost:
        raise HTTPException(
            400, f"Insufficient credits: need {cost}, have {s.ledger.balance_credits}"
        )

    s.ledger.record_cost(s.day_index, req.action, f"{req.action} {req.params}", cost)

    # Apply action
    grain_g_m2 = 0.0
    revenue_credits = 0
    profit_credits = 0
    harvest_product = ""
    sold_kg_ha = 0.0
    settlements: list[HarvestSettlement] = []
    if req.action == "harvest":
        (
            grain_g_m2,
            revenue_credits,
            profit_credits,
            product,
            settlement,
        ) = _harvest_action(s, field, prices, patch_idx)
        settlements.append(settlement)
        harvest_product = product.name
        sold_kg_ha = round(_sold_kg_ha(grain_g_m2, product), 1)
    elif req.action == "plant":
        # Sow exactly the patches the seed charge was priced on (#525).
        crop_key = req.params.get("crop_key", "maize")
        crops = load_crop_presets(Path("data/crops/presets.yaml"))
        for patch in targets:
            climate_key = patch.config.climate_key
            preset = crops.get_preset(crop_key, climate_key)
            # reset_crop clears the event bus; Patch.reset_crop re-subscribes
            # the recorder so new-crop events are captured (#402).
            patch.reset_crop(preset)
            # Clear any prior-season harvested yield so /report reflects the
            # freshly planted crop, not the last harvest (#341).
            patch.harvested_grain_g_m2 = None
            patch.harvested_crop_key = None
            patch.config = PatchConfig(
                soil_profile_key=patch.config.soil_profile_key,
                crop_key=crop_key,
                climate_key=climate_key,
                area_fraction=patch.config.area_fraction,
            )
    else:
        for patch in field.patches:
            if req.action == "irrigate":
                patch.orch.apply_irrigation(req.params.get("amount_mm", 20.0))
            elif req.action == "fertilize":
                patch.orch.apply_fertilizer(
                    req.params.get("type", "urea"),
                    req.params.get("amount_kg_ha", 50.0),
                )
            elif req.action == "lime":
                patch.orch.apply_lime(
                    float(req.params.get("amount_kg_ha", 0.0)), lime_layer
                )
            elif req.action == "tillage":
                intensity = float(req.params.get("intensity", 0.5))
                if not (0.0 <= intensity <= 1.0):
                    raise HTTPException(
                        400,
                        f"Tillage intensity must be 0.0–1.0, got {intensity}",
                    )
                patch.orch.apply_tillage(intensity)

    return ActionResponse(
        status="executed",
        action=req.action,
        cost_credits=cost,
        balance_credits=s.ledger.balance_credits,
        day_number=s.day_index,
        date=s.current_date.isoformat(),
        settlements=settlements,
        grain_g_m2=round(grain_g_m2, 1),
        revenue_credits=revenue_credits,
        profit_credits=profit_credits,
        harvest_product=harvest_product,
        sold_kg_ha=sold_kg_ha,
    )


@router.post("/games/{game_id}/action/preview", response_model=ActionPreviewResponse)
def preview_action(game_id: str, req: ActionRequest) -> ActionPreviewResponse:
    """Preview an action's cost without executing it (#318).

    Uses the same ``_compute_action_cost`` as ``/action`` so the frontend
    cost preview cannot drift from the ledger deduction (single source of
    truth). Returns whether the current balance covers the cost. ``patch_idx``
    is validated and resolved to targets as on ``/action``, so a ``plant``
    previews the seed for the patches it would sow (#525).
    """
    s = _get_session(game_id)
    if req.field_id not in s.field_manager.fields:
        raise HTTPException(404, f"Field {req.field_id} not found")
    if req.action not in _VALID_ACTIONS:
        raise HTTPException(400, f"Unknown action: {req.action}")

    field = s.field_manager.fields[req.field_id]
    targets = _target_patches(field, _validated_patch_idx(field, req))
    if req.action == "lime":
        _validate_lime_params(field, req.params)

    return _preview(s, req.action, req.params, targets, PriceTable.load())


def _preview(
    s: GameSession,
    action: str,
    params: dict,
    targets: Sequence[Patch],
    prices: PriceTable,
) -> ActionPreviewResponse:
    """The cost of a validated action on ``targets`` against the balance.

    The one builder behind ``/action/preview`` and the load replies' bar
    quotes (#717), so a load prices the bar exactly as a step's previews do.
    """
    cost = _action_cost_or_400(action, params, prices, targets)
    return ActionPreviewResponse(
        action=action,
        cost_credits=cost,
        balance_credits=s.ledger.balance_credits,
        affordable=s.ledger.balance_credits >= cost,
    )


# The action bar's priced buttons and the exact params the client previews them
# with (game/scripts/action_previews.gd: ACTIONS and params_for, which take the
# cheapest FertilizerPicker and LimePicker tiers). Pinned on both sides by
# tests/test_game_load_action_costs.py and game/tests/unit/test_action_previews.gd
# (#717).
BAR_QUOTE_PARAMS: dict[str, dict] = {
    "irrigate": {"amount_mm": 20},
    "fertilize": {"type": "urea", "amount_kg_ha": 25.0},
    "tillage": {"intensity": 0.8},
    "lime": {"amount_kg_ha": 1000.0, "layer": 0},
}


def _bar_quotes(s: GameSession) -> dict[str, ActionPreviewResponse]:
    """The bar's four ``/action/preview`` replies on the first field (#717).

    The first field in creation order is the one the client makes active on
    load. A read: it prices and changes nothing.
    """
    field = next(iter(s.field_manager.fields.values()))
    prices = PriceTable.load()
    return {
        action: _preview(s, action, params, field.patches, prices)
        for action, params in BAR_QUOTE_PARAMS.items()
    }


@dataclass(frozen=True)
class _ProjectionInputs:
    """Anchor-day inputs to ``project_soil_forecast``, named as its keywords.

    (#318/#353/#366/#383/#689.) The water bucket is the root zone floored at
    layer 0, as the Root zone gauge reads it; the mineral-N zone is the unfloored
    root zone, deepening from the anchor depth. The N fluxes are the engine's own
    on the anchor day. The elongation factor is the engine's constant, not a
    per-patch value: it no longer reads aggregate structure (ADR-021, #526).
    """

    available_water_mm: float
    total_available_water_mm: float
    topsoil_available_mm: float
    topsoil_capacity_mm: float
    topsoil_root_fraction: float
    cumulative_evap_mm: float
    residue_cover_fraction: float
    curve_number: int
    depletion_fraction_p: float | None
    mineral_n_kg_ha: float
    lai: float
    som_mineralization_kg_ha_day: float
    anchor_temp_c: float | None
    plant_n_uptake_kg_ha_day: float
    no3_share: float
    root_zone_fc_mm: float
    n_no3_by_layer: list[float]
    n_nh4_by_layer: list[float]
    layer_depths_cm: list[float]
    root_depth_cm: float
    root_growth_rate_cm_per_day: float
    root_max_depth_cm: float
    root_stage_multiplier: float
    root_penetration_factor: float
    crop_n_uptake: bool


def _projection_inputs(
    patch: Patch, anchor_temp_c: float | None = None
) -> _ProjectionInputs:
    """Extract the anchor-day projection inputs for a patch.

    Water (#689): the bucket and layer 0's store, the ``ETRuntime``'s stage clock
    and residue cover, the engine's layer-0 CN, and the crop's FAO-56 p (None on
    a fallow patch). Mineral N (#689): the root-zone weighting of the anchor
    day's SOM net mineralisation,
    the day's plant N uptake, the zone's NO3 share and the bucket's
    field-capacity storage. Deepening (#366/#383): the per-layer mineral N, the
    root-growth params and the engine's constant elongation factor
    (``CALIBRATED_ROOT_ELONGATION_FACTOR``; tillage must not slow rooting,
    ADR-021, #526). A crop at MATURITY takes up no N in the engine, so its
    projection drops the uptake (#539).
    """
    orch = patch.orch
    snap = orch.snapshot_soil()
    layers = orch.profile.layers
    depths = [ly.depth_cm for ly in layers]
    fc = [ly.field_capacity for ly in layers]
    wp = [ly.wilting_point for ly in layers]
    theta = list(snap.water_theta)
    root_depth = orch.root_state.current_depth_cm
    bucket_depth = max(root_depth, depths[0])
    available, taw = root_zone_water_mm(theta, depths, fc, wp, bucket_depth)
    topsoil, topsoil_capacity = root_zone_water_mm(theta, depths, fc, wp, depths[0])
    # Field-capacity storage per layer, θ_fc (m³/m³) × d (cm) × 10 = mm.
    fc_storage = [f * d * 10.0 for f, d in zip(fc, depths, strict=True)]
    n_no3 = list(snap.n_no3)
    n_nh4 = list(snap.n_nh4)
    mineral_n = root_zone_mineral_n_kg_ha(n_no3, n_nh4, depths, root_depth)
    no3 = root_zone_sum(n_no3, depths, root_depth)
    cumulative_evap, residue_cover = orch.soil_evaporation_memory
    root_fractions = orch.root_state.layer_fractions
    root_params = orch.roots.params
    # The elongation factor of RootModule._constraint_factor (#383). The engine
    # (agrogame/plant/roots/runtime.py) passes the same constant, which does
    # not read aggregate structure (ADR-021, #526), so the forecast mirrors it.
    from agrogame.soil.aggregation.dynamic_state import (
        CALIBRATED_ROOT_ELONGATION_FACTOR,
    )

    return _ProjectionInputs(
        available_water_mm=available,
        total_available_water_mm=taw,
        topsoil_available_mm=topsoil,
        topsoil_capacity_mm=topsoil_capacity,
        topsoil_root_fraction=root_fractions[0] if root_fractions else 0.0,
        cumulative_evap_mm=cumulative_evap,
        residue_cover_fraction=residue_cover,
        curve_number=orch.water_model.texture_cn(orch.profile),
        depletion_fraction_p=_depletion_fraction_p(patch),
        mineral_n_kg_ha=mineral_n,
        lai=orch.canopy.state.lai,
        som_mineralization_kg_ha_day=root_zone_sum(
            orch.n_cycle.som_mineralized_n_by_layer, depths, root_depth
        ),
        anchor_temp_c=anchor_temp_c,
        plant_n_uptake_kg_ha_day=orch.n_cycle.plant_uptake_kg_ha,
        no3_share=no3 / mineral_n if mineral_n > 0.0 else 1.0,
        root_zone_fc_mm=root_zone_sum(fc_storage, depths, bucket_depth),
        n_no3_by_layer=n_no3,
        n_nh4_by_layer=n_nh4,
        layer_depths_cm=depths,
        root_depth_cm=root_depth,
        # A fallow anchor has no roots to deepen (#542).
        root_growth_rate_cm_per_day=(
            0.0 if orch.is_fallow else root_params.growth_rate_cm_per_day
        ),
        root_max_depth_cm=root_params.max_depth_cm,
        root_stage_multiplier=stage_depth_multiplier(
            orch.phenology.state.stage, root_params.stage_multipliers
        ),
        root_penetration_factor=CALIBRATED_ROOT_ELONGATION_FACTOR,
        crop_n_uptake=orch.phenology.state.stage is not PhenologyStage.MATURITY,
    )


def _project_patch(
    s: GameSession, patch: Patch, window: Sequence[WeatherRecord]
) -> list[SoilForecastPoint]:
    """Project ``patch`` over ``window`` from today's state (#318, #689).

    The anchor temperature is the mean air temperature of the last simulated
    day, which drove the anchor day's mineralisation; day 0 has none.
    """
    prev = s.weather[s.day_index - 1] if s.day_index > 0 else None
    anchor_temp = (prev.tmin_c + prev.tmax_c) / 2.0 if prev is not None else None
    inputs = _projection_inputs(patch, anchor_temp)
    weather = [
        ((r.tmin_c + r.tmax_c) / 2.0, r.shortwave_mj_m2 or 12.0, r.precip_mm or 0.0)
        for r in window
    ]
    # The dataclass fields are named as the projection's keywords.
    return project_soil_forecast(weather=weather, **vars(inputs))


@router.get("/games/{game_id}/forecast", response_model=ForecastResponse)
def get_forecast(
    game_id: str, days: int = 5, seed: int = 42, field_id: str | None = None
) -> ForecastResponse:
    """Peek ahead: weather plus projected water-stress and mineral-N (#318).

    The soil/crop trajectory is a lightweight decision-support projection
    (see ``agrogame.api.forecast``) anchored on patch 0 of ``field_id``, or of
    the first field when it is omitted (#547), advanced day-by-day over the
    forecast weather. Weather is farm-level, so the window is the same for
    every field. An unknown ``field_id`` is a 404, raised before weather is
    generated so the lookup has no side effect.
    """
    s = _get_session(game_id)
    if field_id is None:
        field = next(iter(s.field_manager.fields.values()))
    elif field_id in s.field_manager.fields:
        field = s.field_manager.fields[field_id]
    else:
        raise HTTPException(404, f"Field {field_id} not found")
    _ensure_weather(s, seed)
    return ForecastResponse(
        current_day=s.day_index, forecast=_outlook(s, field, s.weather, days)
    )


def _outlook(
    s: GameSession, field: Field, weather: Sequence[WeatherRecord], days: int = 5
) -> list[ForecastDayResponse]:
    """The outlook of ``field`` over ``weather``'s next ``days`` days (#318, #714).

    The one builder behind ``/forecast``, ``GET /games/{id}`` and ``/status``,
    so a load shows what a step shows. It reads ``weather`` rather than
    ``s.weather`` and changes nothing, so a read-only caller may pass a series
    it did not store. An exhausted series gives ``[]``.
    """
    end = min(s.day_index + days, len(weather))
    window = weather[s.day_index : end]

    projection = _project_patch(s, field.patches[0], window)

    forecast: list[ForecastDayResponse] = []
    for rec, point in zip(window, projection, strict=True):
        forecast.append(
            ForecastDayResponse(
                date=rec.day.isoformat() if rec.day else "",
                tmin_c=round(rec.tmin_c, 1),
                tmax_c=round(rec.tmax_c, 1),
                rain_mm=round(rec.precip_mm or 0.0, 1),
                water_stress=point.water_stress,
                mineral_n_kg_ha=point.mineral_n_kg_ha,
            )
        )
    return forecast


def _first_field_outlook(s: GameSession) -> list[ForecastDayResponse]:
    """The first field's outlook for a read-only reply (#714).

    Before the game's first ``/step`` there is no series yet, so one is
    generated with the default seed and not stored: the reply previews what the
    client (which always plays seed 42) will see, and a later ``/step?seed=N``
    still generates its own series.
    """
    field = next(iter(s.field_manager.fields.values()))
    return _outlook(s, field, s.weather or _generated_weather(s))


# ---------------------------------------------------------------------------
# Harvest report (#116)
# ---------------------------------------------------------------------------

# GYGA water-limited yield potentials (t/ha) — source: GYGA global dataset
_GYGA_YIELDS: dict[str, dict[str, float]] = {
    "maize": {
        "netherlands_temperate": 11.0,
        "kenya_highlands": 7.0,
        "sahel_arid": 3.0,
    },
    "sorghum": {"sahel_arid": 3.0},
    "spring_wheat": {
        "netherlands_temperate": 8.5,
        "kenya_highlands": 5.0,
    },
}


def _yield_grade(ratio: float) -> str:
    """Letter grade based on yield/GYGA ratio."""
    if ratio >= 0.90:
        return "A"
    if ratio >= 0.75:
        return "B"
    if ratio >= 0.60:
        return "C"
    if ratio >= 0.45:
        return "D"
    return "F"


@router.get("/games/{game_id}/report", response_model=HarvestReportResponse)
def get_harvest_report(game_id: str) -> HarvestReportResponse:
    """End-of-season harvest report with yield, GYGA grade, and P&L."""
    s = _get_session(game_id)
    if not s.turn_manager or not s.turn_manager.result:
        raise HTTPException(
            400, "No completed season — run /start-season or /step first"
        )

    from datetime import timedelta

    r = s.turn_manager.result
    end_date = s.current_date
    start_date = end_date - timedelta(days=r.total_days)

    # Settle any still-standing grain (accrues onto the running season total),
    # then read the balance. Patches already harvested per-patch were settled at
    # harvest time and are skipped, and the grain is zeroed after settling so a
    # repeated /report is idempotent (ADR-003 per-patch accrual).
    prices = PriceTable.load()
    first_field = next(iter(s.field_manager.fields.values()))
    balance_before = s.ledger.balance_credits
    _settle_standing_grain(s, first_field, prices, r.crop_key)
    balance_after = s.ledger.balance_credits

    # Build per-patch yield reports
    patch_reports: dict[str, list[PatchYieldReport]] = {}
    for fid, fld in s.field_manager.fields.items():
        patch_reports[fid] = []
        for i, p in enumerate(fld.patches):
            # Prefer the grain + crop captured at harvest so the per-patch
            # breakdown survives the crop being cleared (#341); fall back to
            # the live canopy state for a still-standing crop.
            grain_g_m2 = (
                p.harvested_grain_g_m2
                if p.harvested_grain_g_m2 is not None
                else p.orch.canopy.state.grain_biomass_g_m2
            )
            crop_key = p.harvested_crop_key or p.config.crop_key
            grain_t_ha = grain_g_m2 / 100.0
            climate = p.config.climate_key
            product = _harvest_product(crop_key, climate)
            gyga = _GYGA_YIELDS.get(crop_key, {}).get(climate, 10.0)
            ratio = min(grain_t_ha / gyga, 1.0) if gyga > 0 else 0.0
            snap = p.orch.snapshot_soil()
            som_total = _som_total_g_m2(snap)
            patch_reports[fid].append(
                PatchYieldReport(
                    patch_idx=i,
                    crop_key=crop_key,
                    soil_profile=p.config.soil_profile_key,
                    grain_t_ha=round(grain_t_ha, 2),
                    gyga_potential_t_ha=gyga,
                    yield_ratio=round(ratio, 3),
                    grade=_yield_grade(ratio),
                    som_total_c_g_m2=round(som_total, 1),
                    theta_surface=round(
                        snap.water_theta[0] if snap.water_theta else 0.0, 4
                    ),
                    harvest_product=product.name,
                    sold_kg_ha=round(_sold_kg_ha(grain_g_m2, product), 1),
                )
            )

    costs = [
        CostBreakdown(
            category=c.category,
            description=c.description,
            amount_credits=c.amount_credits,
        )
        for c in s.ledger.costs
    ]

    return HarvestReportResponse(
        season_number=s.run_count,
        start_date=start_date.isoformat(),
        end_date=end_date.isoformat(),
        total_days=r.total_days,
        patches=patch_reports,
        revenue_credits=s.ledger.season_revenue,
        costs=costs,
        total_cost_credits=s.ledger.season_costs,
        profit_credits=s.ledger.season_profit,
        balance_before=balance_before,
        balance_after=balance_after,
        # Running P&L for the season = revenue − all season costs (#359). Using
        # season_profit (not balance_after − balance_before) makes this correct
        # whether the season was already settled by a mid-season harvest action
        # — in which case balance_after == balance_before, so the old expression
        # read 0 — or settled here by /report itself.
        balance_delta=s.ledger.season_profit,
    )


# Save directory — configurable via environment or default
_SAVE_DIR = Path(os.environ.get("AGROGAME_SAVE_DIR", "saves"))


@router.post("/games/{game_id}/save")
def save_game(game_id: str) -> dict:
    """Save game state to disk as JSON with checksum."""
    s = _get_session(game_id)

    from agrogame.game.save import GameState, save_to_file

    state = GameState(
        game_id=game_id,
        field_manager_data=s.field_manager.to_dict(),
        ledger_data=s.ledger.to_dict(),
        weather_data=[w.to_dict() for w in s.weather],
        current_date=s.current_date.isoformat(),
        base_seed=s.base_seed,
        run_count=s.run_count,
        day_index=s.day_index,
        season_days=s.season_days,
        season_active=s.season_active,
        season_settled=s.season_settled,
        pause_detector_data=(
            s.pause_detector.to_dict() if s.pause_detector is not None else None
        ),
        pause_events_data=[pe.to_dict() for pe in s.pause_events],
    )
    path = _SAVE_DIR / f"{game_id}.agrosave.json"
    save_to_file(state, path)
    return {"status": "saved", "game_id": game_id, "path": str(path)}


@router.post("/games/{game_id}/load")
def load_game(game_id: str) -> dict:
    """Load game state from a save file on disk."""
    from agrogame.game.save import load_from_file

    path = _SAVE_DIR / f"{game_id}.agrosave.json"
    if not path.exists():
        raise HTTPException(404, f"No save found for {game_id}")
    try:
        state = load_from_file(path)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    kwargs = state.to_session_kwargs()
    session = GameSession(**kwargs)
    games[game_id] = session
    return {"status": "loaded", "game_id": game_id}
