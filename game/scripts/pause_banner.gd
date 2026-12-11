class_name PauseBanner
extends PanelContainer
## The stop banner (#494; ADR-017, ADR-018 decision 3): why a /step reply
## stopped, or what it noticed on the way, and the action that answers it. Its
## text comes from each pause event's reason, field and day, and from the crops
## on the tiles; the event's free text is never read, because it carries model
## abbreviations and crop keys. It sits top-centre under the field strip, is
## replaced by every /step reply, and closes with its × or one of its actions.

const NODE_NAME: String = "PauseBanner"
const WIDTH: float = 440.0
## The gap under the field strip; FALLBACK_TOP is the top on a layer without one.
const GAP: float = 8.0
const FALLBACK_TOP: float = 108.0
const ICON_BOX := Vector2(16, 16)
## The art guide's value size (11-13 px), so a row fits one line at 440 px.
const FONT_SIZE: int = 13
const ICONS: String = "res://assets/icons/"
const FROST: String = "frost_warning"
const HARVEST: String = "harvest_ready"
## Reason -> [icon, button, icon tint]. A reason without a button only informs.
const KINDS: Dictionary = {
	"drought": ["icon_drought.svg", "Irrigate", UiTheme.ACCENT_RED],
	"nutrient_deficiency": ["icon_n_deficiency.svg", "Fertilize", UiTheme.ACCENT_RED],
	HARVEST: ["icon_harvest.svg", "Harvest", UiTheme.ACCENT_GOLD],
	FROST: ["icon_frost.svg", "", UiTheme.TEXT_SECONDARY],
}
## Any reason this client does not know yet (sowing time, until #597's client half).
const OTHER: Array = ["icon_warning.svg", "", UiTheme.ICON_TINT]

var _header: String = ""
var _rows: Array[Dictionary] = []
var _on_action: Callable
var _buttons: Array[Button] = []
var _bar: Dictionary = {}  # reason -> the action bar's button for it
var _mirrors: Array[Array] = []  # [banner button, bar button] pairs


## How far a Run or Next 7 days went: "Stopped after 5 of 200 days" when an
## alert stopped it, else "Ran 7 days". The second figure is what it would have run.
static func status_for(reply: Dictionary) -> String:
	var stepped: int = int(reply.get("days_stepped", 0))
	if reply.get("stopped_on_pause", false):
		var asked: int = stepped + int(reply.get("days_remaining", 0))
		return "Stopped after %d of %d days" % [stepped, asked]
	return "Ran 1 day" if stepped == 1 else "Ran %d days" % stepped


## The banner's header: the stop, or "" when the reply ran its days in full.
static func header_for(reply: Dictionary) -> String:
	return status_for(reply) if reply.get("stopped_on_pause", false) else ""


## One row per pause event, as {text, icon, button, tint, reason, field_id,
## patch_indices}: the drought, nitrogen and harvest rows in reply order, then
## one frost row per field, then a row per event of any other reason.
static func rows_for(reply: Dictionary, tile_data: Array) -> Array[Dictionary]:
	var acts: Array[Dictionary] = []
	var others: Array[Dictionary] = []
	var frost_days: Dictionary = {}  # field_id -> its notices' days, first field first
	for event: Dictionary in reply.get("pause_events", []):
		var reason: String = str(event.get("reason", ""))
		var field_id: String = str(event.get("field_id", ""))
		var day: int = int(event.get("day", 0))
		var where := ActiveField.display_name(field_id)
		var patch_indices: Array = event.get("patch_indices", [])
		if reason == FROST:
			if not frost_days.has(field_id):
				frost_days[field_id] = []
			(frost_days[field_id] as Array).append(day)
		elif reason == "drought":
			acts.append(
				_row(reason, "Day %d · A crop on %s is short of water" % [day, where], event)
			)
		elif reason == "nutrient_deficiency":
			var text := "Day %d · A crop on %s is short of nitrogen" % [day, where]
			acts.append(_row(reason, text, event))
		elif reason == HARVEST:
			var ready := _harvest_text(field_id, patch_indices, tile_data)
			acts.append(_row(reason, "Day %d · %s" % [day, ready], event))
		else:
			others.append(_row(reason, "Day %d · %s needs your attention" % [day, where], event))
	for field_id: String in frost_days:
		acts.append(_frost_row(field_id, frost_days[field_id]))
	acts.append_array(others)
	return acts


