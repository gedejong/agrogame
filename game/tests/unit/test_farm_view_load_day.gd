extends GutTest
## A loaded game shows its day, not day 0 (#701, and the Quick Status gauges of
## #702): since #701 GET /games/{id} carries every /step patch member plus the
## day, date and weather, and the view applies it as it applies a step reply.
## Patch values are the backend's GET replies at day 60 after 60 seed-42 days
## (NL maize on three soils; Kenya maize and spring wheat), measured on the #701
## branch, with the events trimmed to the ones the client reads.

const FarmViewScene = preload("res://scenes/farm_view.tscn")
const ActiveTest = preload("res://tests/unit/test_farm_view_active.gd")
const QuickStatusTest = preload("res://tests/unit/test_quick_status_card.gd")

const SOIL := {
	"water_theta": [0.08, 0.09, 0.1],
	"layer_thickness_cm": [25.0, 35.0, 40.0],
	"field_capacity": [0.12, 0.11, 0.1],
	"wilting_point": [0.05, 0.05, 0.04],
	"texture": ["sand", "sand", "sand"],
	"soc_pct": [0.696, 0.464, 0.29],
}
## Tile keys a load must write as the step reply does (criterion 7).
const TILE_KEYS: Array[String] = [
	"crop_key",
	"crop_stage",
	"crop_stage_name",
	"dev_stage",
	"lai",
	"grain_g_m2",
	"root_depth_cm",
	"water_ks",
	"n_stress",
	"growth_vs_potential",
	"root_zone_water_fraction",
	"depletion_fraction_p",
]

var _auto_soil_view: bool


func before_each() -> void:
	_auto_soil_view = ProjectSettings.get_setting("agrogame/debug/auto_soil_view", false)
	ProjectSettings.set_setting("agrogame/debug/auto_soil_view", false)


func after_each() -> void:
	ProjectSettings.set_setting("agrogame/debug/auto_soil_view", _auto_soil_view)
	GameState.game_id = ""


## One /step patch: `row` is [crop, stage, DVS, LAI, roots cm, growth, root-zone
## fraction], `nutrients` maps nutrient -> the engine's stress (1 = none).
func _day_patch(idx: int, row: Array, nutrients: Dictionary) -> Dictionary:
	var events: Array = [{"event_type": "WaterStressComputed", "data": {"stress": 1.0}}]
	for nutrient: String in nutrients:
		var data := {"nutrient": nutrient, "stress": nutrients[nutrient]}
		events.append({"event_type": "NutrientStressComputed", "data": data})
	return {
		"patch_idx": idx,
		"crop_key": row[0],
		"crop_stage": row[1],
		"dev_stage": row[2],
		"lai": row[3],
		"grain_g_m2": 0.0,
		"root_depth_cm": row[4],
		"soil_theta_surface": 0.0808,
		"som_total_c_g_m2": 7320.1,
		"water_stress": 1.0,
		"growth_vs_potential": row[5],
		"root_zone_water_fraction": row[6],
		"depletion_fraction_p": 0.55,
		"soil_state": SOIL.duplicate(true),
		"events": events,
	}


## NL day 60: field_1 sandy, loam and clay maize.
func _nl_day60() -> Dictionary:
	var sandy := ["maize", "vegetative", 0.606, 1.44, 51.0, 0.447, 0.557]
	var loam := ["maize", "vegetative", 0.606, 2.43, 51.0, 0.867, 0.622]
	var clay := ["maize", "vegetative", 0.606, 2.65, 51.0, 0.974, 0.687]
	return {
		"field_1":
		[
			_day_patch(0, sandy, {"N": 0.39411808, "Fe": 0.89732542, "Zn": 0.89457095}),
			_day_patch(1, loam, {"N": 0.79008022}),
			_day_patch(2, clay, {"N": 0.92184299}),
		]
	}


## Kenya day 60: field_1 loam maize, field_2 clay spring wheat.
func _kenya_day60() -> Dictionary:
	var maize := ["maize", "vegetative", 0.811, 2.42, 57.3, 0.492, 0.923]
	var wheat := ["spring_wheat", "vegetative", 0.925, 4.26, 47.3, 0.515, 0.935]
	return {
		"field_1": [_day_patch(0, maize, {"N": 0.48855743, "S": 0.63161386})],
		"field_2": [_day_patch(0, wheat, {"N": 0.51864986})],
	}


