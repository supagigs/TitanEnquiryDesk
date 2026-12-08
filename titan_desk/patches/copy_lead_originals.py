import frappe


def execute():
	"""1.1.0 (D1): keep the customer's own words. Copy the current enquiry, requirement details and summary
	into the new original-text fields where those are still empty. The existing fields stay as they are
	(FlowForge writes English to them from 1.1.0). No data is deleted."""
	if not frappe.db.exists("DocType", "CRM Lead"):
		return
	from titan_desk.install import ensure_lead_fields

	ensure_lead_fields()  # custom fields are otherwise created after patches run
	frappe.clear_cache(doctype="CRM Lead")
	pairs = (("titan_enquiry_message", "titan_enquiry_original"), ("titan_spec_json", "titan_spec_original_json"),
		("titan_ai_summary", "titan_summary_original"))
	fields = ["name"] + [f for pair in pairs for f in pair]
	for row in frappe.get_all("CRM Lead", fields=fields):
		values = {dst: row.get(src) for src, dst in pairs if row.get(src) and not row.get(dst)}
		if values:
			frappe.db.set_value("CRM Lead", row.name, values, update_modified=False)
