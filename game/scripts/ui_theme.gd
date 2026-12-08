class_name UiTheme
extends RefCounted
## Shared UI theme: glassmorphism design system per art guide.
## Dark slate-navy with transparency — Cities: Skylines II / Frostpunk.

# --- Panel backgrounds ---
## Primary panel: #1E2532 at 80% opacity
const PANEL_BG := Color(0.118, 0.145, 0.196, 0.80)
## Inner card: white at 6%
const INNER_CARD_BG := Color(1.0, 1.0, 1.0, 0.06)
## Inline element: white at 4%
const INLINE_BG := Color(1.0, 1.0, 1.0, 0.04)
## Bottom HUD bar: #161C24 at 85%
const BAR_BG := Color(0.086, 0.110, 0.141, 0.85)

# --- Borders & shadows ---
const BORDER_COLOR := Color(1.0, 1.0, 1.0, 0.12)
const SHADOW_COLOR := Color(0, 0, 0, 0.3)
const SHADOW_SIZE := 6
const DIVIDER_COLOR := Color(1.0, 1.0, 1.0, 0.12)

# --- Corner radii ---
const CORNER_RADIUS := 10
const INNER_RADIUS := 8
const PILL_RADIUS := 4

# --- Typography ---
const TEXT_PRIMARY := Color.WHITE
const TEXT_SECONDARY := Color(0.627, 0.667, 0.710)  # #A0AAB5
const TEXT_MUTED := Color(0.627, 0.667, 0.710, 0.7)
const TEXT_DISABLED := Color(1.0, 1.0, 1.0, 0.3)

# --- Button states ---
const BTN_NORMAL_BG := Color(1.0, 1.0, 1.0, 0.08)
const BTN_HOVER_BG := Color(1.0, 1.0, 1.0, 0.14)
const BTN_PRESSED_BG := Color(1.0, 1.0, 1.0, 0.05)
const BTN_DISABLED_BG := Color(1.0, 1.0, 1.0, 0.03)
const BTN_BORDER := Color(1.0, 1.0, 1.0, 0.10)
const BTN_HOVER_BORDER := Color(1.0, 1.0, 1.0, 0.25)
const BTN_CORNER_RADIUS := 6
## Vertical content margin of a button in the bottom bar's 28 px info row
## (#667): 2 px keeps the row, and so the bar, at its 87 px height (measured in
## the #667 refinement; 6 px makes it 94), which #646's slab clearance assumes.
const COMPACT_BUTTON_MARGIN_Y := 2

# --- Functional accent colors ---
const ACCENT_GREEN := Color(0.290, 0.871, 0.502)  # #4ADE80
const ACCENT_RED := Color(0.937, 0.267, 0.267)  # #EF4444
const ACCENT_GOLD := Color(0.984, 0.749, 0.141)  # #FBBF24
const ACCENT_BLUE := Color(0.376, 0.647, 0.980)  # #60A5FA
const ACCENT_LIME := Color(0.502, 0.800, 0.333)  # #80CC55 — N-available
const ACCENT_PURPLE := Color(0.655, 0.545, 0.980)  # #A78BFA — phosphorus

# --- Substance colors (single source of truth for 3D tubes, 2D bars, graphs) ---
const SUBSTANCE_WATER := Color(0.30, 0.60, 0.95, 0.8)  # vivid blue
const SUBSTANCE_NO3 := Color(0.20, 0.85, 0.40, 0.8)  # bright green — mobile nitrate
const SUBSTANCE_NH4 := Color(0.15, 0.80, 0.80, 0.8)  # saturated teal — adsorbed ammonium
const SUBSTANCE_ORGANIC_N := Color(0.40, 0.68, 0.28, 0.8)  # olive green — organic N
const SUBSTANCE_PHOSPHORUS := Color(0.60, 0.45, 0.95, 0.8)  # vivid purple — available P
const SUBSTANCE_PHOSPHORUS_FIXED := Color(0.40, 0.30, 0.72, 0.8)  # deep purple — fixed P
const SUBSTANCE_SULFUR := Color(0.92, 0.46, 0.68, 0.8)  # rose — dissolved sulfate (#738)
const SUBSTANCE_CARBON := Color(0.96, 0.72, 0.10, 0.8)  # warm gold — organic C / SOM
const SUBSTANCE_CO2 := Color(0.55, 0.55, 0.55, 0.8)  # neutral grey — gas
const SUBSTANCE_MICROBE := Color(0.92, 0.52, 0.08, 0.8)  # orange — microbial biomass
const SUBSTANCE_PH := Color(0.55, 0.55, 0.60, 0.8)  # cool grey
const SUBSTANCE_FROST := Color(0.6, 0.85, 1.0, 0.8)  # ice-blue — frost damage
const SUBSTANCE_HEAT := Color(0.95, 0.3, 0.2, 0.8)  # warm red — heat stress
const SUBSTANCE_REDOX := Color(0.7, 0.5, 0.3, 0.8)  # brown/orange — redox Eh
const SUBSTANCE_AGGREGATE := Color(0.65, 0.50, 0.30, 0.8)  # earthy brown — aggregation MWD

