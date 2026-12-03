import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_to_date, now_datetime

from titan_desk import followups


class TestFollowupGuard(IntegrationTestCase):
	def test_one_bad_lead_does_not_stop_the_run(self):
		s = frappe.get_single("Titan Desk Settings")
		s.update({"automation_engine": "Desk", "supervised_mode": 0, "whatsapp_mode": "Simulated", "business_hours_start": "00:00:00",
			"business_hours_end": "23:59:59", "working_days": "Mon,Tue,Wed,Thu,Fri,Sat,Sun"})
		s.save()
		due = add_to_date(now_datetime(), minutes=-5)
		bad = frappe.get_doc({"doctype": "CRM Lead", "first_name": "Bad", "mobile_no": "9800000031"}).insert(ignore_permissions=True).name
		good = frappe.get_doc({"doctype": "CRM Lead", "first_name": "Good", "mobile_no": "9800000032"}).insert(ignore_permissions=True).name
		from titan_desk import desk
		for l in (bad, good):
			desk.simulate_incoming(l, "hi")
			frappe.db.set_value("CRM Lead", l, {"titan_ai_status": "Active", "titan_next_followup": due})
		frappe.db.set_value("CRM Lead", bad, "mobile_no", "12345")  # unclear number from old data
		followups.run()
		self.assertEqual(frappe.db.get_value("CRM Lead", bad, "titan_ai_status"), "Paused (escalated)")
		self.assertIn("Follow-up failed", frappe.db.get_value("CRM Lead", bad, "titan_escalation_reason"))
		self.assertEqual(frappe.db.get_value("CRM Lead", good, "titan_followup_count"), 1)
