"""1.1.3 (Unattended alerts, review fix): the alerts job reads a lead's "Unattended alert" and "Message out" Titan Desk
Events by (lead, event) on every check. Add that index (add_index does nothing when it already exists)."""

import frappe


def execute():
	if frappe.db.exists("DocType", "Titan Desk Event"):
		frappe.db.add_index("Titan Desk Event", ["lead", "event"], index_name="titan_lead_event")
