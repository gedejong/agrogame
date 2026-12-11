"""In-season pause dynamics on every catalog scenario, through the API (#470).

Each scenario in ``game/scripts/scenario_catalog.gd`` is played for two
consecutive seasons per seed (42 and 43) exactly as the client will drive it:
``/step`` with ``stop_on_pause=true``, resuming after every stop. The bounds
asserted here are the refined acceptance criteria of #470 (ADR-017). They
check game-alert behaviour, not crop science: (a) is a rarity judgement, and
(b)-(e) follow from the trigger design.

A control replays seed 42 with detection disabled and plain ``/step`` calls,
and requires the simulation to be identical to 1e-9: observing and stopping
must change nothing.

*Harvest ready* (#590, ADR-018 decision 4) is checked on seeds 42-46: every
patch whose crop reaches MATURITY is announced exactly once, on its first
MATURITY day or on the first day interrupt spacing allows.
"""

from __future__ import annotations

import importlib.util
import json
import re
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.skipif(
    not importlib.util.find_spec("fastapi") or not importlib.util.find_spec("httpx"),
    reason="fastapi or httpx not installed",
)

CATALOG = Path(__file__).resolve().parents[2] / "game/scripts/scenario_catalog.gd"
SEEDS = (42, 43)
HARVEST_SEEDS = (44, 45, 46)  # with SEEDS, the 42-46 panel of #590's AC1
SEASONS = 2
MAX_INTERRUPTS_PER_SEASON = 4  # (a): judgement, anchored on ADR-004's ~5 min season
SPACING_DAYS = 3  # (e)
FROST_GATE = {"emerged", "vegetative", "flowering"}  # (c)
N_GATE = {"emerged", "vegetative", "flowering"}  # (d)
DROUGHT_KS = 0.4  # PauseConfig.drought_ks_threshold


def _catalog_literal() -> str:
    """The Godot catalog's ``SCENARIOS`` array literal, comment lines dropped."""
    text = CATALOG.read_text(encoding="utf-8")
    match = re.search(r"^const SCENARIOS: Array = (\[.*?^\])", text, re.S | re.M)
    if match is None:
        raise ValueError(f"no `const SCENARIOS: Array = [...]` in {CATALOG}")
    return re.sub(r"^\s*#.*$", "", match.group(1), flags=re.M)


def _catalog() -> list[tuple[str, list[dict[str, Any]]]]:
    """Each scenario's label and fields, read whole from the Godot catalog.

    The literal is JSON once its trailing commas are dropped, so fields and
    patches come out as nested in the catalog (#548) and go to ``POST /games``
    as the client sends them. Any other GDScript syntax makes ``json.loads``
    raise rather than drop a scenario.
    """
    literal = re.sub(r",(\s*[\]}])", r"\1", _catalog_literal())
    return [(s["label"], s["fields"]) for s in json.loads(literal)]


SCENARIOS = _catalog()
LABELS = [label for label, _ in SCENARIOS]


@dataclass
class Season:
    """One season's alerts, per-day stages and final simulation state."""

    events: list[dict[str, Any]] = field(default_factory=list)
    stages: dict[tuple[str, int], set[str]] = field(default_factory=dict)
    # Lowest emitted Ks (WaterStressComputed) over the field's patches per day.
    min_ks: dict[tuple[str, int], float] = field(default_factory=dict)
    status_events: list[dict[str, Any]] = field(default_factory=list)
    final: dict[str, Any] = field(default_factory=dict)
    # First day each (field, patch) was snapshot at MATURITY (#590).
    first_maturity: dict[tuple[str, int], int] = field(default_factory=dict)


def _final_state(game_id: str) -> dict[str, Any]:
    from agrogame.api.state import games

    s = games[game_id]
    state: dict[str, Any] = {"balance": s.ledger.balance_credits}
    for fid, fld in s.field_manager.fields.items():
        for i, p in enumerate(fld.patches):
            snap = p.orch.snapshot_soil()
            state[f"{fid}/{i}"] = {
                "grain": p.orch.canopy.state.grain_biomass_g_m2,
                "biomass": p.orch.canopy.state.biomass_g_m2,
                "lai": p.orch.canopy.state.lai,
                "no3": list(snap.n_no3),
                "nh4": list(snap.n_nh4),
                "theta": list(snap.water_theta),
            }
    return state


def _new_game(client, fields: list[dict[str, Any]]) -> str:
    resp = client.post("/api/v1/games", json={"fields": fields})
    assert resp.status_code == 200, resp.text
    return resp.json()["game_id"]


