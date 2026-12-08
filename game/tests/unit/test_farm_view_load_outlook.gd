extends GutTest
## A load fills the 5-day outlook (#714): since #714 GET /games/{id} carries the
## first field's outlook as `forecast`, the rows /forecast sends for it, and the
## view applies them on load without another request (#701's one-request load).
## The rows are the backend's GET replies after seed-42 steps (NL maize on three
## soils, Sahel sorghum), measured on the #714 branch.

const FarmViewScene = preload("res://scenes/farm_view.tscn")
const ActiveTest = preload("res://tests/unit/test_farm_view_active.gd")
const ApiClientTest = preload("res://tests/unit/test_api_client.gd")
const LoadDayTest = preload("res://tests/unit/test_farm_view_load_day.gd")
const ForecastPanel = preload("res://scripts/forecast_panel.gd")

const NL_DAY0 := [
	["2024-04-01", 5.8, 15.8, 4.2, 1.0, 1.81],
	["2024-04-02", 4.0, 17.6, 1.3, 1.0, 1.92],
	["2024-04-03", 7.4, 16.6, 3.1, 1.0, 2.03],
	["2024-04-04", 8.5, 19.3, 0.3, 1.0, 2.14],
	["2024-04-05", 8.0, 16.4, 3.1, 1.0, 2.26],
]
const NL_DAY92 := [
	["2024-07-02", 15.8, 25.3, 3.9, 0.714, 8.19],
	["2024-07-03", 16.7, 22.8, 1.1, 0.614, 8.23],
	["2024-07-04", 15.3, 21.4, 3.2, 0.636, 8.26],
	["2024-07-05", 11.5, 21.4, 4.2, 0.72, 8.28],
	["2024-07-06", 11.9, 23.2, 4.6, 0.805, 8.3],
]
const SAHEL_DAY0 := [
	["2024-04-01", 26.3, 40.6, 0.0, 1.0, 1.07],
	["2024-04-02", 24.3, 41.4, 0.0, 1.0, 1.15],
	["2024-04-03", 26.8, 42.6, 0.0, 1.0, 1.22],
	["2024-04-04", 25.0, 41.3, 0.0, 1.0, 1.3],
	["2024-04-05", 27.3, 38.7, 0.0, 1.0, 1.37],
]
const SAHEL_DAY92 := [
	["2024-07-02", 25.2, 34.6, 3.3, 1.0, 3.44],
	["2024-07-03", 23.9, 34.3, 0.0, 1.0, 3.51],
	["2024-07-04", 22.5, 35.0, 0.0, 1.0, 3.58],
	["2024-07-05", 25.7, 32.0, 0.0, 1.0, 3.65],
	["2024-07-06", 24.0, 34.1, 0.0, 1.0, 3.73],
]
## ScenarioCatalog's "Sahel sorghum (drought)".
const SAHEL := 2

var _auto_soil_view: bool
var _fx: Node


func before_each() -> void:
	_auto_soil_view = ProjectSettings.get_setting("agrogame/debug/auto_soil_view", false)
	ProjectSettings.set_setting("agrogame/debug/auto_soil_view", false)
	_fx = autofree(LoadDayTest.new())


func after_each() -> void:
	ProjectSettings.set_setting("agrogame/debug/auto_soil_view", _auto_soil_view)
	GameState.game_id = ""


## `rows` as /forecast's ForecastDayResponse list.
func _forecast(rows: Array) -> Array:
	return rows.map(
		func(r: Array) -> Dictionary:
			return {
				"date": r[0],
				"tmin_c": r[1],
				"tmax_c": r[2],
				"rain_mm": r[3],
				"water_stress": r[4],
				"mineral_n_kg_ha": r[5],
			}
	)


## Scenario `option`'s day-0 GET reply (a server since #701), with `rows` as its
## `forecast` unless `rows` is null (a server before #714).
func _reply(option: int, rows: Variant) -> Dictionary:
	var reply: Dictionary = _fx._game(_fx._layout(_fx._day0(option), option), 0, "2024-04-01", null)
	if rows != null:
		reply["forecast"] = _forecast(rows)
	return reply


## A farm view loading game "g" over ActiveTest's stub, answered with `reply`.
func _enter(reply: Dictionary) -> Node3D:
	GameState.game_id = "g"
	var api := ActiveTest.Stub.new()
	api.game_reply = [true, reply]
	add_child_autofree(api)
	var view: Node3D = FarmViewScene.instantiate()
	view._api_client = api
	add_child_autofree(view)
	return view


## A farm view loading game "g" over the real client, its transport stubbed.
func _enter_real() -> Array:
	GameState.game_id = "g"
	var api: ApiClientTest.StubClient = ApiClientTest.StubClient.new()
	add_child_autofree(api)
	var view: Node3D = FarmViewScene.instantiate()
	view._api_client = api
	add_child_autofree(view)
	return [view, api]


