extends GutTest
## The farm view halts on an alert and offers its action (#494 C1-C3, C5, C6,
## C8), driven through StubClient: the real client and its queues, every
## transport stubbed. Replies carry the crops in `patches`, as on PR 781.

const FarmViewScene = preload("res://scenes/farm_view.tscn")
const ApiClientTest = preload("res://tests/unit/test_api_client.gd")
const FarmViewTest = preload("res://tests/unit/test_farm_view.gd")
const ReceiptCapture = preload("res://scripts/harvest_receipt_capture.gd")
const SAHEL := "Sahel sorghum (drought)"
const KENYA := "Kenya highlands: maize and wheat"
## Sahel sorghum on PR 781, seed 42: day 5 (drought) and day 78 (ready).
const SORGHUM_DAY_5 := {
	"crop_key": "sorghum",
	"crop_stage": "vegetative",
	"dev_stage": 0.097,
	"lai": 0.12,
	"root_depth_cm": 8.6,
}
const SORGHUM_DAY_78 := {
	"crop_key": "sorghum",
	"crop_stage": "maturity",
	"dev_stage": 2.0,
	"lai": 0.0,
	"root_depth_cm": 72.7,
	"grain_g_m2": 37.7,
}
const VEGETATIVE := {"crop_stage": "vegetative", "dev_stage": 0.4, "lai": 1.0}

var _auto_soil_view: bool


func before_each() -> void:
	_auto_soil_view = ProjectSettings.get_setting("agrogame/debug/auto_soil_view", false)
	ProjectSettings.set_setting("agrogame/debug/auto_soil_view", false)


func after_each() -> void:
	ProjectSettings.set_setting("agrogame/debug/auto_soil_view", _auto_soil_view)
	GameState.game_id = ""


## A farm view on game "g", laid out as the catalog scenario `label`.
func _view(label: String) -> Node3D:
	GameState.game_id = ""
	var api: ApiClientTest.StubClient = ApiClientTest.StubClient.new()
	add_child_autofree(api)
	var view: Node3D = FarmViewScene.instantiate()
	view._api_client = api
	add_child_autofree(view)
	view._game_id = "g"
	for option in range(ScenarioCatalog.option_count()):
		if ScenarioCatalog.label_for(option) == label:
			view._apply_layout(ScenarioCatalog.fields_for(option))
	return view


func _event(
	reason: String, day: int, field_id: String = "field_1", patches: Array = []
) -> Dictionary:
	return {
		"day": day,
		"field_id": field_id,
		"reason": reason,
		"message": "Drought: water stress Ks 0.00 below 0.40",
		"interrupt": reason != "frost_warning",
		"patch_indices": patches,
	}


func _reply(
	day: int, events: Array, stepped: int, left: int, patches: Dictionary = {}
) -> Dictionary:
	return {
		"day_number": day,
		"date": "2024-06-01",
		"weather": {},
		"balance_credits": 9000,
		"patches": {"field_1": [SORGHUM_DAY_5]} if patches.is_empty() else patches,
		"pause_events": events,
		"days_stepped": stepped,
		"days_remaining": left,
		"stopped_on_pause": left > 0 and not events.is_empty(),
	}


func _api(view: Node3D) -> ApiClientTest.StubClient:
	return view._api_client


func _sent(view: Node3D, endpoint: String) -> Array:
	return _api(view).sends.filter(func(s: Array) -> bool: return s[0] == endpoint)


## The body of the last /action sent.
func _action(view: Node3D) -> Dictionary:
	var sends := _sent(view, "action")
	return {} if sends.is_empty() else JSON.parse_string(sends[-1][3])


func _banner(view: Node3D) -> PauseBanner:
	return view.get_node_or_null("UILayer/" + PauseBanner.NODE_NAME)


func _press(view: Node3D, text: String) -> void:
	for b: Node in _banner(view).find_children("*", "Button", true, false):
		if (b as Button).text == text:
			(b as Button).pressed.emit()
			return
	fail_test("no %s button" % text)


func _labels(view: Node3D) -> Array:
	var labels := _banner(view).find_children("*", "Label", true, false)
	return labels.map(func(n: Node) -> String: return (n as Label).text)


func test_next_7_days_stops_shows_why_and_never_resumes() -> void:
	var view := _view(SAHEL)
	for cycle in range(2):
		view._on_ff7()
		var url: String = _sent(view, "step")[-1][1]
		assert_true(url.ends_with("/games/g/step?days=7&stop_on_pause=true"), url)
		_api(view).reply_ok("step", _reply(5 + 8 * cycle, [_event("drought", 5 + 8 * cycle)], 5, 2))
		var day := "Day %d" % (5 + 8 * cycle)
		assert_eq(view.status_label.text, "Stopped after 5 of 7 days")
		assert_eq(
			_labels(view),
			["Stopped after 5 of 7 days", day + " · A crop on Field 1 is short of water"]
		)
		await wait_process_frames(3)
		assert_eq(_sent(view, "step").size(), 1 + 2 * cycle, "no step the player did not ask for")
		# Next day keeps its own status line and plain URL; no alert removes the banner.
		view.status_label.text = "Irrigated Field 1: 40 credits"
		view._on_next_day()
		assert_true(_sent(view, "step")[-1][1].ends_with("/step?days=1"))
		_api(view).reply_ok("step", _reply(6 + 8 * cycle, [], 1, 0))
		assert_null(_banner(view), "cycle %d: removed" % cycle)
		assert_eq(view.status_label.text, "Irrigated Field 1: 40 credits")


