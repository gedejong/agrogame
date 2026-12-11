"""The *harvest ready* alert (#590, ADR-018 decision 4).

Harvest ready is an interrupting alert, raised once per patch per crop cycle on
the first day the patch's crop stands at MATURITY, under ADR-017's interrupt
spacing. The catalog-wide checks (one alert per maturing patch on seeds 42-46,
the spacing rule, none for NL maize) are in
``tests/integration/test_pause_dynamics.py``. This file holds the detector's
unit behaviour and the API paths: a bare patch, ``stop_on_pause``, save/load,
and a second crop cycle after Harvest and Plant.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from agrogame.game.turn import (
    PatchDayObservation,
    PauseDetector,
    PauseEvent,
    PauseReason,
    interrupt_count,
)
from agrogame.params.phenology import PhenologyStage

HARVEST = PauseReason.HARVEST_READY
DROUGHT = PauseReason.DROUGHT
MATURE = PhenologyStage.MATURITY
GRAIN_FILL = PhenologyStage.GRAIN_FILL

needs_api = pytest.mark.skipif(
    not importlib.util.find_spec("fastapi") or not importlib.util.find_spec("httpx"),
    reason="fastapi or httpx not installed",
)


def _obs(
    stage: PhenologyStage = GRAIN_FILL,
    crop_key: str = "sorghum",
    water: float | None = 1.0,
) -> PatchDayObservation:
    return PatchDayObservation(
        crop_key=crop_key,
        stage=stage,
        water_stress=water,
        n_stress=1.0,
        frost_threshold_c=0.0,
    )


def _run(
    detector: PauseDetector,
    days: list[list[PatchDayObservation]],
    start_day: int = 1,
) -> list[PauseEvent]:
    """Feed one field's days as ``observe_fields`` does: latches, then harvest."""
    fired: list[PauseEvent] = []
    for offset, patches in enumerate(days):
        day = start_day + offset
        fired += detector.observe_field("f1", day, patches, None)
        harvest = detector.observe_harvest("f1", day, patches)
        if harvest is not None:
            fired.append(harvest)
    return fired


# ---------------------------------------------------------------------------
# Detector
# ---------------------------------------------------------------------------
def test_fires_once_on_the_first_maturity_day() -> None:
    days = [[_obs()]] * 3 + [[_obs(MATURE)]] * 20
    fired = _run(PauseDetector(), days)
    assert [(e.day, e.reason, e.patch_indices, e.interrupt) for e in fired] == [
        (4, HARVEST, (0,), True)
    ]
    assert interrupt_count(fired) == 1


def test_patches_maturing_together_share_one_alert() -> None:
    fired = _run(PauseDetector(), [[_obs(MATURE), _obs(), _obs(MATURE)]])
    assert [e.patch_indices for e in fired] == [(0, 2)]
    assert fired[0].message == "Harvest ready: crop mature on 2 patches"


def test_a_bare_patch_is_never_announced() -> None:
    # A fallow patch has no crop key whatever stage its phenology reports.
    days = [[_obs(MATURE, crop_key=""), _obs(GRAIN_FILL)]] * 5 + [
        [_obs(MATURE, crop_key=""), _obs(MATURE)]
    ] * 5
    fired = _run(PauseDetector(), days)
    assert [(e.day, e.patch_indices) for e in fired] == [(6, (1,))]


def test_deferred_by_spacing_then_fired_not_dropped() -> None:
    # Drought fires on day 2 (onset 2 days); patch 0 matures on day 3 and is
    # held back until day 6, the first day more than 3 days after day 2.
    days = [[_obs(water=0.1), _obs()]] * 2 + [[_obs(MATURE), _obs(water=0.9)]] * 6
    fired = _run(PauseDetector(), days)
    assert [(e.day, e.reason) for e in fired] == [(2, DROUGHT), (6, HARVEST)]


