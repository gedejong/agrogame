extends GutTest
## The bottom bar fits the 1280 px logical canvas (#667). The farm view loads the
## Kenya maize-and-wheat scenario through the #717 path, priced 40 / 86 / 50 / 125
## at balance 9799 (the #717 refinement's quotes), with field_2 active. Godot
## caches a Container's minimum size until layout runs, so every measurement
## waits two process frames; the staleness guard proves the wait is real.

const FarmViewScene = preload("res://scenes/farm_view.tscn")
const LoadCostsTest = preload("res://tests/unit/test_farm_view_load_action_costs.gd")
const LoadDayTest = preload("res://tests/unit/test_farm_view_load_day.gd")

## The logical canvas (project.godot: stretch mode canvas_items, aspect keep).
const CANVAS_WIDTH := 1280.0
## The bar's height on main before #667; the slab-corner bound in
## test_diorama_slab.gd (y < 625) and #646's EXTENSION_FACTOR assume it.
const BAR_HEIGHT := 87.0
## Option A's measured widths in the #667 refinement (886 and 950 px), rounded
## up as its criterion A5 states.
const A5_TODAY := 900.0
const A5_STRESS := 980.0
const COSTS := {"irrigate": 40, "fertilize": 86, "tillage": 50, "lime": 125}
## Four-digit prices: a headroom case the refinement chose, not cited prices.
const STRESS := {"irrigate": 1040, "fertilize": 1086, "tillage": 1050, "lime": 1125}

var _auto_soil_view: bool
var _fx: Node


func before_each() -> void:
	_auto_soil_view = ProjectSettings.get_setting("agrogame/debug/auto_soil_view", false)
	ProjectSettings.set_setting("agrogame/debug/auto_soil_view", false)
	_fx = autofree(LoadDayTest.new())


func after_each() -> void:
	ProjectSettings.set_setting("agrogame/debug/auto_soil_view", _auto_soil_view)
	GameState.game_id = ""


func _quotes(costs: Dictionary) -> Dictionary:
	var out := {}
	for action: String in costs:
		out[action] = {"cost_credits": costs[action], "balance_credits": 9799, "affordable": true}
	return out


## Kenya day 0 loaded with the bar priced, then field_2 activated.
func _enter() -> Node3D:
	var option := ScenarioCatalog.option_count() - 1
	var reply: Dictionary = _fx._game(_fx._layout(_fx._day0(option), option), 0, "2024-04-01", null)
	reply["balance_credits"] = 9799
	reply["action_costs"] = _quotes(COSTS)
	GameState.game_id = "g"
	var api := LoadCostsTest.QuoteStub.new()
	api.game_reply = [true, reply]
	api.quotes = _quotes(COSTS)
	add_child_autofree(api)
	var view: Node3D = FarmViewScene.instantiate()
	view._api_client = api
	add_child_autofree(view)
	view._on_field_card("field_2")
	return view


func _bar(view: Node3D) -> PanelContainer:
	return view.get_node("UILayer/BottomBar")


## The bar's minimum size once layout has run.
func _measure(view: Node3D) -> Vector2:
	await wait_process_frames(2)
	return _bar(view).get_combined_minimum_size()


func _buttons(node: Node) -> Array[Button]:
	var out: Array[Button] = []
	for child: Node in node.get_children():
		if child is Button and (child as Button).visible:
			out.append(child)
		out.append_array(_buttons(child))
	return out


func _assert_on_screen(view: Node3D) -> void:
	var buttons := _buttons(_bar(view))
	assert_eq(buttons.size(), 10, "three time controls and seven bar actions")
	for btn: Button in buttons:
		var rect := btn.get_global_rect()
		assert_true(rect.position.x >= 0.0, "%s starts on screen (%s)" % [btn.name, rect])
		assert_true(rect.end.x <= CANVAS_WIDTH, "%s ends on screen (%s)" % [btn.name, rect])


func test_one_canvas_width_covers_every_window_size() -> void:
	assert_eq(get_viewport().get_visible_rect().size.x, CANVAS_WIDTH)


func test_the_priced_bar_fits_1280() -> void:
	var view := _enter()
	var size: Vector2 = await _measure(view)
	assert_eq(view.active_field_label.text, "Field 2")
	assert_true(size.x <= CANVAS_WIDTH, "bar needs %.0f px" % size.x)
	assert_true(size.x <= A5_TODAY, "A5: %.0f <= %.0f" % [size.x, A5_TODAY])
	assert_true(size.y <= BAR_HEIGHT, "bar is %.0f px tall" % size.y)
	_assert_on_screen(view)


func test_four_digit_prices_and_field_6_still_fit() -> void:
	var view := _enter()
	view._previews.apply_quotes(_quotes(STRESS))
	view.active_field_label.text = "Field 6"
	var size: Vector2 = await _measure(view)
	assert_true(size.x <= CANVAS_WIDTH, "bar needs %.0f px" % size.x)
	assert_true(size.x <= A5_STRESS, "A5: %.0f <= %.0f" % [size.x, A5_STRESS])
	assert_true(size.y <= BAR_HEIGHT, "bar is %.0f px tall" % size.y)
	_assert_on_screen(view)


## Without the awaits the minimum is stale and a threshold passes vacuously.
func test_the_measurement_follows_the_labels() -> void:
	var view := _enter()
	var before: Vector2 = await _measure(view)
	view.irrigate_btn.text += " ".repeat(60)
	var after: Vector2 = await _measure(view)
	assert_true(after.x > before.x + 150.0, "%.0f grew from %.0f" % [after.x, before.x])


func test_holding_the_bar_disables_the_time_controls() -> void:
	var view := _enter()
	view._set_buttons_disabled(true)
	for btn: Button in [view.next_day_btn, view.ff7_btn, view.ff_all_btn]:
		assert_true(btn.disabled, btn.name)
	view._set_buttons_disabled(false)
	for btn: Button in [view.next_day_btn, view.ff7_btn, view.ff_all_btn]:
		assert_false(btn.disabled, btn.name)


## (A1, A2) Time controls on the info row; the bar is field actions | crop | views.
func test_the_bar_is_grouped() -> void:
	var view := _enter()
	for btn: Button in [view.next_day_btn, view.ff7_btn, view.ff_all_btn]:
		assert_eq(btn.get_parent().name, "TopBar", btn.name)
	var bar: Node = view.irrigate_btn.get_parent()
	var names: Array = bar.get_children().map(func(n: Node) -> String: return n.name)
	var groups := ["ActiveFieldLabel", "IrrigateButton", "FertilizeButton", "TillageButton"]
	groups.append_array(["LimeButton", "Sep2", "PlantButton", "HarvestButton", "Sep3"])
	assert_eq(names, groups + ["SoilViewButton"])
	# #742: sentence case, and the date and credits are not upper-cased.
	var time: Array = [view.next_day_btn, view.ff7_btn, view.ff_all_btn, view.soil_view_btn]
	var words: Array = time.map(func(b: Button) -> String: return b.text)
	assert_eq(words, ["Next day", "Next 7 days", "Run season", "View soil"])
	assert_false(view.date_label.uppercase or view.credits_label.uppercase, "no all-caps")
