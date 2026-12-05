"""Tests for FastAPI game API (AGRO-111)."""

from __future__ import annotations

import importlib.util

import pytest

# Skip all tests if fastapi or httpx not installed
pytestmark = pytest.mark.skipif(
    not importlib.util.find_spec("fastapi") or not importlib.util.find_spec("httpx"),
    reason="fastapi or httpx not installed",
)


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from agrogame.api.app import create_app
    from agrogame.api.state import games

    games.clear()
    app = create_app()
    return TestClient(app)


def _create_game(client) -> str:
    resp = client.post(
        "/api/v1/games",
        json={
            "fields": [
                {
                    "field_id": "f1",
                    "patches": [
                        {
                            "soil_profile_key": "loam_temperate",
                            "crop_key": "maize",
                            "climate_key": "netherlands_temperate",
                            "area_fraction": 1.0,
                        }
                    ],
                }
            ],
            "starting_credits": 10000,
        },
    )
    assert resp.status_code == 200
    return resp.json()["game_id"]


def _run_season(client, game_id: str, days: int, seed: int | None = None) -> dict:
    """Run Season as the client now does it (#487): set up, then step every day.

    ``/start-season`` only sets the season up; ``/step`` drives the days. Returns
    the end-of-season ``SeasonResultResponse`` from ``GET /status``, which carries
    what ``/start-season`` itself returned before #487.
    """
    query = f"days={days}" + (f"&seed={seed}" if seed is not None else "")
    setup = client.post(f"/api/v1/games/{game_id}/start-season?{query}")
    assert setup.status_code == 200, setup.text
    assert setup.json()["day_number"] == 0
    step = client.post(f"/api/v1/games/{game_id}/step?days={days}")
    assert step.status_code == 200, step.text
    assert step.json()["season_complete"]
    result = client.get(f"/api/v1/games/{game_id}/status").json()["season_result"]
    assert result is not None
    return result


# ---------------------------------------------------------------------------
# AC: full lifecycle — create, plan, run, get results
# ---------------------------------------------------------------------------
def test_full_lifecycle(client) -> None:
    game_id = _create_game(client)

    # Submit plan
    resp = client.post(
        f"/api/v1/games/{game_id}/plan",
        json={
            "field_id": "f1",
            "events": [
                {"day": 10, "action": "irrigate", "params": {"amount_mm": 20}},
                {
                    "day": 30,
                    "action": "fertilize",
                    "params": {"type": "urea", "amount_kg_ha": 50},
                },
            ],
        },
    )
    assert resp.status_code == 200
    assert resp.json()["event_count"] == 2

    # Start season
    data = _run_season(client, game_id, 50, 42)
    assert data["total_days"] == 50

    # Get status with results
    resp = client.get(f"/api/v1/games/{game_id}/status")
    assert resp.status_code == 200
    status = resp.json()
    assert status["phase"] == "settling"


