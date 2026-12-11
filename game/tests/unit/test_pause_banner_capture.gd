extends GutTest
## The capture scene shows both measured stops (#494 C10).

const CaptureScene = preload("res://scenes/pause_banner_capture.tscn")


func _shown(which: String) -> Array:
	var cap: Node = CaptureScene.instantiate()
	cap.which = which
	add_child_autofree(cap)
	await wait_process_frames(2)
	assert_eq(cap.view.status_label.text, cap.view.get_node("UILayer/PauseBanner")._header)
	var banner: Node = cap.view.get_node("UILayer/PauseBanner")
	var nodes: Array = banner.find_children("*", "Label", true, false)
	nodes.append_array(banner.find_children("*", "Button", true, false))
	return nodes.map(func(n: Node) -> String: return n.text)


func test_the_drought_stop() -> void:
	var shown: Array = await _shown("drought")
	assert_eq(
		shown,
		[
			"Stopped after 5 of 200 days",
			"Day 5 · A crop on Field 1 is short of water",
			"×",
			"Irrigate",
		]
	)


func test_the_harvest_ready_stop() -> void:
	var shown: Array = await _shown("harvest")
	assert_eq(
		shown,
		[
			"Stopped after 43 of 165 days",
			"Day 78 · Sorghum on Field 1 is ready to harvest",
			"×",
			"Harvest",
		]
	)


## The drought stop at 30 credits, below Irrigate's 40: Irrigate is gated in the
## banner as on the bar.
func test_the_drought_stop_without_the_credits_to_irrigate() -> void:
	var shown: Array = await _shown("broke")
	assert_eq(shown[1], "Day 5 · A crop on Field 1 is short of water")
	var cap: Node = get_child(get_child_count() - 1)
	var banner: Node = cap.view.get_node("UILayer/PauseBanner")
	var irrigate: Button = banner.find_children("*", "Button", true, false)[1]
	assert_eq(irrigate.text, "Irrigate")
	assert_true(irrigate.disabled)
	assert_true(cap.view.irrigate_btn.disabled)
	assert_eq(
		irrigate.tooltip_text,
		"Irrigate costs 40 credits — you only have 30 (short 10). Not enough credits."
	)
