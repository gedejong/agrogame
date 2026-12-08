extends GutTest

const NutrientPanel = preload("res://scripts/nutrient_panel.gd")
## Seed 42, day 21, sandy patch 0, 0-25 cm: the engine's kg/ha pools (#693).
const _DAY21_SANDY := {"NO₃": 5.9124, "NH₄": 4.1108, "P": 13.9613, "Microbe": 188.4933}


func test_nutrient_bars_defined() -> void:
	for key: String in ["NO₃", "NH₄", "P", "Water", "pH", "Microbe", "MWD"]:
		assert_true(NutrientPanel.NUTRIENT_BARS.has(key), "Bar config for %s" % key)
	assert_false(NutrientPanel.NUTRIENT_BARS.has("SOM"), "Carbon is not a stress bar")


func test_carbon_uses_original_som_row_position() -> void:
	var panel := PanelContainer.new()
	panel.set_script(NutrientPanel)
	add_child_autofree(panel)
	var layers: Array[Dictionary] = [{"depth_label": "0-20cm", "values": {}}]
	panel.show_layers(layers)
	var body: VBoxContainer = panel._layer_bodies[0]
	assert_eq(body.get_child(3).name, &"OrganicCarbonSummary", "Carbon follows N, N, P")


func test_biology_bars_defined() -> void:
	# #317: microbial N and fungal fraction per-layer bars.
	for key: String in ["MicrobeN", "Fungal"]:
		assert_true(NutrientPanel.NUTRIENT_BARS.has(key), "Bar config for %s" % key)
	assert_eq(NutrientPanel.NUTRIENT_BARS["Fungal"]["max"], 1.0, "Fungal frac max 1.0")


func test_biomass_row_renders() -> void:
	# #317: root vs stem biomass split rendered when biomass dict passed.
	var panel := PanelContainer.new()
	panel.set_script(NutrientPanel)
	add_child_autofree(panel)
	var layers: Array[Dictionary] = [
		{"depth_label": "0-20cm", "values": {}, "dominant_acceptor": "O2"},
	]
	panel.show_layers(layers, {"root_g_m2": 120.0, "stem_g_m2": 80.0})
	assert_eq(panel._layer_bodies.size(), 1, "Layer body still built with biomass")
	var texts: Array = panel._biomass.find_children("*", "Label", true, false).map(
		func(l: Label) -> String: return l.text
	)
	assert_eq(texts, ["Plant biomass", "Root 120, stem 80 g/m²"], "sentence case, words (#742)")


func test_biomass_row_stem_only_when_root_zero() -> void:
	# #330: engine reports root_g_m2 == 0, so the split renders stem-only
	# (no visibly-wrong "R 0" bar) until root biomass is wired through.
	var panel := PanelContainer.new()
	panel.set_script(NutrientPanel)
	add_child_autofree(panel)
	var layers: Array[Dictionary] = [
		{"depth_label": "0-20cm", "values": {}, "dominant_acceptor": "O2"},
	]
	panel.show_layers(layers, {"root_g_m2": 0.0, "stem_g_m2": 80.0})
	assert_eq(panel._layer_bodies.size(), 1, "Layer body still built with stem-only biomass")
	var row: HBoxContainer = panel._biomass.get_child(1)
	assert_eq(row.tooltip_text, "Stem biomass: 80 g/m².\nRoot biomass is not shown yet.")


func test_nutrient_bars_have_icon() -> void:
	for key: String in NutrientPanel.NUTRIENT_BARS:
		var cfg: Dictionary = NutrientPanel.NUTRIENT_BARS[key]
		assert_true(cfg.has("icon"), "%s has icon path" % key)


func test_stress_color_optimal() -> void:
	var c: Color = NutrientPanel._stress_color("NO₃", 30.0, 5.0, 60.0)
	assert_eq(c, NutrientPanel.BAR_OK, "Optimal = green")


func test_stress_color_deficient() -> void:
	var c: Color = NutrientPanel._stress_color("NO₃", 0.5, 5.0, 60.0)
	assert_eq(c, NutrientPanel.BAR_STRESS, "Very low = red")


