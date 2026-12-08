"""``GET /games/{id}`` and ``/status`` carry the 5-day outlook (#714).

After a load the client's outlook stayed empty until a step or a field change,
because the load is one ``GET`` (#701) and the outlook came from ``/forecast``.
The ``GET`` and ``/status`` replies now carry the first field's outlook, built
by the helper ``/forecast`` uses. Being reads, they must not change what a
later ``/step`` plays: before the first step they preview the default-seed
series without storing it. Expected values were measured in the #714
refinement (seed 42, the scenarios as the client's ScenarioCatalog sends them).
"""

from __future__ import annotations

import importlib.util
from typing import Any

import pytest

pytestmark = pytest.mark.skipif(
    not importlib.util.find_spec("fastapi") or not importlib.util.find_spec("httpx"),
    reason="fastapi or httpx not installed",
)


def _patch(soil: str, crop: str, climate: str, frac: float = 1.0) -> dict[str, Any]:
    return {
        "soil_profile_key": soil,
        "crop_key": crop,
        "climate_key": climate,
        "area_fraction": frac,
    }


_NL_CLIMATE = "netherlands_temperate"
# "Netherlands maize (default)" and "Sahel sorghum (drought)" in
# game/scripts/scenario_catalog.gd
_NL = [
    {
        "field_id": "field_1",
        "patches": [
            _patch("sandy_temperate", "maize", _NL_CLIMATE, 0.333),
            _patch("loam_temperate", "maize", _NL_CLIMATE, 0.334),
            _patch("clay_temperate", "maize", _NL_CLIMATE, 0.333),
        ],
    }
]
_SAHEL = [
    {
        "field_id": "field_1",
        "patches": [_patch("sandy_subsaharan", "sorghum", "sahel_arid")],
    }
]
_SCENARIOS = {"nl": _NL, "sahel": _SAHEL}
# Row 0 spot checks from the refinement (criterion 2); the soil members to 0.05.
# Sahel re-pinned by #579 (AR(1) temperature anomalies): was 26.3, 40.6.
# NL re-pinned by #587 (De Bilt normals): was 15.8, 25.3, 3.9, 0.714, 8.2.
# NL re-pinned by #730 (DSSAT-CSM SOILNI nitrification, Edwin's D2): was
# 0.387, 8.9.
_ROW0 = {
    ("nl", 92): ("2024-07-02", 15.4, 20.6, 0.0, 0.378, 4.78),
    ("sahel", 0): ("2024-04-01", 26.0, 40.5, 0.0, 1.0, 1.1),
}


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from agrogame.api.app import create_app
    from agrogame.api.state import games

    games.clear()
    return TestClient(create_app())


def _create(client, fields: list[dict]) -> str:
    resp = client.post("/api/v1/games", json={"fields": fields})
    assert resp.status_code == 200, resp.text
    return str(resp.json()["game_id"])


def _get(client, game_id: str) -> dict[str, Any]:
    resp = client.get(f"/api/v1/games/{game_id}")
    assert resp.status_code == 200, resp.text
    return dict(resp.json())


def _step(client, game_id: str, days: int, seed: int = 42) -> dict[str, Any]:
    resp = client.post(f"/api/v1/games/{game_id}/step?days={days}&seed={seed}")
    assert resp.status_code == 200, resp.text
    return dict(resp.json())


def _forecast(client, game_id: str, field_id: str = "field_1") -> list[dict]:
    resp = client.get(f"/api/v1/games/{game_id}/forecast?field_id={field_id}")
    assert resp.status_code == 200, resp.text
    return list(resp.json()["forecast"])


@pytest.mark.parametrize("get_first", [True, False], ids=["get-first", "fc-first"])
@pytest.mark.parametrize("day", [0, 92])
@pytest.mark.parametrize("scenario", ["nl", "sahel"])
def test_get_outlook_equals_forecast(
    client, scenario: str, day: int, get_first: bool
) -> None:
    """(1, 2) ``GET``'s outlook is ``/forecast``'s exactly, in either order."""
    game_id = _create(client, _SCENARIOS[scenario])
    if day:
        _step(client, game_id, day)
    if get_first:
        got = _get(client, game_id)["forecast"]
        want = _forecast(client, game_id)
    else:
        want = _forecast(client, game_id)
        got = _get(client, game_id)["forecast"]
    assert len(want) == 5
    assert got == want
    expected = _ROW0.get((scenario, day))
    if expected is not None:
        row = got[0]
        weather = (row["date"], row["tmin_c"], row["tmax_c"], row["rain_mm"])
        assert weather == expected[:4]
        assert row["water_stress"] == pytest.approx(expected[4], abs=0.001)
        assert row["mineral_n_kg_ha"] == pytest.approx(expected[5], abs=0.05)


