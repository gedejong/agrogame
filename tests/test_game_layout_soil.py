"""``GET /games/{id}`` carries each patch's soil, so the client can draw on load (#688).

The layout's ``fields`` used to hold only config, so the slab faces and the
status line stayed empty until the first ``/step``. Expected values are the
day-0 state from ``_build_soil_state`` (ADR-015 steady-state SOM, the soil
presets' initial theta) measured in the #688 refinement.
"""

from __future__ import annotations

import importlib.util
from typing import Any

import pytest

pytestmark = pytest.mark.skipif(
    not importlib.util.find_spec("fastapi") or not importlib.util.find_spec("httpx"),
    reason="fastapi or httpx not installed",
)

_SLAB_KEYS = (
    "water_theta",
    "layer_thickness_cm",
    "field_capacity",
    "wilting_point",
    "texture",
    "soc_pct",
)

# soil key -> (SOM gC/m², theta top) at day 0, from the #688 refinement table
_DAY0 = {
    "sandy_temperate": (7345.1, 0.12),
    "loam_temperate": (12368.5, 0.25),
    "clay_temperate": (18345.4, 0.36),
}


def _patch(soil: str, crop: str, climate: str, frac: float = 1.0) -> dict[str, Any]:
    return {
        "soil_profile_key": soil,
        "crop_key": crop,
        "climate_key": climate,
        "area_fraction": frac,
    }


_NL = [
    {
        "field_id": "field_1",
        "patches": [
            _patch("sandy_temperate", "maize", "netherlands_temperate", 0.333),
            _patch("loam_temperate", "maize", "netherlands_temperate", 0.334),
            _patch("clay_temperate", "maize", "netherlands_temperate", 0.333),
        ],
    }
]
_KENYA = [
    {
        "field_id": "field_1",
        "patches": [_patch("loam_temperate", "maize", "kenya_highlands")],
    },
    {
        "field_id": "field_2",
        "patches": [_patch("clay_temperate", "rice", "kenya_highlands")],
    },
]


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from agrogame.api.app import create_app
    from agrogame.api.state import games

    games.clear()
    return TestClient(create_app())


def _create(client, fields: list[dict]) -> str:
    resp = client.post(
        "/api/v1/games", json={"fields": fields, "starting_credits": 10000}
    )
    assert resp.status_code == 200, resp.text
    return str(resp.json()["game_id"])


def _layout(client, game_id: str) -> dict[str, list[dict[str, Any]]]:
    resp = client.get(f"/api/v1/games/{game_id}")
    assert resp.status_code == 200, resp.text
    return resp.json()["fields"]


@pytest.mark.parametrize("scenario", [_NL, _KENYA], ids=["nl", "kenya"])
def test_day0_layout_carries_soil(client, scenario) -> None:
    """(a) Every patch has the slab's six keys per layer and the day-0 values."""
    fields = _layout(client, _create(client, scenario))
    seen = 0
    for spec in scenario:
        for i, patch_spec in enumerate(spec["patches"]):
            entry = fields[spec["field_id"]][i]
            soil = entry["soil_state"]
            n_layers = len(soil["water_theta"])
            assert n_layers == 3
            for key in _SLAB_KEYS:
                assert len(soil[key]) == n_layers, key
            som, theta = _DAY0[patch_spec["soil_profile_key"]]
            assert entry["som_total_c_g_m2"] == pytest.approx(som, abs=0.1)
            assert entry["soil_theta_surface"] == pytest.approx(theta, abs=0.005)
            assert entry["root_depth_cm"] == pytest.approx(5.0)
            assert entry["som_total_c_g_m2"] == pytest.approx(
                soil["som_total_c_g_m2"], abs=0.05
            )
            seen += 1
    assert seen == sum(len(f["patches"]) for f in scenario)


def test_layout_soil_equals_build_soil_state(client) -> None:
    """(b) The layout's soil_state is exactly ``_build_soil_state`` of the patch."""
    from agrogame.api.routes import _build_soil_state
    from agrogame.api.state import games

    game_id = _create(client, _NL)
    fields = _layout(client, game_id)
    patches = games[game_id].field_manager.fields["field_1"].patches
    for i, p in enumerate(patches):
        assert fields["field_1"][i]["soil_state"] == _build_soil_state(p).model_dump()


def test_layout_after_step_carries_stepped_state(client) -> None:
    """(c) A GET after /step reads the step's state, not day 0's (mid-season load)."""
    game_id = _create(client, _NL)
    day0 = _layout(client, game_id)
    resp = client.post(f"/api/v1/games/{game_id}/step?days=1&seed=42")
    assert resp.status_code == 200, resp.text
    stepped = resp.json()["patches"]["field_1"]
    after = _layout(client, game_id)["field_1"]
    for i, entry in enumerate(after):
        assert entry["soil_state"] == stepped[i]["soil_state"]
        for key in ("soil_theta_surface", "som_total_c_g_m2", "root_depth_cm"):
            assert entry[key] == stepped[i][key], key
        assert entry["soil_state"] != day0["field_1"][i]["soil_state"]


def test_layout_mid_season_two_seasons(client) -> None:
    """(c') Loads at day 200 and 400 (past the first maturity) read the live state."""
    game_id = _create(client, _KENYA)
    dates: list[str] = []
    for _ in range(2):
        resp = client.post(f"/api/v1/games/{game_id}/step?days=200&seed=42")
        assert resp.status_code == 200, resp.text
        step = resp.json()
        # day_number counts the season, so the run's length is checked by date
        assert step["days_stepped"] == 200
        dates.append(step["date"])
        after = _layout(client, game_id)
        for fid in ("field_1", "field_2"):
            got, want = after[fid][0], step["patches"][fid][0]
            assert got["soil_state"] == want["soil_state"]
            assert got["som_total_c_g_m2"] == want["som_total_c_g_m2"]
            assert got["soil_theta_surface"] == want["soil_theta_surface"]
    assert dates == ["2024-10-18", "2025-05-06"]


def test_status_carries_same_fields(client) -> None:
    """(d) ``/status`` builds the same ``fields`` as ``GET /games/{id}``."""
    game_id = _create(client, _KENYA)
    status = client.get(f"/api/v1/games/{game_id}/status")
    assert status.status_code == 200, status.text
    assert status.json()["fields"] == _layout(client, game_id)


def test_saved_game_load_carries_its_soil(client, tmp_path, monkeypatch) -> None:
    """(c'') A game saved mid-season and loaded into a fresh session reads the
    saved soil on its first GET, before any step (the manager's note on #688)."""
    from agrogame.api import routes
    from agrogame.api.state import games

    monkeypatch.setattr(routes, "_SAVE_DIR", tmp_path)
    game_id = _create(client, _KENYA)
    resp = client.post(f"/api/v1/games/{game_id}/step?days=30&seed=42")
    assert resp.status_code == 200, resp.text
    before = _layout(client, game_id)
    assert client.post(f"/api/v1/games/{game_id}/save").status_code == 200
    games.clear()
    assert client.post(f"/api/v1/games/{game_id}/load").status_code == 200
    after = _layout(client, game_id)
    # The event recorder is not saved, so events are empty until the next step
    # (#701 criterion 4; issue 530 owns saving it). Everything else round-trips.
    for fid in before:
        for got, want in zip(after[fid], before[fid], strict=True):
            assert got["events"] == []
            assert {**got, "events": None} == {**want, "events": None}
    for fid in ("field_1", "field_2"):
        assert after[fid][0]["root_depth_cm"] > 5.0, "the saved, grown roots"
        assert len(after[fid][0]["soil_state"]["water_theta"]) == 3
