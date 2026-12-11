"""``GET /games/{id}`` and ``/status`` carry the action bar's prices (#717).

After a load the client's Irrigate, Fertilize, Tillage and Lime buttons showed
no price and were never gated on affordability until the first step, because
the load is one ``GET`` (#701) and the prices came from four
``/action/preview`` calls. The ``GET`` and ``/status`` replies now carry the
four quotes as ``action_costs``, built for the first field by the helper
``/action/preview`` uses. Expected values were measured in the #717
refinement (seed 42, the scenarios as the client's ScenarioCatalog sends them).
"""

from __future__ import annotations

import importlib.util
from typing import Any

import pytest
from session_snapshot import assert_reads_leave_session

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
_KENYA_CLIMATE = "kenya_highlands"
# "Netherlands maize (default)", "Sahel sorghum (drought)" and "Kenya
# highlands: maize and wheat" in game/scripts/scenario_catalog.gd
_SCENARIOS: dict[str, list[dict[str, Any]]] = {
    "nl": [
        {
            "field_id": "field_1",
            "patches": [
                _patch("sandy_temperate", "maize", _NL_CLIMATE, 0.333),
                _patch("loam_temperate", "maize", _NL_CLIMATE, 0.334),
                _patch("clay_temperate", "maize", _NL_CLIMATE, 0.333),
            ],
        }
    ],
    "sahel": [
        {
            "field_id": "field_1",
            "patches": [_patch("sandy_subsaharan", "sorghum", "sahel_arid")],
        }
    ],
    "kenya": [
        {
            "field_id": "field_1",
            "patches": [_patch("loam_temperate", "maize", _KENYA_CLIMATE)],
        },
        {
            "field_id": "field_2",
            "patches": [_patch("clay_temperate", "spring_wheat", _KENYA_CLIMATE)],
        },
    ],
}
# Measured in the refinement: the balance after the creation-time seed charge
_BALANCE = {"nl": 9799, "sahel": 9880, "kenya": 9650}
# 2 cr/mm x 20; 50 + 1.47 x 25; labour 50; round(50 + 0.075 x 1000)
_COST = {"irrigate": 40, "fertilize": 86, "tillage": 50, "lime": 125}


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


def _status(client, game_id: str) -> dict[str, Any]:
    resp = client.get(f"/api/v1/games/{game_id}/status")
    assert resp.status_code == 200, resp.text
    return dict(resp.json())


def _step(client, game_id: str, days: int, seed: int = 42) -> dict[str, Any]:
    resp = client.post(f"/api/v1/games/{game_id}/step?days={days}&seed={seed}")
    assert resp.status_code == 200, resp.text
    return dict(resp.json())


def _preview(client, game_id: str, field_id: str, action: str) -> dict[str, Any]:
    from agrogame.api.routes import BAR_QUOTE_PARAMS

    body = {"field_id": field_id, "action": action, "params": BAR_QUOTE_PARAMS[action]}
    resp = client.post(f"/api/v1/games/{game_id}/action/preview", json=body)
    assert resp.status_code == 200, resp.text
    return dict(resp.json())


def test_bar_parameters_are_pinned() -> None:
    """(3) The server's bar parameters are the client's, literally.

    ``ActionPreviews.ACTIONS`` and ``params_for`` in
    game/scripts/action_previews.gd send these; the GUT pin
    ``test_params_for_are_the_servers_bar_quote_params`` in
    game/tests/unit/test_action_previews.gd holds the client to the same
    literals, so neither side can change them alone.
    """
    from agrogame.api.routes import BAR_QUOTE_PARAMS

    assert BAR_QUOTE_PARAMS == {
        "irrigate": {"amount_mm": 20},
        "fertilize": {"type": "urea", "amount_kg_ha": 25.0},
        "tillage": {"intensity": 0.8},
        "lime": {"amount_kg_ha": 1000.0, "layer": 0},
    }
    assert list(BAR_QUOTE_PARAMS) == ["irrigate", "fertilize", "tillage", "lime"]