# --- Mass unit display ---
## Toggle between g/m² and kg/ha for nutrient/biomass display.
## Setting: agrogame/display/mass_unit ("g/m²" or "kg/ha")
## Conversion: 1 g/m² = 10 kg/ha.
const MASS_UNIT_GM2 := "g/m²"
const MASS_UNIT_KGHA := "kg/ha"

# --- Icon tint ---
const ICON_TINT := Color.WHITE
const ICON_MUTED := Color(0.627, 0.667, 0.710)

# --- Graph / sparkline ---
const GRAPH_BG := Color(1.0, 1.0, 1.0, 0.04)
const STAGE_MARKER := Color(1.0, 1.0, 1.0, 0.15)

# --- Progress bar ---
const TRACK_BG := Color(1.0, 1.0, 1.0, 0.05)
const OPT_ZONE := Color(1.0, 1.0, 1.0, 0.06)

# --- Blur shader ---
const BLUR_SHADER_PATH := "res://shaders/ui_blur.gdshader"
const BLUR_AMOUNT := 3.0

# --- Legacy aliases for panels that still reference old names ---
const HEADER_COLOR := TEXT_PRIMARY
const BODY_COLOR := TEXT_PRIMARY
const MUTED_COLOR := TEXT_SECONDARY
const VALUE_COLOR := TEXT_PRIMARY
const SEPARATOR_COLOR := DIVIDER_COLOR

# --- Mass unit helpers ---


static func mass_unit() -> String:
	return ProjectSettings.get_setting("agrogame/display/mass_unit", MASS_UNIT_GM2)


static func to_display_mass(value_kg_ha: float) -> float:
	"""Convert a value in kg/ha to the active display unit."""
	if mass_unit() == MASS_UNIT_GM2:
		return value_kg_ha / 10.0
	return value_kg_ha


static func to_display_mass_from_gm2(value_g_m2: float) -> float:
	"""Convert a value in g/m² to the active display unit."""
	if mass_unit() == MASS_UNIT_KGHA:
		return value_g_m2 * 10.0
	return value_g_m2


static func mass_label() -> String:
	"""Return the active mass unit label string."""
	return mass_unit()


static func carbon_label() -> String:
	"""Return the active carbon mass label."""
	if mass_unit() == MASS_UNIT_KGHA:
		return "kgC/ha"
	return "gC/m²"


## SOM carbon (API g C/m²) in the display unit, thousands separated: "7,345".
static func som_text(som_g_m2: float) -> String:
	var digits := str(roundi(UiTheme.to_display_mass_from_gm2(som_g_m2)))
	var out := ""
	for i in range(digits.length()):
		if i > 0 and (digits.length() - i) % 3 == 0:
			out += ","
		out += digits[i]
	return out


static func format_mass(value_kg_ha: float, decimals: int = 2) -> String:
	"""Format a kg/ha value in the active display unit with smart precision."""
	var v: float = to_display_mass(value_kg_ha)
	if absf(v) < 0.005 and absf(v) > 0.0:
		return "%.*f" % [decimals + 1, v]
	return "%.*f" % [decimals, v]


# --- Panel styles ---


