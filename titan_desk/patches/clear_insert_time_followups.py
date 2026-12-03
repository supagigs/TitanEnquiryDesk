import frappe


def execute():
	"""B1: leads got next follow-up = creation time. Clear it where Titan never sent a message."""
	if not frappe.db.exists("DocType", "CRM Lead") or not frappe.db.has_column("CRM Lead", "titan_next_followup"):
		return
	has_wa = frappe.db.exists("DocType", "WhatsApp Message")
	for lead in frappe.get_all("CRM Lead", filters={"titan_next_followup": ["is", "set"]}, pluck="name"):
		if has_wa and frappe.db.exists("WhatsApp Message", {"reference_doctype": "CRM Lead", "reference_name": lead, "type": "Outgoing"}):
			continue
		frappe.db.set_value("CRM Lead", lead, "titan_next_followup", None, update_modified=False)
