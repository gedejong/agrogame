class_name WeatherText
extends RefCounted
## The HUD weather label's text and tooltip (#709). The API's `weather` is the
## last stepped day, the day before the session date the date label shows, so
## the label names its own day from `weather.date` in the outlook's MM-DD form.


## "07-01  26–34°C  21.4mm"; without a YYYY-MM-DD `date`, no prefix.
static func label(w: Dictionary) -> String:
	var date := _date(w)
	var prefix := date.substr(5) + "  " if date != "" else ""
	var temps := (
		"%.0f–%.0f°C  %.1fmm" % [w.get("tmin_c", 0.0), w.get("tmax_c", 0.0), w.get("rain_mm", 0.0)]
	)
	return prefix + temps


## Names the full date of the day shown; "" without one.
static func tooltip(w: Dictionary) -> String:
	var date := _date(w)
	if date == "":
		return ""
	return "Weather on %s, the last simulated day. Click for the 5-day outlook." % date


## `w.date` when it has the ISO YYYY-MM-DD shape, else "".
static func _date(w: Dictionary) -> String:
	var date := str(w.get("date", ""))
	if date.length() == 10 and date[4] == "-" and date[7] == "-":
		return date
	return ""
