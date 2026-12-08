class_name ActionCost
extends RefCounted
## Decision-support formatting for action cost preview (#318).
##
## Cost values themselves come from the backend /action/preview endpoint
## (the single source of truth == _compute_action_cost); this helper only
## turns a (cost, balance) pair into button labels, affordability and
## explanatory tooltips so an expensive click is never blind.

## The status line's verb for a done field action (#742): "Irrigated" for
## "irrigate"; an action without one reads as its key, capitalised.
const PAST_TENSE := {
	"irrigate": "Irrigated", "fertilize": "Fertilized", "tillage": "Tilled", "lime": "Limed"
}


static func past_tense(action: String) -> String:
	return PAST_TENSE.get(action, action.capitalize())


static func is_affordable(cost: int, balance: int) -> bool:
	"""True when the current balance covers the action's cost."""
	return balance >= cost


static func format_button_label(base_label: String, cost: int, from_price: bool = false) -> String:
	"""Append the estimated cost to a button label, e.g. 'Irrigate (40cr)'.

	Set from_price for a multi-tier action whose cost is a lower bound, e.g.
	'Fertilize (from 75cr)', so the label does not read as a fixed price.
	"""
	if from_price:
		return "%s (from %dcr)" % [base_label, cost]
	return "%s (%dcr)" % [base_label, cost]


static func format_bar_label(base_label: String, cost: int, from_price: bool = false) -> String:
	"""The action bar's short form, e.g. 'Irrigate 40cr', or 'Fertilize 86cr+'
	for a from-price, so the bar fits 1280 px (#667). The tooltip spells the
	'from' out; the crop popup keeps format_button_label's long form.
	"""
	return "%s %dcr%s" % [base_label, cost, "+" if from_price else ""]


static func tooltip_text(
	action: String, cost: int, balance: int, from_price: bool = false
) -> String:
	"""Explanatory tooltip: cost when affordable, block reason when not.

	from_price marks the cost as a lower bound: 'costs from 86 credits' (#667).
	"""
	var pretty: String = action.capitalize()
	var price: String = ("from %d" if from_price else "%d") % cost
	if is_affordable(cost, balance):
		return "%s costs %s credits (balance: %d)." % [pretty, price, balance]
	var short: int = cost - balance
	return (
		"%s costs %s credits — you only have %d (short %d). Not enough credits."
		% [pretty, price, balance, short]
	)