def _play_season(client, game_id: str, seed: int, stop: bool) -> Season:
    from agrogame.api.state import DEFAULT_SEASON_DAYS

    season = Season()
    remaining = DEFAULT_SEASON_DAYS
    query = "&stop_on_pause=true" if stop else ""
    while remaining:
        resp = client.post(
            f"/api/v1/games/{game_id}/step?days={remaining}&seed={seed}{query}"
        )
        assert resp.status_code == 200, resp.text
        r = resp.json()
        season.events += r["pause_events"]
        for snap in r["daily_snapshots"]:
            key = (snap["field_id"], snap["day_number"])
            season.stages.setdefault(key, set()).add(snap["crop_stage"])
            if snap["crop_stage"] == "maturity":
                patch = (snap["field_id"], snap["patch_idx"])
                season.first_maturity.setdefault(patch, snap["day_number"])
            for ev in snap["events"]:
                if ev["event_type"] == "WaterStressComputed":
                    low = min(season.min_ks.get(key, 1.0), ev["data"]["stress"])
                    season.min_ks[key] = low
        remaining = r["days_remaining"]
    status = client.get(f"/api/v1/games/{game_id}/status").json()
    season.status_events = status["pause_events"]
    assert status["season_result"]["pause_count"] == sum(
        1 for e in season.events if e["interrupt"]
    )
    season.final = _final_state(game_id)
    return season


def _play(client, fields, seed: int, detect: bool) -> list[Season]:
    from agrogame.api.state import games

    game_id = _new_game(client, fields)
    if not detect:
        games[game_id].pause_detector = None
    return [_play_season(client, game_id, seed, stop=detect) for _ in range(SEASONS)]


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient

    from agrogame.api.app import create_app

    return TestClient(create_app())


@pytest.fixture(scope="module")
def runs(client) -> dict[tuple[str, int], list[Season]]:
    from agrogame.api.state import games

    played = {}
    for label, fields in SCENARIOS:
        for seed in SEEDS:
            played[(label, seed)] = _play(client, fields, seed, detect=True)
            games.clear()
    return played


def _seasons(runs, label: str | None = None):
    for (lab, seed), seasons in runs.items():
        if label is None or lab == label:
            for n, season in enumerate(seasons, start=1):
                yield f"{lab} seed {seed} season {n}", season


def _interrupts_by_field(season: Season) -> dict[str, list[int]]:
    days: dict[str, list[int]] = {}
    for e in season.events:
        if e["interrupt"]:
            days.setdefault(e["field_id"], []).append(e["day"])
    return days


def test_catalog_is_parsed() -> None:
    # Counted on the source text, independently of the parse: every catalog
    # scenario is played, never a silent subset (#573).
    assert len(SCENARIOS) == _catalog_literal().count('"label":')
    assert len(SCENARIOS) >= 6
    assert all(fields for _, fields in SCENARIOS)
    assert all(f["patches"] for _, fields in SCENARIOS for f in fields)
    assert any("Sahel" in label for label in LABELS)


def test_catalog_keys_are_presets() -> None:
    """Every catalog preset key exists in ``data/``, looked up as ``POST /games`` does.

    The keys come from ``_PresetKeys``, the files ``Patch`` builds from (#552),
    so a renamed or removed preset fails here rather than at a player's pick
    (#573). This is the backend-side check of the GUT catalog test's
    hard-coded key lists.
    """
    from agrogame.api.routes import _PresetKeys

    keys = _PresetKeys.load()
    for label, fields in SCENARIOS:
        for f in fields:
            for p in f["patches"]:
                where = (label, f["field_id"], p)
                assert p["climate_key"] in keys.climate, where
                assert p["soil_profile_key"] in keys.soil, where
                # An empty crop_key is a bare (fallow) patch (#542), not a lookup.
                assert not p["crop_key"] or p["crop_key"] in keys.crop, where


def test_a_interrupts_per_season_per_field_are_rare(runs) -> None:
    # ADR-018: the rarity target applies to the stress alerts, drought and N;
    # harvest ready is a once-per-crop milestone (#590).
    stress = {"drought", "nutrient_deficiency"}
    for name, season in _seasons(runs):
        counts: dict[str, int] = {}
        for e in season.events:
            if e["reason"] in stress:
                counts[e["field_id"]] = counts.get(e["field_id"], 0) + 1
        for fid, count in counts.items():
            assert count <= MAX_INTERRUPTS_PER_SEASON, (name, fid, season.events)


def test_b_sahel_sorghum_gets_a_drought_pause_every_season(runs) -> None:
    sahel = next(label for label in LABELS if "Sahel" in label)
    for name, season in _seasons(runs, sahel):
        drought = [e for e in season.events if e["reason"] == "drought"]
        assert drought and all(e["interrupt"] for e in drought), name


def test_drought_alerts_agree_with_the_simulated_water_stress(runs) -> None:
    """Every drought alert day has a patch whose emitted Ks is below threshold.

    Guards the signal itself: a proxy such as topsoil theta/FC still fires in
    the Sahel, so (b) alone cannot tell it from Ks. The emitted
    ``WaterStressComputed`` payload is used, not the snapshot ``water_stress``
    field, which holds the canopy's memory-averaged, VPD-scaled growth factor.
    """
    for name, season in _seasons(runs):
        for e in season.events:
            if e["reason"] == "drought":
                key = (e["field_id"], e["day"])
                assert season.min_ks[key] < DROUGHT_KS, (name, e)


