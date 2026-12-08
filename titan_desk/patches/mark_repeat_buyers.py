import frappe


def execute():
	"""1.1.1 (4), owner answer 8 Dec 2026: mark existing open leads as repeat buyers once, by the same rule as new leads.
	Leads set or cleared by hand are never touched."""
	if not frappe.db.exists("DocType", "CRM Lead"):
		return
	from titan_desk.install import ensure_lead_fields

	ensure_lead_fields()  # custom fields are otherwise created after patches run
	frappe.clear_cache(doctype="CRM Lead")
	from titan_desk.leads import mark_repeat_buyers

	# The won leads are read once and every open lead is checked in Python (review, 8 Dec 2026: one query per lead was slow).
	mark_repeat_buyers()
