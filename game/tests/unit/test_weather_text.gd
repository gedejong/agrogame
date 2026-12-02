extends GutTest
## WeatherText (#709): the HUD weather label names the day whose weather it shows.
## Values are the Sahel sorghum seed-42 replies measured in the #709 refinement.

const DAY92 := {"date": "2024-07-01", "tmin_c": 26.2, "tmax_c": 34.2, "rain_mm": 21.4}
const TIP92 := "Weather on 2024-07-01, the last simulated day. Click for the 5-day outlook."


## (1, 2) Day 92: the label and tooltip name 2024-07-01, not the session date.
func test_day92_label_and_tooltip() -> void:
	assert_eq(WeatherText.label(DAY92), "07-01  26–34°C  21.4mm")
	assert_eq(WeatherText.tooltip(DAY92), TIP92)


## (4) After 12 × FF 7 Days: the last of the seven days, a dry one.
func test_fast_forward_label() -> void:
	var w := {"date": "2024-06-24", "tmin_c": 23.9, "tmax_c": 38.3, "rain_mm": 0.0}
	assert_eq(WeatherText.label(w), "06-24  24–38°C  0.0mm")


## (5) The Run Season reply.
func test_season_end_label() -> void:
	var w := {"date": "2024-10-17", "tmin_c": 24.1, "tmax_c": 36.7, "rain_mm": 0.0}
	assert_eq(WeatherText.label(w), "10-17  24–37°C  0.0mm")


## (6) No date, or one not in YYYY-MM-DD form: no prefix, no leading space, no tooltip.
func test_missing_or_malformed_date() -> void:
	var w := {"tmin_c": 13.1, "tmax_c": 25.1, "rain_mm": 1.2}
	for date: Variant in [null, "", "07-01", "2024/07/01"]:
		if date != null:
			w["date"] = date
		assert_eq(WeatherText.label(w), "13–25°C  1.2mm", str(date))
		assert_eq(WeatherText.tooltip(w), "", str(date))


## (6) The step stub's empty weather reads as before.
func test_empty_weather() -> void:
	assert_eq(WeatherText.label({}), "0–0°C  0.0mm")
	assert_eq(WeatherText.tooltip({}), "")