def test_c_frost_notices_only_in_canopy_damage_stages(runs) -> None:
    for name, season in _seasons(runs):
        for e in season.events:
            if e["reason"] != "frost_warning":
                continue
            assert e["interrupt"] is False, (name, e)
            assert season.stages[(e["field_id"], e["day"])] & FROST_GATE, (name, e)


def test_d_n_pauses_only_in_the_response_window(runs) -> None:
    for name, season in _seasons(runs):
        for e in season.events:
            if e["reason"] == "nutrient_deficiency":
                assert season.stages[(e["field_id"], e["day"])] & N_GATE, (name, e)


def test_e_interrupts_on_a_field_are_more_than_three_days_apart(runs) -> None:
    for name, season in _seasons(runs):
        for fid, days in _interrupts_by_field(season).items():
            gaps = [b - a for a, b in pairwise(days)]
            assert all(g > SPACING_DAYS for g in gaps), (name, fid, days)


def test_no_duplicate_alerts_within_or_across_seasons(runs) -> None:
    for name, season in _seasons(runs):
        keys = [(e["field_id"], e["reason"], e["day"]) for e in season.events]
        assert len(keys) == len(set(keys)), name
        # /status lists exactly this season's alerts, nothing carried over.
        assert season.status_events == season.events, name


@pytest.mark.parametrize("label", LABELS)
def test_detection_changes_no_simulation_value(client, runs, label) -> None:
    """Detection on with stops, versus off with plain steps: identical to 1e-9."""
    from agrogame.api.state import games

    fields = dict(SCENARIOS)[label]
    control = _play(client, fields, SEEDS[0], detect=False)
    games.clear()
    for observed, plain in zip(runs[(label, SEEDS[0])], control, strict=True):
        assert plain.events == []
        assert observed.final.keys() == plain.final.keys()
        for key, value in plain.final.items():
            if isinstance(value, dict):
                for var, expected in value.items():
                    assert observed.final[key][var] == pytest.approx(
                        expected, abs=1e-9, rel=0
                    ), (label, key, var)
            else:
                assert observed.final[key] == value, (label, key)


@pytest.fixture(scope="module")
def harvest_seasons(client, runs) -> list[tuple[str, Season]]:
    """Every catalog season on seeds 42-46: ``runs`` plus one season of 44-46."""
    from agrogame.api.state import games

    seasons = list(_seasons(runs))
    for label, fields in SCENARIOS:
        for seed in HARVEST_SEEDS:
            game_id = _new_game(client, fields)
            seasons.append(
                (
                    f"{label} seed {seed} season 1",
                    _play_season(client, game_id, seed, True),
                )
            )
            games.clear()
    return seasons


def _harvest_events(season: Season) -> list[dict[str, Any]]:
    return [e for e in season.events if e["reason"] == "harvest_ready"]


def test_harvest_ready_once_per_maturing_patch(harvest_seasons) -> None:
    """AC1 (#590): exactly one alert per patch that reaches MATURITY, none else."""
    matured = 0
    for name, season in harvest_seasons:
        announced: list[tuple[str, int]] = []
        for e in _harvest_events(season):
            assert e["interrupt"] is True, (name, e)
            assert e["patch_indices"], (name, e)
            announced += [(e["field_id"], i) for i in e["patch_indices"]]
        assert sorted(announced) == sorted(season.first_maturity), name
        matured += len(announced)
    # Five crops mature within 200 days on this panel; a regression that never
    # fires would otherwise pass vacuously.
    assert matured >= 5 * len(HARVEST_SEEDS + SEEDS)


def test_harvest_ready_on_first_maturity_day_or_first_spaced_day(
    harvest_seasons,
) -> None:
    """AC1 (#590): fired on the first MATURITY day, or deferred, not dropped,
    to the first day more than three days after the field's last interrupt."""
    for name, season in harvest_seasons:
        for e in _harvest_events(season):
            others = [
                o["day"]
                for o in season.events
                if o["interrupt"] and o["field_id"] == e["field_id"] and o is not e
            ]

            def blocked(day: int, others: list[int] = others) -> bool:
                return any(0 <= day - other <= SPACING_DAYS for other in others)

            for i in e["patch_indices"]:
                first = season.first_maturity[(e["field_id"], i)]
                assert e["day"] >= first, (name, e)
                assert not blocked(e["day"]), (name, e)
                assert all(blocked(d) for d in range(first, e["day"])), (name, e)


def test_netherlands_maize_gets_no_harvest_ready(harvest_seasons) -> None:
    """AC1 (#590, E1 on #531): NL maize does not mature within 200 days."""
    nl_maize = [(n, s) for n, s in harvest_seasons if "Netherlands maize" in n]
    assert nl_maize
    for name, season in nl_maize:
        assert not season.first_maturity, name
        assert not _harvest_events(season), name
