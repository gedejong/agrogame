"""``GET /games/{id}`` carries the day a ``/step`` reply carries (#701).

A mid-season load used to read ``current_day`` 0 (it read the turn manager,
which ``/step`` never advances) and no crop stage, LAI, gauge, event, date or
weather, so the client drew day 0 and freshly sown crops until the next step.
Each layout patch is now a superset of the ``/step`` patch, built by the same
code. Expected values were measured in the #701 refinement (seed 42, the
scenarios as the client's ScenarioCatalog sends them).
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
# "Kenya highlands: maize and wheat" in game/scripts/scenario_catalog.gd
_KENYA = [
    {
        "field_id": "field_1",
        "patches": [_patch("loam_temperate", "maize", "kenya_highlands")],
    },
    {
        "field_id": "field_2",
        "patches": [_patch("clay_temperate", "spring_wheat", "kenya_highlands")],
    },
]
# The second check day, its date and the step reply's weather (refinement
# table, criterion 2). NL checks day 75 since #587: on De Bilt weather its
# sandy patch has LAI 0.90 on day 60. At day 75 Kenya's wheat is in grain_fill,
# so Kenya stays at day 60.
_CHECK_DAY = {
    "nl": (
        75,
        "2024-06-15",
        {"date": "2024-06-14", "tmin_c": 9.1, "tmax_c": 18.5, "rain_mm": 2.3},
    ),
    "kenya": (
        60,
        "2024-05-31",
        {"date": "2024-05-30", "tmin_c": 11.6, "tmax_c": 27.5, "rain_mm": 4.1},
    ),
}
_SCENARIOS = {"nl": _NL, "kenya": _KENYA}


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


def _step(client, game_id: str, days: int) -> dict[str, Any]:
    resp = client.post(f"/api/v1/games/{game_id}/step?days={days}&seed=42")
    assert resp.status_code == 200, resp.text
    return dict(resp.json())


def _day_keys() -> list[str]:
    from agrogame.api.models import PatchDayResponse

    return list(PatchDayResponse.model_fields)


def _day_part(patch: dict[str, Any]) -> dict[str, Any]:
    return {k: patch[k] for k in _day_keys()}


@pytest.mark.parametrize("scenario", ["nl", "kenya"])
def test_layout_patch_equals_step_patch(client, scenario: str) -> None:
    """(1, 2) Right after a step, every layout patch holds the step reply's
    patch exactly, events included, and the reply's day, date and weather."""
    game_id = _create(client, _SCENARIOS[scenario])
    check_day, check_date, check_weather = _CHECK_DAY[scenario]
    for days, day in ((1, 1), (check_day - 1, check_day)):
        step = _step(client, game_id, days)
        game = _get(client, game_id)
        assert game["current_day"] == step["day_number"] == day
        assert game["date"] == step["date"]
        assert game["weather"] == step["weather"]
        assert set(game["fields"]) == set(step["patches"])
        for fid, patches in step["patches"].items():
            layout = game["fields"][fid]
            assert [_day_part(p) for p in layout] == patches
    assert game["date"] == check_date
    assert game["weather"] == check_weather
    # The check day has a vegetative crop, not the sown stage (the #701 report)
    for patches in game["fields"].values():
        assert {p["crop_stage"] for p in patches} == {"vegetative"}
        assert all(p["lai"] > 1.0 and p["events"] for p in patches)


@pytest.mark.parametrize("scenario", ["nl", "kenya"])
def test_day_zero_layout(client, scenario: str) -> None:
    """(2, 3) A new game: day 0, the start date, no weather, sown crops at the
    field-capacity start (root-zone fraction 1.0, measured in the refinement)."""
    game = _get(client, _create(client, _SCENARIOS[scenario]))
    assert game["current_day"] == 0
    assert game["date"] == "2024-04-01"
    assert game["weather"] is None
    patches = [p for ps in game["fields"].values() for p in ps]
    assert len(patches) == (3 if scenario == "nl" else 2)
    for p in patches:
        assert p["crop_stage"] == "planted"
        assert p["dev_stage"] == 0.0
        assert p["lai"] == 0.0
        assert p["grain_g_m2"] == 0.0
        assert p["growth_vs_potential"] is None
        assert p["root_zone_water_fraction"] == 1.0
        assert p["depletion_fraction_p"] == 0.55
        assert p["water_stress"] == 1.0
        assert p["events"] == []


def test_current_day_after_start_season(client) -> None:
    """(2) ``/start-season`` then five steps reads day 5 (it read 0 before #701),
    and the weather appears only once a day of the season has been stepped."""
    game_id = _create(client, _NL)
    resp = client.post(f"/api/v1/games/{game_id}/start-season?days=150&seed=42")
    assert resp.status_code == 200, resp.text
    assert _get(client, game_id)["weather"] is None
    step = _step(client, game_id, 5)
    game = _get(client, game_id)
    assert game["phase"] == "executing"
    assert game["current_day"] == 5
    assert game["weather"] == step["weather"]


