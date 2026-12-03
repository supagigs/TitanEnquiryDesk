import frappe

from titan_desk.events import log_event, normalise_phone
from titan_desk.phone import lead_country


def execute():
	"""I5: store lead numbers as +<country code><number>. Each change is kept as a Titan Desk Event
	("Phone normalised", with the old and new value); values that are not clearly one phone number
	are left unchanged and listed as "Phone not normalised" so someone can fix them by hand."""
	if not frappe.db.exists("DocType", "CRM Lead"):
		return
	has_country = frappe.db.has_column("CRM Lead", "titan_country")
	fields = ["name", "mobile_no", "phone", "organization"] + (["titan_country"] if has_country else [])
	for row in frappe.get_all("CRM Lead", fields=fields):
		values, kept = {}, {}
		country = lead_country(row)
		for f in ("mobile_no", "phone"):
			old = row.get(f)
			if not old:
				continue
			new = normalise_phone(old, country)
			if new != old:
				values[f] = new
			elif not str(old).startswith("+"):
				kept[f] = old
		if values:
			frappe.db.set_value("CRM Lead", row.name, values, update_modified=False)
			log_event("Phone normalised", row.name, {f: {"old": row.get(f), "new": v} for f, v in values.items()}, user="Administrator")
		if kept:
			log_event("Phone not normalised", row.name, kept, user="Administrator")
