import frappe
from frappe.utils import add_days, now_datetime

PURGED = ["Titan Desk Event", "Titan Zoho Sync Log", "Titan Reply Approval"]
APPROVAL = "Titan Reply Approval"
CHUNK = 500


def purge_old_records():
	days = frappe.db.get_single_value("Titan Desk Settings", "retention_days") or 90
	cutoff = add_days(now_datetime(), -int(days))
	for dt in PURGED:
		filters = {"creation": ["<", cutoff]}
		if dt == APPROVAL:
			# Pending and Scheduled approvals are still to be decided or sent: never purged, however old.
			filters["status"] = ["not in", ["Pending", "Scheduled"]]
			_purge_approvals(filters)
			continue
		frappe.db.delete(dt, filters)


def _purge_approvals(filters):
	"""Old decided approvals go with their draft options (Titan Reply Option child rows), never leaving orphans."""
	names = frappe.get_all(APPROVAL, filters=filters, pluck="name")
	for i in range(0, len(names), CHUNK):
		chunk = names[i:i + CHUNK]
		frappe.db.delete("Titan Reply Option", {"parenttype": APPROVAL, "parent": ["in", chunk]})
		frappe.db.delete(APPROVAL, {"name": ["in", chunk]})
