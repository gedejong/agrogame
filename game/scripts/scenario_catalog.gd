class_name ScenarioCatalog
extends RefCounted
## Curated start-of-game scenarios for the scenario picker (issue #440).
##
## Each scenario maps a human-readable name to a list of fields, each a
## field_id and its patch configs (crop_key, climate_key, soil_profile_key,
## area_fraction), that the backend's POST /games (CreateGameRequest) accepts
## directly (#548) — the keys mirror the presets in data/crops, data/climate
## and data/soils. The default scenario (id 0) reproduces the historical
## one-field, 3-patch NL-maize layout so quick-start behaviour is unchanged.
##
## This is a pure data/logic module (no scene, no HTTP) so it can be unit
## tested in isolation, mirroring the fertilizer_picker.gd pattern.

## Option id of the quick-start default scenario.
const DEFAULT_ID: int = 0

## Curated scenarios in display order. Every crop/climate/soil key below is a
## real preset key (data/crops/presets.yaml, data/climate/presets.yaml,
## data/soils/presets.yaml). Four climates exist today (netherlands_temperate,
## kenya_highlands, sahel_arid and kenya_coast_lowland), so the tested envelope
## spans those four.
const SCENARIOS: Array = [
	{
		"label": "Netherlands maize (default)",
		# Historical default: one field, three soil textures under NL maize.
		"fields":
		[
			{
				"field_id": "field_1",
				"patches":
				[
					{
						"soil_profile_key": "sandy_temperate",
						"crop_key": "maize",
						"climate_key": "netherlands_temperate",
						"area_fraction": 0.333,
					},
					{
						"soil_profile_key": "loam_temperate",
						"crop_key": "maize",
						"climate_key": "netherlands_temperate",
						"area_fraction": 0.334,
					},
					{
						"soil_profile_key": "clay_temperate",
						"crop_key": "maize",
						"climate_key": "netherlands_temperate",
						"area_fraction": 0.333,
					},
				],
			},
		],
	},
	{
		"label": "Kenya-highland maize",
		"fields":
		[
			{
				"field_id": "field_1",
				"patches":
				[
					{
						"soil_profile_key": "loam_temperate",
						"crop_key": "maize",
						"climate_key": "kenya_highlands",
						"area_fraction": 1.0,
					},
				],
			},
		],
	},
	{
		"label": "Sahel sorghum (drought)",
		"fields":
		[
			{
				"field_id": "field_1",
				"patches":
				[
					{
						"soil_profile_key": "sandy_subsaharan",
						"crop_key": "sorghum",
						"climate_key": "sahel_arid",
						"area_fraction": 1.0,
					},
				],
			},
		],
	},
	{
		# Rain-fed, aerobic rice on the Kenyan coast (Malindi, FAO AEZ L3, sown
		# 1-30 April); the engine has no paddy (ponding) model (#500).
		"label": "Kenya coast rice (rain-fed)",
		"fields":
		[
			{
				"field_id": "field_1",
				"patches":
				[
					{
						"soil_profile_key": "clay_temperate",
						"crop_key": "rice",
						"climate_key": "kenya_coast_lowland",
						"area_fraction": 1.0,
					},
				],
			},
		],
	},
	{
		"label": "Netherlands spring wheat",
		"fields":
		[
			{
				"field_id": "field_1",
				"patches":
				[
					{
						"soil_profile_key": "clay_netherlands",
						"crop_key": "spring_wheat",
						"climate_key": "netherlands_temperate",
						"area_fraction": 1.0,
					},
				],
			},
		],
	},
	{
		"label": "Netherlands winter wheat",
		"fields":
		[
			{
				"field_id": "field_1",
				"patches":
				[
					{
						"soil_profile_key": "clay_netherlands",
						"crop_key": "winter_wheat",
						"climate_key": "netherlands_temperate",
						"area_fraction": 1.0,
					},
				],
			},
		],
	},
	{
		# Two fields on one farm, one climate (weather is farm-level, ADR-002):
		# the Kenya-highland maize field and a spring-wheat field (#658). Sowing
		# 2024-04-01 and the 2024-10-18 replant lie in the FAO Crop Calendar windows
		# for Kenya, Wheat bread, AEZ LH1-LH4 (1 Mar-30 Apr; LH4 31 Jul-31 Oct), 2021.
		"label": "Kenya highlands: maize and wheat",
		"fields":
		[
			{
				"field_id": "field_1",
				"patches":
				[
					{
						"soil_profile_key": "loam_temperate",
						"crop_key": "maize",
						"climate_key": "kenya_highlands",
						"area_fraction": 1.0,
					},
				],
			},
			{
				"field_id": "field_2",
				"patches":
				[
					{
						"soil_profile_key": "clay_temperate",
						"crop_key": "spring_wheat",
						"climate_key": "kenya_highlands",
						"area_fraction": 1.0,
					},
				],
			},
		],
	},
]


## Number of scenarios offered by the picker.
static func option_count() -> int:
	return SCENARIOS.size()


## True when option_id addresses a real scenario.
static func is_valid(option_id: int) -> bool:
	return option_id >= 0 and option_id < SCENARIOS.size()


## Display label for a scenario, or "" when out of range.
static func label_for(option_id: int) -> String:
	if not is_valid(option_id):
		return ""
	return SCENARIOS[option_id]["label"]


## Fields for a scenario, each {field_id, patches}, as a fresh (deep-copied)
## Array ready to hand to ApiClient.create_game. Returns [] when out of range.
static func fields_for(option_id: int) -> Array:
	if not is_valid(option_id):
		return []
	var fields: Array = SCENARIOS[option_id]["fields"]
	return fields.duplicate(true)


## Canonical quick-start fields (the default scenario), used when no explicit
## selection is made. Always returns a valid non-empty layout.
static func default_fields() -> Array:
	return fields_for(DEFAULT_ID)


## The first field's patch configs for a scenario as a fresh (deep-copied)
## Array of Dictionaries. Returns [] when out of range.
static func patches_for(option_id: int) -> Array:
	if not is_valid(option_id):
		return []
	var patches: Array = SCENARIOS[option_id]["fields"][0]["patches"]
	return patches.duplicate(true)


## The default scenario's first-field patches: the farm view's placeholder
## layout until the backend reports one.
static func default_patches() -> Array:
	return patches_for(DEFAULT_ID)


## Primary crop_key of a scenario (first field's first patch), or "" when out
## of range. Convenience accessor for tests/HUD; scenarios are single-crop today.
static func crop_for(option_id: int) -> String:
	if not is_valid(option_id):
		return ""
	return SCENARIOS[option_id]["fields"][0]["patches"][0]["crop_key"]


## Climate_key of a scenario (first field's first patch), or "" when out of range.
static func climate_for(option_id: int) -> String:
	if not is_valid(option_id):
		return ""
	return SCENARIOS[option_id]["fields"][0]["patches"][0]["climate_key"]


## Soil_profile_key of a scenario (first field's first patch), or "" when out of
## range.
static func soil_for(option_id: int) -> String:
	if not is_valid(option_id):
		return ""
	return SCENARIOS[option_id]["fields"][0]["patches"][0]["soil_profile_key"]
