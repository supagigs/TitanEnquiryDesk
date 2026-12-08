import frappe


def execute():
	"""1.1.1 (4), owner answer 8 Dec 2026: mark existing open leads as repeat buyers once, by the same rule as new leads.
	Leads set or cleared by hand are never touched."""
	if not frappe.db.exists("DocType", "CRM Lead"):
		return
	from titan_desk.install import ensure_lead_fields

	ensure_lead_fields()  # custom fields are otherwise created after patches run
	frappe.clear_cache(doctype="CRM Lead")
	from titan_desk.leads import is_repeat_buyer, open_lead_names

	for name in open_lead_names():
		if frappe.db.get_value("CRM Lead", name, "titan_repeat_buyer_manual"):
			continue
		if is_repeat_buyer(name):
			frappe.db.set_value("CRM Lead", name, "titan_repeat_buyer", 1, update_modified=False)
