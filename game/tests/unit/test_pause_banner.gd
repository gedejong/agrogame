extends GutTest
## The stop banner's text, icons, buttons and life cycle (#494 C4, C5, C7),
## built from replies shaped as PR 781 measured them on seed 42.

const ICONS := "res://assets/icons/"
## Words no row may show (#494 C4): model abbreviations, keys and reasons.
const BANNED: Array[String] = [
	"Ks",
	"stress",
	"_",
	"field_",
	"drought",
	"nutrient_deficiency",
	"harvest_ready",
	"frost_warning",
	"sowing_time",
]


## A /step reply carrying `events`.
func _reply(events: Array, stopped: bool = true, stepped: int = 5, left: int = 195) -> Dictionary:
	return {
		"day_number": 5,
		"pause_events": events,
		"days_stepped": stepped,
		"days_remaining": left,
		"stopped_on_pause": stopped,
	}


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


## Tiles as FarmLayout lays them out: one per (field, patch, crop) given.
func _tiles(crops: Array) -> Array:
	var tiles: Array = []
	for i in range(crops.size()):
		tiles.append({"field_id": "field_1", "patch_idx": i, "crop_key": crops[i], "crop_stage": 5})
	return tiles


## The rows for `reply`, each checked by the word guard of C4.
func _rows(reply: Dictionary, tiles: Array = []) -> Array[Dictionary]:
	var rows := PauseBanner.rows_for(reply, tiles)
	for row: Dictionary in rows:
		_assert_plain(row["text"])
	return rows


func _assert_plain(text: String) -> void:
	for word: String in BANNED:
		assert_false(text.contains(word), "%s in %s" % [word, text])


## [text, icon, button] of each row.
func _shown(rows: Array[Dictionary]) -> Array:
	return rows.map(func(r: Dictionary) -> Array: return [r["text"], r["icon"], r["button"]])


func test_status_and_header_of_a_stopped_and_a_full_reply() -> void:
	var stopped := _reply([_event("drought", 5)])
	assert_eq(PauseBanner.status_for(stopped), "Stopped after 5 of 200 days")
	assert_eq(PauseBanner.header_for(stopped), "Stopped after 5 of 200 days")
	# Sahel press 3 on PR 781: 43 days stepped, 122 left of the 200-day window.
	assert_eq(PauseBanner.header_for(_reply([], true, 43, 122)), "Stopped after 43 of 165 days")
	var full := _reply([_event("frost_warning", 45)], false, 7, 0)
	assert_eq(PauseBanner.status_for(full), "Ran 7 days")
	assert_eq(PauseBanner.header_for(full), "", "no header when it ran in full")
	assert_eq(PauseBanner.status_for(_reply([], false, 1, 0)), "Ran 1 day")


func test_drought_and_nitrogen_on_field_1() -> void:
	var rows := _rows(_reply([_event("drought", 5), _event("nutrient_deficiency", 35)]))
	assert_eq(
		_shown(rows),
		[
			["Day 5 · A crop on Field 1 is short of water", ICONS + "icon_drought.svg", "Irrigate"],
			[
				"Day 35 · A crop on Field 1 is short of nitrogen",
				ICONS + "icon_n_deficiency.svg",
				"Fertilize"
			],
		]
	)
	assert_eq(rows[0]["field_id"], "field_1")
	assert_eq(rows[0]["tint"], UiTheme.ACCENT_RED)


func test_nitrogen_on_field_2() -> void:
	var rows := _rows(_reply([_event("nutrient_deficiency", 19, "field_2")]))
	assert_eq(rows[0]["text"], "Day 19 · A crop on Field 2 is short of nitrogen")
	assert_eq(rows[0]["field_id"], "field_2")


func test_harvest_ready_on_one_patch() -> void:
	var rows := _rows(_reply([_event("harvest_ready", 78, "field_1", [0])]), _tiles(["sorghum"]))
	assert_eq(
		_shown(rows),
		[["Day 78 · Sorghum on Field 1 is ready to harvest", ICONS + "icon_harvest.svg", "Harvest"]]
	)
	assert_eq(rows[0]["patch_indices"], [0])
	assert_eq(rows[0]["tint"], UiTheme.ACCENT_GOLD)


func test_harvest_ready_on_three_patches_of_one_crop() -> void:
	var tiles := _tiles(["maize", "maize", "maize"])
	var rows := _rows(_reply([_event("harvest_ready", 172, "field_1", [0, 1, 2])]), tiles)
	assert_eq(rows[0]["text"], "Day 172 · Maize on Field 1 is ready to harvest on 3 patches")


func test_harvest_ready_on_two_patches_of_two_crops() -> void:
	var tiles := _tiles(["maize", "spring_wheat"])
	var rows := _rows(_reply([_event("harvest_ready", 90, "field_1", [0, 1])]), tiles)
	assert_eq(rows[0]["text"], "Day 90 · Maize and spring wheat on Field 1 are ready to harvest")
	tiles = _tiles(["maize", "spring_wheat", "sorghum", "maize"])
	rows = _rows(_reply([_event("harvest_ready", 90, "field_1", [3, 2, 1, 0])]), tiles)
	assert_eq(
		rows[0]["text"],
		"Day 90 · Maize, sorghum and spring wheat on Field 1 are ready to harvest",
		"patch order, the first capitalised, no patch count with two or more crops"
	)