static func _row(reason: String, text: String, event: Dictionary) -> Dictionary:
	var kind: Array = KINDS.get(reason, OTHER)
	return {
		"text": text,
		"icon": ICONS + kind[0],
		"button": kind[1],
		"tint": kind[2],
		"reason": reason,
		"field_id": str(event.get("field_id", "")),
		"patch_indices": event.get("patch_indices", []),
	}


static func _frost_row(field_id: String, days: Array) -> Dictionary:
	var where := ActiveField.display_name(field_id)
	var text := "Day %d · Frost cold enough to damage the crop on %s" % [days[0], where]
	if days.size() > 1:
		text = (
			"Days %d–%d · %d frosts cold enough to damage the crop on %s"
			% [days.min(), days.max(), days.size(), where]
		)
	return _row(FROST, text, {"field_id": field_id})


## "Sorghum on Field 1 is ready to harvest", "Maize on Field 1 is ready to
## harvest on 3 patches", "Maize and spring wheat on Field 1 are ready to
## harvest": the distinct crops on the listed patches, in patch order.
static func _harvest_text(field_id: String, patch_indices: Array, tile_data: Array) -> String:
	var crops: Array[String] = []
	var patches: int = 0
	for idx: Variant in patch_indices:
		var tiles := FarmLayout.tiles_of(field_id, int(idx), tile_data)
		var crop: String = "" if tiles.is_empty() else tile_data[tiles[0]].get("crop_key", "")
		if crop.is_empty():
			continue
		patches += 1
		if not crops.has(crop):
			crops.append(crop)
	var where := ActiveField.display_name(field_id)
	if crops.is_empty():
		return "The crop on %s is ready to harvest" % where
	var names := PackedStringArray()
	for i in range(crops.size()):
		var crop_name := CropStatus.display_name(crops[i])
		names.append(crop_name if i == 0 else crop_name.to_lower())
	var subject: String = names[-1]
	if names.size() > 1:
		subject = ", ".join(names.slice(0, -1)) + " and " + names[-1]
	var text := (
		"%s on %s %s ready to harvest" % [subject, where, "is" if crops.size() == 1 else "are"]
	)
	if crops.size() == 1 and patches > 1:
		text += " on %d patches" % patches
	return text


## The first tile of the first listed patch that still carries a standing crop,
## which the banner's Harvest selects; -1 when every listed patch is bare.
static func standing_tile(field_id: String, patch_indices: Array, tile_data: Array) -> int:
	for idx: Variant in patch_indices:
		for i: int in FarmLayout.tiles_of(field_id, int(idx), tile_data):
			var tile: Dictionary = tile_data[i]
			if not str(tile.get("crop_key", "")).is_empty() and int(tile.get("crop_stage", 0)) > 0:
				return i
	return -1


## Replace any banner on `layer` with one for `reply`; null, and none left, when
## the reply carries no pause events. `on_action` gets (reason, field_id,
## patch_indices) when a row's button is pressed. `bar` maps a reason to the
## action bar's button for the same action: the row's button then follows that
## button's disabled state and tooltip, so it is gated exactly as the bar is.
static func show_in(
	layer: Node, reply: Dictionary, tile_data: Array, on_action: Callable, bar: Dictionary = {}
) -> PauseBanner:
	var old: Node = layer.get_node_or_null(NODE_NAME)
	if old != null:
		layer.remove_child(old)
		old.queue_free()
	var rows := rows_for(reply, tile_data)
	if rows.is_empty():
		return null
	var banner := PauseBanner.new()
	banner.name = NODE_NAME
	banner._header = header_for(reply)
	banner._rows = rows
	banner._on_action = on_action
	banner._bar = bar
	banner.anchor_left = 0.5  # top-centre, as the field strip
	banner.anchor_right = 0.5
	banner.offset_left = -WIDTH * 0.5
	banner.offset_right = WIDTH * 0.5
	banner.offset_top = top_in(layer)
	banner.grow_horizontal = Control.GROW_DIRECTION_BOTH
	layer.add_child(banner)
	return banner


