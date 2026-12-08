"""The API serves the soil nutrient pools in the engine's kg/ha, unconverted (#693).

Before #693 the schema described NO₃, NH₄, organic N and available P as g/m²,
and the client converted them as such, so the Soil Analysis panel and the
History "N available" read ten times high. These tests pin the documented unit
to what is actually served.
"""

from __future__ import annotations

import importlib.util

import pytest

pytestmark = pytest.mark.skipif(
    not importlib.util.find_spec("fastapi") or not importlib.util.find_spec("httpx"),
    reason="fastapi or httpx not installed",
)

# The client's "Netherlands maize (default)" farm (game/scripts/scenario_catalog.gd).
_DEFAULT_FARM = {
    "fields": [
        {
            "field_id": "field_1",
            "patches": [
                {
                    "soil_profile_key": key,
                    "crop_key": "maize",
                    "climate_key": "netherlands_temperate",
                    "area_fraction": frac,
                }
                for key, frac in (
                    ("sandy_temperate", 0.333),
                    ("loam_temperate", 0.334),
                    ("clay_temperate", 0.333),
                )
            ],
        }
    ],
}


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from agrogame.api.app import create_app
    from agrogame.api.state import games

    games.clear()
    return TestClient(create_app())


def _new_game(client) -> str:
    resp = client.post("/api/v1/games", json=_DEFAULT_FARM)
    assert resp.status_code == 200, resp.text
    return resp.json()["game_id"]


def _step(client, game_id: str, days: int, seed: int | None = None) -> dict:
    query = f"days={days}" + (f"&seed={seed}" if seed is not None else "")
    resp = client.post(f"/api/v1/games/{game_id}/step?{query}")
    assert resp.status_code == 200, resp.text
    return resp.json()


def _patch0_orch(game_id: str):
    from agrogame.api.state import games

    return games[game_id].field_manager.fields["field_1"].patches[0].orch


def test_soil_pool_fields_are_documented_in_kg_per_ha(client) -> None:
    """C1: the schema states the engine's units; g/m² only on *_g_m2 fields."""
    schemas = client.app.openapi()["components"]["schemas"]
    soil = schemas["SoilStateResponse"]["properties"]
    assert "kg N/ha" in soil["n_no3"]["description"]
    assert "kg N/ha" in soil["n_nh4"]["description"]
    assert "kg N/ha" in soil["n_organic"]["description"]
    assert "kg P/ha" in soil["p_available"]["description"]
    assert "kg S/ha" in soil["s_available"]["description"]
    assert "kg C/ha" in soil["microbe_c"]["description"]
    snap = schemas["DailySnapshot"]["properties"]["n_available_total"]
    assert "kg N/ha" in snap["description"]
    for name, schema in schemas.items():
        for field, prop in schema.get("properties", {}).items():
            if "g/m²" in prop.get("description", ""):
                assert field.endswith("_g_m2"), f"{name}.{field} says g/m²"


def test_soil_state_serves_engine_pools_unconverted(client) -> None:
    """C2: the served arrays equal the patch orchestrator's kg/ha pools exactly."""
    game_id = _new_game(client)
    body = _step(client, game_id, 21, seed=42)
    soil = body["patches"]["field_1"][0]["soil_state"]
    orch = _patch0_orch(game_id)
    assert soil["n_no3"] == list(orch.n_state.no3)
    assert soil["n_nh4"] == list(orch.n_state.nh4)
    assert soil["n_organic"] == list(orch.n_state.organic_n)
    assert soil["p_available"] == list(orch.p_state.available_p)
    # #738: dissolved sulfate only; the adsorbed pool is not served.
    assert soil["s_available"] == list(orch.s_state.available_s)
    assert soil["microbe_c"] == [ly.c_kg_ha for ly in orch.microbes.state.layers]
    last = [
        s
        for s in body["daily_snapshots"]
        if s["field_id"] == "field_1" and s["patch_idx"] == 0
    ][-1]
    assert last["n_available_total"] == round(
        sum(soil["n_no3"]) + sum(soil["n_nh4"]), 1
    )


def _patch0_n_available(body: dict) -> float:
    return [
        s["n_available_total"]
        for s in body["daily_snapshots"]
        if s["field_id"] == "field_1" and s["patch_idx"] == 0
    ][-1]


def test_urea_dressing_raises_served_mineral_n_by_its_rate(client) -> None:
    """C3: 50 kg N/ha of urea lands as +50 in the served kg/ha pool."""
    fert = _new_game(client)
    twin = _new_game(client)
    _step(client, fert, 21, seed=42)
    _step(client, twin, 21, seed=42)

    nh4_before = _patch0_orch(fert).n_state.nh4[0]
    resp = client.post(
        f"/api/v1/games/{fert}/action",
        json={
            "field_id": "field_1",
            "action": "fertilize",
            "params": {"type": "urea", "amount_kg_ha": 50},
        },
    )
    assert resp.status_code == 200, resp.text
    assert _patch0_orch(fert).n_state.nh4[0] == pytest.approx(nh4_before + 50.0)

    gap = _patch0_n_available(_step(client, fert, 1)) - _patch0_n_available(
        _step(client, twin, 1)
    )
    # Losses in one day (volatilisation, leaching, uptake) take a few kg; a
    # g/m² API would serve a gap of about 5.
    assert 45.0 <= gap <= 50.0
