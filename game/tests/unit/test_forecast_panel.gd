extends GutTest
## Tests for the forecast panel with SVG icons.

const ForecastPanel = preload("res://scripts/forecast_panel.gd")


func test_update_forecast_creates_panel_with_rows() -> void:
	var panel := VBoxContainer.new()
	panel.set_script(ForecastPanel)
	add_child_autofree(panel)

	var forecast := [
		{"date": "2024-04-02", "tmin_c": 5.0, "tmax_c": 15.0, "rain_mm": 0.0},
		{"date": "2024-04-03", "tmin_c": 6.0, "tmax_c": 18.0, "rain_mm": 8.0},
	]
	panel.update_forecast(forecast)

	# Should have 1 PanelContainer child (the background wrapper)
	assert_eq(panel.get_child_count(), 1, "Should have 1 panel container")


func test_empty_forecast_shows_header_only() -> void:
	var panel := VBoxContainer.new()
	panel.set_script(ForecastPanel)
	add_child_autofree(panel)

	panel.update_forecast([])
	assert_eq(panel.get_child_count(), 1, "Empty forecast = panel with header only")


func test_forecast_with_soil_projection_builds_rows() -> void:
	var panel := VBoxContainer.new()
	panel.set_script(ForecastPanel)
	add_child_autofree(panel)

	var forecast := [
		{
			"date": "2024-04-02",
			"tmin_c": 5.0,
			"tmax_c": 15.0,
			"rain_mm": 0.0,
			"water_stress": 0.9,
			"mineral_n_kg_ha": 80.0,
		},
		{
			"date": "2024-04-03",
			"tmin_c": 6.0,
			"tmax_c": 18.0,
			"rain_mm": 8.0,
			"water_stress": 0.3,
			"mineral_n_kg_ha": 12.0,
		},
	]
	panel.update_forecast(forecast)
	assert_eq(panel.get_child_count(), 1, "Should have 1 panel container")


func test_projection_color_flags_water_stress_risk() -> void:
	var panel := VBoxContainer.new()
	panel.set_script(ForecastPanel)
	add_child_autofree(panel)
	# Low Ta/Tp (below WATER_STRESS_WARN) -> risk color (red).
	var risk: Color = panel._projection_color(0.3)
	assert_eq(risk, UiTheme.ACCENT_RED, "Low water-stress projection flags red")


func _soil_label(panel: VBoxContainer, row: int) -> Label:
	## The projection label of forecast row ``row`` (header and legend are content
	## children 0 and 1).
	## The background panel also holds the blur ColorRect, so find the content.
	var content: VBoxContainer = null
	for child: Node in panel.get_child(0).get_children():
		if child is VBoxContainer:
			content = child
	return content.get_child(row + 2).get_child(2)


func test_low_nitrogen_does_not_colour_the_row() -> void:
	## #689: the uncited 30 kg/ha threshold is gone; in true kg/ha it would
	## turn every unfertilised row red. Only W colours the row.
	var panel := VBoxContainer.new()
	panel.set_script(ForecastPanel)
	add_child_autofree(panel)
	panel.update_forecast([{"date": "2024-05-15", "water_stress": 1.0, "mineral_n_kg_ha": 0.4}])
	var soil := _soil_label(panel, 0)
	assert_eq(soil.get_theme_color("font_color"), UiTheme.ACCENT_GREEN)


func test_projection_row_reads_w_percent_and_n_in_kg_ha() -> void:
	## #689 C12: "• W<%.0f>% N<%.1f>", with N in true kg/ha (one decimal).
	var panel := VBoxContainer.new()
	panel.set_script(ForecastPanel)
	add_child_autofree(panel)
	var forecast := [
		{"date": "2024-05-15", "water_stress": 0.954, "mineral_n_kg_ha": 2.46},
		{"date": "2024-05-16", "water_stress": 0.3, "mineral_n_kg_ha": 0.04},
	]
	panel.update_forecast(forecast)
	var first := _soil_label(panel, 0)
	var second := _soil_label(panel, 1)
	assert_eq(first.text, "\u2022 W95% N2.5")
	assert_eq(second.text, "\u2022 W30% N0.0")
	assert_eq(second.get_theme_color("font_color"), UiTheme.ACCENT_RED)


func test_the_legend_explains_w_and_n_only_above_rows() -> void:
	var panel := VBoxContainer.new()
	panel.set_script(ForecastPanel)
	add_child_autofree(panel)
	for days: Array in [[{"date": "2024-05-15"}], [], [{"date": "2024-05-16"}]]:
		panel.update_forecast(days)
		var content: VBoxContainer = null
		for child: Node in panel.get_child(panel.get_child_count() - 1).get_children():
			if child is VBoxContainer:
				content = child
		var texts: Array = content.get_children().slice(0, 2).map(
			func(c: Node) -> String: return (c as Label).text if c is Label else ""
		)
		var expected: Array = ["5-day outlook", ForecastPanel.LEGEND] if days else ["5-day outlook"]
		assert_eq(texts, expected, str(days))
	assert_eq(ForecastPanel.LEGEND, "W: crop water supply. N: soil nitrogen, kg/ha.")


func test_projection_tooltip_names_both_quantities_and_units() -> void:
	var panel := VBoxContainer.new()
	panel.set_script(ForecastPanel)
	add_child_autofree(panel)
	panel.update_forecast([{"date": "2024-05-15"}])
	var soil := _soil_label(panel, 0)
	var tip := (
		"W: the water the crop is projected to use, as a share of what it would use"
		+ " with ample water.\nN: projected nitrate and ammonium in the root zone, in kg/ha,"
		+ " at today's rates."
	)
	assert_eq(soil.tooltip_text, tip)
	# A Label ignores the mouse by default, which would hide the tooltip.
	assert_eq(soil.mouse_filter, Control.MOUSE_FILTER_PASS)


func test_projection_color_healthy_is_green() -> void:
	var panel := VBoxContainer.new()
	panel.set_script(ForecastPanel)
	add_child_autofree(panel)
	var ok: Color = panel._projection_color(1.0)
	assert_eq(ok, UiTheme.ACCENT_GREEN, "Healthy projection is green")


func test_icon_paths_valid() -> void:
	# Verify SVG icon files exist (load() returns null in headless CI)
	assert_true(
		FileAccess.file_exists(ForecastPanel.ICON_SUN),
		"Sun icon file should exist",
	)
	assert_true(
		FileAccess.file_exists(ForecastPanel.ICON_CLOUD),
		"Cloud icon file should exist",
	)
	assert_true(
		FileAccess.file_exists(ForecastPanel.ICON_RAIN),
		"Rain icon file should exist",
	)