## The outlook as shown: one "<weather> <projection>" string per row, after the
## "5-day outlook" header and the legend; [] when the panel was never filled.
func _rows(view: Node3D) -> Array:
	var panel: VBoxContainer = view.forecast_panel
	if panel.get_child_count() == 0:
		return []
	var content: VBoxContainer = null
	for child: Node in panel.get_child(0).get_children():
		if child is VBoxContainer:
			content = child
	assert_eq((content.get_child(0) as Label).text, "5-day outlook")
	var rows := content.get_child_count() - 1
	if rows > 0:  # the legend shows only above rows (#742)
		assert_eq((content.get_child(1) as Label).text, ForecastPanel.LEGEND)
	var out: Array = []
	for i in range(2, content.get_child_count()):
		var row: HBoxContainer = content.get_child(i)
		out.append((row.get_child(1) as Label).text + " " + (row.get_child(2) as Label).text)
	return out


## (8, 9) NL day 92 through the real client: five rows, and only `game` sent.
func test_nl_day92_load_fills_the_outlook_with_one_request() -> void:
	var pair := _enter_real()
	var view: Node3D = pair[0]
	var api: ApiClientTest.StubClient = pair[1]
	api.reply_ok("game", _reply(ScenarioCatalog.DEFAULT_ID, NL_DAY92))
	var rows := _rows(view)
	assert_eq(rows.size(), 5)
	assert_eq(rows[0], "07-02 16–25°C 3.9mm • W71% N8.2")
	assert_eq(rows[4], "07-06 12–23°C 4.6mm • W80% N8.3")
	var endpoints: Array = api.sends.map(func(s: Array) -> String: return s[0])
	assert_eq(endpoints, ["game"], "the load sends only the game request")


## (9) Row 0 of the other measured loads.
func test_measured_first_rows() -> void:
	var cases: Array = [
		[ScenarioCatalog.DEFAULT_ID, NL_DAY0, "04-01 6–16°C 4.2mm • W100% N1.8"],
		[SAHEL, SAHEL_DAY0, "04-01 26–41°C 0.0mm • W100% N1.1"],
		[SAHEL, SAHEL_DAY92, "07-02 25–35°C 3.3mm • W100% N3.4"],
	]
	for case: Array in cases:
		var view := _enter(_reply(case[0], case[1]))
		var rows := _rows(view)
		assert_eq(rows.size(), 5, case[2])
		assert_eq(rows[0], case[2])
		var api: ActiveTest.Stub = view._api_client
		assert_eq(api.calls, [["get_game", "g"]], "one get_game: no forecast")
	var sahel := _enter(_reply(SAHEL, SAHEL_DAY0))
	assert_eq(_rows(sahel)[4], "04-05 27–39°C 0.0mm • W100% N1.4")


## (8) A server before #701 sends a config-only layout: the outlook applies too.
func test_the_config_only_path_applies_the_outlook() -> void:
	var reply: Dictionary = _fx._config(ScenarioCatalog.DEFAULT_ID)
	reply["forecast"] = _forecast(NL_DAY0)
	var rows := _rows(_enter(reply))
	assert_eq(rows.size(), 5)
	assert_eq(rows[4], "04-05 8–16°C 3.1mm • W100% N2.3")


## (8, 9) `forecast: []` at season end still applies: the header, no rows.
func test_an_empty_outlook_shows_the_header_only() -> void:
	var view := _enter(_reply(SAHEL, []))
	assert_eq(view.forecast_panel.get_child_count(), 1, "the panel is built")
	assert_eq(_rows(view), [])


## (10) The same rows as a /forecast reply and as a GET member read the same.
func test_load_equals_the_step_path() -> void:
	var stepped := _enter(_reply(ScenarioCatalog.DEFAULT_ID, null))
	stepped._on_forecast_received(true, {"current_day": 92, "forecast": _forecast(NL_DAY92)})
	var loaded := _enter(_reply(ScenarioCatalog.DEFAULT_ID, NL_DAY92))
	assert_eq(_rows(loaded), _rows(stepped))
	assert_eq(_rows(loaded).size(), 5)


## (11) A server before #714: the panel stays unbuilt and only `game` is sent.
func test_a_reply_without_an_outlook_leaves_the_panel_alone() -> void:
	var pair := _enter_real()
	var view: Node3D = pair[0]
	var api: ApiClientTest.StubClient = pair[1]
	api.reply_ok("game", _reply(ScenarioCatalog.DEFAULT_ID, null))
	assert_eq(view.forecast_panel.get_child_count(), 0)
	var endpoints: Array = api.sends.map(func(s: Array) -> String: return s[0])
	assert_eq(endpoints, ["game"])


## (12) A reconcile re-reads credits and crops, never the outlook.
func test_a_reconcile_ignores_the_outlook() -> void:
	var view := _enter(_reply(ScenarioCatalog.DEFAULT_ID, NL_DAY92))
	var before := _rows(view)
	assert_eq(before.size(), 5, "the load filled the outlook")
	var reread := _reply(ScenarioCatalog.DEFAULT_ID, [])
	view._on_reconciled(true, reread, "Action timed out", view._releases)
	assert_eq(_rows(view), before)
	assert_string_contains(view.status_label.text, "Credits and crops refreshed.")
