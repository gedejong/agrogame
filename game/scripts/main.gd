extends Control
## Main menu — minimal connectivity proof for AGRO-113.
## "New Game" button calls POST /api/v1/games via the ApiClient.

const FARM_SCENE := "res://scenes/farm_view.tscn"

var api_client: Node
## Scene changer, swappable so tests can observe the hand-off (#516).
var _change_scene: Callable

@onready var new_game_button: Button = $VBoxContainer/NewGameButton
@onready var status_label: Label = $VBoxContainer/StatusLabel
@onready var scenario_picker: OptionButton = $VBoxContainer/ScenarioPicker


func _ready() -> void:
	_change_scene = get_tree().change_scene_to_file
	api_client = preload("res://scripts/api_client.gd").new()
	add_child(api_client)
	_populate_scenarios()
	new_game_button.pressed.connect(_on_new_game_pressed)
	status_label.text = "Ready — backend at localhost:8000"
	if ProjectSettings.get_setting("agrogame/debug/crop_preview", false):
		get_tree().change_scene_to_file("res://scenes/crop_preview.tscn")
		return
	_auto_start()


## Debug starts: load_game_id hands an existing game to the farm view, without
## creating one (#701: a mid-season load); else skip_menu creates a new game.
func _auto_start() -> void:
	var load_id: String = ProjectSettings.get_setting("agrogame/debug/load_game_id", "")
	if not load_id.is_empty():
		# Deferred: a scene change inside _ready finds the root busy adding us.
		_on_game_created.call_deferred(true, {"game_id": load_id})
	elif ProjectSettings.get_setting("agrogame/debug/skip_menu", false):
		_on_new_game_pressed()


## Fill the scenario dropdown from the curated catalog and select the default.
func _populate_scenarios() -> void:
	scenario_picker.clear()
	for i in range(ScenarioCatalog.option_count()):
		scenario_picker.add_item(ScenarioCatalog.label_for(i), i)
	scenario_picker.selected = ScenarioCatalog.DEFAULT_ID


## Fields of the currently selected scenario (#548), falling back to the
## default when the selection is somehow out of range.
func _selected_fields() -> Array:
	var option_id: int = scenario_picker.selected
	if not ScenarioCatalog.is_valid(option_id):
		return ScenarioCatalog.default_fields()
	return ScenarioCatalog.fields_for(option_id)


func _on_new_game_pressed() -> void:
	status_label.text = "Creating game..."
	new_game_button.disabled = true
	api_client.create_game(_on_game_created, _selected_fields())


func _on_game_created(success: bool, data: Dictionary) -> void:
	new_game_button.disabled = false
	var game_id: String = data.get("game_id", "")
	if not success or game_id.is_empty():
		status_label.text = "Error: could not reach backend"
		return
	# Hand the chosen scenario's game to the farm view, which otherwise starts a
	# default one (#516).
	GameState.game_id = game_id
	status_label.text = "Game created: %s — loading farm..." % game_id
	_change_scene.call(FARM_SCENE)
