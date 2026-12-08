extends GutTest
## A loaded game shows its soil before the first step (#688): GET /games/{id}
## carries each patch's soil_state, soil_theta_surface, som_total_c_g_m2 and
## root_depth_cm, and the load writes them to the tiles, the slab faces, the
## status line and the Soil Analysis panel. Day-0 values are the backend's
## (_build_soil_state, measured in the #688 refinement); the day-60 values are
## the NL sandy patch after 60 seed-42 days, a mid-season load.

const FarmViewScene = preload("res://scenes/farm_view.tscn")
const ActiveTest = preload("res://tests/unit/test_farm_view_active.gd")

## soil key -> [SOM gC/m², theta per layer, thickness cm, FC, WP, texture, SOC %]
const DAY0 := {
	"sandy_temperate":
	[
		7345.1,
		[0.12, 0.11, 0.1],
		[25.0, 35.0, 40.0],
		[0.12, 0.11, 0.1],
		[0.05, 0.05, 0.04],
		"sand",
		[0.696, 0.464, 0.29],
	],
	"loam_temperate":
	[
		12368.5,
		[0.25, 0.24, 0.22],
		[25.0, 35.0, 40.0],
		[0.25, 0.24, 0.22],
		[0.12, 0.12, 0.11],
		"loam",
		[1.16, 0.87, 0.58],
	],
	"clay_temperate":
	[
		18345.4,
		[0.36, 0.35, 0.34],
		[30.0, 35.0, 40.0],
		[0.36, 0.35, 0.34],
		[0.2, 0.19, 0.18],
		"clay",
		[1.74, 1.276, 0.87],
	],
}

var _auto_soil_view: bool
var _mass_unit: String


## The SOM and θ assertions read the debug tile readout (#742 D1), so it is on here.
func before_each() -> void:
	ProjectSettings.set_setting(FarmViewDebug.TILE_READOUT_SETTING, true)
	_auto_soil_view = ProjectSettings.get_setting("agrogame/debug/auto_soil_view", false)
	ProjectSettings.set_setting("agrogame/debug/auto_soil_view", false)
	_mass_unit = UiTheme.mass_unit()
	ProjectSettings.set_setting("agrogame/display/mass_unit", UiTheme.MASS_UNIT_GM2)


func after_each() -> void:
	ProjectSettings.set_setting(FarmViewDebug.TILE_READOUT_SETTING, null)
	ProjectSettings.set_setting("agrogame/debug/auto_soil_view", _auto_soil_view)
	ProjectSettings.set_setting("agrogame/display/mass_unit", _mass_unit)
	GameState.game_id = ""


## A layout entry for `patch` (a scenario patch config) with its day-0 soil.
func _with_soil(patch: Dictionary, idx: int) -> Dictionary:
	var row: Array = DAY0[patch["soil_profile_key"]]
	var theta: Array = row[1]
	var out := patch.duplicate()
	out["patch_idx"] = idx
	out["soil_state"] = {
		"water_theta": theta,
		"layer_thickness_cm": row[2],
		"field_capacity": row[3],
		"wilting_point": row[4],
		"texture": [row[5], row[5], row[5]],
		"soc_pct": row[6],
		"som_total_c_g_m2": row[0],
		"theta_surface": theta[0],
	}
	out["soil_theta_surface"] = theta[0]
	out["som_total_c_g_m2"] = row[0]
	out["root_depth_cm"] = 5.0
	return out


## The `fields` of scenario `option` as GET /games/{id} returns them since #688.
func _fields(option: int) -> Dictionary:
	var fields := {}
	for field: Dictionary in ScenarioCatalog.fields_for(option):
		var patches: Array = []
		for i in range((field["patches"] as Array).size()):
			patches.append(_with_soil(field["patches"][i], i))
		fields[field["field_id"]] = patches
	return fields


func _enter(fields: Dictionary) -> Node3D:
	GameState.game_id = "g"
	var api := ActiveTest.Stub.new()
	api.game_reply = [true, {"game_id": "g", "fields": fields}]
	add_child_autofree(api)
	var view: Node3D = FarmViewScene.instantiate()
	view._api_client = api
	add_child_autofree(view)
	return view