static func create_panel_style(transparent: bool = false) -> StyleBoxFlat:
	"""Primary panel: dark slate-navy glass, rounded, bordered, shadowed."""
	var s := StyleBoxFlat.new()
	s.bg_color = Color(0, 0, 0, 0) if transparent else PANEL_BG
	s.corner_radius_top_left = CORNER_RADIUS
	s.corner_radius_top_right = CORNER_RADIUS
	s.corner_radius_bottom_left = CORNER_RADIUS
	s.corner_radius_bottom_right = CORNER_RADIUS
	s.content_margin_left = 16
	s.content_margin_right = 16
	s.content_margin_top = 16
	s.content_margin_bottom = 16
	s.border_width_left = 1
	s.border_width_right = 1
	s.border_width_top = 1
	s.border_width_bottom = 1
	s.border_color = BORDER_COLOR
	s.shadow_color = SHADOW_COLOR
	s.shadow_size = SHADOW_SIZE
	s.shadow_offset = Vector2(0, 2)
	return s


static func create_bar_style(transparent: bool = false) -> StyleBoxFlat:
	"""Bottom HUD bar style (top bar / action bar strips)."""
	var s := create_panel_style(transparent)
	if not transparent:
		s.bg_color = BAR_BG
	s.corner_radius_top_left = 0
	s.corner_radius_top_right = 0
	s.shadow_size = 2
	return s


static func create_hud_style(transparent: bool = false) -> StyleBoxFlat:
	"""Bottom HUD bar: full-width, no bottom corners, generous padding."""
	var s := create_bar_style(transparent)
	s.corner_radius_bottom_left = 0
	s.corner_radius_bottom_right = 0
	s.content_margin_left = 12
	s.content_margin_right = 12
	s.content_margin_top = 6
	s.content_margin_bottom = 6
	return s


static func add_divider(parent: Node, at_index: int) -> void:
	"""Insert a styled HSeparator into parent at the given child index."""
	var div := HSeparator.new()
	var s := StyleBoxFlat.new()
	s.bg_color = DIVIDER_COLOR
	s.content_margin_top = 2
	s.content_margin_bottom = 2
	div.add_theme_stylebox_override("separator", s)
	parent.add_child(div)
	parent.move_child(div, at_index)


static func create_inner_card_style() -> StyleBoxFlat:
	"""Inner card: subtle white overlay inside a panel."""
	var s := StyleBoxFlat.new()
	s.bg_color = INNER_CARD_BG
	s.corner_radius_top_left = INNER_RADIUS
	s.corner_radius_top_right = INNER_RADIUS
	s.corner_radius_bottom_left = INNER_RADIUS
	s.corner_radius_bottom_right = INNER_RADIUS
	s.content_margin_left = 12
	s.content_margin_right = 12
	s.content_margin_top = 12
	s.content_margin_bottom = 12
	return s


static func create_button_style(state: String, margin_y: int = 6) -> StyleBoxFlat:
	"""Button StyleBoxFlat for normal/hover/pressed/disabled."""
	var s := StyleBoxFlat.new()
	s.corner_radius_top_left = BTN_CORNER_RADIUS
	s.corner_radius_top_right = BTN_CORNER_RADIUS
	s.corner_radius_bottom_left = BTN_CORNER_RADIUS
	s.corner_radius_bottom_right = BTN_CORNER_RADIUS
	s.content_margin_left = 8
	s.content_margin_right = 8
	s.content_margin_top = margin_y
	s.content_margin_bottom = margin_y
	s.border_width_left = 1
	s.border_width_right = 1
	s.border_width_top = 1
	s.border_width_bottom = 1
	match state:
		"hover":
			s.bg_color = BTN_HOVER_BG
			s.border_color = BTN_HOVER_BORDER
		"pressed":
			s.bg_color = BTN_PRESSED_BG
			s.border_color = BTN_BORDER
		"disabled":
			s.bg_color = BTN_DISABLED_BG
			s.border_color = Color(0, 0, 0, 0)
		_:
			s.bg_color = BTN_NORMAL_BG
			s.border_color = BTN_BORDER
	return s


static func style_button(btn: Button, margin_y: int = 6) -> void:
	"""Apply full glassmorphism theme to a Button (all 4 states + text).

	margin_y is the vertical content margin; COMPACT_BUTTON_MARGIN_Y fits the
	button in the bottom bar's 28 px info row (#667).
	"""
	for state: String in ["normal", "hover", "pressed", "disabled"]:
		btn.add_theme_stylebox_override(state, create_button_style(state, margin_y))
	btn.add_theme_color_override("font_color", TEXT_SECONDARY)
	btn.add_theme_color_override("font_hover_color", TEXT_PRIMARY)
	btn.add_theme_color_override("font_pressed_color", TEXT_PRIMARY)
	btn.add_theme_color_override("font_disabled_color", TEXT_DISABLED)
	btn.add_theme_color_override("icon_normal_color", TEXT_SECONDARY)
	btn.add_theme_color_override("icon_hover_color", TEXT_PRIMARY)


