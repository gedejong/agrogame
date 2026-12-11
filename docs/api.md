---
module: agrogame.api
doc_type: module
references:
  - "FastAPI documentation — REST API patterns"
  - "ADR-005 — Frontend architecture (Godot ↔ FastAPI)"
key_classes: []
key_events: []
primary_tests:
  - tests/test_api.py
  - tests/test_api_multifield.py
related_adrs: [ADR-002, ADR-003, ADR-005, ADR-017]
---

# API

FastAPI REST API for AgroGame. Powers the Godot frontend (ADR-005) and any
external automation. In-memory game sessions are keyed by `game_id`.

## Endpoints (selected)

- `POST /api/v1/games` — create a game session from
  `{"fields": [{"field_id", "patches": [...]}], "starting_credits"}`. The body
  is rejected with **422**, and no session is created, when (#547, #552):
  - `fields` is empty (a game needs at least one field);
  - two fields share a `field_id` (the detail names it);
  - a field has an empty `patches` list (the detail names the field);
  - a patch's `climate_key` is not a climate preset (the detail names the
    field, the patch index and the valid keys, currently `kenya_coast_lowland`,
    `kenya_highlands`, `netherlands_temperate` and `sahel_arid`);
  - a patch's `crop_key` is not a crop preset, or its `soil_profile_key` is
    not a soil preset (the detail names the field, the patch index and the
    valid keys). An empty `crop_key` is a bare, fallow patch (#542) and is
    accepted;
  - a patch's `area_fraction` lies outside (0, 1] (the detail names the field,
    the patch index and the value), even when the field still sums to 1, so a
    1.5 / -0.5 split or a zero-area patch is rejected;
  - a field's patch `area_fraction`s do not sum to 1.0 within ±0.01, so the
    sum must lie in [0.99, 1.01] (the detail names the field, the sum and the
    tolerance). This is the bound `FieldManager` enforces
    (`AREA_FRACTION_SUM_TOLERANCE`), so fractions rounded to three places
    (3 × 0.333 = 0.999) are accepted;
  - the patches carry more than one distinct `climate_key` (the detail lists
    them). Weather is farm-level, so a game has one climate (ADR-002).

  A duplicate `field_id`, an empty `patches` list, an unknown climate, crop or
  soil key and an off-sum area split used to fail with a 500. An empty
  `fields` list used to create a session whose `/forecast` then failed with a
  500, and an out-of-range patch area used to be accepted whenever the field
  summed to 1. A second climate used to be accepted and then ignored, because
  weather follows the first patch's climate.
- `POST /api/v1/games/{game_id}/plan`: set a management plan,
  `{"field_id", "events": [{"day", "action", "params"}]}`, on every patch of
  the field; 404 for an unknown `field_id`.
- `POST /api/v1/games/{game_id}/revise`: replace the events from `from_day`
  on in the plan of the session's turn manager with `events`; 400 when there
  is none. The request's `field_id` is not read.
- `POST /api/v1/games/{game_id}/start-season` — set up a season (crop and
  ledger reset from season 2 on, seeded weather) **without stepping**; see below