func test_harvest_ready_without_a_crop_on_the_tiles() -> void:
	var rows := _rows(_reply([_event("harvest_ready", 78, "field_1", [0])]))
	assert_eq(rows[0]["text"], "Day 78 · The crop on Field 1 is ready to harvest")
	rows = _rows(_reply([_event("harvest_ready", 78, "field_1", [0])]), _tiles([""]))
	assert_eq(rows[0]["text"], "Day 78 · The crop on Field 1 is ready to harvest", "bare tile")


func test_one_frost_notice() -> void:
	var rows := _rows(_reply([_event("frost_warning", 45)], false, 7, 0))
	assert_eq(
		_shown(rows),
		[["Day 45 · Frost cold enough to damage the crop on Field 1", ICONS + "icon_frost.svg", ""]]
	)
	assert_eq(rows[0]["tint"], UiTheme.TEXT_SECONDARY)


## NL maize Run on PR 781: seven notices on days 45-191 in one reply.
func test_seven_frost_notices_are_one_row() -> void:
	var events: Array = []
	for day: int in [45, 52, 60, 120, 150, 170, 191]:
		events.append(_event("frost_warning", day))
	var rows := _rows(_reply(events, false, 170, 0))
	assert_eq(
		_shown(rows),
		[
			[
				"Days 45–191 · 7 frosts cold enough to damage the crop on Field 1",
				ICONS + "icon_frost.svg",
				""
			]
		]
	)


func test_an_unknown_reason() -> void:
	var rows := _rows(_reply([_event("sowing_time", 12)]))
	assert_eq(
		_shown(rows), [["Day 12 · Field 1 needs your attention", ICONS + "icon_warning.svg", ""]]
	)


func test_row_order_is_actions_then_frost_then_the_rest() -> void:
	var events: Array = [
		_event("frost_warning", 60, "field_2"),
		_event("sowing_time", 61),
		_event("frost_warning", 50),
		_event("frost_warning", 62, "field_2"),
		_event("drought", 63, "field_2"),
		_event("nutrient_deficiency", 63),
	]
	var texts: Array = _rows(_reply(events)).map(func(r: Dictionary) -> String: return r["text"])
	assert_eq(
		texts,
		[
			"Day 63 · A crop on Field 2 is short of water",
			"Day 63 · A crop on Field 1 is short of nitrogen",
			"Days 60–62 · 2 frosts cold enough to damage the crop on Field 2",
			"Day 50 · Frost cold enough to damage the crop on Field 1",
			"Day 61 · Field 1 needs your attention",
		]
	)


func test_the_icons_exist() -> void:
	for path: String in ["drought", "n_deficiency", "harvest", "frost", "warning"]:
		assert_not_null(load(ICONS + "icon_%s.svg" % path), path)


func test_show_in_draws_the_header_rows_and_buttons() -> void:
	var layer: Control = add_child_autofree(Control.new())
	var reply := _reply([_event("drought", 5)])
	var banner := PauseBanner.show_in(
		layer, reply, [], func(_r: String, _f: String, _p: Array) -> void: pass
	)
	assert_eq(banner.get_parent(), layer)
	assert_eq(banner.name, PauseBanner.NODE_NAME)
	assert_eq(
		_texts(banner, "Label"),
		["Stopped after 5 of 200 days", "Day 5 · A crop on Field 1 is short of water"]
	)
	assert_eq(_texts(banner, "Button"), ["×", "Irrigate"])
	var icons := banner.find_children("*", "TextureRect", true, false)
	assert_eq(icons.size(), 1)
	assert_eq((icons[0] as TextureRect).texture.resource_path, ICONS + "icon_drought.svg")


func test_without_a_header_the_first_row_carries_the_close_button() -> void:
	var layer: Control = add_child_autofree(Control.new())
	var reply := _reply([_event("frost_warning", 45)], false, 7, 0)
	var banner := PauseBanner.show_in(
		layer, reply, [], func(_r: String, _f: String, _p: Array) -> void: pass
	)
	assert_eq(_texts(banner, "Label"), ["Day 45 · Frost cold enough to damage the crop on Field 1"])
	assert_eq(_texts(banner, "Button"), ["×"], "a notice has no action")


func test_a_reply_replaces_and_an_empty_reply_removes_the_banner() -> void:
	var layer: Control = add_child_autofree(Control.new())
	var no_op := func(_r: String, _f: String, _p: Array) -> void: pass
	for cycle in range(2):
		var first := PauseBanner.show_in(layer, _reply([_event("drought", 5)]), [], no_op)
		var second := PauseBanner.show_in(
			layer, _reply([_event("nutrient_deficiency", 35)]), [], no_op
		)
		assert_ne(first, second)
		assert_eq(layer.get_children(), [second], "cycle %d: one banner" % cycle)
		assert_null(PauseBanner.show_in(layer, _reply([], false, 1, 0), [], no_op))
		assert_null(layer.get_node_or_null(PauseBanner.NODE_NAME), "cycle %d: removed" % cycle)
		assert_null(PauseBanner.show_in(layer, {}, [], no_op), "a reply without the key")


