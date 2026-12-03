import frappe

from titan_desk.events import log_event, normalise_phone


def execute():
	"""Add the country code to existing Contact numbers (WhatsApp needs it). Each change is a Titan Desk
	Event "Phone normalised" with the contact, field, old and new value; values that are not clearly one
	phone number are left unchanged and listed as "Phone not normalised" to fix by hand."""
	if not frappe.db.exists("DocType", "Contact"):
		return
	changes, kept = [], []
	for row in frappe.get_all("Contact Phone", filters={"parenttype": "Contact"}, fields=["name", "parent", "phone"]):
		new = normalise_phone(row.phone)
		if row.phone and new != row.phone:
			frappe.db.set_value("Contact Phone", row.name, "phone", new, update_modified=False)
			changes.append({"contact": row.parent, "field": "phone_nos", "old": row.phone, "new": new})
		elif row.phone and not str(row.phone).startswith("+"):
			kept.append({"contact": row.parent, "field": "phone_nos", "value": row.phone})
	for c in frappe.get_all("Contact", fields=["name", "mobile_no", "phone"]):
		values = {}
		for f in ("mobile_no", "phone"):
			old = c.get(f)
			if not old:
				continue
			new = normalise_phone(old)
			if new != old:
				values[f] = new
				changes.append({"contact": c.name, "field": f, "old": old, "new": new})
		if values:
			frappe.db.set_value("Contact", c.name, values, update_modified=False)
	for ch in changes:
		log_event("Phone normalised", None, ch, user="Administrator")
	for k in kept:
		log_event("Phone not normalised", None, k, user="Administrator")