@pytest.mark.parametrize("day", [0, 92])
@pytest.mark.parametrize("scenario", ["nl", "sahel", "kenya"])
def test_load_quotes_equal_the_previews(client, scenario: str, day: int) -> None:
    """(1, 2) ``GET`` and ``/status`` quote what ``/action/preview`` replies,
    exactly, on every field of the scenario, before and after a step."""
    game_id = _create(client, _SCENARIOS[scenario])
    if day:
        _step(client, game_id, day)
    got = _get(client, game_id)["action_costs"]
    assert _status(client, game_id)["action_costs"] == got
    assert list(got) == ["irrigate", "fertilize", "tillage", "lime"]
    for field in _SCENARIOS[scenario]:
        for action, quote in got.items():
            assert quote == _preview(client, game_id, field["field_id"], action)
    balance = _get(client, game_id)["balance_credits"]
    for action, quote in got.items():
        assert quote == {
            "action": action,
            "cost_credits": _COST[action],
            "balance_credits": balance,
            "affordable": True,
        }
    assert balance == _BALANCE[scenario]  # nothing spent since the seed charge


def test_low_balance_gates_fertilize_and_lime(client) -> None:
    """(4) At 60 credits Irrigate (40) and Tillage (50) stay affordable,
    Fertilize (86) and Lime (125) do not, and the costs are unchanged."""
    from agrogame.api.state import games

    game_id = _create(client, _SCENARIOS["nl"])
    games[game_id].ledger.balance_credits = 60
    for reply in (_get(client, game_id), _status(client, game_id)):
        quotes = reply["action_costs"]
        assert {a: q["cost_credits"] for a, q in quotes.items()} == _COST
        assert {a: q["balance_credits"] for a, q in quotes.items()} == dict.fromkeys(
            _COST, 60
        )
        assert {a: q["affordable"] for a, q in quotes.items()} == {
            "irrigate": True,
            "fertilize": False,
            "tillage": True,
            "lime": False,
        }


def test_low_balance_quotes_equal_the_previews(client) -> None:
    """(2, 4) The gated quotes are the previews' too, not only the cheap ones."""
    from agrogame.api.state import games

    game_id = _create(client, _SCENARIOS["nl"])
    games[game_id].ledger.balance_credits = 60
    got = _get(client, game_id)["action_costs"]
    for action, quote in got.items():
        assert quote == _preview(client, game_id, "field_1", action)


def _without_id(body: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in body.items() if k != "game_id"}


@pytest.mark.parametrize("seed", [42, 7])
def test_a_day0_read_leaves_the_step_unchanged(client, seed: int) -> None:
    """(5) A day-0 ``GET`` and ``/status`` leave the step reply and the next
    ``GET`` equal to a never-read twin's, balance included."""
    read, twin = _create(client, _SCENARIOS["nl"]), _create(client, _SCENARIOS["nl"])
    _get(client, read)
    _status(client, read)
    assert _step(client, read, 92, seed) == _step(client, twin, 92, seed)
    assert _without_id(_get(client, read)) == _without_id(_get(client, twin))


def test_reads_across_two_seasons_change_nothing(client) -> None:
    """(5) Reads mid-season, at season end and into season 2 leave both
    seasons, and the quotes, equal to a never-read twin's, and leave the
    session itself unchanged at every stop (#720)."""
    from agrogame.api.state import games

    read, twin = _create(client, _SCENARIOS["sahel"]), _create(
        client, _SCENARIOS["sahel"]
    )
    for days in (92, 108, 1, 60):  # day 92, day 200 (end), season 2 day 1, 61
        assert_reads_leave_session(games[read], lambda: _get(client, read))
        assert_reads_leave_session(games[read], lambda: _status(client, read))
        assert _step(client, read, days) == _step(client, twin, days)
    got, want = _get(client, read), _get(client, twin)
    assert _without_id(got) == _without_id(want)
    assert {a: q["cost_credits"] for a, q in got["action_costs"].items()} == _COST


@pytest.mark.parametrize("read", ["get", "status"])
@pytest.mark.parametrize("day", [0, 92])
@pytest.mark.parametrize("scenario", ["nl", "sahel"])
def test_reads_leave_the_session_unchanged(
    client, scenario: str, day: int, read: str
) -> None:
    """(#720) Three ``GET``s or ``/status`` reads leave the ledger, the
    counters, the date, the season flags, the weather and the alerts as they
    were. The twins above never harvest, so a read that touched
    ``season_costs`` passed them."""
    from agrogame.api.state import games

    game_id = _create(client, _SCENARIOS[scenario])
    if day:
        _step(client, game_id, day)
    reader = {"get": _get, "status": _status}[read]
    assert_reads_leave_session(games[game_id], lambda: reader(client, game_id))