@pytest.mark.parametrize(
    ("second_patch", "expected"),
    [
        # Patch 1 matures on day 3: held back to day 5, the first day more
        # than 3 days after patch 0's alert on day 1.
        ([_obs()] + [_obs(MATURE)] * 9, [(1, HARVEST, (0,)), (5, HARVEST, (1,))]),
        # Patch 1's drought is ready on day 3 (2-day onset): deferred to day 5.
        ([_obs()] + [_obs(water=0.1)] * 9, [(1, HARVEST, (0,)), (5, DROUGHT, ())]),
    ],
    ids=["second-harvest", "drought"],
)
def test_harvest_ready_counts_toward_interrupt_spacing(
    second_patch: list[PatchDayObservation],
    expected: list[tuple[int, PauseReason, tuple[int, ...]]],
) -> None:
    """ADR-018 decision 4: harvest ready obeys ADR-017's interrupt spacing, so
    it also holds back the next interrupt on the same field for 3 days."""
    days = [[_obs(MATURE), later] for later in second_patch]
    fired = _run(PauseDetector(), days)
    assert [(e.day, e.reason, e.patch_indices) for e in fired] == expected


def _stand_in_patch(stage: PhenologyStage, ks: float) -> SimpleNamespace:
    """The attributes ``observe_patch`` reads from a ``Patch``, and no more."""
    ks_event = SimpleNamespace(event_type="WaterStressComputed", data={"stress": ks})
    return SimpleNamespace(
        recorder=SimpleNamespace(events=[ks_event]),
        config=SimpleNamespace(crop_key="sorghum"),
        orch=SimpleNamespace(
            phenology=SimpleNamespace(state=SimpleNamespace(stage=stage)),
            canopy=SimpleNamespace(params=SimpleNamespace(frost_threshold_c=0.0)),
        ),
    )


def test_observe_fields_evaluates_stress_before_harvest() -> None:
    """AC4: on the day a drought becomes ready on one patch and another patch
    matures, the drought fires and harvest ready is deferred. In the reverse
    order the drought would be deferred, and drought events would differ from
    a detector without harvest ready (ADR-017: the earlier reason fires, the
    later one is deferred)."""
    dry = _stand_in_patch(GRAIN_FILL, ks=0.1)
    days = [
        [dry, _stand_in_patch(GRAIN_FILL, ks=1.0)],
        [dry, _stand_in_patch(MATURE, ks=1.0)],
    ] + [[_stand_in_patch(GRAIN_FILL, ks=1.0), _stand_in_patch(MATURE, ks=1.0)]] * 5
    det = PauseDetector()
    fired: list[PauseEvent] = []
    for day, patches in enumerate(days, start=1):
        field = SimpleNamespace(patches=patches)
        fired += det.observe_fields(day, cast(Any, {"f1": field}), None)
    assert [(e.day, e.reason, e.patch_indices) for e in fired] == [
        (2, DROUGHT, ()),
        (6, HARVEST, (1,)),
    ]


def test_a_later_patch_is_announced_on_its_own_day() -> None:
    days = [[_obs(MATURE), _obs()]] * 5 + [[_obs(MATURE), _obs(MATURE)]] * 5
    fired = _run(PauseDetector(), days)
    assert [(e.day, e.patch_indices) for e in fired] == [(1, (0,)), (6, (1,))]


def test_a_new_crop_cycle_is_announced_again() -> None:
    # Harvest leaves the patch bare; Plant starts a crop at an early stage.
    cycle = [[_obs(MATURE)]] * 4
    days = (
        cycle
        + [[_obs(PhenologyStage.PLANTED, crop_key="")]] * 2
        + [[_obs(PhenologyStage.EMERGED)]] * 5
        + cycle
    )
    fired = _run(PauseDetector(), days)
    assert [e.day for e in fired] == [1, 12]


