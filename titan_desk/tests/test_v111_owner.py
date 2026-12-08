"""1.1.1 owner answers from the review (8 Dec 2026): archived leads aren't escalated; managers are notified only about
escalations raised after go-live."""
import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_to_date, now_datetime

from titan_desk import desk, escalation, leads
from titan_desk.events import log_event


class TestV111OwnerAnswers(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.reasons = escalation.escalation_reasons()
		self.l = frappe.get_doc({"doctype": "CRM Lead", "first_name": "V111 owner answers", "titan_ai_status": "Active"}).insert(
			ignore_permissions=True).name

	def test_archived_lead_is_not_escalated(self):
		if not self.reasons:
			self.skipTest("no escalation reasons on this site")
		leads.archive_lead(self.l)
		with self.assertRaisesRegex(frappe.ValidationError, "restore it before escalating"):
			desk.escalate_lead(self.l, self.reasons[0], "x")
		self.assertIsNone(escalation.evaluate_message(self.l, "price please, urgent complaint, drawing", has_attachment=True))
		self.assertFalse(frappe.db.get_value("CRM Lead", self.l, "titan_escalation_reason"))

	def test_only_escalations_after_go_live_are_notified(self):
		from unittest.mock import patch
		frappe.db.set_default(escalation.NOTIFY_START_KEY, str(now_datetime()))
		frappe.db.set_value("CRM Lead", self.l, "titan_escalation_reason", "Asked for price")
		log_event("Escalated", self.l, {"reason": "Asked for price"})
		ev = frappe.get_all("Titan Desk Event", filters={"lead": self.l, "event": "Escalated"}, pluck="name")[0]
		# raised two hours before go-live: never notified
		frappe.db.set_value("Titan Desk Event", ev, "creation", add_to_date(now_datetime(), hours=-2), update_modified=False)
		with patch("titan_desk.api.escalation_manager_users", return_value=["Administrator"]):
			self.assertEqual(escalation.notify_managers(add_to_date(now_datetime(), hours=1)), 0)
			# raised after go-live and unanswered past the target: notified once
			frappe.db.set_value("Titan Desk Event", ev, "creation", add_to_date(now_datetime(), minutes=1), update_modified=False)
			self.assertEqual(escalation.notify_managers(add_to_date(now_datetime(), hours=1)), 1)
			self.assertEqual(escalation.notify_managers(add_to_date(now_datetime(), hours=2)), 0)

	def test_go_live_time_set_once(self):
		frappe.db.set_default(escalation.NOTIFY_START_KEY, "")
		first = escalation.notify_start()
		self.assertEqual(escalation.notify_start(), first)