@pytest.mark.parametrize("scenario", ["nl", "kenya"])
def test_saved_game_load_carries_its_day(
    client, tmp_path, monkeypatch, scenario: str
) -> None:
    """(4) Save at day 60, drop the session, load: the day, date, weather and
    every step-patch member round-trip; events are empty, because the event
    recorder is not saved (documented; issue 530 owns saving it)."""
    from agrogame.api import routes
    from agrogame.api.state import games

    monkeypatch.setattr(routes, "_SAVE_DIR", tmp_path)
    game_id = _create(client, _SCENARIOS[scenario])
    _step(client, game_id, 60)
    before = _get(client, game_id)
    assert client.post(f"/api/v1/games/{game_id}/save").status_code == 200
    games.clear()
    assert client.post(f"/api/v1/games/{game_id}/load").status_code == 200
    after = _get(client, game_id)
    for key in ("current_day", "date", "weather"):
        assert after[key] == before[key], key
    assert after["current_day"] == 60
    for fid, patches in before["fields"].items():
        for got, want in zip(after["fields"][fid], patches, strict=True):
            assert want["events"], "the in-process session holds the last day's"
            assert got["events"] == []
            assert {**_day_part(got), "events": []} == {**_day_part(want), "events": []}
    status = client.get(f"/api/v1/games/{game_id}/status")
    assert status.status_code == 200, status.text
    body = status.json()
    for key in ("current_day", "date", "weather", "fields"):
        assert body[key] == after[key], key


# "Sahel sorghum (drought)" in game/scripts/scenario_catalog.gd
_SAHEL = [
    {
        "field_id": "field_1",
        "patches": [_patch("sandy_subsaharan", "sorghum", "sahel_arid")],
    }
]


def _record(rec: Any) -> dict[str, Any]:
    """A WeatherRecord as ``/step`` and ``/forecast`` round it."""
    return {
        "date": rec.day.isoformat(),
        "tmin_c": round(rec.tmin_c, 1),
        "tmax_c": round(rec.tmax_c, 1),
        "rain_mm": round(rec.precip_mm or 0.0, 1),
    }


def _assert_weather_is_yesterday(client, game_id: str, reply: dict) -> None:
    """``weather`` is the day before the session ``date`` on the reply and on
    ``GET /games`` and ``/status``; a non-empty outlook starts at ``date``."""
    from datetime import date, timedelta

    for body in (
        reply,
        _get(client, game_id),
        client.get(f"/api/v1/games/{game_id}/status").json(),
    ):
        yesterday = date.fromisoformat(body["date"]) - timedelta(days=1)
        assert body["weather"]["date"] == yesterday.isoformat(), body["date"]
    rows = client.get(f"/api/v1/games/{game_id}/forecast").json()["forecast"]
    if rows:
        assert rows[0]["date"] == reply["date"]


def test_weather_is_the_day_before_the_session_date(
    client, tmp_path, monkeypatch
) -> None:
    """(#709, 8) The HUD weather label names ``weather.date``, the last stepped
    day, beside the session ``date``: the contract it reads, through a 1-, 7-
    and long step, the end of the weather window, the roll-over and a load."""
    from agrogame.api import routes
    from agrogame.api.state import games

    monkeypatch.setattr(routes, "_SAVE_DIR", tmp_path)
    game_id = _create(client, _SAHEL)
    for days in (1, 7, 84):
        reply = _step(client, game_id, days)
        _assert_weather_is_yesterday(client, game_id, reply)
    # Day 92: the weather shown is s.weather[91], the outlook's first row s.weather[92]
    s = games[game_id]
    assert (reply["day_number"], reply["date"]) == (92, "2024-07-02")
    assert reply["weather"] == _record(s.weather[91])
    rows = client.get(f"/api/v1/games/{game_id}/forecast").json()["forecast"]
    assert {k: rows[0][k] for k in _record(s.weather[92])} == _record(s.weather[92])
    # The end of the weather window (season_complete is already true from day 92)
    end = len(s.weather)
    reply = _step(client, game_id, end - reply["day_number"])
    assert (reply["day_number"], reply["date"]) == (end, "2024-10-18")
    _assert_weather_is_yesterday(client, game_id, reply)
    reply = _step(client, game_id, 1)  # the roll-over into the next season
    assert (reply["day_number"], reply["date"]) == (1, "2024-10-19")
    assert reply["weather"]["date"] == "2024-10-18"
    _assert_weather_is_yesterday(client, game_id, reply)
    assert client.post(f"/api/v1/games/{game_id}/save").status_code == 200
    games.clear()
    assert client.post(f"/api/v1/games/{game_id}/load").status_code == 200
    _assert_weather_is_yesterday(client, game_id, _get(client, game_id))