def test_outlook_is_the_first_field_in_creation_order(client) -> None:
    """(3) Created ``[field_2, field_1]``: ``GET`` projects ``field_2``."""
    kenya = "kenya_highlands"
    game_id = _create(
        client,
        [
            {
                "field_id": "field_2",
                "patches": [_patch("clay_temperate", "spring_wheat", kenya)],
            },
            {
                "field_id": "field_1",
                "patches": [_patch("loam_temperate", "maize", kenya)],
            },
        ],
    )
    _step(client, game_id, 30)
    got = _get(client, game_id)["forecast"]
    assert got == _forecast(client, game_id, "field_2")
    assert got != _forecast(client, game_id, "field_1")


def test_window_edges(client) -> None:
    """(4) Three rows at day 197; ``[]`` at day 200, with no refill."""
    from agrogame.api.state import games

    game_id = _create(client, _SAHEL)
    _step(client, game_id, 197)
    rows = _get(client, game_id)["forecast"]
    assert [r["date"] for r in rows] == ["2024-10-15", "2024-10-16", "2024-10-17"]
    _step(client, game_id, 3)
    assert _get(client, game_id)["forecast"] == []
    status = client.get(f"/api/v1/games/{game_id}/status").json()
    assert status["forecast"] == []
    assert len(games[game_id].weather) == 200
    # The next step still rolls into the next season (#487).
    nxt = _step(client, game_id, 1)
    assert (nxt["day_number"], nxt["date"]) == (1, "2024-10-19")


def _read_everything(client, game_id: str) -> None:
    """Every read that now carries the outlook."""
    _get(client, game_id)
    assert client.get(f"/api/v1/games/{game_id}/status").status_code == 200


def _without_id(body: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in body.items() if k != "game_id"}


@pytest.mark.parametrize("seed", [42, 7])
def test_a_day0_read_leaves_the_season_to_the_step(client, seed: int) -> None:
    """(5) A day-0 ``GET`` and ``/status`` store no weather and leave the step
    reply (patches and weather) and the following ``GET`` equal to a twin's
    that was never read, at the default seed and at another."""
    from agrogame.api.state import games

    read, twin = _create(client, _NL), _create(client, _NL)
    _read_everything(client, read)
    assert games[read].weather == []
    assert games[read].season_active is games[twin].season_active is False
    got, want = _step(client, read, 92, seed), _step(client, twin, 92, seed)
    assert got == want
    assert _without_id(_get(client, read)) == _without_id(_get(client, twin))


def test_another_seed_plays_another_season(client) -> None:
    """Guards the test above against a vacuous pass: seed 7 differs from 42."""
    a, b = _create(client, _NL), _create(client, _NL)
    assert _step(client, a, 92, 7)["patches"] != _step(client, b, 92, 42)["patches"]


def test_reads_across_two_seasons_change_nothing(client) -> None:
    """(5) Reads mid-season, at season end and after the roll into season 2
    leave both seasons equal to a twin's that was never read."""
    read, twin = _create(client, _SAHEL), _create(client, _SAHEL)
    for days in (92, 108, 1, 60):  # day 92, day 200 (end), season 2 day 1, 61
        _read_everything(client, read)
        assert _step(client, read, days) == _step(client, twin, days)
    _read_everything(client, read)
    assert _without_id(_get(client, read)) == _without_id(_get(client, twin))


def test_outlook_survives_save_and_load(client, tmp_path, monkeypatch) -> None:
    """(6) Save at day 92, drop the session, load: the outlook is unchanged,
    and ``/status`` carries the same outlook as ``GET``."""
    from agrogame.api import routes
    from agrogame.api.state import games

    monkeypatch.setattr(routes, "_SAVE_DIR", tmp_path)
    game_id = _create(client, _NL)
    _step(client, game_id, 92)
    before = _get(client, game_id)["forecast"]
    assert client.post(f"/api/v1/games/{game_id}/save").status_code == 200
    games.clear()
    assert client.post(f"/api/v1/games/{game_id}/load").status_code == 200
    after = _get(client, game_id)["forecast"]
    assert len(after) == 5
    assert after == before
    status = client.get(f"/api/v1/games/{game_id}/status").json()
    assert status["forecast"] == after
