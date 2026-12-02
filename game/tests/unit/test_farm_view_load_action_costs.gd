extends GutTest
## A load prices and gates the action bar (#717): since #717 GET /games/{id}
## carries the bar's four /action/preview replies as `action_costs`, and the
## view applies them on load without another request (#701's one-request load).
## The quotes are the backend's, measured in the #717 refinement: 40 / 86 / 50 /
## 125 credits, NL at balance 9799.

const FarmViewScene = preload("res://scenes/farm_view.tscn")
const ActiveTest = preload("res://tests/unit/test_farm_view_active.gd")
const ApiClientTest = preload("res://tests/unit/test_api_client.gd")
const LoadDayTest = preload("res://tests/unit/test_farm_view_load_day.gd")

const COSTS := {"irrigate": 40, "fertilize": 86, "tillage": 50, "lime": 125}
const BARE := ["Irrigate (20mm)", "Fertilize", "Tillage", "Lime"]


## Answers each preview with the quote `quotes` holds for its action.
class QuoteStub:
	extends ActiveTest.Stub
	var quotes: Dictionary = {}

	func preview_action(
		_id: String, field_id: String, action: String, params: Dictionary, cb: Callable
	) -> void:
		calls.append(["preview", field_id, action, params])
		cb.call(true, quotes[action])


var _auto_soil_view: bool
var _fx: Node


func before_each() -> void:
	_auto_soil_view = ProjectSettings.get_setting("agrogame/debug/auto_soil_view", false)
	ProjectSettings.set_setting("agrogame/debug/auto_soil_view", false)
	_fx = autofree(LoadDayTest.new())


func after_each() -> void:
	ProjectSettings.set_setting("agrogame/debug/auto_soil_view", _auto_soil_view)
	GameState.game_id = ""


## The four quotes at `balance`, as /action/preview replies them.
func _quotes(balance: int) -> Dictionary:
	var out := {}
	for action: String in COSTS:
		out[action] = {
			"action": action,
			"cost_credits": COSTS[action],
			"balance_credits": balance,
			"affordable": balance >= COSTS[action],
		}
	return out


## NL's day-0 GET reply at `balance`, carrying `quotes` unless null (a server
## before #717).
func _reply(balance: int, quotes: Variant) -> Dictionary:
	var option := ScenarioCatalog.DEFAULT_ID
	var reply: Dictionary = _fx._game(_fx._layout(_fx._day0(option), option), 0, "2024-04-01", null)
	reply["balance_credits"] = balance
	if quotes != null:
		reply["action_costs"] = quotes
	return reply


## A farm view loading `reply` over a stub that answers previews with `quotes`.
func _enter(reply: Dictionary, quotes: Dictionary = {}) -> Node3D:
	GameState.game_id = "g"
	var api := QuoteStub.new()
	api.game_reply = [true, reply]
	api.quotes = quotes
	add_child_autofree(api)
	var view: Node3D = FarmViewScene.instantiate()
	view._api_client = api
	add_child_autofree(view)
	return view


## A farm view loading game "g" over the real client, its transport stubbed.
func _enter_real() -> Array:
	GameState.game_id = "g"
	var api: ApiClientTest.StubClient = ApiClientTest.StubClient.new()
	add_child_autofree(api)
	var view: Node3D = FarmViewScene.instantiate()
	view._api_client = api
	add_child_autofree(view)
	return [view, api]


func _bar(view: Node3D) -> Array:
	return [view.irrigate_btn, view.fertilize_btn, view.tillage_btn, view.lime_btn]


## Each priced button as [text, tooltip, disabled].
func _read(view: Node3D) -> Array:
	return _bar(view).map(func(b: Button) -> Array: return [b.text, b.tooltip_text, b.disabled])


func _endpoints(api: ApiClientTest.StubClient) -> Array:
	return api.sends.map(func(s: Array) -> String: return s[0])