## Day 0 of scenario `option`: every patch sown, at the field-capacity start.
func _day0(option: int) -> Dictionary:
	var fields := {}
	for field: Dictionary in ScenarioCatalog.fields_for(option):
		var patches: Array = []
		for i in range((field["patches"] as Array).size()):
			var crop: String = field["patches"][i]["crop_key"]
			var patch := _day_patch(i, [crop, "planted", 0.0, 0.0, 5.0, null, 1.0], {})
			patch["events"] = []
			patches.append(patch)
		fields[field["field_id"]] = patches
	return fields


## `day` patches with each scenario patch's layout keys, as GET /games/{id} has them.
func _layout(day: Dictionary, option: int) -> Dictionary:
	var out := {}
	for field: Dictionary in ScenarioCatalog.fields_for(option):
		var patches: Array = []
		for i in range((field["patches"] as Array).size()):
			var patch: Dictionary = (field["patches"][i] as Dictionary).duplicate()
			patch.merge(day[field["field_id"]][i], true)
			patches.append(patch)
		out[field["field_id"]] = patches
	return out


func _game(fields: Dictionary, day: int, date: String, weather: Variant) -> Dictionary:
	return {
		"game_id": "g",
		"phase": "planning",
		"current_day": day,
		"date": date,
		"weather": weather,
		"balance_credits": 9650,
		"pause_events": [],
		"fields": fields,
	}


func _enter(reply: Dictionary) -> Node3D:
	GameState.game_id = "g"
	var api := ActiveTest.Stub.new()
	api.game_reply = [true, reply]
	add_child_autofree(api)
	var view: Node3D = FarmViewScene.instantiate()
	view._api_client = api
	add_child_autofree(view)
	return view


## The scenario's config-only layout (an older server), as #685's tests load it.
func _config(option: int) -> Dictionary:
	var fields := {}
	for field: Dictionary in ScenarioCatalog.fields_for(option):
		fields[field["field_id"]] = field["patches"]
	return {"game_id": "g", "fields": fields}


func _texts(view: Node3D) -> Array:
	return view._strip.cards().map(func(c: Button) -> String: return c.text)


func _select(view: Node3D, field_id: String, patch_idx: int) -> void:
	var tile: Dictionary = view._tile_data[
		FarmLayout.tiles_of(field_id, patch_idx, view._tile_data)[0]
	]
	view._select_tile(tile["col"], tile["row"])


## The card's gauge `key` as shown: the value, then its mark if any ("39 ⚠").
func _gauge(view: Node3D, key: String) -> String:
	var val: Label = view._quick_status._gauge_labels[key]
	var row := val.get_parent()
	var text := val.text
	if val.get_index() + 1 < row.get_child_count():
		text += " " + QuickStatusTest.mark_text(row.get_child(val.get_index() + 1))
	return text


## Each stress icon's tile and stress keys, as the step or the load drew them.
func _icons(view: Node3D) -> Dictionary:
	var out := {}
	for key: String in view._stress_icons._icons:
		out[key] = (view._stress_icons._icons[key] as Node3D).get_meta("stress_keys", [])
	return out


func _card_texts(view: Node3D) -> Array:
	var labels: Array = view._quick_status.find_children("*", "Label", true, false)
	return labels.map(func(l: Label) -> String: return l.text)


## (8) NL day 60 loaded: the HUD, the sandy tile's card and the strip read the
## day-60 step, not day 0, and the load is one get_game call, nothing else.
func test_nl_day60_load_reads_the_day() -> void:
	var weather := {"date": "2024-05-30", "tmin_c": 13.1, "tmax_c": 25.1, "rain_mm": 1.2}
	var reply := _game(_layout(_nl_day60(), ScenarioCatalog.DEFAULT_ID), 60, "2024-05-31", weather)
	var view := _enter(reply)
	assert_eq(view.date_label.text, "Day 60 | 2024-05-31")
	assert_eq(view.weather_label.text, "05-30  13–25°C  1.2mm", "the weather's own day (#709)")
	assert_eq(view.weather_icon.texture.resource_path, "res://assets/icons/icon_cloud.svg")
	assert_eq(view.credits_label.text, "9650")
	assert_eq(_texts(view), ["Field 1 · maize\nvegetative · Nutrients 39"])
	_select(view, "field_1", 0)
	var gauges := ["water", "nutrient", "growth", "root_zone"].map(
		func(k: String) -> String: return _gauge(view, k)
	)
	assert_eq(gauges, ["100", "39 ⚠", "44 !", "55"])
	var card := _card_texts(view)
	assert_has(card, "Vegetative · development 0.61")
	assert_has(card, "Roots 51 cm")
	var advice := "Nitrogen is limiting growth. Apply urea or ammonium nitrate."
	assert_eq(view._quick_status._recommendation_label.text, advice)
	var api: ActiveTest.Stub = view._api_client
	assert_eq(api.calls, [["get_game", "g"]], "one get_game: no step, forecast or preview")


