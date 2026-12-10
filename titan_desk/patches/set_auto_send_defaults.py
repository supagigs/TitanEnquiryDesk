"""1.1.2 (2): auto-send starts off and, once switched on, limited to test leads (owner). A new Check field's default
only applies to new records, so set "Test leads only" on the existing Titan Desk Settings."""

import frappe


def execute():
	frappe.reload_doc("titan_desk", "doctype", "titan_desk_settings")
	frappe.db.set_single_value("Titan Desk Settings", {"auto_send_replies": 0, "auto_send_test_only": 1})
