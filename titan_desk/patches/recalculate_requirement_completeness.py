import json

import frappe


def execute():
	"""1.1.0 (A1): store the requirement % for every lead from its spec and its product line's template,
	so every screen reads the same saved value."""
	if not frappe.db.exists("DocType", "CRM Lead") or not frappe.db.has_column("CRM Lead", "titan_spec_json"):
		return
	from titan_desk.desk import completeness

	for row in frappe.get_all("CRM Lead", fields=["name", "titan_product_line", "titan_spec_json", "titan_spec_completeness"]):
		try:
			spec = json.loads(row.titan_spec_json or "{}") or {}
		except Exception:
			spec = {}
		pct = completeness(row.titan_product_line, spec) if isinstance(spec, dict) else 0
		if (row.titan_spec_completeness or 0) != pct:
			frappe.db.set_value("CRM Lead", row.name, "titan_spec_completeness", pct, update_modified=False)