func test_stress_color_marginal() -> void:
	var c: Color = NutrientPanel._stress_color("NO₃", 3.0, 5.0, 60.0)
	assert_eq(c, NutrientPanel.BAR_MARGINAL, "Low = yellow")


func test_stress_color_ph_extreme() -> void:
	var c: Color = NutrientPanel._stress_color("pH", 3.5, 5.5, 7.5)
	assert_eq(c, NutrientPanel.BAR_STRESS, "Extreme pH = red")


func test_stress_color_ph_optimal() -> void:
	var c: Color = NutrientPanel._stress_color("pH", 6.5, 5.5, 7.5)
	assert_eq(c, NutrientPanel.BAR_OK, "Optimal pH = green")


func test_format_acceptor_all_values() -> void:
	assert_eq(NutrientPanel._format_acceptor("O2"), "O\u2082")
	assert_eq(NutrientPanel._format_acceptor("NO3"), "NO\u2083\u207b")
	assert_eq(NutrientPanel._format_acceptor("Fe3+"), "Fe\u00b3\u207a")
	assert_eq(NutrientPanel._format_acceptor("CH4"), "CH\u2084")


func test_format_acceptor_unknown() -> void:
	assert_eq(NutrientPanel._format_acceptor("Mn4+"), "Mn4+", "Unknown returns as-is")


func test_mwd_bar_stress_color_good() -> void:
	var c: Color = NutrientPanel._stress_color("MWD", 1.8, 1.5, 2.5)
	assert_eq(c, NutrientPanel.BAR_OK, "Good MWD >1.5 = green")


func test_mwd_bar_stress_color_marginal() -> void:
	var c: Color = NutrientPanel._stress_color("MWD", 0.8, 1.5, 2.5)
	assert_eq(c, NutrientPanel.BAR_MARGINAL, "Moderate MWD 0.5-1.5 = yellow")


func test_mwd_bar_stress_color_degraded() -> void:
	var c: Color = NutrientPanel._stress_color("MWD", 0.3, 1.5, 2.5)
	assert_eq(c, NutrientPanel.BAR_STRESS, "Degraded MWD <0.5 = red")


# --- #693: the API serves kg/ha (kg C/ha for Microbe); labels convert, bars don't ---
# Rows are found by their drawn name (#742).


func _rows_in(unit: String) -> Dictionary:
	var saved: Variant = ProjectSettings.get_setting("agrogame/display/mass_unit")
	ProjectSettings.set_setting("agrogame/display/mass_unit", unit)
	var panel := PanelContainer.new()
	panel.set_script(NutrientPanel)
	add_child_autofree(panel)
	var layers: Array[Dictionary] = [{"depth_label": "0-25cm", "values": _DAY21_SANDY}]
	panel.show_layers(layers)
	ProjectSettings.set_setting("agrogame/display/mass_unit", saved)
	var rows: Dictionary = {}
	for row: Node in panel._layer_bodies[0].find_children("*", "HBoxContainer", true, false):
		if row.get_child_count() == 4 and row.get_child(1) is Label:
			rows[(row.get_child(1) as Label).text] = row
	return rows


func _value_text(rows: Dictionary, key: String) -> String:
	return (rows[key].get_child(3) as Label).text


func test_values_convert_from_kg_ha_in_g_m2_mode() -> void:
	var rows := _rows_in(UiTheme.MASS_UNIT_GM2)
	assert_eq(_value_text(rows, "NO₃"), "0.59 g/m²", "main read 5.9 g/m²")
	assert_eq(_value_text(rows, "NH₄"), "0.41 g/m²", "main read 4.1 g/m²")
	assert_eq(_value_text(rows, "P"), "1.4 g/m²", "main read 14.0 g/m²")
	assert_eq(_value_text(rows, "Microbes"), "18.8 gC/m²", "main read 188 gC/m²")


func test_values_pass_through_in_kg_ha_mode() -> void:
	var rows := _rows_in(UiTheme.MASS_UNIT_KGHA)
	assert_eq(_value_text(rows, "NO₃"), "5.9 kg/ha", "main read 59.1 kg/ha")
	assert_eq(_value_text(rows, "NH₄"), "4.1 kg/ha", "main read 41.1 kg/ha")
	assert_eq(_value_text(rows, "P"), "14.0 kg/ha", "main read 140 kg/ha")
	assert_eq(_value_text(rows, "Microbes"), "188 kgC/ha", "main read 1885 kgC/ha")


