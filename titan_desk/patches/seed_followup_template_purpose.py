import frappe


def execute():
	"""1.1.0 (C4, owner decision 7 Dec 2026): templates are chosen by purpose. Carry the 1.0 "Follow-up template"
	setting over to the Follow-up purpose (with an empty placeholder mapping for a manager to fill on the WhatsApp
	page), so out-of-window approvals are not blocked after the upgrade. Runs once; an existing Follow-up row wins."""
	if not frappe.db.exists("DocType", "Titan Template Purpose"):
		return
	s = frappe.get_single("Titan Desk Settings")
	tpl = s.get("followup_template")
	if not tpl or not frappe.db.exists("WhatsApp Templates", tpl):
		return
	if any(r.purpose == "Follow-up" for r in s.get("template_purposes") or []):
		return
	s.append("template_purposes", {"purpose": "Follow-up", "template": tpl, "placeholder_map": "{}"})
	s.flags.ignore_permissions = True
	s.save()