static func wrap_in_panel(node: Control, style: StyleBoxFlat) -> PanelContainer:
	"""Reparent a Control inside a styled PanelContainer at the same tree position."""
	var parent: Node = node.get_parent()
	var idx: int = node.get_index()
	var rect := Rect2(node.offset_left, node.offset_top, node.offset_right, node.offset_bottom)
	parent.remove_child(node)
	var bg := PanelContainer.new()
	bg.add_theme_stylebox_override("panel", style)
	bg.add_child(node)
	parent.add_child(bg)
	parent.move_child(bg, idx)
	bg.offset_left = rect.position.x
	bg.offset_top = rect.position.y
	bg.offset_right = rect.size.x
	bg.offset_bottom = rect.size.y
	return bg


static func style_vseparator(sep: VSeparator) -> void:
	"""Apply muted divider style to a VSeparator."""
	var s := StyleBoxFlat.new()
	s.bg_color = DIVIDER_COLOR
	s.content_margin_left = 4
	s.content_margin_right = 4
	sep.add_theme_stylebox_override("separator", s)


static func replace_spacers(parent: Node, names: Array) -> void:
	"""Replace named spacer Controls with styled VSeparators."""
	for spacer_name: String in names:
		var spacer: Control = parent.get_node(spacer_name)
		var sep := VSeparator.new()
		style_vseparator(sep)
		var idx: int = spacer.get_index()
		parent.remove_child(spacer)
		spacer.queue_free()
		parent.add_child(sep)
		parent.move_child(sep, idx)


static func style_popup_menu(popup: PopupMenu) -> void:
	"""Apply dark glassmorphism theme to a PopupMenu."""
	var panel_style := create_panel_style()
	panel_style.content_margin_left = 4
	panel_style.content_margin_right = 4
	panel_style.content_margin_top = 4
	panel_style.content_margin_bottom = 4
	popup.add_theme_stylebox_override("panel", panel_style)
	var hover_style := StyleBoxFlat.new()
	hover_style.bg_color = BTN_HOVER_BG
	hover_style.corner_radius_top_left = 4
	hover_style.corner_radius_top_right = 4
	hover_style.corner_radius_bottom_left = 4
	hover_style.corner_radius_bottom_right = 4
	popup.add_theme_stylebox_override("hover", hover_style)
	popup.add_theme_color_override("font_color", TEXT_PRIMARY)
	popup.add_theme_color_override("font_hover_color", TEXT_PRIMARY)


static func add_blur_bg(panel: Control, tint: Color = PANEL_BG) -> ColorRect:
	"""Add blur ColorRect as first child of panel (content area).

	Draws before content children so content renders on top of the frosted
	glass effect. Panel border/shadow are drawn by the StyleBoxFlat.
	"""
	var shader: Shader = load(BLUR_SHADER_PATH)
	if not shader:
		return null
	var mat := ShaderMaterial.new()
	mat.shader = shader
	mat.set_shader_parameter("blur_amount", BLUR_AMOUNT)
	mat.set_shader_parameter("tint_color", tint)
	var rect := ColorRect.new()
	rect.material = mat
	rect.set_anchors_preset(Control.PRESET_FULL_RECT)
	rect.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	rect.size_flags_vertical = Control.SIZE_EXPAND_FILL
	rect.mouse_filter = Control.MOUSE_FILTER_IGNORE
	panel.add_child(rect)
	panel.move_child(rect, 0)
	return rect


static func style_label(label: Label, type: String) -> void:
	"""Set label font color and style by type: header, body, muted, value."""
	match type:
		"header":
			label.add_theme_color_override("font_color", TEXT_PRIMARY)
			label.uppercase = true
		"body":
			label.add_theme_color_override("font_color", TEXT_SECONDARY)
		"muted":
			label.add_theme_color_override("font_color", TEXT_MUTED)
		_:
			label.add_theme_color_override("font_color", TEXT_PRIMARY)