func test_bars_use_the_raw_value_in_either_mode() -> void:
	for unit: String in [UiTheme.MASS_UNIT_GM2, UiTheme.MASS_UNIT_KGHA]:
		var rows := _rows_in(unit)
		for key: String in _DAY21_SANDY:
			var cfg: Dictionary = NutrientPanel.NUTRIENT_BARS[key]
			var val: float = _DAY21_SANDY[key]
			var fill: ColorRect = rows[cfg["name"]].get_child(2).get_child(2)
			var frac: float = clampf(val / float(cfg["max"]), 0.0, 1.0)
			assert_almost_eq(fill.size.x, maxf(frac * 100.0, 1.0), 1e-4, "%s %s" % [key, unit])
			var want: Color = NutrientPanel._stress_color(key, val, cfg["opt_min"], cfg["opt_max"])
			assert_eq(fill.color, want, "%s %s colour" % [key, unit])
		var no3: ColorRect = rows["NO₃"].get_child(2).get_child(2)
		assert_almost_eq(no3.size.x, 5.9124, 1e-4, "NO₃ fills 5.9 of 100 px")
		assert_eq(no3.color, NutrientPanel.BAR_OK, "NO₃ 5.9 kg/ha is in its band")


# --- #738: dissolved sulfate, first under Details, with no cited band ---


func test_so4_row_is_first_in_details_without_a_band() -> void:
	assert_false(NutrientPanel.HEADLINE_ROWS.has("SO₄"), "no sulfur fertiliser to offer")
	var keys: Array = NutrientPanel.NUTRIENT_BARS.keys()
	assert_eq(keys[keys.find("P") + 1], "SO₄", "configured directly after P")
	var cfg: Dictionary = NutrientPanel.NUTRIENT_BARS["SO₄"]
	assert_false(cfg.has("opt_min") or cfg.has("opt_max"), "no cited band (#513)")
	assert_false(cfg.has("icon_glyph"), "no text glyph as a row icon (#747 C8)")
	var saved: Variant = ProjectSettings.get_setting("agrogame/display/mass_unit")
	for unit: String in [UiTheme.MASS_UNIT_GM2, UiTheme.MASS_UNIT_KGHA]:
		ProjectSettings.set_setting("agrogame/display/mass_unit", unit)
		var panel := PanelContainer.new()
		panel.set_script(NutrientPanel)
		add_child_autofree(panel)
		var layers: Array[Dictionary] = [{"depth_label": "0-20cm", "values": {"SO₄": 35.0}}]
		panel.show_layers(layers)
		var row: HBoxContainer = panel._layer_details[0].get_child(0)
		assert_eq((row.get_child(1) as Label).text, "SO₄", "first Details row (%s)" % unit)
		var column: Control = row.get_child(0)
		assert_eq(column.get_child_count(), 0, "the label names it; no icon")
		assert_eq(column.custom_minimum_size, Vector2(14, 14), "keeps the 14 px column")
		var want := "3.5 g/m²" if unit == UiTheme.MASS_UNIT_GM2 else "35.0 kg/ha"
		var value: Label = row.get_child(3)
		assert_eq(value.text, want)
		assert_eq(value.get_theme_color("font_color"), UiTheme.SUBSTANCE_SULFUR, "no state colour")
		var track: Control = row.get_child(2)
		assert_eq(track.get_child_count(), 3, "track, bar and outline: no optimal zone")
		var fill: ColorRect = track.get_child(1)
		assert_eq(fill.color, UiTheme.SUBSTANCE_SULFUR, "the bar keeps the substance colour")
		assert_almost_eq(fill.size.x, 35.0 / 60.0 * 100.0, 1e-4, "kg/ha against 60")
		assert_eq(row.tooltip_text, cfg["tooltip"])
	ProjectSettings.set_setting("agrogame/display/mass_unit", saved)