func test_run_names_the_days_it_ran() -> void:
	var view := _view(SAHEL)
	view._on_ff_all()
	assert_true(_sent(view, "step")[-1][1].ends_with("/step?days=200&stop_on_pause=true"))
	_api(view).reply_ok("step", _reply(78, [], 165, 0))
	assert_eq(view.status_label.text, "Ran 165 days")
	assert_null(_banner(view))


func test_a_banner_action_is_held_while_a_step_is_in_flight() -> void:
	var view := _view(SAHEL)
	view._on_ff7()
	_api(view).reply_ok("step", _reply(5, [_event("drought", 5)], 5, 2))
	view._on_next_day()
	var irrigate: Button = _banner(view).find_children("*", "Button", true, false)[1]
	assert_eq(irrigate.text, "Irrigate")
	assert_true(irrigate.disabled, "held with the bar")
	_api(view).reply_ok("step", _reply(6, [_event("nutrient_deficiency", 6)], 1, 0))
	# No header now, so the row's own line ends in the ×.
	var fertilize: Button = _banner(view).find_children("*", "Button", true, false)[0]
	assert_eq(fertilize.text, "Fertilize")
	assert_false(fertilize.disabled, "a new reply's banner starts released")


func test_irrigate_acts_on_the_alerts_field() -> void:
	var view := _view(KENYA)
	var patches := {"field_1": [SORGHUM_DAY_5], "field_2": [SORGHUM_DAY_5]}
	view._on_ff7()
	_api(view).reply_ok("step", _reply(20, [_event("drought", 20, "field_2")], 7, 0, patches))
	assert_eq(view._active.id, "field_1")
	_press(view, "Irrigate")
	assert_null(_banner(view))
	assert_eq(view._active.id, "field_2")
	var body := _action(view)
	assert_eq([body["field_id"], body["action"]], ["field_2", "irrigate"])
	# The 1-day step the action's reply triggers is read as well.
	_api(view).reply_ok(
		"action", {"action": "irrigate", "cost_credits": 40, "balance_credits": 9000}
	)
	assert_true(_api(view).awaiting("step"))
	_api(view).reply_ok("step", _reply(21, [_event("frost_warning", 21, "field_2")], 1, 0, patches))
	assert_eq(_labels(view), ["Day 21 · Frost cold enough to damage the crop on Field 2"])
	assert_eq(view.status_label.text, "Irrigated Field 2: 40 credits")


## Kenya day 19 on PR 781: nitrogen on field_2 while field_1 is active.
func test_fertilize_makes_the_alerts_field_active_and_fertilizes_it() -> void:
	var view := _view(KENYA)
	view._select_tile(0, 0)  # a field_1 tile, let go when field_2 becomes active
	var patches := {"field_1": [VEGETATIVE], "field_2": [VEGETATIVE]}
	view._on_ff_all()
	var reply := _reply(19, [_event("nutrient_deficiency", 19, "field_2")], 19, 181, patches)
	_api(view).reply_ok("step", reply)
	assert_eq(view.status_label.text, "Stopped after 19 of 200 days")
	assert_eq(_labels(view)[1], "Day 19 · A crop on Field 2 is short of nitrogen")
	_press(view, "Fertilize")
	assert_eq(view._active.id, "field_2")
	assert_eq(view._selected_tile, Vector2i(-1, -1), "the field_1 tile is let go")
	assert_true(view._fertilizer_popup.visible, "the picker is open")
	assert_eq(_sent(view, "action").size(), 0, "nothing sent before a choice")
	view._on_fertilizer_selected(0)
	var body := _action(view)
	assert_eq([body["field_id"], body["action"]], ["field_2", "fertilize"])
	view._fertilizer_popup.hide()


func test_harvest_harvests_the_listed_patch() -> void:
	var view := _view(SAHEL)
	view._on_ff_all()
	var reply := _reply(78, [_event("harvest_ready", 78, "field_1", [0])], 43, 122)
	reply["patches"] = {"field_1": [SORGHUM_DAY_78]}
	_api(view).reply_ok("step", reply)
	assert_eq(view.status_label.text, "Stopped after 43 of 165 days")
	assert_eq(_labels(view)[1], "Day 78 · Sorghum on Field 1 is ready to harvest")
	_press(view, "Harvest")
	assert_null(_banner(view))
	var body := _action(view)
	assert_eq([body["field_id"], body["action"]], ["field_1", "harvest"])
	assert_eq(int(body["params"]["patch_idx"]), 0)
	_api(view).reply_ok("action", ReceiptCapture.GRAPE_REPLY)
	assert_not_null(view.get_node_or_null("UILayer/HarvestReceipt"), "the receipt as today")