func _tiles(view: Node3D, field_id: String, patch_idx: int) -> Array:
	var tiles: Array = []
	for i: int in FarmLayout.tiles_of(field_id, patch_idx, view._tile_data):
		tiles.append(view._tile_data[i])
	return tiles


func _select(view: Node3D, field_id: String, patch_idx: int) -> String:
	var tile: Dictionary = _tiles(view, field_id, patch_idx)[0]
	view._select_tile(tile["col"], tile["row"])
	return view.status_label.text


func _segment(view: Node3D, field_id: String, patch_idx: int) -> Dictionary:
	for seg: Dictionary in view._slab._segments:
		if seg["field_id"] == field_id and seg["patch_idx"] == patch_idx:
			return seg
	return {}


func _face_height(seg: Dictionary) -> int:
	var mat: ShaderMaterial = (seg["mesh"] as MeshInstance3D).material_override
	var tex: Texture2D = mat.get_shader_parameter("profile_tex")
	return -1 if tex == null else tex.get_height()


## (e) NL three soils: tiles hold the reply's SOM and theta, and every face is
## drawn 210 samples tall (105 cm, the clay patch, at 2 per cm) before any step.
func test_nl_load_writes_tiles_and_draws_every_face() -> void:
	var view := _enter(_fields(ScenarioCatalog.DEFAULT_ID))
	var soils := ["sandy_temperate", "loam_temperate", "clay_temperate"]
	for idx in range(3):
		var row: Array = DAY0[soils[idx]]
		for tile: Dictionary in _tiles(view, "field_1", idx):
			assert_almost_eq(float(tile["som_total_c_g_m2"]), float(row[0]), 0.01)
			assert_almost_eq(float(tile["theta_surface"]), float(row[1][0]), 0.0001)
			assert_true(tile.has("surface_albedo"), "the top is coloured from its profile (#680)")
		var seg := _segment(view, "field_1", idx)
		assert_true((seg["mesh"] as MeshInstance3D).visible, "face %d drawn" % idx)
		assert_eq(_face_height(seg), ceili(105.0 * SoilFaceColour.SAMPLES_PER_CM))
	for ext: Dictionary in view._slab._extensions:
		assert_true((ext["mesh"] as MeshInstance3D).visible)
	for side: Dictionary in view._slab._sides:
		assert_true((side["mesh"] as MeshInstance3D).visible)
	var api: ActiveTest.Stub = view._api_client
	var loads: Array = api.calls.filter(func(c: Array) -> bool: return c[0] == "get_game")
	assert_eq(loads.size(), 1, "the load is still one get_game call, no soil request")


## (f) The status line reads the loaded SOM and theta, never SOM 0 or θ 0.00;
## in kgC/ha the figure is ten times the g/m² one.
func test_status_line_reads_the_loaded_soil() -> void:
	var view := _enter(_fields(ScenarioCatalog.DEFAULT_ID))
	var sandy := _select(view, "field_1", 0)
	assert_string_contains(sandy, "SOM 7,345 gC/m² | θ 0.12")
	assert_false(sandy.contains("SOM 0 "), sandy)
	assert_false(sandy.contains("θ 0.00"), sandy)
	assert_string_contains(_select(view, "field_1", 1), "SOM 12,369 gC/m² | θ 0.25")
	assert_string_contains(_select(view, "field_1", 2), "SOM 18,345 gC/m² | θ 0.36")
	ProjectSettings.set_setting("agrogame/display/mass_unit", UiTheme.MASS_UNIT_KGHA)
	assert_string_contains(_select(view, "field_1", 0), "SOM 73,451 kgC/ha | θ 0.12")


## The Soil Analysis panel opens on the loaded soil instead of asking for a step.
func test_soil_panel_opens_before_any_step() -> void:
	var view := _enter(_fields(ScenarioCatalog.DEFAULT_ID))
	_select(view, "field_1", 0)
	view._on_soil_view()
	assert_true(view._soil_panel.is_open(), view.status_label.text)
	view._soil_panel.hide_nutrient_panel()