## (7, 8) NL through the real client: the bar is priced and only `game` is sent.
func test_a_load_prices_the_bar_with_one_request() -> void:
	var pair := _enter_real()
	var view: Node3D = pair[0]
	var api: ApiClientTest.StubClient = pair[1]
	api.reply_ok("game", _reply(9799, _quotes(9799)))
	var texts: Array = _bar(view).map(func(b: Button) -> String: return b.text)
	var priced := [
		"Irrigate (40cr)", "Fertilize (from 86cr)", "Tillage (50cr)", "Lime (from 125cr)"
	]
	assert_eq(texts, priced)
	assert_eq(view.irrigate_btn.tooltip_text, "Irrigate costs 40 credits (balance: 9799).")
	for btn: Button in _bar(view):
		assert_false(btn.disabled, btn.text)
	assert_eq(_endpoints(api), ["game"], "the load sends only the game request")


## (8) The same quotes as /action/preview replies and as `action_costs` read the same.
func test_load_equals_the_step_path() -> void:
	var stepped := _enter(_reply(9799, null), _quotes(9799))
	stepped._previews.refresh("g", "field_1")
	var loaded := _enter(_reply(9799, _quotes(9799)))
	assert_eq(_read(loaded), _read(stepped))
	var fertilize := ["Fertilize (from 86cr)", "Fertilize costs 86 credits (balance: 9799).", false]
	assert_eq(_read(loaded)[1], fertilize)
	var api: ActiveTest.Stub = loaded._api_client
	assert_eq(api.calls, [["get_game", "g"]], "one get_game: no previews")


## (9) At 60 credits a load disables Fertilize and Lime, as a step would.
func test_a_low_balance_load_gates_fertilize_and_lime() -> void:
	var view := _enter(_reply(60, _quotes(60)))
	assert_eq(
		_read(view),
		[
			["Irrigate (40cr)", "Irrigate costs 40 credits (balance: 60).", false],
			[
				"Fertilize (from 86cr)",
				"Fertilize costs 86 credits — you only have 60 (short 26). Not enough credits.",
				true
			],
			["Tillage (50cr)", "Tillage costs 50 credits (balance: 60).", false],
			[
				"Lime (from 125cr)",
				"Lime costs 125 credits — you only have 60 (short 65). Not enough credits.",
				true
			],
		]
	)
	assert_eq(view._balance_credits, 60)
	var stepped := _enter(_reply(60, null), _quotes(60))
	stepped._previews.refresh("g", "field_1")
	assert_eq(_read(view), _read(stepped), "the step path gates the same")


## (7) A server before #701 sends a config-only layout: its quotes apply too.
func test_the_config_only_path_applies_the_quotes() -> void:
	var reply: Dictionary = _fx._config(ScenarioCatalog.DEFAULT_ID)
	reply["balance_credits"] = 60
	reply["action_costs"] = _quotes(60)
	var view := _enter(reply)
	assert_eq(_read(view)[3][0], "Lime (from 125cr)")
	assert_true(view.lime_btn.disabled, "unaffordable after the blanket enable")
	assert_false(view.tillage_btn.disabled)


## (7) A quote missing from `action_costs` leaves its button as it was.
func test_a_partial_reply_prices_only_its_actions() -> void:
	var quotes := _quotes(9799)
	quotes.erase("lime")
	var view := _enter(_reply(9799, quotes))
	assert_eq(view.tillage_btn.text, "Tillage (50cr)")
	assert_eq(view.lime_btn.text, "Lime")
	assert_eq(view.lime_btn.tooltip_text, "")


## (11) A server before #717: the bar keeps its unpriced labels, one request.
func test_a_reply_without_quotes_leaves_the_bar_unpriced() -> void:
	var pair := _enter_real()
	var view: Node3D = pair[0]
	var api: ApiClientTest.StubClient = pair[1]
	api.reply_ok("game", _reply(9799, null))
	assert_eq(_bar(view).map(func(b: Button) -> String: return b.text), BARE)
	for btn: Button in _bar(view):
		assert_eq(btn.tooltip_text, "", btn.text)
		assert_false(btn.disabled, btn.text)
	assert_eq(_endpoints(api), ["game"])