- `POST /api/v1/games/{game_id}/step` — advance N days, returning daily snapshots
  and in-season alerts; `stop_on_pause=true` stops on an interrupting alert.
  `som_total_c_g_m2` (on `soil_state`, each patch's day result and `/report`) is
  the whole-profile SOM carbon in g C/m²: the pool arrays are kg C/ha and the
  field is their sum ÷ 10. Before #629 it carried the kg C/ha sum, 10× high.
  The `soil_state` nutrient arrays are the engine's pools, unconverted, per
  layer: `n_no3`, `n_nh4`, `n_organic` and `microbe_n` in kg N/ha,
  `p_available` in kg P/ha, `s_available` (dissolved sulfate, adsorbed S
  excluded; #738) in kg S/ha and `microbe_c` in kg C/ha. A 50 kg N/ha urea
  dressing raises `n_nh4[0]` by 50.0. `daily_snapshots[].n_available_total` is
  the whole-profile NO₃ + NH₄ in kg N/ha (1 dp). Before #693 the schema called
  these g/m², so the Soil Analysis panel and History's "N available" read 10×
  high.
  `soil_state` also carries the profile layout the diorama slab's cut faces
  draw (#646, ADR-022), additive, per layer top-down and each the length of
  `water_theta`: `layer_thickness_cm` (cm), `field_capacity` and
  `wilting_point` (m³/m³), `texture` (`sand`, `sandy_loam`, `loam`,
  `clay_loam`, `clay` or `peat`) and `soc_pct`, the soil organic carbon in %
  by mass: 100 × (labile + intermediate + stable kg C/ha) / (bulk density
  g/cm³ × thickness cm × 1e5), the inverse of the OM % to kg C/ha conversion
  in `SOMPools.initialize_from_profile`. The slab reads these, and the Soil
  Analysis panel (View soil) labels each layer's depth from
  `layer_thickness_cm`: the Sahel profile's 20/40/50 cm layers read 0–20,
  20–60 and 60–110 cm. A payload without it shows "Layer 1" and so on (#647).
- `POST /api/v1/games/{game_id}/action` — apply a management action (plant,
  irrigate, fertilize, harvest, …). `plant` and `harvest` take an optional
  `patch_idx` (default `-1`: every patch). An index at or past the field's
  patch count returns **400** and records no cost (#516); it used to return
  200, and `plant` charged seed while planting nothing. `plant` charges seed
  per ha × each targeted patch's `area_fraction`, rounded per patch, exactly
  as the creation-time seed charge does (#525): on the default field one patch
  of maize costs 67, all three 201.
  Every `/action` reply carries `date` (ISO session date after the action,
  additive, #631). A `harvest` reply also carries `settlements`, one entry per
  crop group settled (a full-field harvest is one entry today), and `[]` for
  every other action and for a no-op. Each entry holds `crop_key`, `product`
  (`grain` or `fruit`), `patch_indices`, `area_ha` (ha), `dry_kg_ha` (kg/ha
  dry mass), `dry_matter_fraction` (0 to 1), `sold_kg_ha` (kg/ha fresh),
  `sold_kg` (kg over the area), `quarter` (1 to 4), `base_credits_per_kg`,
  `seasonal_multiplier`, `price_credits_per_kg` (base x multiplier, cr/kg) and
  `revenue_credits` (ledger delta, credits; the reply's `revenue_credits` is
  their sum). The client renders these as the harvest receipt.
- `POST /api/v1/games/{game_id}/action/preview` — estimate an action's credit
  cost and affordability without executing it (same cost source as `/action`).
  `patch_idx` is validated as on `/action`, with the same 422 and 400 (#525)
- `GET /api/v1/games/{game_id}/status`: the same `GameStatusResponse` as
  `GET /api/v1/games/{game_id}` below, plus `season_result` once a season
  result is recorded.
- `GET /api/v1/games/{game_id}` — current session state, including `fields`
  (#516): each `field_id` maps to its patches in order, each
  `{patch_idx, soil_profile_key, soil_name, crop_key, climate_key,
  area_fraction}` with the patch's current config (`crop_key` is `""` after a per-patch harvest). `soil_name` is the soil
  preset's display name from `data/soils/presets.yaml` (e.g. `Loam - Temperate`),
  which the client shows instead of deriving a label from the key (#629).
  Each patch also carries its current soil under the same names as a `/step`
  patch (#688): `soil_state` (a full `SoilStateResponse`), `soil_theta_surface`
  (top-layer θ, m³/m³), `som_total_c_g_m2` (total SOM carbon, g C/m²) and
  `root_depth_cm` (cm). They hold the day-0 state on a new game and the live
  state on a stepped or loaded one, so the client draws the slab faces, the
  tiles' soil and the status line on load, before the next step.
  Since #701 each patch carries every `/step` patch member under the same name,
  built by the same code: also `crop_stage`, `dev_stage`, `lai`, `grain_g_m2`,
  `water_stress`, `growth_vs_potential`, `root_zone_water_fraction`,
  `depletion_fraction_p` and `events`. Right after a `/step` these equal that
  reply's patch exactly. The reply also carries `date` (the session date, ISO,
  as `/step`'s `date`) and `weather` (the last stepped day's
  `DayWeatherResponse`, `null` before the first step of a season), and
  `current_day` is the number of days stepped this season (it read 0 after any
  `/step` before #701). The client applies the reply as it applies a step reply.
  On every `/step` and `GET` reply `date` is the session date: the day the
  next `/step` simulates, the day an `/action` lands on and the first
  `/forecast` row. `weather` is the day before it, the last stepped day, and
  carries that day's own `date`, which the HUD weather label shows as `MM-DD`
  beside its temperatures and rain (#709).
  A new game reads `crop_stage` `planted`, `growth_vs_potential` `null` and
  `root_zone_water_fraction` 1.0 (the field-capacity start). **Caveat:** the
  event recorder is not saved, so after `/load` each patch's `events` is `[]`
  until the next step; the Water and Nutrients gauges and the stress icons,
  which read `events`, show no stress until then (issue 530 owns saving it).
  `fields` lists every field in creation order, and the client lays out every
  field from it (#600): fields as row bands of the 6x6 map in this order, each
  field's patches as column bands, and day results, Plant and Harvest mapped by
  (field, patch). `GET /status` carries the same
  `fields`, and also the same `current_day`, `date` and `weather` (#701). An unknown `game_id` is a 404.
  Both also carry `forecast` (#714): the first field's outlook (creation
  order, the field `/forecast` projects without `field_id`), the same
  `ForecastDayResponse` rows `/forecast` returns for it, built by the same
  helper, over `min(5, days left)` days; `[]` once the season's series is
  exhausted (day 200), and no refill. The client fills its 5-day outlook from
  it on load, so the load stays one request. Unlike `/forecast`, these reads
  change nothing: before the game's first `/step` there is no series yet, so
  the outlook previews the default-seed (42) series without storing it, and a
  later `/step?seed=N` still generates and plays seed N (its outlook then
  differs from the preview; the client always plays 42). `/forecast` still
  stores the series it generates, which pins that season's seed.
  Both also carry `action_costs` (#717): the action bar's four
  `/action/preview` replies on the first field (creation order), keyed
  `irrigate`, `fertilize`, `tillage` and `lime`, each an
  `ActionPreviewResponse` built by the same helper as `/action/preview`, with
  the params the client previews: `{"amount_mm": 20}`,
  `{"type": "urea", "amount_kg_ha": 25.0}` (the cheapest Fertilize tier),
  `{"intensity": 0.8}` and `{"amount_kg_ha": 1000.0, "layer": 0}` (the
  cheapest Lime tier). These prices read only the price table, so they do not
  vary by field or day today; `balance_credits` and `affordable` follow the
  ledger. The client prices and gates the bar from them on load, so the load
  stays one request. A read: it prices and changes nothing.
- `GET /api/v1/games/{game_id}/forecast?field_id=<id>` — short-range forecast:
  weather plus a projected water-stress and mineral-N trajectory for decision
  support, anchored on patch 0 of `field_id` (#547). Without `field_id` it
  projects the first field, exactly as before. An unknown `field_id` is a 404.
  The weather part is the same for every field. Each row's projection (#689):
  - `water_stress` is the day's projected Ta/Tp, the quantity the Water gauge
    reads (1.0 when there is no potential transpiration). The bucket is the
    root zone floored at layer 0; the projection calls the engine's
    Priestley-Taylor ET0, Beer's-law E/T split, SCS runoff, Ritchie (1972)
    soil evaporation with the patch's stage clock and residue cover, and
    FAO-56 Ks with the crop's p.
  - `mineral_n_kg_ha` is root-zone NO3 + NH4 in kg/ha, as the engine holds its
    pools, rounded to 0.01. The anchor day's engine fluxes are held over the
    horizon: SOM net mineralisation (scaled by Q10 = 2 to each day's
    temperature) and plant N uptake, plus root-zone deepening and NO3 leaching
    by the engine's mixing-cell rule. Until #693 the Soil panel's NO3 and NH4
    read ten times higher than this.
- `GET /api/v1/games/{game_id}/report` — end-of-season harvest report
- `POST /api/v1/games/{game_id}/save`: write the session to
  `$AGROGAME_SAVE_DIR/<game_id>.agrosave.json` (default directory `saves`),
  with a schema version and a checksum (ADR-001).
- `POST /api/v1/games/{game_id}/load`: replace the session with that file;
  404 when there is none, 400 when it is not JSON or its schema version or
  checksum does not match.

## One day loop (#487)

`/step` is the only path that advances simulation days, so per-day behaviour
(snapshots, recorder events, pause detection) exists in one place.
`/start-season` used to run its own embedded 150-day loop; it now only sets the
season up and returns a `SeasonStartedResponse`:

```json
{"season_number": 1, "start_date": "2024-04-01", "season_days": 150, "day_number": 0}
```

A client runs a whole season with `/start-season` followed by
`/step?days=<season_days>`. End-of-season results come from that final `/step`
(`season_complete: true`), `GET /status` (`season_result`) and `/report`.
Driven this way, a season is numerically identical to the old embedded loop.

## In-season alerts (#470, ADR-017)

Every `/step` response lists the alerts raised on the days it stepped:

```json
{"pause_events": [{"day": 6, "field_id": "field_1", "reason": "drought",
  "message": "Drought: water stress Ks 0.33 below 0.40", "interrupt": true,
  "patch_indices": []}],
 "days_stepped": 6, "days_remaining": 194, "stopped_on_pause": true}
```

`reason` is `drought`, `nutrient_deficiency`, `frost_warning` or
`harvest_ready`. Frost is a notice (`interrupt: false`) and never stops a step.
`harvest_ready` (#590, ADR-018) is interrupting. It is raised once per patch per
crop cycle, on the first day the patch's crop is at maturity, or on the first
day ADR-017's interrupt spacing (more than 3 days after the field's previous
interrupt) allows. `patch_indices` lists the newly mature patches of
`field_id`; it is `[]` for the other reasons. A bare patch is never announced,
a load does not announce a crop again, and a crop sown by Plant is announced
when it matures. The Godot client shows `harvest_ready` in its stop banner,
naming the crops on the listed patches, and its Harvest button harvests the
first listed patch still standing (#494). By default `/step` steps all N days. With `stop_on_pause=true` it stops after the first day on which an
interrupting alert fires, and `days_remaining` is the part of the request left
unstepped, so a client resumes with `/step?days=<days_remaining>`. Stopping and
resuming gives the same simulation as one uninterrupted call. `GET /status`
returns this season's alerts, and `season_result.pause_count` counts the
interrupting ones.

`daily_snapshots[]` also carries `root_depth_cm` (cm, 1 dp), the same value as
`patches[...].root_depth_cm` on that day; 0.0 for a bare patch (#630).
`HeatDamageApplied` and `FrostDamageApplied` events carry `threshold_c` (°C), the
crop's heat or frost threshold, so a client can say what a damage day crossed (#630).

## Crop gauges (#660)

Each `patches[...]` day result carries what the Quick Status card's gauges read:

| Field | Meaning |
|---|---|
| `water_stress` | The **growth water factor**, not Ks: the running mean of daily Ta/Tp over the crop's `stress_memory_days` times the VPD RUE factor; 2 dp. Today's Ks is the last `WaterStressComputed.stress` in `events`, the value the ADR-017 drought alert reads. |
| `growth_vs_potential` | Shoot biomass so far over the biomass of a read-only **potential-production shadow canopy**: the same crop, same light, temperature and VPD factor, with water and nutrients unlimited and no frost, waterlogging or drought-senescence damage (van Ittersum & Rabbinge 1997, *Field Crops Res.* 52:197-208). 0 to 1, 3 dp; `null` on a bare patch and before the potential has any biomass (before emergence). It freezes at maturity as the season's realised share of potential. |
| `root_zone_water_fraction` | Plant-available water over total available water (TAW) in the root zone (FAO-56 Eq. 82), with the root depth floored at the top layer's thickness; 3 dp. Uncapped: above 1 when the profile is wetter than field capacity (peat), 0.0 when TAW is 0. Set on bare patches too. |
| `depletion_fraction_p` | The crop's FAO-56 Table 22 depletion fraction p for no stress (RAW = p · TAW, Eq. 83): maize, sorghum and both wheats 0.55, soybean 0.50, rice 0.20 (Table 22 footnote 4, applied to TAW), grape 0.45 (wine). `null` on a bare patch. The engine's water stress reads the same p, adjusted for the day's ETc (FAO-56 Eq. 84, ADR-023); this field reports the unadjusted Table 22 value. |

`daily_snapshots[]` carries `root_zone_water_fraction` as well, equal to that
day's `patches[...]` value, so the History panel's Water tab plots the Water and
Root zone gauges for every stepped day (#669). Each snapshot's Water value is
the last `WaterStressComputed.stress` in its `events`.

The shadow canopy is saved with the patch (`potential_canopy_state`, optional in
schema v1); a save without it seeds the potential from the actual canopy. A
crop change starts a fresh one. It changes no simulated quantity.

## Event payloads (#562)

`/step` lists each day's simulation events in `patches[...].events` and
`daily_snapshots[].events`; [API events](api-events.md) is the per-type
reference. Every event `data` value is plain JSON data, and two identical runs
(same game, same seed) return byte-identical `/step` responses:

- A nested record is an object of its fields. `DayTick.drivers`, set on the
  `water` and `et` phases and `null` on the others, is
  `{"rainfall_mm", "irrigation_mm", "evaporation_mm", "rainfall_intensity_mm_hr"}`.
- A date is an ISO string (`"sim_date": "2024-04-01"`), and an enum is its
  value (`StageChanged` stages are `"emerged"`, `"flowering"`, … as in
  `crop_stage`).
- The emit wall-clock `timestamp` is not sent. Simulated time is the
  response's `date`.

`DayTick.drivers` used to go out as Python's
`<agrogame.soil.water.types.DailyDrivers object at 0x…>`, stage changes as
`PhenologyStage.EMERGED`, and every event carried the server's wall-clock
`timestamp`, so no two runs matched byte for byte. The client reads none of
these fields. A payload value with no JSON form is now a server error naming
its type, where it used to be sent as its repr. A unit test discovers every
`BaseEvent` subclass in `agrogame` and serialises one instance of each, so a
new event type with such a field fails in CI rather than during play.

## Simulation errors (#606)

A simulation handler that raises fails the request with **500** and names the
failing handler and event type:

```json
{"detail": "agrogame.atmosphere.et.runtime.ETRuntime._on_day_tick raised AttributeError while handling DayTick",
 "handler": "agrogame.atmosphere.et.runtime.ETRuntime._on_day_tick",
 "event_type": "DayTick"}
```

This is a simulation defect, not a bad request. The server logs it at ERROR
with the traceback, and the body carries no traceback or exception message.
The mapping is app-wide, so `/action`, `/start-season` and `/load` answer
the same way as `/step`. The session is **not rolled back**: its patches may be partly stepped, so the
client should start a new game. The Godot client treats any non-200 `/step`
as "Step failed — backend error" and does not read the body. Such a handler
error used to be swallowed, and `/step` returned 200 with that day's physics
missing.

## Run

```bash
poetry install -E api
make serve-api
```

The API binds to `localhost:8000` by default; the Godot client points at
`localhost:8000/api/v1/`.

## Architecture

Routes live in `agrogame/api/routes.py`. Pydantic request/response models
in `agrogame/api/models.py`. Session state held in `agrogame/api/state.py`.
Game logic delegates to `agrogame.game` (economy, turns) and
`agrogame.sim` (orchestrator).
