"""1.1.3 (Unattended alerts): a new field's default only applies to new records, so set the owner's defaults on the
existing Titan Desk Settings (drafts 30 min, unanswered messages 30 min, managers off, check every 5 minutes)."""

import frappe


def execute():
	frappe.reload_doc("titan_desk", "doctype", "titan_desk_settings")
	frappe.db.set_single_value("Titan Desk Settings", {"alert_draft_minutes": 30, "alert_unanswered_minutes": 30,
		"alert_manager_minutes": 0, "alert_check_minutes": 5})
	# Go-live (owner D1, 11 Dec 2026): only drafts and messages that become unattended from now on alert.
	from frappe.utils import now_datetime

	from titan_desk.alerts import START_KEY

	if not frappe.db.get_default(START_KEY):
		frappe.db.set_default(START_KEY, str(now_datetime()))