def test_round_trip_does_not_re_announce() -> None:
    days = [[_obs(MATURE), _obs()]] * 3
    straight = PauseDetector()
    expected = _run(straight, days + days)

    first = PauseDetector()
    head = _run(first, days)
    restored = PauseDetector.from_dict(json.loads(json.dumps(first.to_dict())))
    tail = _run(restored, days, start_day=4)
    assert head + tail == expected
    assert [e.day for e in expected] == [1]
    assert restored.to_dict() == straight.to_dict()
    assert straight.to_dict()["harvest_announced"] == [
        {"field_id": "f1", "patch_idx": 0}
    ]


def test_detector_saved_before_590_loads_with_nothing_announced() -> None:
    restored = PauseDetector.from_dict({"latches": [], "last_interrupt_day": {}})
    assert [e.day for e in _run(restored, [[_obs(MATURE)]] * 2)] == [1]


def test_pause_event_carries_patch_indices_through_a_save() -> None:
    ev = PauseEvent(
        day=78, reason=HARVEST, message="m", field_id="f1", patch_indices=(0, 2)
    )
    data = json.loads(json.dumps(ev.to_dict()))
    assert data["patch_indices"] == [0, 2]
    assert PauseEvent.from_dict(data) == ev
    legacy = {"day": 3, "reason": "drought", "message": "", "field_id": "f1"}
    assert PauseEvent.from_dict(legacy).patch_indices == ()


def test_reset_forgets_announcements() -> None:
    det = PauseDetector()
    _run(det, [[_obs(MATURE)]])
    det.reset()
    assert det.to_dict() == {"latches": [], "last_interrupt_day": {}}
    assert len(_run(det, [[_obs(MATURE)]], start_day=10)) == 1


# ---------------------------------------------------------------------------
# API: Sahel sorghum matures on day 78 at seed 42 (measured on main, #590)
# ---------------------------------------------------------------------------
SEED = 42
SAHEL_SORGHUM: dict[str, str | float] = {
    "soil_profile_key": "sandy_subsaharan",
    "crop_key": "sorghum",
    "climate_key": "sahel_arid",
    "area_fraction": 1.0,
}


@pytest.fixture()
def client(tmp_path: Path):
    from fastapi.testclient import TestClient

    from agrogame.api import routes
    from agrogame.api.app import create_app
    from agrogame.api.state import games

    games.clear()
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(routes, "_SAVE_DIR", tmp_path)
        yield TestClient(create_app())
    games.clear()


def _new_game(client, patches: list[dict[str, Any]]) -> str:
    resp = client.post(
        "/api/v1/games",
        json={"fields": [{"field_id": "field_1", "patches": patches}]},
    )
    assert resp.status_code == 200, resp.text
    return str(resp.json()["game_id"])


def _step(client, game_id: str, days: int, stop: bool = False) -> dict[str, Any]:
    query = "&stop_on_pause=true" if stop else ""
    resp = client.post(f"/api/v1/games/{game_id}/step?days={days}&seed={SEED}{query}")
    assert resp.status_code == 200, resp.text
    return dict(resp.json())


def _harvest_ready(events: list[dict[str, Any]]) -> list[tuple[int, list[int]]]:
    return [
        (e["day"], e["patch_indices"]) for e in events if e["reason"] == "harvest_ready"
    ]


def _first_maturity(snapshots: list[dict[str, Any]], patch: int = 0) -> int:
    return min(
        s["day_number"]
        for s in snapshots
        if s["patch_idx"] == patch and s["crop_stage"] == "maturity"
    )


def _act(client, game_id: str, action: str, **params: Any) -> None:
    resp = client.post(
        f"/api/v1/games/{game_id}/action",
        json={"field_id": "field_1", "action": action, "params": params},
    )
    assert resp.status_code == 200, resp.text


