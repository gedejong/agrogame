extends GutTest
## SVG icons in place of emoji and glyphs (#747, rows C1-C12 of #742): Quick
## Status gauges and their severe mark, the Soil analysis rows, and the action
## bar's Harvest and View soil buttons. Read from the drawn nodes, because a row
## whose icon path does not exist silently draws nothing.

const QSC = preload("res://scripts/quick_status_card.gd")
const NutrientPanel = preload("res://scripts/nutrient_panel.gd")
const FarmViewScene = preload("res://scenes/farm_view.tscn")
const ICONS := "res://assets/icons/"
## C1-C4: gauge key to the icon its row draws.
const GAUGE_ICONS := {
	"water": ICONS + "icon_water.svg",
	"nutrient": ICONS + "icon_fertilize.svg",
	"growth": ICONS + "icon_growth.svg",
	"root_zone": ICONS + "icon_root_zone.svg",
}
## C6, C7, C9, C10: Soil analysis row (drawn name) to its icon; C8: Fe, Zn and Mn draw none.
const ROW_ICONS := {
	"Microbe N": ICONS + "icon_microbe.svg",
	"Fungi": ICONS + "icon_fungi.svg",
	"Redox": ICONS + "icon_eh.svg",
	"Crumb size": ICONS + "icon_aggregate.svg",
}
const NO_ICON_ROWS: Array[String] = ["Fe", "Zn", "Mn"]


## A Quick Status card on a vegetative maize tile short of water (Ks 0.2: ⚠)
## and of nitrogen (0.6: "!").
func _card() -> QuickStatusCard:
	var card: QuickStatusCard = QSC.new()
	add_child_autofree(card)
	var tile := {
		"crop_key": "maize",
		"crop_stage_name": "vegetative",
		"water_ks": 0.2,
		"n_stress": 0.4,
		"growth_vs_potential": 0.9,
		"root_zone_water_fraction": 0.9,
		"depletion_fraction_p": 0.55,
	}
	card.show_status(tile, "Loam - Temperate")
	return card


## The gauge row of `key`: [icon, label, value, mark?].
func _row(card: QuickStatusCard, key: String) -> HBoxContainer:
	return (card._gauge_labels[key] as Label).get_parent()


## Soil analysis rows of layer 0, all expanded, by drawn name.
func _soil_rows() -> Dictionary:
	var panel := PanelContainer.new()
	panel.set_script(NutrientPanel)
	add_child_autofree(panel)
	var layer := {"depth_label": "0-20cm", "values": {}, "dominant_acceptor": "O2"}
	panel.show_layers([layer] as Array[Dictionary], {})
	panel._on_expand_all()
	var out := {}
	for row: Node in panel._layer_bodies[0].find_children("*", "HBoxContainer", true, false):
		if row.get_child_count() > 1 and row.get_child(1) is Label:
			out[(row.get_child(1) as Label).text] = row
	return out


func test_gauge_rows_draw_their_svg_icon() -> void:
	var card := _card()
	for key: String in GAUGE_ICONS:
		var icon := _row(card, key).get_child(0) as TextureRect
		assert_not_null(icon, "%s draws a TextureRect, not an emoji Label" % key)
		assert_eq(icon.texture.resource_path, GAUGE_ICONS[key], key)
		assert_eq(icon.custom_minimum_size, Vector2(24, 16), "%s keeps the emoji's column" % key)
		assert_eq(icon.expand_mode, TextureRect.EXPAND_IGNORE_SIZE, key)
		assert_eq(
			icon.mouse_filter, Control.MOUSE_FILTER_IGNORE, "%s: hover shows the row tip" % key
		)


func test_severe_mark_is_the_red_warning_icon() -> void:
	var card := _card()
	var mark := _row(card, "water").get_child(3) as TextureRect
	assert_not_null(mark, "the severe mark is an icon")
	assert_eq(mark.texture.resource_path, ICONS + "icon_warning.svg")
	assert_eq(mark.modulate, UiTheme.ACCENT_RED, "tinted red, as the value")
	assert_eq(mark.custom_minimum_size, Vector2(14, 14), "the glyph's 14 px size")
	assert_eq(mark.mouse_filter, Control.MOUSE_FILTER_IGNORE, "hover shows the row tip")
	var amber := _row(card, "nutrient").get_child(3) as Label
	assert_eq(amber.text.strip_edges(), "!", "the amber mark stays text")


func test_no_label_on_the_card_draws_an_emoji_or_warning_glyph() -> void:
	var card := _card()
	for lbl: Label in card.find_children("*", "Label", true, false):
		for glyph: String in ["⚠", "💧", "🌿", "📈", "🏗"]:
			assert_false(lbl.text.contains(glyph), "%s in '%s'" % [glyph, lbl.text])


func test_soil_rows_draw_their_svg_icon_at_14_px() -> void:
	var rows := _soil_rows()
	for name: String in ROW_ICONS:
		assert_true(rows.has(name), "row %s drawn" % name)
		var column: Control = rows[name].get_child(0)
		assert_eq(column.get_child_count(), 1, "%s has one icon" % name)
		var icon := column.get_child(0) as TextureRect
		assert_not_null(icon, "%s draws a TextureRect, not a glyph Label" % name)
		assert_eq(icon.texture.resource_path, ROW_ICONS[name], name)
		assert_eq(icon.size, Vector2(14, 14), "%s fits the 14 px column" % name)


func test_fe_zn_mn_rows_leave_the_icon_column_empty() -> void:
	var rows := _soil_rows()
	for name: String in NO_ICON_ROWS:
		assert_true(rows.has(name), "row %s drawn" % name)
		var column: Control = rows[name].get_child(0)
		assert_eq(column.get_child_count(), 0, "%s: the label already names it" % name)
		assert_eq(column.custom_minimum_size, Vector2(14, 14), "%s keeps the column" % name)


func test_harvest_has_its_own_icon_and_view_soil_none() -> void:
	var view: Node3D = FarmViewScene.instantiate()
	var bar := "UILayer/BottomBar/BottomVBox/ActionBar/"
	var harvest: Button = view.get_node(bar + "HarvestButton")
	var plant: Button = view.get_node(bar + "PlantButton")
	assert_eq(harvest.icon.resource_path, ICONS + "icon_harvest.svg")
	assert_eq(plant.icon.resource_path, ICONS + "icon_plant.svg", "Plant keeps the seedling")
	assert_null((view.get_node(bar + "SoilViewButton") as Button).icon, "View soil has no icon")
	view.free()
