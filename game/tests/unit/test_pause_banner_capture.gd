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
