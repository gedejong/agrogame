extends Node
## Capture scene for /visual-check (#494 C10): the real farm view on the Sahel
## sorghum layout, fed one Run reply measured on PR 781's backend (seed 42), no
## backend needed. `which` picks the reply, "drought" (default) or "harvest";
## the command line picks it after "--":
## godot --path game res://scenes/pause_banner_capture.tscn --write-movie out.png
##   --fixed-fps 20 --quit-after 30 -- harvest

const FarmViewScene = preload("res://scenes/farm_view.tscn")
const SAHEL: String = "Sahel sorghum (drought)"
## The first and third Run from day 0, measured on PR 781 at b9f18ec; the
## alert's free text is left out, since the banner never reads it.
const REPLIES: Dictionary = {
	"drought":
	{
		"day_number": 5,
		"date": "2024-04-06",
		"weather": {"date": "2024-04-05", "tmin_c": 25.7, "tmax_c": 39.5, "rain_mm": 0.0},
		"balance_credits": 9880,
		"patches":
		{
			"field_1":
			[
				{
					"crop_key": "sorghum",
					"crop_stage": "vegetative",
					"dev_stage": 0.097,
					"lai": 0.12,
					"root_depth_cm": 8.6,
				}
			]
		},
		"pause_events":
		[
			{
				"day": 5,
				"field_id": "field_1",
				"reason": "drought",
				"interrupt": true,
				"patch_indices": [],
			}
		],
		"days_stepped": 5,
		"days_remaining": 195,
		"stopped_on_pause": true,
	},
	"harvest":
	{
		"day_number": 78,
		"date": "2024-06-18",
		"weather": {"date": "2024-06-17", "tmin_c": 26.3, "tmax_c": 37.0, "rain_mm": 8.4},
		"balance_credits": 9880,
		"patches":
		{
			"field_1":
			[
				{
					"crop_key": "sorghum",
					"crop_stage": "maturity",
					"dev_stage": 2.0,
					"lai": 0.0,
					"root_depth_cm": 72.7,
					"grain_g_m2": 37.7,
				}
			]
		},
		"pause_events":
		[
			{
				"day": 78,
				"field_id": "field_1",
				"reason": "harvest_ready",
				"interrupt": true,
				"patch_indices": [0],
			}
		],
		"days_stepped": 43,
		"days_remaining": 122,
		"stopped_on_pause": true,
	},
}

var which: String = "drought"
var view: Node3D = null


## Answers nothing: the forecast a step reply asks for never arrives here.
class QuietApi:
	extends Node

	func get_forecast(_game_id: String, _field_id: String, _callback: Callable) -> void:
		pass


func _ready() -> void:
	if OS.get_cmdline_user_args().has("harvest"):
		which = "harvest"
	ProjectSettings.set_setting("agrogame/debug/auto_soil_view", false)
	view = FarmViewScene.instantiate()
	view._api_client = QuietApi.new()
	add_child(view)
	view.add_child(view._api_client)
	for option in range(ScenarioCatalog.option_count()):
		if ScenarioCatalog.label_for(option) == SAHEL:
			view._apply_layout(ScenarioCatalog.fields_for(option))
	view._on_run_complete.call_deferred(true, REPLIES[which])