func test_harvest_on_a_patch_no_longer_standing_only_closes() -> void:
	var view := _view(SAHEL)
	view._on_ff_all()
	var reply := _reply(78, [_event("harvest_ready", 78, "field_1", [0])], 43, 122)
	reply["patches"] = {"field_1": [SORGHUM_DAY_78]}
	_api(view).reply_ok("step", reply)
	FarmTiles.clear_crop("field_1", 0, view._tile_data)
	_press(view, "Harvest")
	assert_null(_banner(view))
	assert_eq(_sent(view, "action").size(), 0)


func test_close_sends_nothing() -> void:
	var view := _view(SAHEL)
	view._on_ff7()
	_api(view).reply_ok("step", _reply(5, [_event("drought", 5)], 5, 2))
	var before := _api(view).sends.size()
	_press(view, "×")
	assert_null(_banner(view))
	assert_eq(_api(view).sends.size(), before)


func test_a_frost_notice_leaves_the_bar_enabled() -> void:
	var view := _view(SAHEL)
	view._on_next_day()
	_api(view).reply_ok("step", _reply(1, [], 1, 0))
	view._select_tile(0, 0)  # a standing crop, so Harvest is enabled too
	view._on_ff7()
	_api(view).reply_ok("step", _reply(8, [_event("frost_warning", 7)], 7, 0))
	assert_eq(view.status_label.text, "Ran 7 days")
	assert_eq(_labels(view), ["Day 7 · Frost cold enough to damage the crop on Field 1"])
	for btn: String in FarmViewTest._BAR:
		assert_false(view.get(btn).disabled, btn)


## C6: top-centre under the strip, inside 1280x720, clear of the strip, the bar,
## the Quick Status card and a harvest receipt; on one field and on two.
func test_the_banner_clears_the_hud() -> void:
	for label: String in [SAHEL, KENYA]:
		var view := _view(label)
		view._select_tile(0, 0)
		var patches := {"field_1": [SORGHUM_DAY_78], "field_2": [SORGHUM_DAY_78]}
		var events: Array = [_event("harvest_ready", 78, "field_1", [0]), _event("drought", 78)]
		events.append(_event("frost_warning", 70, "field_2"))
		view._on_ff_all()
		_api(view).reply_ok("step", _reply(78, events, 43, 122, patches))
		HarvestReceipt.show_in(view.get_node("UILayer"), ReceiptCapture.GRAPE_REPLY, "field_1")
		await wait_process_frames(2)
		var rect := _banner(view).get_global_rect()
		var strip: Control = view.get_node("UILayer/FieldStrip")
		assert_eq(rect.position.y, strip.get_global_rect().end.y + PauseBanner.GAP, label)
		assert_eq(rect.size.x, PauseBanner.WIDTH, label)
		assert_almost_eq(rect.get_center().x, 640.0, 0.5, label)
		assert_true(Rect2(0, 0, 1280, 720).encloses(rect), "%s: %s on screen" % [label, rect])
		var card: Control = view._quick_status
		var others := {
			"strip": strip.get_global_rect(),
			"bar": (view.get_node("UILayer/BottomBar") as Control).get_global_rect(),
			"card": Rect2(QuickStatusCard.ORIGIN, Vector2(QuickStatusCard.WIDTH, 720)),
			"drawn card": card.get_global_rect(),
			"receipt": (view.get_node("UILayer/HarvestReceipt") as Control).get_global_rect(),
		}
		for name: String in others:
			assert_false(rect.intersects(others[name]), "%s: clear of the %s" % [label, name])


## Below Irrigate's cost the banner's Irrigate is gated as the bar's is: the same
## disabled state and tooltip, and a press sends nothing and shows the bar's text.
func test_irrigate_is_gated_on_credits_as_the_bar_is() -> void:
	var view := _view(SAHEL)
	var short := "Irrigate costs 40 credits — you only have 30 (short 10). Not enough credits."
	for balance: int in [30, 9000, 30]:
		view._on_ff7()
		var reply := _reply(5, [_event("drought", 5)], 5, 2)
		reply["balance_credits"] = balance
		_api(view).reply_ok("step", reply)
		var quote := {"cost_credits": 40, "balance_credits": balance, "affordable": balance >= 40}
		_api(view).reply_ok("preview", quote)  # the bar's Irrigate preview
		await wait_process_frames(1)
		var irrigate: Button = _banner(view).find_children("*", "Button", true, false)[1]
		assert_eq(irrigate.text, "Irrigate")
		assert_eq(irrigate.disabled, balance < 40, "balance %d" % balance)
		assert_eq(irrigate.disabled, view.irrigate_btn.disabled)
		assert_eq(irrigate.tooltip_text, view.irrigate_btn.tooltip_text)
	assert_eq(view.irrigate_btn.tooltip_text, short)
	view._on_pause_action("drought", "field_1", [])
	assert_eq(_sent(view, "action").size(), 0, "no request, so never 'Action failed'")
	assert_eq(view.status_label.text, short)