# ---------------------------------------------------------------------------
# AC: create game returns correct structure
# ---------------------------------------------------------------------------
def test_create_game(client) -> None:
    resp = client.post(
        "/api/v1/games",
        json={
            "fields": [
                {
                    "field_id": "field_1",
                    "patches": [
                        {
                            "soil_profile_key": "loam_temperate",
                            "crop_key": "maize",
                            "climate_key": "netherlands_temperate",
                            "area_fraction": 1.0,
                        }
                    ],
                }
            ],
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "game_id" in data
    assert data["phase"] == "planning"
    assert data["field_count"] == 1
    # The patch arrives pre-planted, so season-1 seed (maize, 200 cr/ha at
    # area_fraction 1.0) is charged at creation — it used to be free (#508).
    assert data["balance_credits"] == 10000 - 200


# ---------------------------------------------------------------------------
# AC: get game state
# ---------------------------------------------------------------------------
def test_get_game(client) -> None:
    game_id = _create_game(client)
    resp = client.get(f"/api/v1/games/{game_id}")
    assert resp.status_code == 200
    assert resp.json()["game_id"] == game_id
    assert resp.json()["phase"] == "planning"


def _layout(client, game_id: str) -> list[dict]:
    resp = client.get(f"/api/v1/games/{game_id}")
    assert resp.status_code == 200
    return resp.json()["fields"]["field_1"]


def test_get_game_reports_one_patch_layout(client) -> None:
    """A one-patch scenario reports exactly that patch (#516)."""
    patch = {
        "soil_profile_key": "sandy_subsaharan",
        "crop_key": "sorghum",
        "climate_key": "sahel_arid",
        "area_fraction": 1.0,
    }
    resp = client.post(
        "/api/v1/games",
        json={"fields": [{"field_id": "field_1", "patches": [patch]}]},
    )
    assert resp.status_code == 200
    layout = _layout(client, resp.json()["game_id"])
    # The patch's soil (#688) and the rest of a /step patch (#701) ride along;
    # tests/test_game_layout_soil.py and tests/test_game_layout_day.py check
    # their values. The config part is still compared exactly.
    from agrogame.api.models import PatchDayResponse

    day_keys = set(PatchDayResponse.model_fields) - {"patch_idx", "crop_key"}
    assert [{k: v for k, v in p.items() if k not in day_keys} for p in layout] == [
        {"patch_idx": 0, "soil_name": "Sandy - Sub-Saharan Variant", **patch}
    ]
    assert [set(p) & day_keys for p in layout] == [day_keys]


def test_get_game_reports_three_patches_in_order(client) -> None:
    """The default scenario's patches come back in request order, and a
    per-patch harvest clears only that patch's crop_key (#516)."""
    soils = ["sandy_temperate", "loam_temperate", "clay_temperate"]
    fractions = [0.333, 0.334, 0.333]
    patches = [
        {
            "soil_profile_key": soil,
            "crop_key": "maize",
            "climate_key": "netherlands_temperate",
            "area_fraction": frac,
        }
        for soil, frac in zip(soils, fractions, strict=True)
    ]
    resp = client.post(
        "/api/v1/games",
        json={"fields": [{"field_id": "field_1", "patches": patches}]},
    )
    game_id = resp.json()["game_id"]
    layout = _layout(client, game_id)
    assert [p["patch_idx"] for p in layout] == [0, 1, 2]
    assert [p["soil_profile_key"] for p in layout] == soils
    assert [p["area_fraction"] for p in layout] == fractions
    assert [p["soil_name"] for p in layout] == [
        "Sandy - Temperate",
        "Loam - Temperate",
        "Clay - Temperate",
    ]
    assert {p["crop_key"] for p in layout} == {"maize"}
    assert {p["climate_key"] for p in layout} == {"netherlands_temperate"}

    harvest = client.post(
        f"/api/v1/games/{game_id}/action",
        json={"field_id": "field_1", "action": "harvest", "params": {"patch_idx": 1}},
    )
    assert harvest.status_code == 200, harvest.text
    crops = [p["crop_key"] for p in _layout(client, game_id)]
    assert crops == ["maize", "", "maize"]


# ---------------------------------------------------------------------------
# AC: 404 for nonexistent game
# ---------------------------------------------------------------------------
def test_get_nonexistent_game(client) -> None:
    resp = client.get("/api/v1/games/nope")
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# AC: save and load round-trip via API
# ---------------------------------------------------------------------------
def test_save_and_load_roundtrip(client, tmp_path, monkeypatch) -> None:
    """Save a game to disk, load it back, verify state preserved."""
    import agrogame.api.routes as _routes

    monkeypatch.setattr(_routes, "_SAVE_DIR", tmp_path)

    game_id = _create_game(client)

    # Run a short season to change state
    _run_season(client, game_id, 10, 42)

    # Get state before save
    status_before = client.get(f"/api/v1/games/{game_id}/status").json()

    # Save
    resp = client.post(f"/api/v1/games/{game_id}/save")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "saved"
    assert "path" in data

    # Verify file exists on disk
    save_path = tmp_path / f"{game_id}.agrosave.json"
    assert save_path.exists()

    # Load
    resp = client.post(f"/api/v1/games/{game_id}/load")
    assert resp.status_code == 200
    assert resp.json()["status"] == "loaded"

    # Verify state restored
    status_after = client.get(f"/api/v1/games/{game_id}").json()
    assert status_after["balance_credits"] == status_before["balance_credits"]


def test_load_nonexistent_save_returns_404(client, tmp_path, monkeypatch) -> None:
    import agrogame.api.routes as _routes

    monkeypatch.setattr(_routes, "_SAVE_DIR", tmp_path)
    resp = client.post("/api/v1/games/no-save/load")
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# AC: CORS headers present
# ---------------------------------------------------------------------------
def test_cors_headers(client) -> None:
    resp = client.options(
        "/api/v1/games",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert "access-control-allow-origin" in resp.headers


# ---------------------------------------------------------------------------
# AC: OpenAPI docs available
# ---------------------------------------------------------------------------
def test_openapi_docs(client) -> None:
    resp = client.get("/openapi.json")
    assert resp.status_code == 200
    assert "paths" in resp.json()
    assert "/api/v1/games" in resp.json()["paths"]


# ---------------------------------------------------------------------------
# AC (AGRO-120): season response includes soil state per patch
# ---------------------------------------------------------------------------
def test_season_response_includes_soil_state(client) -> None:
    """Soil state fields present and physically plausible after season."""
    game_id = _create_game(client)
    data = _run_season(client, game_id, 50, 42)

    # Backward compat: grain_g_m2 still present
    assert "field_results" in data
    patches = data["field_results"]["f1"]
    assert len(patches) >= 1
    patch = patches[0]
    assert "grain_g_m2" in patch
    assert "grain_kg_ha" in patch

    # Soil state present
    ss = patch["soil_state"]
    assert ss is not None

    # Per-layer arrays exist and have correct length (>= 1 layer)
    assert len(ss["water_theta"]) >= 1
    assert len(ss["n_no3"]) >= 1
    assert len(ss["n_nh4"]) >= 1
    assert len(ss["p_available"]) >= 1
    assert len(ss["ph"]) >= 1
    assert len(ss["som_labile_c"]) >= 1
    assert len(ss["som_intermediate_c"]) >= 1
    assert len(ss["som_stable_c"]) >= 1
    assert len(ss["microbe_c"]) >= 1

    # Physical plausibility
    for theta in ss["water_theta"]:
        assert 0.0 <= theta <= 0.6, f"theta {theta} out of range"
    for no3 in ss["n_no3"]:
        assert no3 >= 0.0, f"NO3 {no3} negative"
    for nh4 in ss["n_nh4"]:
        assert nh4 >= 0.0, f"NH4 {nh4} negative"
    for ph_val in ss["ph"]:
        assert 3.0 <= ph_val <= 10.0, f"pH {ph_val} out of range"
    for som_c in ss["som_labile_c"]:
        assert som_c >= 0.0, f"SOM labile C {som_c} negative"

    # The inspector receives native kg C/ha, not g C/m²; convert only in the UI.
    from agrogame.api.state import games

    som = games[game_id].field_manager.fields["f1"].patches[0].orch.som
    for pool in ("labile", "intermediate", "stable"):
        assert ss[f"som_{pool}_c"] == pytest.approx(
            [getattr(layer, pool).c_kg_ha for layer in som.state.layers]
        )

    # Aggregates
    assert ss["som_total_c_g_m2"] > 0.0, "Total SOM should be positive"
    assert 0.0 <= ss["theta_surface"] <= 0.6


def test_season_response_backward_compatible(client) -> None:
    """Existing fields (total_days, pause_count, field_results) unchanged."""
    game_id = _create_game(client)
    data = _run_season(client, game_id, 30, 1)
    assert "total_days" in data
    assert data["total_days"] == 30
    assert "pause_count" in data
    assert "field_results" in data


def test_status_includes_soil_state(client) -> None:
    """GET /status also includes soil_state after season."""
    game_id = _create_game(client)
    _run_season(client, game_id, 30, 42)
    resp = client.get(f"/api/v1/games/{game_id}/status")
    assert resp.status_code == 200
    status = resp.json()
    sr = status["season_result"]
    assert sr is not None
    patch = sr["field_results"]["f1"][0]
    assert patch["soil_state"] is not None
    assert len(patch["soil_state"]["water_theta"]) >= 1


# ---------------------------------------------------------------------------
# AC (#121): multi-season date progression
# ---------------------------------------------------------------------------
def test_season_response_includes_dates(client) -> None:
    """Response includes start_date and end_date in ISO format."""
    game_id = _create_game(client)
    data = _run_season(client, game_id, 50, 42)
    assert data["start_date"] == "2024-04-01"
    assert data["end_date"] == "2024-05-21"
    assert data["total_days"] == 50


def test_consecutive_seasons_advance_date(client) -> None:
    """Each /start-season continues from where the previous ended."""
    game_id = _create_game(client)

    r1 = _run_season(client, game_id, 50, 42)
    assert r1["start_date"] == "2024-04-01"
    assert r1["end_date"] == "2024-05-21"
    assert r1["season_number"] == 1

    r2 = _run_season(client, game_id, 50)
    assert r2["start_date"] == "2024-05-21"
    assert r2["end_date"] == "2024-07-10"
    assert r2["season_number"] == 2

    r3 = _run_season(client, game_id, 50)
    assert r3["start_date"] == "2024-07-10"
    assert r3["season_number"] == 3


def test_consecutive_seasons_produce_different_yields(client) -> None:
    """Soil state evolves between runs — yields and SOM should differ."""
    game_id = _create_game(client)

    r1 = _run_season(client, game_id, 100, 42)
    r2 = _run_season(client, game_id, 100)

    p1 = r1["field_results"]["f1"][0]
    p2 = r2["field_results"]["f1"][0]

    # Yields should differ (different weather seed, different soil state)
    assert p1["grain_g_m2"] != p2["grain_g_m2"], "Yields should differ between runs"

    # Soil state should evolve
    som1 = p1["soil_state"]["som_total_c_g_m2"]
    som2 = p2["soil_state"]["som_total_c_g_m2"]
    assert som1 != som2, "SOM should evolve between runs"


def test_first_season_backward_compatible(client) -> None:
    """First season with explicit seed behaves identically to old behavior."""
    game_id = _create_game(client)
    data = _run_season(client, game_id, 50, 42)
    assert data["total_days"] == 50
    assert "field_results" in data
    assert data["start_date"] == "2024-04-01"


# ---------------------------------------------------------------------------
# AC (#122): multi-patch field with different soil types
# ---------------------------------------------------------------------------
def _create_multi_patch_game(client) -> str:
    resp = client.post(
        "/api/v1/games",
        json={
            "fields": [
                {
                    "field_id": "f1",
                    "patches": [
                        {
                            "soil_profile_key": "sandy_temperate",
                            "crop_key": "maize",
                            "climate_key": "netherlands_temperate",
                            "area_fraction": 0.333,
                        },
                        {
                            "soil_profile_key": "loam_temperate",
                            "crop_key": "maize",
                            "climate_key": "netherlands_temperate",
                            "area_fraction": 0.334,
                        },
                        {
                            "soil_profile_key": "clay_temperate",
                            "crop_key": "maize",
                            "climate_key": "netherlands_temperate",
                            "area_fraction": 0.333,
                        },
                    ],
                }
            ],
        },
    )
    assert resp.status_code == 200
    return resp.json()["game_id"]


def test_multi_patch_returns_three_patches(client) -> None:
    """3-patch game returns per-patch results with different soil states."""
    game_id = _create_multi_patch_game(client)
    patches = _run_season(client, game_id, 100, 42)["field_results"]["f1"]
    assert len(patches) == 3

    # Each patch should have soil_state
    for p in patches:
        assert p["soil_state"] is not None

    # Sandy and clay should differ in moisture (clay holds more)
    sandy_theta = patches[0]["soil_state"]["theta_surface"]
    clay_theta = patches[2]["soil_state"]["theta_surface"]
    assert (
        sandy_theta != clay_theta
    ), f"Sandy θ={sandy_theta} should differ from clay θ={clay_theta}"

    # SOM should differ (clay starts with higher OM%)
    sandy_som = patches[0]["soil_state"]["som_total_c_g_m2"]
    clay_som = patches[2]["soil_state"]["som_total_c_g_m2"]
    assert (
        sandy_som != clay_som
    ), f"Sandy SOM={sandy_som} should differ from clay SOM={clay_som}"


# ---------------------------------------------------------------------------
# AC (#125): day-by-day game loop
# ---------------------------------------------------------------------------
def test_step_one_day(client) -> None:
    """POST /step advances 1 day and returns day result."""
    game_id = _create_game(client)
    resp = client.post(f"/api/v1/games/{game_id}/step?seed=42")
    assert resp.status_code == 200
    data = resp.json()
    assert data["day_number"] == 1
    assert data["date"] == "2024-04-02"
    assert "weather" in data
    assert data["weather"]["tmin_c"] is not None
    assert data["weather"]["rain_mm"] >= 0
    assert "f1" in data["patches"]
    patch = data["patches"]["f1"][0]
    assert "crop_stage" in patch
    assert 0.0 <= patch["dev_stage"] <= 2.0
    assert "soil_theta_surface" in patch
    assert data["season_complete"] is False


def _pool_sum_g_m2(game_id: str) -> float:
    """Whole-profile SOM C from the live pools (kg C/ha) as g C/m² (#629)."""
    from agrogame.api.state import games

    orch = games[game_id].field_manager.fields["f1"].patches[0].orch
    kg_ha = sum(
        getattr(layer, pool).c_kg_ha
        for layer in orch.som.state.layers
        for pool in ("labile", "intermediate", "stable")
    )
    return kg_ha / 10.0  # 1 kg/ha = 0.1 g/m2


def test_som_total_is_g_c_per_m2_on_every_surface(client) -> None:
    """som_total_c_g_m2 is the pool sum in g/m2 on /step, /status and /report (#629).

    Two seasons: the unit must hold after the season reset, not just at day 1.
    """
    game_id = _create_game(client)
    for season in range(2):
        client.post(f"/api/v1/games/{game_id}/start-season?days=5&seed={42 + season}")
        step = client.post(f"/api/v1/games/{game_id}/step?days=5").json()
        assert step["season_complete"]
        day_som = step["patches"]["f1"][0]["som_total_c_g_m2"]
        state_som = step["patches"]["f1"][0]["soil_state"]["som_total_c_g_m2"]
        expected = _pool_sum_g_m2(game_id)
        assert day_som == pytest.approx(expected, abs=0.1), season
        assert state_som == pytest.approx(expected, abs=0.01), season
        report = client.get(f"/api/v1/games/{game_id}/report").json()
        rep_som = report["patches"]["f1"][0]["som_total_c_g_m2"]
        assert rep_som == pytest.approx(expected, abs=0.1), season


def test_step_multiple_days(client) -> None:
    """POST /step?days=10 advances 10 days."""
    game_id = _create_game(client)
    resp = client.post(f"/api/v1/games/{game_id}/step?days=10&seed=42")
    assert resp.status_code == 200
    data = resp.json()
    assert data["day_number"] == 10
    assert data["date"] == "2024-04-11"


def test_step_daily_snapshots(client) -> None:
    """POST /step?days=5 returns daily_snapshots for all intermediate days."""
    game_id = _create_game(client)
    resp = client.post(f"/api/v1/games/{game_id}/step?days=5&seed=42")
    assert resp.status_code == 200
    data = resp.json()
    snaps = data["daily_snapshots"]
    # 5 days × 1 patch = 5 snapshots
    assert len(snaps) == 5, f"Expected 5 snapshots, got {len(snaps)}"
    # Each snapshot has required fields
    for s in snaps:
        assert "day_number" in s
        assert "date" in s
        assert "field_id" in s
        assert "patch_idx" in s
        assert "lai" in s
        assert "water_stress" in s
        assert "soil_theta_surface" in s
        assert "n_available_total" in s
        assert "rain_mm" in s
    # Day numbers should be 1-5
    day_nums = [s["day_number"] for s in snaps]
    assert day_nums == [1, 2, 3, 4, 5]
    # All should reference field "f1"
    assert all(s["field_id"] == "f1" for s in snaps)


def test_step_events_contain_water_infiltrated(client) -> None:
    """Rainy day step should emit WaterInfiltrated event."""
    game_id = _create_game(client)
    # Step 10 days to get past dry days; seed 42 has rain
    resp = client.post(f"/api/v1/games/{game_id}/step?days=10&seed=42")
    assert resp.status_code == 200
    data = resp.json()
    # Check daily_snapshots for WaterInfiltrated events
    all_events = []
    for snap in data["daily_snapshots"]:
        all_events.extend(snap.get("events", []))
    water_events = [e for e in all_events if e["event_type"] == "WaterInfiltrated"]
    assert len(water_events) > 0, "Should have WaterInfiltrated events over 10 days"
    # Verify event structure
    evt = water_events[0]
    assert "layer_indices" in evt["data"]
    assert "amounts_mm" in evt["data"]


def test_step_events_contain_transpiration(client) -> None:
    """Active crop step should emit TranspirationByLayer event."""
    game_id = _create_game(client)
    # Step enough days for crop to grow and transpire
    resp = client.post(f"/api/v1/games/{game_id}/step?days=30&seed=42")
    assert resp.status_code == 200
    data = resp.json()
    all_events = []
    for snap in data["daily_snapshots"]:
        all_events.extend(snap.get("events", []))
    transp = [e for e in all_events if e["event_type"] == "TranspirationByLayer"]
    assert len(transp) > 0, "Should have TranspirationByLayer with active crop"
    evt = transp[0]
    assert "total_mm" in evt["data"]
    assert "amounts_mm" in evt["data"]


def test_step_events_in_patch_response(client) -> None:
    """PatchDayResponse should include events from the final day."""
    game_id = _create_game(client)
    resp = client.post(f"/api/v1/games/{game_id}/step?seed=42")
    assert resp.status_code == 200
    data = resp.json()
    patch = data["patches"]["f1"][0]
    assert "events" in patch
    assert isinstance(patch["events"], list)
    # Should have at least some events (DayTick triggers water/nutrient cycles)
    assert len(patch["events"]) > 0


def test_daily_snapshot_root_depth_cm(client) -> None:
    """DailySnapshot.root_depth_cm (#630) matches the patch's, and is 0 once bare."""
    game_id = _create_game(client)
    data = client.post(f"/api/v1/games/{game_id}/step?days=7&seed=42").json()
    snaps = data["daily_snapshots"]
    assert snaps[0]["root_depth_cm"] > 0.0
    assert snaps[-1]["root_depth_cm"] == data["patches"]["f1"][0]["root_depth_cm"]
    client.post(
        f"/api/v1/games/{game_id}/action",
        json={"field_id": "f1", "action": "harvest", "params": {"patch_idx": 0}},
    )
    bare = client.post(f"/api/v1/games/{game_id}/step?days=1").json()
    assert bare["daily_snapshots"][0]["root_depth_cm"] == 0.0


def _create_nl_default_game(client) -> str:
    """The client's "Netherlands maize (default)": one field, three soils."""
    soils = ("sandy_temperate", "loam_temperate", "clay_temperate")
    patch = {"crop_key": "maize", "climate_key": "netherlands_temperate"}
    body = {
        "fields": [
            {
                "field_id": "field_1",
                "patches": [
                    {**patch, "soil_profile_key": s, "area_fraction": 1.0 / 3.0}
                    for s in soils
                ],
            }
        ],
        "starting_credits": 10000,
    }
    resp = client.post("/api/v1/games", json=body)
    assert resp.status_code == 200, resp.text
    return resp.json()["game_id"]


def test_daily_snapshot_root_zone_water_fraction_is_the_days_reply(client) -> None:
    """DailySnapshot.root_zone_water_fraction (#669) equals that day's
    PatchDayResponse value, for every field, patch and day of a multi-day step."""
    single = _create_nl_default_game(client)
    by_day: dict[tuple[int, str, int], float] = {}
    for _ in range(14):
        reply = client.post(f"/api/v1/games/{single}/step?days=1&seed=42").json()
        for fid, patches in reply["patches"].items():
            for pi, patch in enumerate(patches):
                key = (reply["day_number"], fid, pi)
                by_day[key] = patch["root_zone_water_fraction"]
    multi = _create_nl_default_game(client)
    snaps: list[dict] = []
    for _ in range(2):
        reply = client.post(f"/api/v1/games/{multi}/step?days=7&seed=42").json()
        snaps.extend(reply["daily_snapshots"])
    assert len(snaps) == 14 * 3
    for s in snaps:
        key = (s["day_number"], s["field_id"], s["patch_idx"])
        assert s["root_zone_water_fraction"] == by_day[key], key
    last = {(s["field_id"], s["patch_idx"]): s for s in snaps[-3:]}
    for pi, patch in enumerate(reply["patches"]["field_1"]):
        got = last[("field_1", pi)]["root_zone_water_fraction"]
        assert got == patch["root_zone_water_fraction"]
    assert len(set(by_day.values())) > 3, "the fraction moves over 14 days"


def test_heat_event_carries_the_crop_heat_threshold(client) -> None:
    """HeatDamageApplied.threshold_c (#630) is the crop's threshold: 35 for maize."""
    game_id = _create_single_patch_game(
        client, "sandy_subsaharan", "maize", "sahel_arid"
    )
    data = client.post(f"/api/v1/games/{game_id}/step?days=80&seed=42").json()
    heat = [e for e in _step_events(data) if e["event_type"] == "HeatDamageApplied"]
    assert heat, "the Sahel maize season has heat days"
    assert {e["data"]["threshold_c"] for e in heat} == {35.0}


def _step_events(data) -> list:
    """Flatten all events across a /step response's daily_snapshots."""
    events: list = []
    for snap in data["daily_snapshots"]:
        events.extend(snap.get("events", []))
    return events


def _basevent_subscriber_count(client_game_id) -> int:
    """Count BaseEvent (recorder) subscriptions on f1/patch0's event bus."""
    from agrogame.api.state import games
    from agrogame.events.base import BaseEvent

    patch = games[client_game_id].field_manager.fields["f1"].patches[0]
    return len(patch.orch.event_bus._handlers[BaseEvent])


def test_step_records_events_after_start_season_reset(client) -> None:
    """Recorder stays live after a start-season crop reset (#402).

    ``start-season`` re-runs ``_reset_all_crops`` from season 2 onward, which
    calls ``orch.reset_crop`` → ``event_bus.clear()``. Before the fix this
    dropped the recorder subscription, so the next ``/step`` returned empty
    events. Assert the season-2 step still records events.
    """
    game_id = _create_game(client)
    # Season 1: run_count 0 -> 1 (no reset yet).
    _run_season(client, game_id, 40, 42)
    # Season 2: run_count > 0 -> _reset_all_crops clears the bus.
    _run_season(client, game_id, 40, 7)
    # Step the freshly reset season and confirm events flow.
    resp = client.post(f"/api/v1/games/{game_id}/step?days=5&seed=42")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["daily_snapshots"]) == 5
    assert len(_step_events(data)) > 0, "season-2 step must record events"
    # No double-recording: exactly one recorder subscribed to the fresh bus.
    assert _basevent_subscriber_count(game_id) == 1


def test_step_records_events_across_step_driven_season_boundary(client) -> None:
    """Recorder stays live across a /step-driven season rollover (#402).

    When ``/step`` runs past the last weather day it calls
    ``_reset_session_for_new_season`` -> ``_reset_all_crops``. Verify events are
    recorded in both the first season and the rolled-over second season, with no
    duplicate subscription.
    """
    from agrogame.api.state import games

    game_id = _create_game(client)
    games[game_id].season_days = 15  # short season to reach the boundary fast
    # Season 1: step the whole season.
    s1 = client.post(f"/api/v1/games/{game_id}/step?days=15&seed=42")
    assert s1.status_code == 200
    s1_events = _step_events(s1.json())
    assert len(s1_events) > 0, "season-1 step must record events"
    # Season 2: stepping past the boundary triggers the reset, then records.
    s2 = client.post(f"/api/v1/games/{game_id}/step?days=5&seed=42")
    assert s2.status_code == 200
    s2_data = s2.json()
    assert len(s2_data["daily_snapshots"]) > 0
    assert len(_step_events(s2_data)) > 0, "season-2 step must record events"
    # Single live recorder subscription -> no double-recording after reset.
    assert _basevent_subscriber_count(game_id) == 1


def test_water_stress_is_transpiration_based(client) -> None:
    """water_stress reflects transpiration supply/demand, not θ/FC proxy."""
    game_id = _create_game(client)
    resp = client.post(f"/api/v1/games/{game_id}/step?days=30&seed=42")
    assert resp.status_code == 200
    data = resp.json()
    patch = data["patches"]["f1"][0]
    ws = patch["water_stress"]
    theta = patch["soil_theta_surface"]
    # Water stress should be between 0 and 1
    assert 0.0 <= ws <= 1.0, f"water_stress {ws} out of range"
    # If theta is well above 0, stress should not be exactly theta/FC
    # (the old proxy). The transpiration-based value has different behavior.
    if theta > 0.05:
        fc = 0.12  # approximate loam field capacity
        proxy = min(theta / fc, 1.0)
        # They should differ because real stress has threshold behavior
        # (stress only kicks in below wilting point, not linearly with theta)
        assert (
            ws != pytest.approx(proxy, abs=0.01) or ws >= 0.95
        ), f"water_stress {ws} ≈ θ/FC proxy {proxy} — should use transpiration"


def test_execute_irrigate_action(client) -> None:
    """POST /action executes irrigation, deducts credits."""
    game_id = _create_game(client)
    # Step 1 day first to init weather
    client.post(f"/api/v1/games/{game_id}/step?seed=42")
    resp = client.post(
        f"/api/v1/games/{game_id}/action",
        json={"field_id": "f1", "action": "irrigate", "params": {"amount_mm": 20}},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "executed"
    assert data["action"] == "irrigate"
    assert data["cost_credits"] > 0
    assert data["balance_credits"] < 10000


def test_execute_fertilize_action(client) -> None:
    """POST /action executes fertilization."""
    game_id = _create_game(client)
    client.post(f"/api/v1/games/{game_id}/step?seed=42")
    resp = client.post(
        f"/api/v1/games/{game_id}/action",
        json={
            "field_id": "f1",
            "action": "fertilize",
            "params": {"type": "urea", "amount_kg_ha": 50},
        },
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "executed"


def test_insufficient_credits_rejected(client) -> None:
    """Action rejected when credits insufficient."""
    game_id = _create_game(client)
    client.post(f"/api/v1/games/{game_id}/step?seed=42")
    # Try irrigation with enormous amount
    resp = client.post(
        f"/api/v1/games/{game_id}/action",
        json={"field_id": "f1", "action": "irrigate", "params": {"amount_mm": 100000}},
    )
    assert resp.status_code == 400


def test_get_forecast(client) -> None:
    """GET /forecast returns 5-day weather peek."""
    game_id = _create_game(client)
    client.post(f"/api/v1/games/{game_id}/step?seed=42")
    resp = client.get(f"/api/v1/games/{game_id}/forecast?seed=42")
    assert resp.status_code == 200
    data = resp.json()
    assert data["current_day"] == 1
    assert len(data["forecast"]) == 5
    for day in data["forecast"]:
        assert "tmin_c" in day
        assert "rain_mm" in day


def test_start_season_sets_up_without_stepping(client) -> None:
    """/start-season sets the season up and steps zero days (#487).

    Replaces the pre-#487 ``test_start_season_still_works``, which asserted the
    old semantics (all days run in one call); this is the approved change.
    """
    from agrogame.api.state import games

    game_id = _create_game(client)
    resp = client.post(f"/api/v1/games/{game_id}/start-season?days=50&seed=42")
    assert resp.status_code == 200
    data = resp.json()
    assert data == {
        "season_number": 1,
        "start_date": "2024-04-01",
        "season_days": 50,
        "day_number": 0,
    }
    s = games[game_id]
    assert s.day_index == 0
    assert len(s.weather) == 50
    assert s.weather[0].day.isoformat() == "2024-04-01"
    assert s.current_date.isoformat() == "2024-04-01"
    assert s.run_count == 0
    patch = s.field_manager.fields["f1"].patches[0]
    assert patch.orch.canopy.state.biomass_g_m2 == 0.0  # nothing grew


# ---------------------------------------------------------------------------
# AC (#116): harvest report
# ---------------------------------------------------------------------------
def test_harvest_report_after_season(client) -> None:
    """GET /report returns yield, GYGA grade, P&L after completed season."""
    game_id = _create_game(client)
    # Run a season and do an action for cost tracking
    _run_season(client, game_id, 100, 42)

    resp = client.get(f"/api/v1/games/{game_id}/report")
    assert resp.status_code == 200
    data = resp.json()

    # Structure
    assert "patches" in data
    assert "f1" in data["patches"]
    patch = data["patches"]["f1"][0]
    assert "grain_t_ha" in patch
    assert "gyga_potential_t_ha" in patch
    assert "yield_ratio" in patch
    assert "grade" in patch
    assert patch["grade"] in ("A", "B", "C", "D", "F")
    assert patch["grain_t_ha"] >= 0

    # P&L
    assert "revenue_credits" in data
    assert "total_cost_credits" in data
    assert "profit_credits" in data
    assert "balance_before" in data
    assert "balance_after" in data
    assert "balance_delta" in data

    # Dates
    assert "start_date" in data
    assert "end_date" in data
    assert data["total_days"] == 100


def test_harvest_report_before_season_fails(client) -> None:
    """GET /report before running a season returns 400."""
    game_id = _create_game(client)
    resp = client.get(f"/api/v1/games/{game_id}/report")
    assert resp.status_code == 400


def test_harvest_report_after_stepping_to_maturity(client) -> None:
    """GET /report works after day-by-day stepping (not just /start-season)."""
    game_id = _create_game(client)
    # Step enough days for crop to mature (or exhaust weather)
    resp = client.post(f"/api/v1/games/{game_id}/step?days=200&seed=42")
    assert resp.status_code == 200
    assert resp.json()["season_complete"] is True

    resp = client.get(f"/api/v1/games/{game_id}/report")
    assert resp.status_code == 200
    data = resp.json()
    assert "patches" in data
    assert data["total_days"] == 200


def test_two_season_economics_roundtrip(client) -> None:
    """Full game loop: season 1 with costs → report → season 2 → report.

    Verifies that ledger resets between seasons, balance_before/after are
    correct, and a zero-yield second season shows zero revenue.
    """
    game_id = _create_game(client)

    # --- Season 1: step, take an action, complete, get report ---
    client.post(f"/api/v1/games/{game_id}/step?days=10&seed=42")
    client.post(
        f"/api/v1/games/{game_id}/action",
        json={"field_id": "f1", "action": "irrigate", "params": {"amount_mm": 20}},
    )
    # Fast-forward rest of season
    client.post(f"/api/v1/games/{game_id}/step?days=190&seed=42")

    r1 = client.get(f"/api/v1/games/{game_id}/report").json()
    assert r1["total_cost_credits"] > 0, "Season 1 should have costs from irrigation"
    assert r1["revenue_credits"] > 0, "Season 1 should have harvest revenue"
    assert r1["balance_after"] > r1["balance_before"], "Profit should increase balance"
    s1_balance_after = r1["balance_after"]

    # Calling report again should NOT change the balance (idempotency)
    r1_again = client.get(f"/api/v1/games/{game_id}/report").json()
    assert (
        r1_again["balance_after"] == s1_balance_after
    ), "Repeated /report must be idempotent"

    # --- Season 2: no actions, fast-forward, get report ---
    client.post(f"/api/v1/games/{game_id}/step?days=200&seed=42")

    r2 = client.get(f"/api/v1/games/{game_id}/report").json()
    assert r2["season_number"] > r1["season_number"], "Season number should increment"
    # Season 2 takes no player actions, but the automatic replant still buys
    # seed — that charge is the whole point of #508, and it must survive
    # EconomicLedger.reset_season.
    assert r2["total_cost_credits"] == 200, "Season 2 costs are seed only"
    # Season 2's pre-settlement balance is season 1's closing balance less the
    # season-2 seed charge — the only cost taken before the report (#508).
    assert r2["balance_before"] == s1_balance_after - 200, (
        f"Season 2 balance_before ({r2['balance_before']}) should equal "
        f"season 1 balance_after ({s1_balance_after}) minus the seed charge"
    )


# ---------------------------------------------------------------------------
# AC (#140): plant action changes crop and deducts seed cost
# ---------------------------------------------------------------------------
def test_plant_action_changes_crop(client) -> None:
    """Plant action with crop_key resets crop and deducts seed cost."""
    game_id = _create_game(client)
    # Step 1 day to init weather
    client.post(f"/api/v1/games/{game_id}/step?seed=42")

    resp = client.post(
        f"/api/v1/games/{game_id}/action",
        json={
            "field_id": "f1",
            "action": "plant",
            "params": {"crop_key": "spring_wheat", "patch_idx": 0},
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "executed"
    assert data["action"] == "plant"
    assert data["cost_credits"] > 0
    # Seed cost for wheat should be 150 (from prices.yaml)
    assert data["balance_credits"] < 10000

    # Step to see the crop is now wheat
    resp = client.post(f"/api/v1/games/{game_id}/step?days=10")
    assert resp.status_code == 200
    patches = resp.json()["patches"]["f1"]
    # Patch 0 should now be spring_wheat
    assert patches[0]["crop_key"] == "spring_wheat"


def test_harvest_action_clears_crop_and_settles(client) -> None:
    """Harvest action (#316) clears the crop and returns yield + P&L mid-season.

    Regression: previously `execute_action` had no `harvest` branch, so a
    harvest POST only charged 50 credits and left the crop standing.
    """
    game_id = _create_game(client)
    # Grow the crop for a while so there is grain to settle.
    client.post(f"/api/v1/games/{game_id}/step?days=140&seed=42")

    resp = client.post(
        f"/api/v1/games/{game_id}/action",
        json={"field_id": "f1", "action": "harvest", "params": {"patch_idx": 0}},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "executed"
    assert data["action"] == "harvest"
    assert data["cost_credits"] == 50, "Harvest charges the labor cost"
    # Settlement fields returned inline (so the frontend can surface P&L).
    assert data["grain_g_m2"] > 0.0, "Harvested grain reported"
    assert data["revenue_credits"] > 0, "Harvest produced revenue"
    # profit = revenue - season costs: the 50-credit harvest labor plus the
    # 200-credit creation-time seed charge (#508).
    assert data["profit_credits"] == data["revenue_credits"] - 50 - 200

    # Crop is cleared: a subsequent /step reports a bare patch.
    resp = client.post(f"/api/v1/games/{game_id}/step?days=1")
    assert resp.status_code == 200
    patches = resp.json()["patches"]["f1"]
    assert patches[0]["crop_key"] == "", "Crop cleared after harvest"


def test_harvest_action_enables_report_mid_season(client) -> None:
    """After a harvest action, GET /report succeeds mid-season (#316).

    Regression: /report returned 400 unless a full season completed, because
    `turn_manager.result` was only set by `_finalize_season`.
    """
    game_id = _create_game(client)
    client.post(f"/api/v1/games/{game_id}/step?days=140&seed=42")

    # Report is unavailable before harvesting mid-season.
    pre = client.get(f"/api/v1/games/{game_id}/report")
    assert pre.status_code == 400

    harvest = client.post(
        f"/api/v1/games/{game_id}/action",
        json={"field_id": "f1", "action": "harvest", "params": {"patch_idx": 0}},
    )
    assert harvest.status_code == 200

    report = client.get(f"/api/v1/games/{game_id}/report")
    assert report.status_code == 200
    rj = report.json()
    # Report P&L is consistent with the harvest action's settlement.
    assert rj["revenue_credits"] == harvest.json()["revenue_credits"]
    assert rj["revenue_credits"] > 0


def test_double_harvest_is_noop(client) -> None:
    """A second harvest on a bare patch is a no-op: no charge, no clobber (#341).

    Regression: `execute_action` had no guard, so re-harvesting an
    already-harvested patch charged another 50 credits (revenue 0) and
    overwrote `turn_manager.result` with a zero-grain SeasonResult.
    """
    game_id = _create_game(client)
    client.post(f"/api/v1/games/{game_id}/step?days=110&seed=42")

    first = client.post(
        f"/api/v1/games/{game_id}/action",
        json={"field_id": "f1", "action": "harvest", "params": {"patch_idx": 0}},
    )
    assert first.status_code == 200
    assert first.json()["status"] == "executed"
    balance_after_first = first.json()["balance_credits"]

    report_after_first = client.get(f"/api/v1/games/{game_id}/report").json()

    # Second harvest: the patch is now bare, so it must be a no-op.
    second = client.post(
        f"/api/v1/games/{game_id}/action",
        json={"field_id": "f1", "action": "harvest", "params": {"patch_idx": 0}},
    )
    assert second.status_code == 200
    sj = second.json()
    assert sj["status"] == "no-op", "Re-harvest of a bare patch is a no-op"
    assert sj["cost_credits"] == 0, "No labor charged for a no-op harvest"
    assert sj["revenue_credits"] == 0
    assert sj["balance_credits"] == balance_after_first, "Balance unchanged"

    # turn_manager.result / report is not clobbered by the no-op.
    report_after_second = client.get(f"/api/v1/games/{game_id}/report").json()
    assert (
        report_after_second["revenue_credits"] == report_after_first["revenue_credits"]
    )
    # The per-patch yield captured at the real harvest also survives the no-op.
    assert (
        report_after_second["patches"]["f1"][0]["grain_t_ha"]
        == report_after_first["patches"]["f1"][0]["grain_t_ha"]
    )


def test_report_preserves_per_patch_yield_after_harvest(client) -> None:
    """/report keeps per-patch grain_t_ha and crop after harvest clears the crop (#341).

    Regression: clearing the crop zeroed `grain_biomass_g_m2`, so the per-patch
    `grain_t_ha` in /report read 0.0 even though grain was harvested.
    """
    game_id = _create_game(client)
    client.post(f"/api/v1/games/{game_id}/step?days=140&seed=42")

    harvest = client.post(
        f"/api/v1/games/{game_id}/action",
        json={"field_id": "f1", "action": "harvest", "params": {"patch_idx": 0}},
    )
    assert harvest.status_code == 200
    grain_g_m2 = harvest.json()["grain_g_m2"]
    assert grain_g_m2 > 0.0

    report = client.get(f"/api/v1/games/{game_id}/report")
    assert report.status_code == 200
    patch = report.json()["patches"]["f1"][0]
    # Per-patch yield reflects the harvested grain, not the cleared 0.0.
    assert patch["grain_t_ha"] > 0.0, "Per-patch yield preserved after harvest"
    # The action and report round independently. Compare integer hundredths
    # of t/ha so a one-step rounding difference has an exact tolerance.
    reported_hundredths = round(patch["grain_t_ha"] * 100)
    harvested_hundredths = round(grain_g_m2)
    assert abs(reported_hundredths - harvested_hundredths) <= 1
    # Crop identity survives the clear, so the GYGA lookup resolves to maize's
    # water-limited potential (11.0) rather than the 10.0 empty-crop default.
    assert patch["crop_key"] == "maize"
    assert patch["gyga_potential_t_ha"] == 11.0


def test_replant_resets_harvested_yield_in_report(client) -> None:
    """Replanting after harvest clears the stale per-patch yield in /report (#341)."""
    game_id = _create_game(client)
    client.post(f"/api/v1/games/{game_id}/step?days=110&seed=42")
    client.post(
        f"/api/v1/games/{game_id}/action",
        json={"field_id": "f1", "action": "harvest", "params": {"patch_idx": 0}},
    )

    # Replant a fresh crop; the just-harvested yield must not carry over.
    plant = client.post(
        f"/api/v1/games/{game_id}/action",
        json={
            "field_id": "f1",
            "action": "plant",
            "params": {"crop_key": "maize", "patch_idx": 0},
        },
    )
    assert plant.status_code == 200

    report = client.get(f"/api/v1/games/{game_id}/report")
    assert report.status_code == 200
    patch = report.json()["patches"]["f1"][0]
    # Fresh crop, no grain yet — report reads live state, not the prior harvest.
    assert patch["crop_key"] == "maize"
    assert patch["grain_t_ha"] == 0.0


# ---------------------------------------------------------------------------
# AC (#392): start-season after a per-patch harvest must not KeyError on the
# bare (crop_key="") patch in _reset_all_crops.
# ---------------------------------------------------------------------------
def test_start_season_after_per_patch_harvest_does_not_keyerror(client) -> None:
    """A per-patch harvest leaves a bare patch; start-season must still reset (#392).

    Regression: `_reset_all_crops` called `get_preset("")` for the harvested
    patch (`crop_key=""`), raising `KeyError: ''` → 500. The bare patch must be
    reset crop-free instead, mirroring the load-path fix in #371.
    """
    game_id = _create_multi_patch_game(client)
    # Grow to maturity so patch 0 has grain to harvest.
    client.post(f"/api/v1/games/{game_id}/step?days=110&seed=42")

    # Harvest patch 0 only → it becomes bare (crop_key="").
    harvest = client.post(
        f"/api/v1/games/{game_id}/action",
        json={"field_id": "f1", "action": "harvest", "params": {"patch_idx": 0}},
    )
    assert harvest.status_code == 200
    assert _session(game_id).field_manager.fields["f1"].patches[0].config.crop_key == ""

    # Start a new season: previously this 500'd on get_preset("").
    patches = _run_season(client, game_id, 60, 7)["field_results"]["f1"]
    assert len(patches) == 3
    # Every patch is in a valid state (soil carried across the reset).
    for p in patches:
        assert p["soil_state"] is not None
    # The harvested patch stays bare (crop-free reset); the others keep maize.
    assert patches[0]["crop_key"] == ""
    assert patches[1]["crop_key"] == "maize"
    assert patches[2]["crop_key"] == "maize"

    # Second season boundary: harvest a still-standing patch, then start-season
    # again — the bare-patch reset path holds across multiple seasons.
    harvest2 = client.post(
        f"/api/v1/games/{game_id}/action",
        json={"field_id": "f1", "action": "harvest", "params": {"patch_idx": 1}},
    )
    assert harvest2.status_code == 200
    patches2 = _run_season(client, game_id, 60, 9)["field_results"]["f1"]
    assert patches2[0]["crop_key"] == ""
    assert patches2[1]["crop_key"] == ""
    assert patches2[2]["crop_key"] == "maize"


def test_start_season_normal_reset_path_unchanged(client) -> None:
    """Consecutive seasons without a manual harvest keep the normal reset (#392).

    Guards the common path where every patch still carries a real crop_key at
    the season boundary, so `_reset_all_crops` calls `get_preset("maize")` — the
    bare-patch branch must not perturb it.
    """
    game_id = _create_multi_patch_game(client)
    # Season 1: no manual harvest — every patch keeps crop_key="maize".
    _run_season(client, game_id, 100, 42)
    # Season 2 triggers _reset_all_crops on all-cropped patches (the normal path).
    patches = _run_season(client, game_id, 100, 7)["field_results"]["f1"]
    assert len(patches) == 3
    for p in patches:
        assert p["crop_key"] == "maize", "Cropped patches keep their crop on reset"
        assert p["soil_state"] is not None


# ---------------------------------------------------------------------------
# AC (#359): harvest honors patch_idx, resets _current_crop, mid-season P&L
# ---------------------------------------------------------------------------
def _session(game_id: str):
    """Grab the in-memory GameSession for white-box assertions."""
    from agrogame.api.state import games

    return games[game_id]


def test_harvest_targets_requested_patch_only(client) -> None:
    """Harvesting patch_idx=1 clears only that patch; others stay standing (#359).

    Regression: `_harvest_action` harvested every patch regardless of the
    requested `patch_idx`, so a multi-patch field lost all its standing crops.
    """
    game_id = _create_multi_patch_game(client)
    client.post(f"/api/v1/games/{game_id}/step?days=110&seed=42")

    resp = client.post(
        f"/api/v1/games/{game_id}/action",
        json={"field_id": "f1", "action": "harvest", "params": {"patch_idx": 1}},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "executed"

    step = client.post(f"/api/v1/games/{game_id}/step?days=1&seed=42")
    patches = step.json()["patches"]["f1"]
    # Only patch 1 is cleared; patches 0 and 2 keep their standing maize.
    assert patches[0]["crop_key"] == "maize", "Patch 0 untouched"
    assert patches[1]["crop_key"] == "", "Patch 1 harvested and cleared"
    assert patches[2]["crop_key"] == "maize", "Patch 2 untouched"


def test_harvest_targets_each_patch_across_two_cycles(client) -> None:
    """Sequentially harvesting patch 0 then patch 2 clears exactly those (#359)."""
    game_id = _create_multi_patch_game(client)
    client.post(f"/api/v1/games/{game_id}/step?days=110&seed=42")

    # Cycle 1: harvest patch 0.
    r0 = client.post(
        f"/api/v1/games/{game_id}/action",
        json={"field_id": "f1", "action": "harvest", "params": {"patch_idx": 0}},
    )
    assert r0.json()["status"] == "executed"
    step1 = client.post(f"/api/v1/games/{game_id}/step?days=1&seed=42")
    p1 = step1.json()["patches"]["f1"]
    assert p1[0]["crop_key"] == ""
    assert p1[1]["crop_key"] == "maize"
    assert p1[2]["crop_key"] == "maize"

    # Cycle 2: harvest patch 2 — patch 1 still stands, patch 0 stays bare.
    r2 = client.post(
        f"/api/v1/games/{game_id}/action",
        json={"field_id": "f1", "action": "harvest", "params": {"patch_idx": 2}},
    )
    assert r2.json()["status"] == "executed"
    step2 = client.post(f"/api/v1/games/{game_id}/step?days=1&seed=42")
    p2 = step2.json()["patches"]["f1"]
    assert p2[0]["crop_key"] == ""
    assert p2[1]["crop_key"] == "maize", "Patch 1 still standing after two harvests"
    assert p2[2]["crop_key"] == ""


def test_harvest_on_bare_target_is_noop_even_if_other_patches_stand(client) -> None:
    """Harvesting an already-bare patch is a no-op though other patches stand (#359).

    The no-op guard must be scoped to the requested patch, not "any patch has a
    crop" — otherwise re-harvesting patch 0 would fire on patch 1's crop.
    """
    game_id = _create_multi_patch_game(client)
    client.post(f"/api/v1/games/{game_id}/step?days=110&seed=42")

    first = client.post(
        f"/api/v1/games/{game_id}/action",
        json={"field_id": "f1", "action": "harvest", "params": {"patch_idx": 0}},
    )
    assert first.json()["status"] == "executed"

    # Patch 0 is now bare; re-harvesting it must no-op even though patches 1/2
    # still carry crops.
    second = client.post(
        f"/api/v1/games/{game_id}/action",
        json={"field_id": "f1", "action": "harvest", "params": {"patch_idx": 0}},
    )
    sj = second.json()
    assert sj["status"] == "no-op"
    assert sj["cost_credits"] == 0


@pytest.mark.parametrize(
    ("action", "params"),
    [
        # One past the end is the index a stale three-band client would send.
        ("harvest", {"patch_idx": 1}),
        ("plant", {"crop_key": "maize", "patch_idx": 1}),
        ("harvest", {"patch_idx": 5}),
        ("plant", {"crop_key": "maize", "patch_idx": 2}),
    ],
)
def test_out_of_range_patch_idx_is_400_and_costs_nothing(
    client, action: str, params: dict
) -> None:
    """A patch_idx past the field's last patch is a 400 with no charge (#516).

    Harvest never touches the wrong patch (#359). Plant used to return 200,
    charge seed and plant nothing.
    """
    game_id = _create_game(client)
    client.post(f"/api/v1/games/{game_id}/step?days=110&seed=42")
    sess = _session(game_id)
    balance_before = sess.ledger.balance_credits
    n_costs_before = len(sess.ledger.costs)

    resp = client.post(
        f"/api/v1/games/{game_id}/action",
        json={"field_id": "f1", "action": action, "params": params},
    )
    assert resp.status_code == 400, resp.text
    assert "out of range" in resp.json()["detail"]
    assert sess.ledger.balance_credits == balance_before
    assert len(sess.ledger.costs) == n_costs_before
    # The still-standing crop is untouched.
    step = client.post(f"/api/v1/games/{game_id}/step?days=1&seed=42")
    assert step.json()["patches"]["f1"][0]["crop_key"] == "maize"


def test_harvest_resets_current_crop(client) -> None:
    """Harvest clears orch._current_crop so no stale crop reference persists (#359)."""
    game_id = _create_game(client)
    client.post(f"/api/v1/games/{game_id}/step?days=110&seed=42")

    sess = _session(game_id)
    orch = sess.field_manager.fields["f1"].patches[0].orch
    assert orch._current_crop is not None, "Crop present before harvest"

    client.post(
        f"/api/v1/games/{game_id}/action",
        json={"field_id": "f1", "action": "harvest", "params": {"patch_idx": 0}},
    )
    assert orch._current_crop is None, "Harvest resets _current_crop to None"


def test_harvest_resets_current_crop_per_targeted_patch(client) -> None:
    """Only the targeted patch's _current_crop is reset; others keep theirs (#359)."""
    game_id = _create_multi_patch_game(client)
    client.post(f"/api/v1/games/{game_id}/step?days=110&seed=42")

    sess = _session(game_id)
    patches = sess.field_manager.fields["f1"].patches
    assert all(p.orch._current_crop is not None for p in patches)

    client.post(
        f"/api/v1/games/{game_id}/action",
        json={"field_id": "f1", "action": "harvest", "params": {"patch_idx": 1}},
    )
    assert patches[0].orch._current_crop is not None, "Patch 0 crop reference kept"
    assert patches[1].orch._current_crop is None, "Patch 1 crop reference reset"
    assert patches[2].orch._current_crop is not None, "Patch 2 crop reference kept"


def test_harvest_single_patch_revenue_is_area_scaled(client) -> None:
    """A single patch settles only its area share, never out-earning the field (#359).

    Regression: `_harvest_action` settled a single patch's grain *density* with
    the default ``area_ha=1.0``, so one patch was credited as a whole hectare and
    could out-earn a full-field harvest. Settlement now scales by the targeted
    patches' ``area_fraction`` sum.
    """
    # Full-field harvest (patch_idx defaults to -1 → whole 1 ha field).
    field_game = _create_multi_patch_game(client)
    client.post(f"/api/v1/games/{field_game}/step?days=140&seed=42")
    full = client.post(
        f"/api/v1/games/{field_game}/action",
        json={"field_id": "f1", "action": "harvest", "params": {}},
    ).json()
    assert full["status"] == "executed"
    full_revenue = full["revenue_credits"]
    assert full_revenue > 0

    # Single-patch harvest on an identical game/seed.
    patch_game = _create_multi_patch_game(client)
    client.post(f"/api/v1/games/{patch_game}/step?days=140&seed=42")
    single = client.post(
        f"/api/v1/games/{patch_game}/action",
        json={"field_id": "f1", "action": "harvest", "params": {"patch_idx": 1}},
    ).json()
    assert single["status"] == "executed"
    single_revenue = single["revenue_credits"]

    assert single_revenue > 0, "A harvested patch still earns its area share"
    assert single_revenue < full_revenue, (
        "One patch (~1/3 ha) must not out-earn the whole field — "
        f"single={single_revenue}, full={full_revenue}"
    )


def test_harvest_bad_patch_idx_returns_422(client) -> None:
    """A malformed patch_idx yields a clean 422, not an unhandled 500 (#359 review).

    Regression: `int(req.params.get("patch_idx", -1))` raised ValueError/TypeError
    on non-numeric input, surfacing as a 500. The API boundary now validates it.
    """
    game_id = _create_game(client)
    client.post(f"/api/v1/games/{game_id}/step?days=110&seed=42")

    for bad in ("not-an-int", None, [1, 2]):
        resp = client.post(
            f"/api/v1/games/{game_id}/action",
            json={"field_id": "f1", "action": "harvest", "params": {"patch_idx": bad}},
        )
        assert resp.status_code == 422, f"patch_idx={bad!r} should be a 422"


def test_report_balance_delta_mid_season_reflects_pnl(client) -> None:
    """balance_delta equals the running P&L after a mid-season harvest (#359).

    Regression: /report computed balance_delta as (balance_after -
    balance_before) around its own settlement. A mid-season harvest action had
    already settled the season, so that difference was 0 even though the sale
    changed the balance.
    """
    game_id = _create_game(client)
    client.post(f"/api/v1/games/{game_id}/step?days=110&seed=42")

    harvest = client.post(
        f"/api/v1/games/{game_id}/action",
        json={"field_id": "f1", "action": "harvest", "params": {"patch_idx": 0}},
    )
    hj = harvest.json()
    assert hj["profit_credits"] != 0

    report = client.get(f"/api/v1/games/{game_id}/report").json()
    # Running P&L is revenue − season costs, matching the harvest action's profit.
    assert report["balance_delta"] != 0, "Mid-season balance_delta must not read 0"
    assert report["balance_delta"] == hj["profit_credits"]
    assert report["balance_delta"] == (
        report["revenue_credits"] - report["total_cost_credits"]
    )


def test_report_balance_delta_full_season_equals_profit(client) -> None:
    """When /report settles the season itself, balance_delta is still the P&L (#359)."""
    game_id = _create_game(client)
    # Full season settled by /report (no mid-season harvest action).
    client.post(
        f"/api/v1/games/{game_id}/action",
        json={"field_id": "f1", "action": "irrigate", "params": {"amount_mm": 20}},
    )
    client.post(f"/api/v1/games/{game_id}/step?days=200&seed=42")

    report = client.get(f"/api/v1/games/{game_id}/report").json()
    assert report["balance_delta"] == report["profit_credits"]
    assert report["balance_delta"] == (
        report["revenue_credits"] - report["total_cost_credits"]
    )


# ---------------------------------------------------------------------------
# AC (#371): per-patch revenue accrual — staggered harvests settle once/season
# ---------------------------------------------------------------------------
def _create_uneven_patch_game(client) -> str:
    """3-patch maize field with unequal area shares (0.5 / 0.3 / 0.2)."""
    resp = client.post(
        "/api/v1/games",
        json={
            "fields": [
                {
                    "field_id": "f1",
                    "patches": [
                        {
                            "soil_profile_key": "loam_temperate",
                            "crop_key": "maize",
                            "climate_key": "netherlands_temperate",
                            "area_fraction": area,
                        }
                        for area in (0.5, 0.3, 0.2)
                    ],
                }
            ],
        },
    )
    assert resp.status_code == 200
    return resp.json()["game_id"]


def test_staggered_patch_harvests_accrue_cumulative_revenue(client) -> None:
    """Harvesting patch 0, then 1, then 2 accrues the cumulative sum (#371).

    Regression: settlement was single-shot per season, so only the first patch
    credited revenue and patches 1/2 settled 0.
    """
    game_id = _create_multi_patch_game(client)
    client.post(f"/api/v1/games/{game_id}/step?days=150&seed=42")

    revenues = []
    for patch_idx in (0, 1, 2):
        r = client.post(
            f"/api/v1/games/{game_id}/action",
            json={
                "field_id": "f1",
                "action": "harvest",
                "params": {"patch_idx": patch_idx},
            },
        ).json()
        assert r["status"] == "executed"
        assert r["revenue_credits"] > 0, f"Patch {patch_idx} must earn its share"
        revenues.append(r["revenue_credits"])

    # /report reflects the cumulative staggered total, not just patch 0's.
    report = client.get(f"/api/v1/games/{game_id}/report").json()
    assert report["revenue_credits"] == sum(revenues)
    assert report["revenue_credits"] > revenues[0], "Later patches added revenue"

    # Re-harvesting a cleared patch settles nothing and does not change the total.
    noop = client.post(
        f"/api/v1/games/{game_id}/action",
        json={"field_id": "f1", "action": "harvest", "params": {"patch_idx": 0}},
    ).json()
    assert noop["status"] == "no-op"
    assert noop["revenue_credits"] == 0
    report_again = client.get(f"/api/v1/games/{game_id}/report").json()
    assert report_again["revenue_credits"] == sum(revenues), "No double counting"


def test_full_field_equals_sum_of_patches_unequal_areas(client) -> None:
    """Full-field revenue == Σ per-patch revenue even for unequal areas (#371).

    Full-field settlement is area-weighted, so it matches the sum of the
    per-patch harvests for any area distribution, not only equal-area patches.
    """
    # Full-field harvest of an uneven field.
    full_game = _create_uneven_patch_game(client)
    client.post(f"/api/v1/games/{full_game}/step?days=150&seed=42")
    full = client.post(
        f"/api/v1/games/{full_game}/action",
        json={"field_id": "f1", "action": "harvest", "params": {}},
    ).json()
    assert full["status"] == "executed"

    # Identical game/seed, harvested patch-by-patch.
    staggered_game = _create_uneven_patch_game(client)
    client.post(f"/api/v1/games/{staggered_game}/step?days=150&seed=42")
    per_patch_sum = 0
    for patch_idx in (0, 1, 2):
        r = client.post(
            f"/api/v1/games/{staggered_game}/action",
            json={
                "field_id": "f1",
                "action": "harvest",
                "params": {"patch_idx": patch_idx},
            },
        ).json()
        per_patch_sum += r["revenue_credits"]

    # Equal within integer rounding across three independent settlements.
    assert full["revenue_credits"] == pytest.approx(per_patch_sum, abs=3)


def test_end_of_season_settles_only_standing_after_partial_harvest(client) -> None:
    """End-of-season /report settles standing patches once; total == harvest-all (#371).

    After a partial staggered harvest (patch 0 only), the end-of-season path
    settles the still-standing patches 1/2 exactly once — patch 0 is not
    re-settled — and the season total equals a full-field harvest of the same
    grain state.
    """
    game_id = _create_multi_patch_game(client)
    client.post(f"/api/v1/games/{game_id}/step?days=150&seed=42")

    r0 = client.post(
        f"/api/v1/games/{game_id}/action",
        json={"field_id": "f1", "action": "harvest", "params": {"patch_idx": 0}},
    ).json()
    assert r0["status"] == "executed"

    # /report is the end-of-season trigger: it settles standing patches 1/2.
    report = client.get(f"/api/v1/games/{game_id}/report").json()
    season_total = report["revenue_credits"]
    assert (
        season_total > r0["revenue_credits"]
    ), "Standing grain 1/2 settled at season end"

    # Idempotent: a repeat /report does not re-settle the (now zeroed) grain.
    report_again = client.get(f"/api/v1/games/{game_id}/report").json()
    assert report_again["revenue_credits"] == season_total

    # The season total equals a full-field harvest on an identical game/seed.
    full_game = _create_multi_patch_game(client)
    client.post(f"/api/v1/games/{full_game}/step?days=150&seed=42")
    full = client.post(
        f"/api/v1/games/{full_game}/action",
        json={"field_id": "f1", "action": "harvest", "params": {}},
    ).json()
    assert season_total == pytest.approx(full["revenue_credits"], abs=3)


def test_staggered_harvest_survives_save_load(client, tmp_path, monkeypatch) -> None:
    """Accrued revenue mid-stagger persists through save/load, keeps accruing (#371)."""
    import agrogame.api.routes as _routes

    monkeypatch.setattr(_routes, "_SAVE_DIR", tmp_path)

    game_id = _create_multi_patch_game(client)
    client.post(f"/api/v1/games/{game_id}/step?days=150&seed=42")

    # Harvest patch 0, then save mid-stagger.
    r0 = client.post(
        f"/api/v1/games/{game_id}/action",
        json={"field_id": "f1", "action": "harvest", "params": {"patch_idx": 0}},
    ).json()
    assert r0["revenue_credits"] > 0
    balance_after_r0 = r0["balance_credits"]

    assert client.post(f"/api/v1/games/{game_id}/save").status_code == 200
    assert client.post(f"/api/v1/games/{game_id}/load").status_code == 200

    # Accrued revenue + balance survived the round-trip.
    reloaded = client.get(f"/api/v1/games/{game_id}").json()
    assert reloaded["balance_credits"] == balance_after_r0

    # Harvesting the remaining patches keeps accruing on top of the restored total.
    for patch_idx in (1, 2):
        r = client.post(
            f"/api/v1/games/{game_id}/action",
            json={
                "field_id": "f1",
                "action": "harvest",
                "params": {"patch_idx": patch_idx},
            },
        ).json()
        assert r["status"] == "executed"
        assert r["revenue_credits"] > 0

    report = client.get(f"/api/v1/games/{game_id}/report").json()
    assert (
        report["revenue_credits"] > r0["revenue_credits"]
    ), "Patch 0's accrual survived"


def test_step_response_includes_redox_state(client) -> None:
    """Step response carries per-layer redox_eh and dominant_acceptor.

    Eh follows the gas-diffusion O2 profile. A well-drained loam under five
    days of light rain stays aerobic through the whole profile: upland
    soils sit at +300 to +500 mV (Reddy & DeLaune 2008), so no layer may
    read as reducing.
    """
    game_id = _create_game(client)
    resp = client.post(f"/api/v1/games/{game_id}/step?days=5&seed=42")
    assert resp.status_code == 200
    patches = resp.json()["patches"]["f1"]
    soil = patches[0]["soil_state"]
    # redox_eh should be a list of floats (one per layer)
    assert "redox_eh" in soil
    assert isinstance(soil["redox_eh"], list)
    assert len(soil["redox_eh"]) > 0
    # Every layer of a well-drained loam is aerobic after 5 days of light rain.
    assert min(soil["redox_eh"]) > 0, soil["redox_eh"]
    # dominant_acceptor should be a list of strings
    assert "dominant_acceptor" in soil
    assert isinstance(soil["dominant_acceptor"], list)
    assert len(soil["dominant_acceptor"]) > 0
    assert soil["dominant_acceptor"][0] in ("O2", "NO3", "Fe3+", "CH4")


def test_step_response_includes_micronutrients(client) -> None:
    """Step response should include Fe, Zn, Mn availability (#237)."""
    game_id = _create_game(client)
    resp = client.post(f"/api/v1/games/{game_id}/step?days=5&seed=42")
    assert resp.status_code == 200
    patches = resp.json()["patches"]["f1"]
    soil = patches[0]["soil_state"]
    for elem in ("fe_available", "zn_available", "mn_available"):
        assert elem in soil, f"{elem} missing from soil_state"
        assert isinstance(soil[elem], list)
        assert len(soil[elem]) > 0
        assert all(v >= 0 for v in soil[elem])


def test_step_response_includes_aggregation(client) -> None:
    """Step response should include aggregate fractions and MWD (#248)."""
    game_id = _create_game(client)
    resp = client.post(f"/api/v1/games/{game_id}/step?days=5&seed=42")
    assert resp.status_code == 200
    patches = resp.json()["patches"]["f1"]
    soil = patches[0]["soil_state"]
    for key in ("agg_macro", "agg_meso", "agg_micro", "agg_mwd"):
        assert key in soil, f"{key} missing from soil_state"
        assert isinstance(soil[key], list)
        assert len(soil[key]) > 0
    # Fractions should sum to ~1.0 per layer
    for i in range(len(soil["agg_macro"])):
        total = soil["agg_macro"][i] + soil["agg_meso"][i] + soil["agg_micro"][i]
        assert abs(total - 1.0) < 0.01, f"Layer {i} fractions sum to {total}"
    # MWD should be positive
    assert all(m > 0 for m in soil["agg_mwd"])
    # DailySnapshots should include agg_mwd_surface
    snaps = resp.json().get("daily_snapshots", [])
    if snaps:
        assert "agg_mwd_surface" in snaps[0]
        assert snaps[0]["agg_mwd_surface"] > 0


def test_tillage_reduces_macro(client) -> None:
    """Tillage action via API should reduce macroaggregate fraction (#248)."""
    game_id = _create_game(client)
    # Step a few days to establish baseline
    resp = client.post(f"/api/v1/games/{game_id}/step?days=3&seed=42")
    assert resp.status_code == 200
    soil_before = resp.json()["patches"]["f1"][0]["soil_state"]
    macro_before = soil_before["agg_macro"][0]
    # Apply intensive tillage
    resp = client.post(
        f"/api/v1/games/{game_id}/action",
        json={
            "field_id": "f1",
            "action": "tillage",
            "params": {"intensity": 1.0},
        },
    )
    assert resp.status_code == 200
    assert resp.json()["action"] == "tillage"
    # Step to see the soil state after tillage
    resp = client.post(f"/api/v1/games/{game_id}/step?days=1&seed=42")
    assert resp.status_code == 200
    soil_after = resp.json()["patches"]["f1"][0]["soil_state"]
    macro_after = soil_after["agg_macro"][0]
    assert (
        macro_after < macro_before
    ), f"Tillage should reduce macro: {macro_before} → {macro_after}"
    # Mass conservation: fractions must still sum to ~1.0
    for i in range(len(soil_after["agg_macro"])):
        total = (
            soil_after["agg_macro"][i]
            + soil_after["agg_meso"][i]
            + soil_after["agg_micro"][i]
        )
        assert abs(total - 1.0) < 0.01, f"Layer {i} fractions sum to {total}"


# ---------------------------------------------------------------------------
# AC (#318): action cost preview + soil/crop forecast
# ---------------------------------------------------------------------------
def test_preview_action_returns_cost(client) -> None:
    """POST /action/preview returns cost + affordability without executing."""
    game_id = _create_game(client)
    client.post(f"/api/v1/games/{game_id}/step?seed=42")
    balance_before = client.get(f"/api/v1/games/{game_id}/status").json()[
        "balance_credits"
    ]
    resp = client.post(
        f"/api/v1/games/{game_id}/action/preview",
        json={"field_id": "f1", "action": "irrigate", "params": {"amount_mm": 20}},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["action"] == "irrigate"
    assert data["cost_credits"] > 0
    assert data["affordable"] is True
    # Preview must NOT deduct credits.
    balance_after = client.get(f"/api/v1/games/{game_id}/status").json()[
        "balance_credits"
    ]
    assert balance_after == balance_before


def test_preview_action_unaffordable_flag(client) -> None:
    """Preview flags actions that exceed the balance as not affordable."""
    game_id = _create_game(client)
    client.post(f"/api/v1/games/{game_id}/step?seed=42")
    resp = client.post(
        f"/api/v1/games/{game_id}/action/preview",
        json={"field_id": "f1", "action": "irrigate", "params": {"amount_mm": 100000}},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["affordable"] is False
    assert data["cost_credits"] > data["balance_credits"]


def test_preview_action_unknown_action_rejected(client) -> None:
    game_id = _create_game(client)
    resp = client.post(
        f"/api/v1/games/{game_id}/action/preview",
        json={"field_id": "f1", "action": "nonsense", "params": {}},
    )
    assert resp.status_code == 400


def test_preview_action_unknown_field_rejected(client) -> None:
    game_id = _create_game(client)
    resp = client.post(
        f"/api/v1/games/{game_id}/action/preview",
        json={"field_id": "nope", "action": "irrigate", "params": {}},
    )
    assert resp.status_code == 404


def test_preview_cost_matches_executed_cost(client) -> None:
    """Contract test (AC4): preview cost == executed /action cost, per action."""
    cases = [
        ("irrigate", {"amount_mm": 15}),
        ("fertilize", {"type": "urea", "amount_kg_ha": 40}),
        ("tillage", {"intensity": 0.5}),
        ("plant", {"crop_key": "maize", "patch_idx": 0}),
        ("harvest", {}),
    ]
    for action, params in cases:
        game_id = _create_game(client)
        client.post(f"/api/v1/games/{game_id}/step?seed=42")
        preview = client.post(
            f"/api/v1/games/{game_id}/action/preview",
            json={"field_id": "f1", "action": action, "params": params},
        ).json()
        executed = client.post(
            f"/api/v1/games/{game_id}/action",
            json={"field_id": "f1", "action": action, "params": params},
        ).json()
        assert (
            preview["cost_credits"] == executed["cost_credits"]
        ), f"{action}: preview {preview} != executed {executed}"


def test_forecast_includes_soil_projection(client) -> None:
    """GET /forecast projects water-stress and mineral-N, not just weather."""
    game_id = _create_game(client)
    client.post(f"/api/v1/games/{game_id}/step?seed=42")
    resp = client.get(f"/api/v1/games/{game_id}/forecast?seed=42")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["forecast"]) == 5
    for day in data["forecast"]:
        assert "water_stress" in day
        assert "mineral_n_kg_ha" in day
        assert 0.0 <= day["water_stress"] <= 1.0
        assert day["mineral_n_kg_ha"] >= 0.0


def test_forecast_mineral_n_trend_matches_engine_sign(client) -> None:
    """GET /forecast mineral-N trend agrees in sign with real engine steps (#353).

    Early-season loam maize accumulates root-zone mineral N (SOM net
    mineralisation dominates the tiny uptake). The projection must trend the
    same way, not opposite (the sink-only bug). We compare a 5-day forecast
    anchored on the established state against 5 real no-action engine steps.
    """
    game_id = _create_game(client)

    def _profile_mineral_n(step_resp: dict) -> float:
        soil = step_resp["patches"]["f1"][0]["soil_state"]
        return sum(soil["n_no3"]) + sum(soil["n_nh4"])  # whole-profile kg/ha

    # Establish ~20 days; the final step response gives the anchor soil state.
    before = _profile_mineral_n(
        client.post(f"/api/v1/games/{game_id}/step?days=20&seed=42").json()
    )

    fc = client.get(f"/api/v1/games/{game_id}/forecast?days=5&seed=42").json()[
        "forecast"
    ]
    forecast_n = [d["mineral_n_kg_ha"] for d in fc]
    assert forecast_n[-1] > forecast_n[0], "forecast N should rise, not fall"

    # Step 5 real no-action days on the same weather and re-read profile N.
    after = _profile_mineral_n(
        client.post(f"/api/v1/games/{game_id}/step?days=5&seed=42").json()
    )

    engine_delta = after - before
    forecast_delta = forecast_n[-1] - forecast_n[0]
    assert engine_delta > 0.0, "engine profile mineral N should rise here"
    assert (forecast_delta > 0) == (engine_delta > 0), "sign disagreement (#353)"


# ---------------------------------------------------------------------------
# Profile layout for the diorama slab's faces (#646, ADR-022)
# ---------------------------------------------------------------------------
_PROFILE_KEYS = (
    "layer_thickness_cm",
    "field_capacity",
    "wilting_point",
    "texture",
    "soc_pct",
)


def test_step_soil_state_carries_the_profile_layout(client) -> None:
    """Thickness, FC, WP and texture per layer come from the preset (#646)."""
    game_id = _create_multi_patch_game(client)
    resp = client.post(f"/api/v1/games/{game_id}/step?seed=42")
    assert resp.status_code == 200
    patches = resp.json()["patches"]["f1"]
    for p in patches:
        soil = p["soil_state"]
        for key in _PROFILE_KEYS:
            assert len(soil[key]) == len(soil["water_theta"]), key
    loam = patches[1]["soil_state"]
    assert loam["layer_thickness_cm"] == [25, 35, 40]
    assert loam["field_capacity"] == [0.25, 0.24, 0.22]
    assert loam["wilting_point"] == [0.12, 0.12, 0.11]
    assert loam["texture"] == ["loam"] * 3


def test_step_soil_state_soc_pct_inverts_the_pool_initialisation(client) -> None:
    """SOC % after one day is the preset's OM % x 0.58, van Bemmelen (#646)."""
    game_id = _create_multi_patch_game(client)
    resp = client.post(f"/api/v1/games/{game_id}/step?seed=42")
    assert resp.status_code == 200
    patches = resp.json()["patches"]["f1"]
    # data/soils/presets.yaml organic_matter_pct x 0.58: sandy 1.2/0.8/0.5,
    # loam 2.0/1.5/1.0, clay 3.0/2.2/1.5.
    expected = {
        0: [0.70, 0.46, 0.29],
        1: [1.16, 0.87, 0.58],
        2: [1.74, 1.28, 0.87],
    }
    for idx, soc in expected.items():
        got = patches[idx]["soil_state"]["soc_pct"]
        assert got == pytest.approx(soc, abs=0.01), (idx, got)


def test_step_soil_state_sahel_layers(client) -> None:
    """The Sahel preset's own thicknesses, not the loam's 25/35/40 (#646)."""
    resp = client.post(
        "/api/v1/games",
        json={
            "fields": [
                {
                    "field_id": "f1",
                    "patches": [
                        {
                            "soil_profile_key": "sandy_subsaharan",
                            "crop_key": "sorghum",
                            "climate_key": "sahel_arid",
                            "area_fraction": 1.0,
                        }
                    ],
                }
            ],
        },
    )
    assert resp.status_code == 200
    game_id = resp.json()["game_id"]
    step = client.post(f"/api/v1/games/{game_id}/step?seed=42")
    assert step.status_code == 200
    soil = step.json()["patches"]["f1"][0]["soil_state"]
    assert soil["layer_thickness_cm"] == [20, 40, 50]
    assert soil["texture"] == ["sand"] * 3


# ---------------------------------------------------------------------------
# Soil-response expansion — biology (#317), pore network (#274),
# dynamic soil properties (#253)
# ---------------------------------------------------------------------------
def test_step_response_includes_microbial_biology(client) -> None:
    """Soil state exposes microbial N + fungal fraction, root/stem biomass (#317)."""
    game_id = _create_game(client)
    resp = client.post(f"/api/v1/games/{game_id}/step?days=40&seed=42")
    assert resp.status_code == 200
    soil = resp.json()["patches"]["f1"][0]["soil_state"]

    # Per-layer microbial N (kg/ha) and fungal fraction (0..1)
    for key in ("microbe_n", "fungal_fraction"):
        assert key in soil, f"{key} missing from soil_state"
        assert isinstance(soil[key], list)
        assert len(soil[key]) > 0
    assert all(v >= 0.0 for v in soil["microbe_n"])
    assert all(0.0 <= f <= 1.0 for f in soil["fungal_fraction"])
    # microbe_n and microbe_c should have matching per-layer length
    assert len(soil["microbe_n"]) == len(soil["microbe_c"])

    # Root + stem biomass surfaced (#317)
    assert "root_biomass_g_m2" in soil
    assert "root_layer_fractions" in soil
    assert "stem_biomass_g_m2" in soil
    assert soil["root_biomass_g_m2"] >= 0.0
    # A maize crop mid-season should have accumulated some stem biomass.
    assert soil["stem_biomass_g_m2"] > 0.0
    # Root layer fractions are populated once the crop is rooting: non-negative,
    # summing to ~1 across the rooted profile.
    assert soil["root_layer_fractions"]
    assert all(f >= 0.0 for f in soil["root_layer_fractions"])
    assert abs(sum(soil["root_layer_fractions"]) - 1.0) < 0.02


def test_step_response_includes_plant_n_nni(client) -> None:
    """Soil state + daily snapshots expose plant-N NNI and shoot-N stock (#367).

    Raw NNI is bounded below by 0 and in general not above by 1: it exceeds 1
    under luxury uptake, and only the derived N-stress mapping caps at 1.0. In
    this 40-day window it stays at or below 1 because the N demand is exactly
    the deficit to critical N (#578, ADR-013 amendment 2026-11-18). No N is
    taken up before emergence and there is no demand floor, so the shoot stock
    never runs ahead of the critical target. The settled band (0..2.5) and the
    per-day band (0..12.0) stay as unit/sign guards; the 12.0 band is not
    widened (#560 T1).
    """
    game_id = _create_game(client)
    resp = client.post(f"/api/v1/games/{game_id}/step?days=40&seed=42")
    assert resp.status_code == 200
    data = resp.json()

    # End-of-window soil state carries both scalar fields.
    soil = data["patches"]["f1"][0]["soil_state"]
    for key in ("plant_n_nni", "plant_n_stock_kg_ha"):
        assert key in soil, f"{key} missing from soil_state"
        assert isinstance(soil[key], int | float)
    assert soil["plant_n_stock_kg_ha"] >= 0.0
    assert soil["plant_n_nni"] >= 0.0
    assert 0.0 <= soil["plant_n_nni"] <= 2.5
    # Stock accumulates as the crop takes up N over the window.
    assert soil["plant_n_stock_kg_ha"] > 0.0

    # Per-day snapshots carry the trajectory (needed for the sparkline).
    snaps = data["daily_snapshots"]
    assert snaps
    for s in snaps:
        assert "plant_n_nni" in s
        assert "plant_n_stock_kg_ha" in s
        assert s["plant_n_stock_kg_ha"] >= 0.0
        # Unit/sign guard; not widened (#560 T1).
        assert 0.0 <= s["plant_n_nni"] <= 12.0
    # Demand is the deficit to critical (#578), so no day in the window runs
    # above critical N. Snapshot NNI is rounded to 2 decimals.
    assert max(s["plant_n_nni"] for s in snaps) <= 1.0


def test_plant_n_pre_emergence_sentinel(client) -> None:
    """Pre-emergence / post-``reset_crop`` sentinel: NNI defaults to 1.0 and
    stock to 0.0, so an older client and a not-yet-rooted patch both read a
    sensible value with no divide-by-zero on near-zero shoot DM (#367 / #364).

    ``stock == 0.0`` is the field default and reset value, and a live sim keeps
    it exactly through a pre-emergence day: no N is taken up before emergence
    (#578), while NNI holds the 1.0 sentinel.
    """
    from agrogame.api.models import DailySnapshot, SoilStateResponse

    for model in (SoilStateResponse, DailySnapshot):
        assert model.model_fields["plant_n_nni"].default == 1.0
        assert model.model_fields["plant_n_stock_kg_ha"].default == 0.0

    # Live pre-emergence day: NNI holds the sentinel, stock is exactly zero.
    game_id = _create_game(client)
    resp = client.post(f"/api/v1/games/{game_id}/step?days=1&seed=42")
    assert resp.status_code == 200
    snaps = resp.json()["daily_snapshots"]
    assert snaps, "expected at least one daily snapshot"
    day1 = snaps[0]
    assert day1["plant_n_nni"] == 1.0
    assert day1["plant_n_stock_kg_ha"] == 0.0


def test_step_response_includes_pore_network(client) -> None:
    """Soil state exposes per-layer pore fractions + connectivity (#274)."""
    game_id = _create_game(client)
    resp = client.post(f"/api/v1/games/{game_id}/step?days=5&seed=42")
    assert resp.status_code == 200
    soil = resp.json()["patches"]["f1"][0]["soil_state"]

    for key in (
        "pore_macro_frac",
        "pore_meso_frac",
        "pore_micro_frac",
        "pore_crypto_frac",
        "pore_connectivity",
    ):
        assert key in soil, f"{key} missing from soil_state"
        assert isinstance(soil[key], list)
        assert len(soil[key]) > 0
        assert all(v >= 0.0 for v in soil[key])

    # Connectivity index is bounded 0..1.
    assert all(0.0 <= t <= 1.0 for t in soil["pore_connectivity"])

    # Pore fractions sum to total porosity per layer (Greenland 1977).
    n = len(soil["pore_macro_frac"])
    for i in range(n):
        pore_sum = (
            soil["pore_macro_frac"][i]
            + soil["pore_meso_frac"][i]
            + soil["pore_micro_frac"][i]
            + soil["pore_crypto_frac"][i]
        )
        # Total porosity of arable soils is roughly 0.3–0.6 m³/m³.
        assert 0.2 <= pore_sum <= 0.65, f"Layer {i} pore sum {pore_sum} implausible"

    # Surface macroporosity sparkline field present and plausible.
    snaps = resp.json().get("daily_snapshots", [])
    if snaps:
        assert "pore_macro_frac_surface" in snaps[0]
        assert 0.0 <= snaps[0]["pore_macro_frac_surface"] <= 0.30


def test_step_response_includes_dynamic_soil_properties(client) -> None:
    """Soil state exposes dynamic ksat (mm/day) + porosity per layer (#253)."""
    game_id = _create_game(client)
    resp = client.post(f"/api/v1/games/{game_id}/step?days=5&seed=42")
    assert resp.status_code == 200
    soil = resp.json()["patches"]["f1"][0]["soil_state"]

    for key in ("ksat_mm_day", "porosity"):
        assert key in soil, f"{key} missing from soil_state"
        assert isinstance(soil[key], list)
        assert len(soil[key]) > 0
    # ksat positive; loam surface ksat is O(10–200 mm/day) but bounded well below.
    assert all(k > 0.0 for k in soil["ksat_mm_day"])
    assert soil["ksat_mm_day"][0] < 5000.0
    # Dynamic porosity clamped to physical bounds by effective_porosity().
    assert all(0.30 <= p <= 0.60 for p in soil["porosity"])

    snaps = resp.json().get("daily_snapshots", [])
    if snaps:
        assert "ksat_surface" in snaps[0]
        assert snaps[0]["ksat_surface"] > 0.0


def test_tillage_lowers_dynamic_ksat(client) -> None:
    """Tillage destroys macroaggregates → dynamic surface ksat drops (#253)."""
    game_id = _create_game(client)
    resp = client.post(f"/api/v1/games/{game_id}/step?days=3&seed=42")
    assert resp.status_code == 200
    ksat_before = resp.json()["patches"]["f1"][0]["soil_state"]["ksat_mm_day"][0]

    resp = client.post(
        f"/api/v1/games/{game_id}/action",
        json={"field_id": "f1", "action": "tillage", "params": {"intensity": 1.0}},
    )
    assert resp.status_code == 200
    resp = client.post(f"/api/v1/games/{game_id}/step?days=1&seed=42")
    assert resp.status_code == 200
    ksat_after = resp.json()["patches"]["f1"][0]["soil_state"]["ksat_mm_day"][0]
    assert (
        ksat_after < ksat_before
    ), f"Tillage should lower dynamic ksat: {ksat_before} → {ksat_after}"


def test_bare_soil_has_zero_plant_biomass(client) -> None:
    """Before emergence, root/stem biomass are zero but microbes populated (#317)."""
    game_id = _create_game(client)
    # One day: crop has not emerged yet, so no root/stem biomass.
    resp = client.post(f"/api/v1/games/{game_id}/step?days=1&seed=42")
    assert resp.status_code == 200
    soil = resp.json()["patches"]["f1"][0]["soil_state"]
    assert soil["stem_biomass_g_m2"] == 0.0
    # Microbial fields still populated for bare/unemerged soil.
    assert len(soil["microbe_n"]) > 0
    assert any(v > 0.0 for v in soil["microbe_n"])


# ---------------------------------------------------------------------------
# Lime action (#465)
# ---------------------------------------------------------------------------
def _lime_body(amount_kg_ha: float, layer: int | None = None) -> dict:
    params: dict = {"amount_kg_ha": amount_kg_ha}
    if layer is not None:
        params["layer"] = layer
    return {"field_id": "f1", "action": "lime", "params": params}


def _ph_by_layer(game_id: str) -> list[float]:
    """Per-layer pH straight off the session, with no intervening day step.

    ``/step`` would also expose it (``SoilStateResponse.ph``), but advancing a
    day applies the daily buffering and the N-cycle proton load, which muddies an
    exact before/after comparison.
    """
    from agrogame.api.state import games

    patch = games[game_id].field_manager.fields["f1"].patches[0]
    return list(patch.orch.chem.ph_by_layer)


def _balance(client, game_id: str) -> int:
    return client.get(f"/api/v1/games/{game_id}/status").json()["balance_credits"]


def test_lime_preview_matches_charged_cost(client) -> None:
    """Preview and execute agree exactly, and the price is not truncated.

    Lime is the first input priced below 1 credit/kg (0.075 cr/kg), so an
    int-typed per-kg price would charge 0 or 1000 rather than 75 (#465).
    """
    game_id = _create_game(client)
    body = _lime_body(1000.0)

    preview = client.post(f"/api/v1/games/{game_id}/action/preview", json=body)
    assert preview.status_code == 200
    # labor 50 + 0.075 cr/kg * 1000 kg/ha = 125 credits.
    assert preview.json()["cost_credits"] == 125

    before = _balance(client, game_id)
    resp = client.post(f"/api/v1/games/{game_id}/action", json=body)
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "executed"
    assert data["cost_credits"] == preview.json()["cost_credits"]
    assert data["balance_credits"] == before - 125


def test_lime_cost_rounds_half_up_matching_client(client) -> None:
    """2.5 t/ha costs 238 on both the preview and the action path.

    labor 50 + 0.075 cr/kg * 2500 kg/ha = 237.5 (exact in binary), so half-up
    rounding gives 238 and truncation 237. The Godot client pins the same tier
    at 238 (``LimePicker.cost_for``, test_lime_picker.gd) and shows "238 cr";
    a truncating backend would display one price and charge another.
    """
    game_id = _create_game(client)
    body = _lime_body(2500.0)

    preview = client.post(f"/api/v1/games/{game_id}/action/preview", json=body)
    assert preview.status_code == 200
    assert preview.json()["cost_credits"] == 238

    before = _balance(client, game_id)
    resp = client.post(f"/api/v1/games/{game_id}/action", json=body)
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "executed"
    assert data["cost_credits"] == 238
    assert data["balance_credits"] == before - 238


def test_lime_raises_topsoil_ph_by_a_plausible_fraction(client) -> None:
    """2.5 t/ha on loam_temperate gives roughly +0.3 pH, not +2.5."""
    game_id = _create_game(client)
    before = _ph_by_layer(game_id)[0]
    resp = client.post(f"/api/v1/games/{game_id}/action", json=_lime_body(2500.0))
    assert resp.status_code == 200
    after = _ph_by_layer(game_id)[0]
    assert 0.25 <= after - before <= 0.40


def test_lime_zero_amount_is_a_free_no_op(client) -> None:
    game_id = _create_game(client)
    before_ph = _ph_by_layer(game_id)
    before_balance = _balance(client, game_id)
    resp = client.post(f"/api/v1/games/{game_id}/action", json=_lime_body(0.0))
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "no-op"
    assert data["cost_credits"] == 0
    assert data["balance_credits"] == before_balance
    assert _ph_by_layer(game_id) == before_ph
    # The preview agrees that a no-op is free.
    preview = client.post(
        f"/api/v1/games/{game_id}/action/preview", json=_lime_body(0.0)
    )
    assert preview.json()["cost_credits"] == 0


def test_lime_out_of_range_layer_is_422_and_costs_nothing(client) -> None:
    game_id = _create_game(client)
    n_layers = len(_ph_by_layer(game_id))
    before_balance = _balance(client, game_id)
    resp = client.post(
        f"/api/v1/games/{game_id}/action", json=_lime_body(1000.0, layer=99)
    )
    assert resp.status_code == 422
    assert f"[0, {n_layers})" in resp.json()["detail"]
    assert _balance(client, game_id) == before_balance
    # Preview rejects it the same way rather than quoting a price.
    preview = client.post(
        f"/api/v1/games/{game_id}/action/preview", json=_lime_body(1000.0, layer=99)
    )
    assert preview.status_code == 422


def test_lime_non_integer_layer_is_422(client) -> None:
    game_id = _create_game(client)
    resp = client.post(
        f"/api/v1/games/{game_id}/action",
        json={
            "field_id": "f1",
            "action": "lime",
            "params": {"amount_kg_ha": 1000.0, "layer": "topsoil"},
        },
    )
    assert resp.status_code == 422


def test_lime_targets_the_requested_layer(client) -> None:
    game_id = _create_game(client)
    before = _ph_by_layer(game_id)
    resp = client.post(
        f"/api/v1/games/{game_id}/action", json=_lime_body(2000.0, layer=1)
    )
    assert resp.status_code == 200
    after = _ph_by_layer(game_id)
    assert after[1] > before[1]
    assert after[0] == pytest.approx(before[0])


def test_lime_absurd_rate_saturates_at_ph_ceiling(client) -> None:
    game_id = _create_game(client)
    resp = client.post(f"/api/v1/games/{game_id}/action", json=_lime_body(50_000.0))
    assert resp.status_code == 200
    assert _ph_by_layer(game_id)[0] == pytest.approx(9.0)


# Grape fruit settlement (#448)
# ---------------------------------------------------------------------------
def _create_crop_game(client, crop_key: str, climate_key: str) -> str:
    resp = client.post(
        "/api/v1/games",
        json={
            "fields": [
                {
                    "field_id": "f1",
                    "patches": [
                        {
                            "soil_profile_key": "loam_temperate",
                            "crop_key": crop_key,
                            "climate_key": climate_key,
                            "area_fraction": 1.0,
                        }
                    ],
                }
            ],
            "starting_credits": 10000,
        },
    )
    assert resp.status_code == 200
    return resp.json()["game_id"]


def _grow_and_harvest(client, crop_key: str, climate_key: str, days: int) -> tuple:
    """Grow, harvest, and return ``(response, harvested g/m2, harvest quarter)``."""
    from agrogame.api.routes import _quarter_of
    from agrogame.api.state import games

    game_id = _create_crop_game(client, crop_key, climate_key)
    resp = client.post(f"/api/v1/games/{game_id}/step?days={days}&seed=42")
    assert resp.status_code == 200
    resp = client.post(
        f"/api/v1/games/{game_id}/action",
        json={"field_id": "f1", "action": "harvest", "params": {}},
    )
    assert resp.status_code == 200
    session = games[game_id]
    patch = session.field_manager.fields["f1"].patches[0]
    return resp.json(), patch.harvested_grain_g_m2, _quarter_of(session.current_date)


# Pinned independently of the preset so a changed fraction fails the test:
# García de Cortázar-Atauri et al. 2009, Eq. 3, Wc = -0.82 Cs + 94.40 (%), at
# 24 °Brix -> Wc = 74.72 %, DMF = 1 - 0.7472 (#506).
_GRAPE_DMF = 0.2528


def _expected_revenue(dry_g_m2: float, crop_key: str, dmf: float, quarter: int) -> int:
    from agrogame.game.economy import PriceTable

    # The ledger settles at the real harvest quarter (#508), area 1.0 ha.
    price = PriceTable.load().get_crop_price(crop_key, quarter)
    return int(dry_g_m2 * 10.0 / dmf * 1.0 * price)


def test_grape_season_earns_fruit_revenue(client) -> None:
    """A Kenya grape season sells fruit and earns money (#448, AC4)."""
    dmf = _GRAPE_DMF
    data, fruit_g_m2, quarter = _grow_and_harvest(
        client, "grape", "kenya_highlands", 150
    )
    assert data["harvest_product"] == "fruit"
    assert fruit_g_m2 > 0.0
    assert data["revenue_credits"] > 0
    assert data["revenue_credits"] == _expected_revenue(
        fruit_g_m2, "grape", dmf, quarter
    )
    assert data["sold_kg_ha"] == pytest.approx(fruit_g_m2 * 10.0 / dmf, abs=0.05)


def test_grape_sahel_marginal_season_settles_without_error(client) -> None:
    data, _fruit, _quarter = _grow_and_harvest(client, "grape", "sahel_arid", 150)
    assert data["status"] == "executed"
    assert data["revenue_credits"] >= 0


def test_grain_harvest_reports_grain_product_at_dry_mass(client) -> None:
    """Grain crops: product 'grain', sold mass == dry kg/ha (fraction 1.0)."""
    data, grain_g_m2, _quarter = _grow_and_harvest(
        client, "maize", "netherlands_temperate", 60
    )
    assert data["harvest_product"] == "grain"
    assert data["sold_kg_ha"] == pytest.approx(grain_g_m2 * 10.0, abs=0.05)


# ---------------------------------------------------------------------------
# AC (#487): one day loop; /start-season sets up, /step drives every day
# ---------------------------------------------------------------------------
def test_first_step_after_start_season_consumes_its_weather(client) -> None:
    """Session date and weather index agree after /start-season (#487).

    Before #487, /start-season stepped 150 days without advancing day_index, so
    the next /step replayed the April record on an August session date.
    """
    from datetime import timedelta

    from agrogame.api.state import games

    game_id = _create_game(client)
    setup = client.post(f"/api/v1/games/{game_id}/start-season?days=20&seed=42")
    first_record = games[game_id].weather[0]
    step = client.post(f"/api/v1/games/{game_id}/step?days=1").json()
    assert step["day_number"] == 1
    assert step["weather"]["date"] == first_record.day.isoformat()
    assert step["weather"]["date"] == setup.json()["start_date"]
    # The session date is the day after the consumed record (the /step
    # convention), not ~150 days later as the old embedded loop left it.
    next_day = first_record.day + timedelta(days=1)
    assert step["date"] == next_day.isoformat()


def test_step_after_completed_season_starts_a_new_one(client) -> None:
    """After Run Season completes, the next /step opens a fresh season (#487)."""
    from agrogame.api.state import games

    game_id = _create_game(client)
    _run_season(client, game_id, 20, 42)
    end_date = games[game_id].current_date
    step = client.post(f"/api/v1/games/{game_id}/step?days=1").json()
    s = games[game_id]
    # _reset_session_for_new_season: fresh weather from the session date,
    # consumed from index 0, so the reported record is the next calendar day.
    assert step["day_number"] == 1
    assert s.day_index == 1
    assert step["weather"]["date"] == end_date.isoformat()
    assert s.weather[0].day == end_date


def test_forecast_after_run_season_does_not_regenerate_weather(client) -> None:
    """The client's /forecast after Run Season keeps the season exhausted (#487).

    ``_on_step_complete`` calls ``GET /forecast`` after Run Season's final /step.
    That read must not refill the used-up series, or the next Next Day consumes
    a record 150 days ahead of the session date instead of opening season 2.
    """
    from agrogame.api.state import games

    gid = _create_game(client)
    client.post(f"/api/v1/games/{gid}/start-season?days=150&seed=42")
    client.post(f"/api/v1/games/{gid}/step?days=150")
    end_date = games[gid].current_date
    client.get(f"/api/v1/games/{gid}/forecast")  # what _on_step_complete does
    step = client.post(f"/api/v1/games/{gid}/step?days=1").json()
    assert step["weather"]["date"] == end_date.isoformat()
    assert step["day_number"] == 1


def test_client_run_season_then_next_day_over_two_cycles(client) -> None:
    """Run Season, /forecast, Next Day opens a new season, twice over (#487).

    Multi-cycle guard for the forecast regeneration defect: an exhausted season
    stays exhausted through the read-only /forecast, and only /step opens the
    next season, with the session date and weather index in agreement.
    """
    from agrogame.api.state import games

    gid = _create_game(client)
    for cycle in (1, 2):
        _run_season(client, gid, 150, 42)
        s = games[gid]
        end_date = s.current_date
        assert s.day_index == len(s.weather) == 150

        fc = client.get(f"/api/v1/games/{gid}/forecast")
        assert fc.status_code == 200, fc.text
        # Nothing is left of this season; the next one does not exist yet.
        assert fc.json()["forecast"] == [], f"cycle {cycle}"
        assert s.day_index == len(s.weather) == 150, f"cycle {cycle}"

        run_count_before = s.run_count
        step = client.post(f"/api/v1/games/{gid}/step?days=1").json()
        assert step["day_number"] == 1, f"cycle {cycle}"
        assert step["weather"]["date"] == end_date.isoformat(), f"cycle {cycle}"
        assert s.run_count == run_count_before + 1, f"cycle {cycle}"

        # The outlook now reads forward from the new season's session date.
        fc = client.get(f"/api/v1/games/{gid}/forecast").json()["forecast"]
        assert fc[0]["date"] == s.current_date.isoformat(), f"cycle {cycle}"


def test_two_run_season_cycles_carry_soil_over(client) -> None:
    """Two Run Season cycles complete on one session; soil carries across (#487).

    Season 2's setup resets the crop but must start from season 1's final soil.
    """
    from agrogame.api.state import games

    game_id = _create_multi_patch_game(client)
    r1 = _run_season(client, game_id, 100, 42)
    patches = games[game_id].field_manager.fields["f1"].patches
    theta_end_1 = [list(p.orch.water_state.theta) for p in patches]
    som_end_1 = [p["soil_state"]["som_total_c_g_m2"] for p in r1["field_results"]["f1"]]

    setup = client.post(f"/api/v1/games/{game_id}/start-season?days=100").json()
    assert setup["season_number"] == 2
    assert [list(p.orch.water_state.theta) for p in patches] == theta_end_1
    for p in patches:
        assert p.orch.canopy.state.biomass_g_m2 == 0.0  # crop reset, soil kept

    client.post(f"/api/v1/games/{game_id}/step?days=100")
    r2 = client.get(f"/api/v1/games/{game_id}/status").json()["season_result"]
    assert r2["season_number"] == 2
    assert r2["start_date"] == r1["end_date"]
    som_end_2 = [p["soil_state"]["som_total_c_g_m2"] for p in r2["field_results"]["f1"]]
    assert som_end_2 != som_end_1  # season 2 evolved from season 1's soil


# ---------------------------------------------------------------------------
# AC (#486), restated for #470: nothing in the game layer accumulates on a bus
# ---------------------------------------------------------------------------
# #486 fixed a turn manager that re-subscribed every season. Since #470 the
# manager subscribes nothing and pause detection reads each patch's day record,
# so the invariant is stronger: no game-layer handler on any patch bus, and the
# bus handler count stays flat across seasons and repeated setup.
def _game_layer_handlers(game_id: str) -> int:
    from agrogame.api.state import games
    from agrogame.game.turn import GameTurnManager, PauseDetector

    count = 0
    for fld in games[game_id].field_manager.fields.values():
        for patch in fld.patches:
            for handlers in patch.orch.event_bus._handlers.values():
                count += sum(
                    1
                    for h in handlers
                    if isinstance(
                        getattr(h, "__self__", None), GameTurnManager | PauseDetector
                    )
                )
    return count


def _bus_handler_total(game_id: str) -> int:
    from agrogame.api.state import games

    bus = games[game_id].field_manager.fields["f1"].patches[0].orch.event_bus
    return sum(len(h) for h in bus._handlers.values())


def test_turn_manager_handlers_constant_across_three_seasons(client) -> None:
    """N=3 seasons leave the bus exactly as one season did (#486, #470)."""
    game_id = _create_game(client)
    _run_season(client, game_id, 60, 42)
    after_one = _bus_handler_total(game_id)
    _run_season(client, game_id, 60)
    _run_season(client, game_id, 60)
    assert _bus_handler_total(game_id) == after_one
    assert _game_layer_handlers(game_id) == 0


def test_repeated_setup_within_a_season_does_not_stack_managers(client) -> None:
    """Re-running /start-season mid-season replaces the manager, adds no handler.

    Setup-only /start-season (#487) does not reset the crop within a season, so
    nothing clears the bus between calls (#486).
    """
    from agrogame.api.state import games

    game_id = _create_game(client)
    client.post(f"/api/v1/games/{game_id}/start-season?days=30&seed=42")
    first = games[game_id].turn_manager
    after_first = _bus_handler_total(game_id)
    client.post(f"/api/v1/games/{game_id}/start-season?days=30&seed=42")
    client.post(f"/api/v1/games/{game_id}/start-season?days=30&seed=42")
    assert games[game_id].turn_manager is not first
    assert _bus_handler_total(game_id) == after_first
    assert _game_layer_handlers(game_id) == 0


# ---------------------------------------------------------------------------
# AC (#470): in-season pauses on the /step path
# ---------------------------------------------------------------------------
def _create_single_patch_game(client, soil: str, crop: str, climate: str) -> str:
    resp = client.post(
        "/api/v1/games",
        json={
            "fields": [
                {
                    "field_id": "f1",
                    "patches": [
                        {
                            "soil_profile_key": soil,
                            "crop_key": crop,
                            "climate_key": climate,
                            "area_fraction": 1.0,
                        }
                    ],
                }
            ],
            "starting_credits": 10000,
        },
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["game_id"]


def _sahel_game(client) -> str:
    return _create_single_patch_game(
        client, "sandy_subsaharan", "sorghum", "sahel_arid"
    )


def _step(client, game_id: str, query: str) -> dict:
    resp = client.post(f"/api/v1/games/{game_id}/step?{query}")
    assert resp.status_code == 200, resp.text
    return resp.json()


def _drive_with_stops(client, game_id: str, days: int, seed: int) -> list[dict]:
    """Step a season with stop_on_pause, resuming after every stop."""
    responses = []
    remaining = days
    while remaining:
        r = _step(client, game_id, f"days={remaining}&seed={seed}&stop_on_pause=true")
        responses.append(r)
        remaining = r["days_remaining"]
    return responses


def test_step_without_stop_on_pause_steps_all_days(client) -> None:
    """Default /step keeps stepping the full N and lists the alerts it raised."""
    game_id = _sahel_game(client)
    r = _step(client, game_id, "days=200&seed=42")
    assert (r["days_stepped"], r["days_remaining"], r["day_number"]) == (200, 0, 200)
    assert r["stopped_on_pause"] is False
    interrupts = [e for e in r["pause_events"] if e["interrupt"]]
    assert interrupts and interrupts[0]["reason"] == "drought"
    assert {e["field_id"] for e in r["pause_events"]} == {"f1"}
    status = client.get(f"/api/v1/games/{game_id}/status").json()
    assert status["pause_events"] == r["pause_events"]
    assert status["season_result"]["pause_count"] == len(interrupts)


def test_step_stop_on_pause_stops_after_the_first_interrupt(client) -> None:
    """stop_on_pause stops on the pause day; resuming reproduces the full run."""
    full = _step(client, _sahel_game(client), "days=200&seed=42")
    first = next(e for e in full["pause_events"] if e["interrupt"])

    game_id = _sahel_game(client)
    responses = _drive_with_stops(client, game_id, 200, 42)
    stop = responses[0]
    assert stop["stopped_on_pause"] is True
    assert stop["days_stepped"] == stop["day_number"] == first["day"]
    assert stop["days_remaining"] == 200 - first["day"]
    assert stop["pause_events"][-1] == first
    assert len(stop["daily_snapshots"]) == first["day"]
    assert sum(r["days_stepped"] for r in responses) == 200
    assert [e for r in responses for e in r["pause_events"]] == full["pause_events"]


def test_frost_notice_never_stops_fast_forward(client) -> None:
    """Frost notices never stop /step; only interrupting pauses do.

    #495: Kenya-highland nights chill rice but do not freeze it (frost
    threshold 0 degC, CERES-Rice SLFT), so the season's own weather raises no
    frost notice. Three -2 degC nights in the vegetative stage are injected.
    """
    from dataclasses import replace

    from agrogame.api.routes import _ensure_weather
    from agrogame.api.state import games

    game_id = _create_single_patch_game(
        client, "clay_temperate", "rice", "kenya_highlands"
    )
    s = games[game_id]
    _ensure_weather(s, 42)
    for k in (30, 45, 60):
        s.weather[k] = replace(s.weather[k], tmin_c=-2.0)
    responses = _drive_with_stops(client, game_id, 200, 42)
    notices = [e for r in responses for e in r["pause_events"] if not e["interrupt"]]
    assert notices and {e["reason"] for e in notices} == {"frost_warning"}
    for r in responses:
        stop_day = [e for e in r["pause_events"] if e["day"] == r["day_number"]]
        assert r["stopped_on_pause"] == any(e["interrupt"] for e in stop_day)
    status = client.get(f"/api/v1/games/{game_id}/status").json()
    interrupts = [e for e in status["pause_events"] if e["interrupt"]]
    assert status["season_result"]["pause_count"] == len(interrupts)
    # The notice warns of tomorrow: `day` is 1-based, so weather[day] is the
    # next day's record, and it is the one below the crop's threshold.
    params = s.field_manager.fields["f1"].patches[0].orch.canopy.params
    for e in notices:
        assert s.weather[e["day"]].tmin_c < params.frost_threshold_c, e


def test_run_season_twice_starts_each_season_with_a_clean_slate(client) -> None:
    """Each /start-season clears the alert log, spacing and latches (#470).

    The client's Run Season flow, two seasons: season 2's /status lists only
    what season 2's /step raised, and pause_count counts only those.
    """
    game_id = _sahel_game(client)
    for _ in range(2):
        setup = client.post(f"/api/v1/games/{game_id}/start-season?days=150&seed=42")
        assert setup.status_code == 200, setup.text
        fired = _step(client, game_id, "days=150")["pause_events"]
        status = client.get(f"/api/v1/games/{game_id}/status").json()
        assert fired and status["pause_events"] == fired
        interrupts = sum(1 for e in fired if e["interrupt"])
        assert status["season_result"]["pause_count"] == interrupts


def test_phase_and_pause_count_through_a_season(client) -> None:
    """planning → executing → settling, with the real interrupt count (#470)."""
    game_id = _sahel_game(client)
    assert client.get(f"/api/v1/games/{game_id}/status").json()["phase"] == "planning"
    client.post(f"/api/v1/games/{game_id}/start-season?days=200&seed=42")
    assert client.get(f"/api/v1/games/{game_id}/status").json()["phase"] == "executing"
    r = _step(client, game_id, "days=200")
    status = client.get(f"/api/v1/games/{game_id}/status").json()
    assert status["phase"] == "settling"
    interrupts = [e for e in r["pause_events"] if e["interrupt"]]
    assert status["season_result"]["pause_count"] == len(interrupts) >= 1


def test_harvest_result_reports_pauses_so_far(client) -> None:
    """A mid-season harvest records the interrupts raised up to that day."""
    game_id = _sahel_game(client)
    r = _step(client, game_id, "days=200&seed=42&stop_on_pause=true")
    resp = client.post(
        f"/api/v1/games/{game_id}/action", json={"field_id": "f1", "action": "harvest"}
    )
    assert resp.status_code == 200, resp.text
    status = client.get(f"/api/v1/games/{game_id}/status").json()
    assert status["season_result"]["pause_count"] == 1 == len(r["pause_events"])


def test_new_season_starts_with_fresh_alerts(client) -> None:
    """A season boundary clears the log and re-arms every latch: no carry-over."""
    from agrogame.api.state import games

    game_id = _sahel_game(client)
    s1 = _step(client, game_id, "days=200&seed=42")["pause_events"]
    s2 = _step(client, game_id, "days=200&seed=42")["pause_events"]
    status = client.get(f"/api/v1/games/{game_id}/status").json()
    assert status["pause_events"] == s2
    for season in (s1, s2):
        keys = [(e["field_id"], e["reason"], e["day"]) for e in season]
        assert len(keys) == len(set(keys))
        assert any(e["reason"] == "drought" for e in season)
    assert games[game_id].pause_detector is not None


def test_pause_latch_survives_save_load_without_duplicate(
    client, tmp_path, monkeypatch
) -> None:
    """Save just after an N alert, load, continue: the alert does not refire."""
    import agrogame.api.routes as _routes
    from agrogame.api.state import games
    from agrogame.game.turn import PauseConfig, PauseReason

    monkeypatch.setattr(_routes, "_SAVE_DIR", tmp_path)
    game_id = _create_game(client)  # NL loam maize: N fires mid-vegetative
    r = _step(client, game_id, "days=200&stop_on_pause=true")
    assert [e["reason"] for e in r["pause_events"]] == ["nutrient_deficiency"]
    before = client.get(f"/api/v1/games/{game_id}/status").json()["pause_events"]

    assert client.post(f"/api/v1/games/{game_id}/save").status_code == 200
    assert client.post(f"/api/v1/games/{game_id}/load").status_code == 200
    assert client.get(f"/api/v1/games/{game_id}/status").json()["pause_events"] == (
        before
    )

    # Step until the N condition has held onset_days in a row after the load:
    # a latch reloaded fresh (armed, zero counters) would have fired by then.
    onset = PauseConfig().n_onset_days
    later: list[dict] = []
    for _ in range(30):
        later += _step(client, game_id, "days=1")["pause_events"]
        detector = games[game_id].pause_detector
        latch = detector.latch("f1", PauseReason.NUTRIENT_DEFICIENCY)
        if latch.run_days >= onset:
            break
    assert latch.run_days >= onset, "N stress never re-held; test proves nothing"
    assert not latch.armed
    assert [e for e in later if e["reason"] == "nutrient_deficiency"] == []


def test_save_load_keeps_a_deferred_reason(client, tmp_path, monkeypatch) -> None:
    """A reason deferred by interrupt spacing is still deferred after load."""
    import agrogame.api.routes as _routes
    from agrogame.api.state import games
    from agrogame.game.turn import PauseReason

    monkeypatch.setattr(_routes, "_SAVE_DIR", tmp_path)
    game_id = _create_game(client)
    _step(client, game_id, "days=5")
    detector = games[game_id].pause_detector
    latch = detector.latch("f1", PauseReason.NUTRIENT_DEFICIENCY)
    latch.deferred, latch.run_days = True, 4
    detector._last_interrupt_day["f1"] = 4
    expected = detector.to_dict()
    client.post(f"/api/v1/games/{game_id}/save")
    client.post(f"/api/v1/games/{game_id}/load")
    assert games[game_id].pause_detector.to_dict() == expected
