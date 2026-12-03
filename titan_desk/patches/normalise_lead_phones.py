import frappe

from titan_desk.events import normalise_phone


def execute():
	"""I5: store mobile numbers in E.164 (+91…). Old values are kept in the Error Log for reference."""
	if not frappe.db.exists("DocType", "CRM Lead"):
		return
	changed = []
	for row in frappe.get_all("CRM Lead", fields=["name", "mobile_no", "phone"]):
		values = {}
		for f in ("mobile_no", "phone"):
			new = normalise_phone(row.get(f))
			if row.get(f) and new != row.get(f):
				values[f] = new
				changed.append(f"{row.name}.{f}: {row.get(f)} -> {new}")
		if values:
			frappe.db.set_value("CRM Lead", row.name, values, update_modified=False)
	if changed:
		frappe.log_error(title="Titan Desk: phone numbers normalised", message="\n".join(changed))