func test_a_button_closes_the_banner_then_hands_over_its_alert() -> void:
	var layer: Control = add_child_autofree(Control.new())
	var got: Array = []
	var record := func(r: String, f: String, p: Array) -> void:
		got.append([r, f, p, layer.get_child_count()])
	var reply := _reply([_event("harvest_ready", 78, "field_1", [0])])
	var banner := PauseBanner.show_in(layer, reply, _tiles(["sorghum"]), record)
	_button(banner, "Harvest").pressed.emit()
	assert_eq(got, [["harvest_ready", "field_1", [0], 0]], "closed before the action")
	banner = PauseBanner.show_in(layer, reply, [], record)
	_button(banner, "×").pressed.emit()
	assert_eq(got.size(), 1, "× hands over nothing")
	assert_eq(layer.get_child_count(), 0)


func test_hold_disables_the_actions_but_not_the_close_button() -> void:
	var layer: Control = add_child_autofree(Control.new())
	PauseBanner.hold(layer, true)  # no banner: nothing to do
	var reply := _reply([_event("drought", 5), _event("frost_warning", 6)])
	var banner := PauseBanner.show_in(
		layer, reply, [], func(_r: String, _f: String, _p: Array) -> void: pass
	)
	PauseBanner.hold(layer, true)
	assert_true(_button(banner, "Irrigate").disabled)
	assert_false(_button(banner, "×").disabled)
	PauseBanner.hold(layer, false)
	assert_false(_button(banner, "Irrigate").disabled)
	await _assert_follows_the_bar()


## A row with a bar button follows it, from the start and on every frame.
func _assert_follows_the_bar() -> void:
	var layer: Control = add_child_autofree(Control.new())
	var bar_irrigate: Button = add_child_autofree(Button.new())
	bar_irrigate.disabled = true
	bar_irrigate.tooltip_text = "Not enough credits."
	var reply := _reply([_event("drought", 5), _event("harvest_ready", 5, "field_1", [0])])
	var no_op := func(_r: String, _f: String, _p: Array) -> void: pass
	var banner := PauseBanner.show_in(layer, reply, [], no_op, {"drought": bar_irrigate})
	var irrigate := _button(banner, "Irrigate")
	assert_true(irrigate.disabled, "as the bar's, from the start")
	assert_eq(irrigate.tooltip_text, "Not enough credits.")
	PauseBanner.hold(layer, false)
	assert_true(irrigate.disabled, "a release does not override the bar's gate")
	assert_false(_button(banner, "Harvest").disabled, "Harvest follows the hold only")
	bar_irrigate.disabled = false
	await wait_process_frames(1)
	assert_false(irrigate.disabled, "follows the bar each frame")


func test_the_top_sits_under_the_field_strip() -> void:
	var layer: Control = add_child_autofree(Control.new())
	assert_eq(PauseBanner.top_in(layer), PauseBanner.FALLBACK_TOP, "no strip")
	var strip := FieldStrip.new()
	layer.add_child(strip)
	strip.lay_out(ScenarioCatalog.default_fields(), [], "field_1")
	var bottom: float = FieldStrip.TOP + strip.get_combined_minimum_size().y
	assert_eq(PauseBanner.top_in(layer), bottom + PauseBanner.GAP)
	var banner := PauseBanner.show_in(
		layer,
		_reply([_event("drought", 5)]),
		[],
		func(_r: String, _f: String, _p: Array) -> void: pass
	)
	assert_eq(banner.offset_top, bottom + PauseBanner.GAP)
	assert_eq(banner.offset_right - banner.offset_left, PauseBanner.WIDTH)
	strip.visible = false
	assert_eq(PauseBanner.top_in(layer), PauseBanner.FALLBACK_TOP, "a hidden strip")


func test_standing_tile_skips_bare_patches() -> void:
	var tiles := _tiles(["", "maize", "maize"])
	tiles[2]["crop_stage"] = 0
	assert_eq(PauseBanner.standing_tile("field_1", [0, 2, 1], tiles), 1)
	assert_eq(PauseBanner.standing_tile("field_1", [0, 2], tiles), -1)
	assert_eq(PauseBanner.standing_tile("field_2", [1], tiles), -1, "another field's patch")


## The guard itself catches what it bans, so its passes elsewhere mean something.
func test_the_word_guard_catches_a_key() -> void:
	var leaky := "Day 5 · Ks 0.00 on field_1"
	var caught: Array = BANNED.filter(func(w: String) -> bool: return leaky.contains(w))
	assert_eq(caught, ["Ks", "_", "field_"])


func _texts(banner: Node, type: String) -> Array:
	return banner.find_children("*", type, true, false).map(func(n: Node) -> String: return n.text)


func _button(banner: Node, text: String) -> Button:
	for b: Node in banner.find_children("*", "Button", true, false):
		if (b as Button).text == text:
			return b
	return null