## (8) Kenya day 60: N stress 0.4886 floors to 48 on the maize card.
func test_kenya_day60_load_strip() -> void:
	var option := ScenarioCatalog.option_count() - 1
	var weather := {"date": "2024-05-30", "tmin_c": 11.6, "tmax_c": 27.5, "rain_mm": 4.1}
	var view := _enter(_game(_layout(_kenya_day60(), option), 60, "2024-05-31", weather))
	var want := [
		"Field 1 · maize\nvegetative · Nutrients 48",
		"Field 2 · spring wheat\nvegetative · Nutrients 51",
	]
	assert_eq(_texts(view), want)
	assert_eq(view.date_label.text, "Day 60 | 2024-05-31")


## (7) The same day applied as a /step reply and as a GET reply draws the same.
func test_load_equals_the_step_it_mirrors() -> void:
	var option := ScenarioCatalog.option_count() - 1
	var weather := {"date": "2024-05-30", "tmin_c": 11.6, "tmax_c": 27.5, "rain_mm": 4.1}
	var stepped := _enter(_config(option))
	var step := {"day_number": 60, "date": "2024-05-31", "weather": weather}
	step["patches"] = _kenya_day60()
	step["balance_credits"] = 9650
	stepped._on_step_complete(true, step)
	var loaded := _enter(_game(_layout(_kenya_day60(), option), 60, "2024-05-31", weather))
	for label: String in ["date_label", "weather_label", "credits_label"]:
		assert_eq(loaded.get(label).text, stepped.get(label).text, label)
	assert_eq(loaded.weather_label.tooltip_text, stepped.weather_label.tooltip_text)
	assert_eq(loaded.weather_label.text, "05-30  12–28°C  4.1mm")
	for i in range(stepped._tile_data.size()):
		for key: String in TILE_KEYS:
			assert_eq(loaded._tile_data[i][key], stepped._tile_data[i][key], "%d %s" % [i, key])
	assert_eq(_texts(loaded), _texts(stepped))
	assert_eq(_icons(loaded), _icons(stepped), "the same stress icons")
	assert_false(_icons(loaded).is_empty(), "the N-limited tiles carry icons")
	for view: Node3D in [stepped, loaded]:
		_select(view, "field_2", 0)
	assert_eq(_card_texts(loaded), _card_texts(stepped))
	assert_string_contains(str(_card_texts(loaded)), "Vegetative · development 0.93")


## (9, #702) Day 0, NL and Kenya: Root zone 100 at the field-capacity start, the
## other gauges "—" (no standing crop), sown, and no weather drawn.
func test_day0_load_gauges_and_hud() -> void:
	for option: int in [ScenarioCatalog.DEFAULT_ID, ScenarioCatalog.option_count() - 1]:
		var view := _enter(_game(_layout(_day0(option), option), 0, "2024-04-01", null))
		assert_eq(view.date_label.text, "Day 0 | 2024-04-01")
		assert_eq(view.weather_label.text, "", "no 0–0°C")
		assert_eq(view.weather_label.tooltip_text, "")
		for text: String in _texts(view):
			assert_string_ends_with(text, "\nplanted")
		_select(view, "field_1", 0)
		var gauges := ["water", "nutrient", "growth", "root_zone"].map(
			func(k: String) -> String: return _gauge(view, k)
		)
		assert_eq(gauges, ["—", "—", "—", "100"], "option %d" % option)
		var card := _card_texts(view)
		assert_has(card, "Sown · development 0.00")
		assert_has(card, "Roots 5 cm")
		assert_eq(view._quick_status._recommendation_label.text, "Sown, not yet emerged.")
		assert_false(view.harvest_btn.disabled, "a standing crop")