def _step_until_harvest_ready(client, game_id: str) -> dict[str, Any]:
    """Run with ``stop_on_pause`` until a step stops on harvest ready."""
    for _ in range(20):
        r = _step(client, game_id, 200, stop=True)
        if _harvest_ready(r["pause_events"]):
            return r
        assert r["stopped_on_pause"], "season ended without a harvest-ready alert"
    raise AssertionError("no harvest-ready alert within 20 stops")


@needs_api
def test_bare_patch_beside_a_maturing_crop_is_never_announced(client) -> None:
    bare = {**SAHEL_SORGHUM, "crop_key": "", "area_fraction": 0.5}
    game_id = _new_game(client, [{**SAHEL_SORGHUM, "area_fraction": 0.5}, bare])
    r = _step(client, game_id, 200)
    day = _first_maturity(r["daily_snapshots"])
    assert _harvest_ready(r["pause_events"]) == [(day, [0])]
    assert not any(
        s["crop_stage"] == "maturity" for s in r["daily_snapshots"] if s["patch_idx"]
    )


@needs_api
def test_stop_on_pause_stops_on_harvest_ready(client) -> None:
    plain = _step(client, _new_game(client, [SAHEL_SORGHUM]), 200)
    day = _first_maturity(plain["daily_snapshots"])

    game_id = _new_game(client, [SAHEL_SORGHUM])
    r = _step_until_harvest_ready(client, game_id)
    assert r["stopped_on_pause"] is True
    last = r["pause_events"][-1]
    assert (last["reason"], last["day"], last["interrupt"]) == (
        "harvest_ready",
        day,
        True,
    )
    assert r["daily_snapshots"][-1]["day_number"] == day
    assert r["days_remaining"] > 0
    status = client.get(f"/api/v1/games/{game_id}/status").json()
    assert _harvest_ready(status["pause_events"]) == [(day, [0])]


@needs_api
def test_not_re_announced_after_save_and_load(client) -> None:
    from agrogame.api.state import games

    game_id = _new_game(client, [SAHEL_SORGHUM])
    r = _step_until_harvest_ready(client, game_id)
    remaining = r["days_remaining"]
    assert client.post(f"/api/v1/games/{game_id}/save").status_code == 200
    games.clear()
    assert client.post(f"/api/v1/games/{game_id}/load").status_code == 200

    rest = _step(client, game_id, remaining, stop=True)
    assert rest["daily_snapshots"][0]["crop_stage"] == "maturity"
    assert _harvest_ready(rest["pause_events"]) == []
    status = client.get(f"/api/v1/games/{game_id}/status").json()
    assert len(_harvest_ready(status["pause_events"])) == 1


@needs_api
@pytest.mark.parametrize("harvest_first", [True, False], ids=["harvest", "replant"])
def test_announced_again_for_a_crop_planted_after_plant(
    client, harvest_first: bool
) -> None:
    """Two crop cycles on one patch in one weather window, across a save/load.

    The first cycle is announced, the game is saved and loaded, and the patch is
    resown, either after Harvest or straight over the mature crop (Plant has no
    bare-patch guard until C12). The second crop's maturity is announced once.
    """
    from agrogame.api.state import games

    game_id = _new_game(client, [SAHEL_SORGHUM])
    first = _step_until_harvest_ready(client, game_id)
    assert client.post(f"/api/v1/games/{game_id}/save").status_code == 200
    games.clear()
    assert client.post(f"/api/v1/games/{game_id}/load").status_code == 200

    if harvest_first:
        _act(client, game_id, "harvest", patch_idx=0)
    _act(client, game_id, "plant", crop_key="sorghum", patch_idx=0)
    second = _step(client, game_id, first["days_remaining"])
    day = _first_maturity(second["daily_snapshots"])
    assert _harvest_ready(second["pause_events"]) == [(day, [0])]
    status = client.get(f"/api/v1/games/{game_id}/status").json()
    assert [d for d, _ in _harvest_ready(status["pause_events"])] == [
        first["pause_events"][-1]["day"],
        day,
    ]