## (g) Kenya two fields: field 1 loam, field 2 clay, both faces drawn, and the
## strip still shows both crops sown (#685).
func test_kenya_two_fields_load_soil_and_crops() -> void:
	var view := _enter(_fields(ScenarioCatalog.option_count() - 1))
	assert_string_contains(_select(view, "field_1", 0), "SOM 12,369 gC/m² | θ 0.25")
	assert_string_contains(_select(view, "field_2", 0), "SOM 18,345 gC/m² | θ 0.36")
	for fid: String in ["field_1", "field_2"]:
		var seg := _segment(view, fid, 0)
		assert_true((seg["mesh"] as MeshInstance3D).visible, fid)
		assert_eq(_face_height(seg), 210)
	var texts: Array = view._strip.cards().map(func(c: Button) -> String: return c.text)
	assert_eq(texts, ["Field 1 · maize\nplanted", "Field 2 · spring wheat\nplanted"])


## A mid-season load (a saved or API-stepped game) shows the live state, not
## day 0: NL sandy after 60 seed-42 days, roots at 52.9 cm.
func test_mid_season_load_shows_the_live_state() -> void:
	var fields := _fields(ScenarioCatalog.DEFAULT_ID)
	var sandy: Dictionary = fields["field_1"][0]
	sandy["som_total_c_g_m2"] = 7320.0
	sandy["soil_theta_surface"] = 0.0823
	sandy["root_depth_cm"] = 52.9
	sandy["soil_state"]["water_theta"] = [0.0823, 0.09, 0.1]
	var view := _enter(fields)
	assert_string_contains(_select(view, "field_1", 0), "SOM 7,320 gC/m² | θ 0.08")
	assert_true((_segment(view, "field_1", 0)["mesh"] as MeshInstance3D).visible)


## (h) A patch without soil (an old server) keeps its tiles at 0 and its face
## hidden, and the others still draw; a reply with no soil at all is today's view.
func test_patch_without_soil_stays_hidden_others_draw() -> void:
	var fields := _fields(ScenarioCatalog.DEFAULT_ID)
	for key: String in ["soil_state", "soil_theta_surface", "som_total_c_g_m2", "root_depth_cm"]:
		(fields["field_1"][1] as Dictionary).erase(key)
	var view := _enter(fields)
	for tile: Dictionary in _tiles(view, "field_1", 1):
		assert_eq(float(tile["som_total_c_g_m2"]), 0.0)
		assert_eq(float(tile["theta_surface"]), 0.0)
	assert_false((_segment(view, "field_1", 1)["mesh"] as MeshInstance3D).visible)
	assert_true((_segment(view, "field_1", 0)["mesh"] as MeshInstance3D).visible)
	var bare := _enter({"field_1": ScenarioCatalog.default_patches()})
	for seg: Dictionary in bare._slab._segments:
		assert_false((seg["mesh"] as MeshInstance3D).visible)
	assert_string_contains(_select(bare, "field_1", 0), "SOM 0 gC/m² | θ 0.00")
	bare._on_soil_view()
	assert_eq(bare.status_label.text, "Press Next day to see the soil")


## (i) write_soil writes only the soil keys; the crop a load sows stays.
func test_write_soil_leaves_the_crop_alone() -> void:
	var tile := {
		"field_id": "field_1",
		"patch_idx": 0,
		"soil_profile_key": "sandy_temperate",
		"crop_key": "maize",
		"crop_stage": 2,
		"lai": 1.5,
	}
	var tiles: Array = [tile]
	var patch := _with_soil(ScenarioCatalog.default_patches()[0], 0)
	assert_eq(FarmTiles.write_soil(patch, "field_1", 0, tiles), [0] as Array[int])
	assert_almost_eq(float(tile["som_total_c_g_m2"]), 7345.1, 0.01)
	assert_almost_eq(float(tile["theta_surface"]), 0.12, 0.0001)
	assert_true(tile.has("surface_saturation"))
	assert_eq([tile["crop_key"], tile["crop_stage"], tile["lai"]], ["maize", 2, 1.5])
	assert_eq(FarmTiles.write_soil(patch, "field_2", 0, tiles), [] as Array[int], "no tile")
