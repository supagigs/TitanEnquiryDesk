import frappe
from frappe.utils import now_datetime


def execute():
	"""1.1.1 (owner, 8 Dec 2026): Titan Desk notifies escalation managers only about escalations raised after go-live.
	Records the go-live time once; older open escalations are not notified."""
	from titan_desk.escalation import NOTIFY_START_KEY

	if not frappe.db.get_default(NOTIFY_START_KEY):
		frappe.db.set_default(NOTIFY_START_KEY, str(now_datetime()))