## (6) A fallow patch on the new server ("" stage) still takes the day path. The
## branch reads field 1's patch 0, so that is the fallow one (a per-patch harvest
## leaves it so): a truthiness test would send this load down the old path.
func test_fallow_patch_takes_the_day_path() -> void:
	var option := ScenarioCatalog.option_count() - 1
	var day := _kenya_day60()
	var bare: Dictionary = day["field_1"][0]
	bare.merge({"crop_key": "", "crop_stage": "", "lai": 0.0, "events": []}, true)
	var view := _enter(_game(_layout(day, option), 60, "2024-05-31", null))
	assert_eq(view.date_label.text, "Day 60 | 2024-05-31")
	assert_eq(_texts(view)[0], "Field 1 · bare")
	assert_eq(_texts(view)[1], "Field 2 · spring wheat\nvegetative · Nutrients 51")
	assert_eq(view.weather_label.text, "", "a null weather draws nothing")
	assert_eq(view.weather_label.tooltip_text, "")


## (6) The day path sets the Soil Analysis source as #688 does: the panel opens on
## the loaded soil instead of asking for a step.
func test_soil_panel_opens_after_a_day_load() -> void:
	var weather := {"date": "2024-05-30", "tmin_c": 13.1, "tmax_c": 25.1, "rain_mm": 1.2}
	var reply := _game(_layout(_nl_day60(), ScenarioCatalog.DEFAULT_ID), 60, "2024-05-31", weather)
	var view := _enter(reply)
	_select(view, "field_1", 0)
	view._on_soil_view()
	assert_true(view._soil_panel.is_open(), view.status_label.text)
	assert_ne(view.status_label.text, "Press Next day to see the soil")
	view._soil_panel.hide_nutrient_panel()


## (10) History after a load holds the loaded day per patch; a step adds one.
func test_history_after_load_then_step() -> void:
	var weather := {"date": "2024-05-30", "tmin_c": 13.1, "tmax_c": 25.1, "rain_mm": 1.2}
	var reply := _game(_layout(_nl_day60(), ScenarioCatalog.DEFAULT_ID), 60, "2024-05-31", weather)
	var view := _enter(reply)
	for idx in range(3):
		var key := FarmLayout.patch_key("field_1", idx)
		assert_eq((view._daily_history.get(key, []) as Array).size(), 1, key)
	var step := {"day_number": 61, "date": "2024-06-01", "weather": weather}
	step["patches"] = _nl_day60()
	view._on_step_complete(true, step)
	for idx in range(3):
		var key := FarmLayout.patch_key("field_1", idx)
		assert_eq((view._daily_history.get(key, []) as Array).size(), 2, key)


## (#709, 1-3) Sahel day 92 as a step reply and as a GET reply: the date label
## keeps the session date, the weather label and tooltip name 2024-07-01, the
## day whose 21.4 mm the icon and the rain show (the refinement's measurement).
func test_sahel_day92_weather_names_its_day() -> void:
	var option := ScenarioCatalog.option_count() - 1
	var weather := {"date": "2024-07-01", "tmin_c": 26.2, "tmax_c": 34.2, "rain_mm": 21.4}
	var stepped := _enter(_config(option))
	var step := {"day_number": 92, "date": "2024-07-02", "weather": weather}
	step["patches"] = _kenya_day60()
	stepped._on_step_complete(true, step)
	var loaded := _enter(_game(_layout(_kenya_day60(), option), 92, "2024-07-02", weather))
	var tip := "Weather on 2024-07-01, the last simulated day. Click for the 5-day outlook."
	for view: Node3D in [stepped, loaded]:
		assert_eq(view.date_label.text, "Day 92 | 2024-07-02")
		assert_eq(view.weather_label.text, "07-01  26–34°C  21.4mm")
		assert_eq(view.weather_label.tooltip_text, tip)
		assert_eq(view.weather_icon.texture.resource_path, "res://assets/icons/icon_rain.svg")


## (#709, 6) A weather without `date` keeps the old text: no prefix, no tooltip.
func test_dateless_weather_has_no_prefix() -> void:
	var weather := {"tmin_c": 13.1, "tmax_c": 25.1, "rain_mm": 1.2}
	var reply := _game(_layout(_nl_day60(), ScenarioCatalog.DEFAULT_ID), 60, "2024-05-31", weather)
	var view := _enter(reply)
	assert_eq(view.weather_label.text, "13–25°C  1.2mm")
	assert_eq(view.weather_label.tooltip_text, "")