## GAP below the field strip's bottom edge, from its minimum height, which is
## known before its first layout; FALLBACK_TOP without a visible strip.
static func top_in(layer: Node) -> float:
	var strip: Control = layer.get_node_or_null("FieldStrip")
	if strip == null or not strip.visible:
		return FALLBACK_TOP
	return strip.offset_top + strip.get_combined_minimum_size().y + GAP


## Disable the banner's actions while the bar is held by a request in flight,
## as the bar's own buttons are (#534), so no action overlaps a /step. A button
## that follows a bar button takes that button's state instead.
static func hold(layer: Node, held: bool) -> void:
	var banner := layer.get_node_or_null(NODE_NAME) as PauseBanner
	if banner != null:
		for button: Button in banner._buttons:
			button.disabled = held
		banner._sync()


## Copy each followed bar button's state: its previews gate it on credits
## (ActionPreviews) and the bar's hold on requests in flight.
func _sync() -> void:
	for pair: Array in _mirrors:
		(pair[0] as Button).disabled = (pair[1] as Button).disabled
		(pair[0] as Button).tooltip_text = (pair[1] as Button).tooltip_text


func _process(_delta: float) -> void:
	_sync()


func _ready() -> void:
	custom_minimum_size = Vector2(WIDTH, 0)
	add_theme_stylebox_override("panel", UiTheme.create_panel_style())
	UiTheme.add_blur_bg(self)
	var vbox := VBoxContainer.new()
	vbox.add_theme_constant_override("separation", 6)
	add_child(vbox)
	if not _header.is_empty():
		vbox.add_child(_line(_label(_header, "header")))
	for row: Dictionary in _rows:
		var line := _line(_icon(row))
		line.add_child(_label(row["text"], "body"))
		if not str(row["button"]).is_empty():
			line.add_child(_action_button(row))
		vbox.add_child(line)
	vbox.get_child(0).add_child(_close_button())
	_sync()


static func _line(first: Control) -> HBoxContainer:
	var line := HBoxContainer.new()
	line.add_theme_constant_override("separation", 6)
	line.add_child(first)
	return line


static func _label(text: String, style: String) -> Label:
	var label := Label.new()
	label.text = text
	label.add_theme_font_size_override("font_size", FONT_SIZE)
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	UiTheme.style_label(label, style)
	return label


static func _icon(row: Dictionary) -> TextureRect:
	var icon := TextureRect.new()
	icon.texture = load(row["icon"])
	icon.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	icon.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	icon.custom_minimum_size = ICON_BOX
	icon.modulate = row["tint"]
	return icon


func _action_button(row: Dictionary) -> Button:
	var button := Button.new()
	button.text = row["button"]
	UiTheme.style_button(button)
	button.pressed.connect(_act.bind(row))
	_buttons.append(button)
	if _bar.has(row["reason"]):
		_mirrors.append([button, _bar[row["reason"]]])
	return button


func _close_button() -> Button:
	var close := Button.new()
	close.name = "CloseButton"
	close.text = "×"
	UiTheme.style_button(close)
	close.pressed.connect(_close)
	return close


## Close, then hand the row's alert to the view, which acts on its field.
func _act(row: Dictionary) -> void:
	var on_action := _on_action
	_close()
	on_action.call(row["reason"], row["field_id"], row["patch_indices"])


func _close() -> void:
	get_parent().remove_child(self)
	queue_free()
