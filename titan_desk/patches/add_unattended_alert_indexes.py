"""1.1.3 (Unattended alerts): the alerts job looks up a lead's WhatsApp messages by lead and time every few minutes.
frappe_whatsapp's WhatsApp Message has no index on its lead link, so add one (a database index only: the app's source
and doctype are not changed). add_index does nothing when the index already exists."""

import frappe


def execute():
	if frappe.db.exists("DocType", "WhatsApp Message"):
		frappe.db.add_index("WhatsApp Message", ["reference_name", "creation"], index_name="titan_ref_creation")
