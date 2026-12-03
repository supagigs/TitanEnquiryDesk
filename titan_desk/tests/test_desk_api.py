import json

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, add_to_date, now_datetime

from titan_desk import desk, followups, retention
from titan_desk.tests.test_desk import make_user


class TestDeskApi(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.sales = make_user("titan.sales@example.com", ["Titan Sales User"])
		cls.sales2 = make_user("titan.sales2@example.com", ["Titan Sales User"])
		cls.manager = make_user("titan.mgr@example.com", ["Titan Sales Manager"])
		s = frappe.get_single("Titan Desk Settings")
		s.whatsapp_mode, s.zoho_mode, s.supervised_mode, s.automation_engine = "Simulated", "Simulated", 1, "Desk"
		s.supervised_start, s.supervised_weeks = frappe.utils.today(), 5
		s.business_hours_start, s.business_hours_end, s.working_days = "00:00:00", "23:59:59", "Mon,Tue,Wed,Thu,Fri,Sat,Sun"
		s.save()

	def tearDown(self):
		frappe.set_user("Administrator")

	def lead(self, owner=None, mobile="+919800000001", **kw):
		kw.setdefault("source", "IndiaMART") if frappe.db.exists("CRM Lead Source", "IndiaMART") else None
		d = frappe.get_doc({"doctype": "CRM Lead", "first_name": "Asha", "organization": "Test Forge", "mobile_no": mobile, "email": "asha@example.com", "lead_owner": owner, **kw})
		d.insert(ignore_permissions=True)
		return d.name

	def test_new_lead_status_follows_automation_sources_and_has_no_followup(self):
		for src in ("IndiaMART", "Website"):
			if not frappe.db.exists("CRM Lead Source", src):
				frappe.get_doc({"doctype": "CRM Lead Source", "source_name": src}).insert(ignore_permissions=True)
		s = frappe.get_single("Titan Desk Settings")
		s.set("automation_sources", [{"lead_source": "IndiaMART"}])
		s.save()
		a = self.lead(source="IndiaMART")
		b = self.lead(source="Website")
		va = frappe.db.get_value("CRM Lead", a, ["titan_ai_status", "titan_next_followup"], as_dict=True)
		self.assertEqual(va.titan_ai_status, "Active")
		self.assertIsNone(va.titan_next_followup)
		self.assertEqual(frappe.db.get_value("CRM Lead", b, "titan_ai_status"), "Paused")

	def test_reply_requires_24h_window(self):
		l = self.lead()
		frappe.set_user(self.sales)
		self.assertRaises(frappe.ValidationError, desk.send_reply, l, "Hello")
		frappe.set_user(self.manager)
		desk.simulate_incoming(l, "Need 40 flanges")
		frappe.set_user(self.sales)
		c = desk.send_reply(l, "Which pressure class?")
		self.assertTrue(c["in_window"])
		self.assertEqual([m["out"] for m in c["messages"]], [False, True])
		self.assertEqual(frappe.db.get_value("CRM Lead", l, "titan_ai_status"), "Paused (human)")

	def test_incoming_price_question_escalates(self):
		l = self.lead()
		frappe.set_user(self.manager)
		desk.simulate_incoming(l, "What is your rate for 2 buckets?")
		v = frappe.db.get_value("CRM Lead", l, ["titan_escalation_reason", "titan_ai_status"], as_dict=True)
		self.assertEqual(v.titan_escalation_reason, "Asked for price")
		self.assertEqual(v.titan_ai_status, "Paused (escalated)")
		self.assertIn(l, [x.name for x in desk.get_inbox("Needs human")])

	def test_simulate_incoming_is_manager_only(self):
		l = self.lead()
		frappe.set_user(self.sales)
		self.assertRaises(frappe.PermissionError, desk.simulate_incoming, l, "hi")

	def test_sales_user_cannot_read_others_conversation(self):
		l = self.lead(owner=self.sales2)
		frappe.set_user(self.sales)
		self.assertRaises(frappe.PermissionError, desk.get_conversation, l)
		self.assertNotIn(l, [x.name for x in desk.get_inbox("All")])

	def test_spec_completeness(self):
		l = self.lead()
		frappe.set_user(self.sales)
		c = desk.update_spec(l, "Flange", {"type_size": "WN 12\"", "material_grade": "A105", "quantity": "40"})
		self.assertEqual(c["completeness"], 43)
		self.assertIn("Pressure class", desk.missing_fields("Flange", json.loads(frappe.db.get_value("CRM Lead", l, "titan_spec_json"))))

	def test_followup_creates_approval_in_supervised_mode(self):
		l = self.lead()
		frappe.db.set_value("CRM Lead", l, {"titan_product_line": "Flange", "titan_next_followup": add_to_date(now_datetime(), minutes=-5)})
		followups.run()
		a = frappe.get_all("Titan Reply Approval", filters={"lead": l, "status": "Pending"}, fields=["name", "draft"])
		self.assertEqual(len(a), 1)
		self.assertIn("type & size", a[0].draft.lower())
		self.assertEqual(frappe.db.get_value("CRM Lead", l, "titan_followup_count"), 1)
		followups.run()
		self.assertEqual(frappe.db.count("Titan Reply Approval", {"lead": l, "status": "Pending"}), 1)

	def test_approve_sends_and_reject_needs_reason(self):
		l = self.lead()
		frappe.set_user(self.manager)
		desk.simulate_incoming(l, "Need flanges")
		a = frappe.get_doc({"doctype": "Titan Reply Approval", "lead": l, "channel": "WhatsApp", "draft": "Which class?"}).insert(ignore_permissions=True)
		r = desk.decide_approval(a.name, "Approved")
		self.assertEqual(r["status"], "Sent")
		self.assertTrue(frappe.db.exists("WhatsApp Message", r["sent_message"]))
		b = frappe.get_doc({"doctype": "Titan Reply Approval", "lead": l, "channel": "WhatsApp", "draft": "x"}).insert(ignore_permissions=True)
		self.assertRaises(frappe.ValidationError, desk.decide_approval, b.name, "Rejected")
		self.assertEqual(desk.decide_approval(b.name, "Rejected", "Wrong tone")["status"], "Rejected")

	def test_book_call_pauses_followups_and_appears_on_calendar(self):
		l = self.lead()
		frappe.db.set_value("CRM Lead", l, "titan_escalation_reason", "Asked for price")
		frappe.set_user(self.sales)
		start = f"{add_days(frappe.utils.today(), 1)} 11:00:00"
		self.assertIn(l, [x["lead"] for x in desk.get_calendar(frappe.utils.today(), add_days(frappe.utils.today(), 7))["to_schedule"]])
		desk.book_call(l, start)
		self.assertEqual(frappe.db.get_value("CRM Lead", l, "titan_ai_status"), "Paused (call booked)")
		cal = desk.get_calendar(frappe.utils.today(), add_days(frappe.utils.today(), 7))
		self.assertIn(l, [e["lead"] for e in cal["events"] if e["kind"] == "call"])
		self.assertNotIn(l, [x["lead"] for x in cal["to_schedule"]])

	def test_move_stage_validates_status(self):
		l = self.lead()
		frappe.set_user(self.sales)
		self.assertRaises(frappe.ValidationError, desk.move_stage, l, "Nonexistent")
		st = frappe.get_all("CRM Lead Status", pluck="name", order_by="position asc")[1]
		self.assertEqual(desk.move_stage(l, st)["status"], st)

	def test_followup_preference_validation(self):
		frappe.set_user(self.sales)
		self.assertRaises(frappe.ValidationError, desk.set_my_followup_preference, "4,abc")
		p = desk.set_my_followup_preference("2,6", 3)
		self.assertEqual(p["followup_hours"], "2,6")

	def test_retention_purges_old_logs_only(self):
		e = frappe.get_doc({"doctype": "Titan Desk Event", "event": "Zoho sync"}).insert(ignore_permissions=True)
		frappe.db.set_value("Titan Desk Event", e.name, "creation", add_days(now_datetime(), -120), update_modified=False)
		new = frappe.get_doc({"doctype": "Titan Desk Event", "event": "Zoho sync"}).insert(ignore_permissions=True)
		retention.purge_old_records()
		self.assertFalse(frappe.db.exists("Titan Desk Event", e.name))
		self.assertTrue(frappe.db.exists("Titan Desk Event", new.name))

	def test_today_and_setup_load(self):
		self.lead()
		frappe.set_user(self.sales)
		t = desk.get_today()
		self.assertIn("needs", t)
		self.assertEqual(t["setup"]["total"], 8)


class FakeMetaResponse:
	def json(self):
		return {"error": {"message": "(#131005) Access denied", "type": "OAuthException", "code": 131005, "fbtrace_id": "TEST123"}}


class TestWhatsAppSend(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.manager = make_user("titan.mgr@example.com", ["Titan Sales Manager"])
		if not frappe.db.exists("WhatsApp Account", "Titan Test"):
			frappe.get_doc({"doctype": "WhatsApp Account", "account_name": "Titan Test", "token": "secret-token", "url": "https://graph.facebook.com",
				"version": "v23.0", "phone_id": "PHONE123", "is_default_outgoing": 1, "is_default_incoming": 1}).insert(ignore_permissions=True)

	def setUp(self):
		s = frappe.get_single("Titan Desk Settings")
		s.whatsapp_mode, s.whatsapp_account = "Simulated", "Titan Test"
		s.save()
		self.lead = frappe.get_doc({"doctype": "CRM Lead", "first_name": "Wa", "organization": "Wa Co", "mobile_no": "+917276377795"}).insert(ignore_permissions=True).name

	def tearDown(self):
		frappe.set_user("Administrator")
		s = frappe.get_single("Titan Desk Settings")
		s.whatsapp_mode = "Simulated"
		s.save()

	def test_simulated_outgoing_is_marked_simulated_not_sent(self):
		frappe.set_user(self.manager)
		desk.simulate_incoming(self.lead, "Hello")
		c = desk.send_reply(self.lead, "Hi")
		out = [m for m in c["messages"] if m["out"]]
		self.assertEqual(out[-1]["status"], "Simulated")

	def test_live_failure_is_logged_with_meta_error_and_no_token(self):
		from frappe_whatsapp.frappe_whatsapp.doctype.whatsapp_message.whatsapp_message import WhatsAppMessage
		frappe.set_user(self.manager)
		desk.simulate_incoming(self.lead, "Hello")
		frappe.set_user("Administrator")
		s = frappe.get_single("Titan Desk Settings")
		s.whatsapp_mode = "Live"
		s.save()

		def fake_notify(self, data):
			frappe.flags.integration_request = FakeMetaResponse()
			raise Exception("403 Forbidden")

		orig = WhatsAppMessage.notify
		WhatsAppMessage.notify = fake_notify
		try:
			frappe.set_user(self.manager)
			with self.assertRaises(frappe.ValidationError) as ctx:
				desk.send_reply(self.lead, "Hi")
		finally:
			WhatsAppMessage.notify = orig
			frappe.flags.integration_request = None
		msg = str(ctx.exception)
		self.assertIn("131005", msg)
		self.assertIn("Titan Test", msg)
		frappe.set_user("Administrator")
		log = frappe.get_all("Error Log", filters={"method": "Titan Desk: WhatsApp send failed"}, fields=["error"], order_by="creation desc", limit=1)
		self.assertTrue(log)
		self.assertIn("PHONE123", log[0].error)
		self.assertIn("TEST123", log[0].error)
		self.assertNotIn("secret-token", log[0].error)
		self.assertEqual(frappe.db.count("WhatsApp Message", {"reference_name": self.lead, "type": "Outgoing"}), 0)

	def test_patch_marks_old_simulated_messages(self):
		from titan_desk.patches.mark_simulated_whatsapp_messages import execute
		m = frappe.get_doc({"doctype": "WhatsApp Message", "type": "Outgoing", "to": "+917276377795", "message": "x", "content_type": "text",
			"status": "Sent", "message_id": "sim-old123", "whatsapp_account": "Titan Test"})
		m.db_insert()
		execute()
		self.assertEqual(frappe.db.get_value("WhatsApp Message", m.name, "status"), "Simulated")



class TestRelease100(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.sales = make_user("titan.sales@example.com", ["Titan Sales User"])
		cls.manager = make_user("titan.mgr@example.com", ["Titan Sales Manager"])

	def tearDown(self):
		frappe.set_user("Administrator")

	def settings(self, **kw):
		s = frappe.get_single("Titan Desk Settings")
		s.update(kw)
		s.save()
		return s

	def lead(self, **kw):
		return frappe.get_doc({"doctype": "CRM Lead", "first_name": "R", "organization": "Rel Co", **kw}).insert(ignore_permissions=True).name

	def test_phone_normalisation(self):
		from titan_desk.events import normalise_phone
		self.assertEqual(normalise_phone("09588625216"), "+919588625216")
		self.assertEqual(normalise_phone("9764692533"), "+919764692533")
		self.assertEqual(normalise_phone("+91 98765 43210"), "+919876543210")
		self.assertEqual(normalise_phone("919876543210"), "+919876543210")
		self.assertEqual(normalise_phone("+1 (415) 555-0100"), "+14155550100")
		self.assertEqual(normalise_phone("0091 98765 43210"), "+919876543210")
		self.assertEqual(normalise_phone("+91 (0) 98765 43210"), "+919876543210")
		self.assertEqual(normalise_phone("091 98765 43210"), "+919876543210")
		# Not clearly one number: left exactly as it was (review finding).
		self.assertEqual(normalise_phone("2223456789"), "+912223456789")  # 10 digits, no country code
		for bad in ("9876543210, 9123456789", "98765 43210 ext 12", "12345", "0", "022 2345 6789 x 12", "+91 98765"):
			self.assertEqual(normalise_phone(bad), bad)
		self.assertEqual(frappe.db.get_value("CRM Lead", self.lead(mobile_no="09588625216"), "mobile_no"), "+919588625216")

	def test_engine_flowforge_stops_desk_followups_but_keeps_escalation(self):
		from titan_desk import followups
		from titan_desk.escalation import evaluate_message
		self.settings(automation_engine="FlowForge", business_hours_start="00:00:00", business_hours_end="23:59:59", working_days="Mon,Tue,Wed,Thu,Fri,Sat,Sun")
		l = self.lead()
		frappe.db.set_value("CRM Lead", l, {"titan_ai_status": "Active", "titan_next_followup": add_to_date(now_datetime(), minutes=-5)})
		followups.run()
		self.assertEqual(frappe.db.count("Titan Reply Approval", {"lead": l}), 0)
		self.assertEqual(evaluate_message(self.lead(), "what is the price"), "Price asked")
		self.settings(automation_engine="Desk")
		followups.run()
		self.assertEqual(frappe.db.count("Titan Reply Approval", {"lead": l}), 1)

	def test_escalation_assignee_fallback(self):
		self.settings(default_escalation_user=self.manager)
		from titan_desk.escalation import evaluate_message
		l = self.lead()
		evaluate_message(l, "what is your rate")
		self.assertTrue(frappe.db.exists("ToDo", {"reference_type": "CRM Lead", "reference_name": l, "allocated_to": self.manager, "status": "Open"}))
		owned = self.lead(lead_owner=self.sales)
		evaluate_message(owned, "what is your rate")
		self.assertTrue(frappe.db.exists("ToDo", {"reference_type": "CRM Lead", "reference_name": owned, "allocated_to": self.sales, "status": "Open"}))

	def test_hot_temperature_escalates(self):
		self.settings(default_escalation_user=self.manager)
		d = frappe.get_doc("CRM Lead", self.lead())
		d.lead_temperature = "Hot"
		d.save(ignore_permissions=True)
		self.assertEqual(frappe.db.get_value("CRM Lead", d.name, "titan_escalation_reason"), "Hot lead")

	def test_automation_settings_api(self):
		from titan_desk.api import get_automation_settings
		s = self.settings(supervised_mode=1, supervised_start="2026-12-01", supervised_weeks=5, default_followup_hours="4,24,72,168", default_max_followups=4, zoho_fallback_user=self.manager)
		s.set("zoho_owner_map", [{"zoho_owner": "Mirza", "user": self.sales}])
		s.save()
		frappe.set_user(self.sales)
		self.assertRaises(frappe.PermissionError, get_automation_settings)
		frappe.set_user(self.manager)
		a = get_automation_settings()
		self.assertEqual(a["supervised"]["end"], "2027-01-05")
		self.assertEqual(a["followup_hours"], [4, 24, 72, 168])
		self.assertEqual(a["zoho_owner_map"], {"Mirza": self.sales})
		self.assertEqual(a["zoho_fallback_user"], self.manager)
		frappe.set_user("Administrator")
		s.append("zoho_owner_map", {"zoho_owner": "mirza", "user": self.manager})
		self.assertRaises(frappe.ValidationError, s.save)

	def test_create_approval_idempotent_and_failed_send_recorded(self):
		self.settings(whatsapp_mode="Simulated")
		l = self.lead(mobile_no="9800000002")
		frappe.set_user(self.sales)
		self.assertRaises(frappe.PermissionError, desk.create_approval, l, "Which grade?", "WhatsApp", "FF-RUN-0")
		frappe.set_user(self.manager)
		a1 = desk.create_approval(l, "Which grade?", "WhatsApp", "FF-RUN-1")
		a2 = desk.create_approval(l, "Which grade?", "WhatsApp", "FF-RUN-1")
		self.assertEqual(a1["name"], a2["name"])
		r = desk.decide_approval(a1["name"], "Approved")
		self.assertEqual(r["status"], "Failed")
		self.assertIn("24-hour", r["reject_reason"])
		desk.simulate_incoming(l, "hi")
		a3 = desk.create_approval(l, "Which grade?", "WhatsApp", "FF-RUN-2")
		self.assertEqual(desk.decide_approval(a3["name"], "Approved")["status"], "Sent")
		# Email approval for a lead with no email address must not show as Sent (review finding).
		a4 = desk.create_approval(l, "Details attached", "Email", "FF-RUN-3")
		r4 = desk.decide_approval(a4["name"], "Approved")
		self.assertEqual(r4["status"], "Failed")
		self.assertIn("no email", r4["reject_reason"])

	def test_enquiry_fields_and_temperature_filter(self):
		l = self.lead(titan_enquiry_message="Need 40 flanges", titan_source_ref="IM-123", lead_temperature="Warm", mobile_no="9800000003")
		frappe.set_user(self.manager)
		c = desk.get_conversation(l)
		self.assertEqual(c["lead"]["titan_enquiry_message"], "Need 40 flanges")
		self.assertEqual(c["lead"]["titan_source_ref"], "IM-123")
		names = [x.name for x in desk.get_inbox("All", None, "Warm")]
		self.assertIn(l, names)
		self.assertNotIn(l, [x.name for x in desk.get_inbox("All", None, "Hot")])

	def test_product_knowledge_permissions(self):
		frappe.set_user(self.sales)
		self.assertRaises(frappe.PermissionError, desk.save_product_knowledge, "Q", "A")
		frappe.set_user(self.manager)
		row = desk.save_product_knowledge("Do you supply 3.1 certificates?", "Yes, EN 10204 3.1 on request.", "Flange")
		self.assertTrue(any(r.name == row["name"] for r in desk.get_product_knowledge("Flange")))
		self.assertTrue(desk.delete_product_knowledge(row["name"]))

	def test_today_daily(self):
		frappe.set_user(self.sales)
		t = desk.get_today()
		self.assertEqual(len(t["daily"]), 7)
		self.assertIn("hot_calls", t["daily"][0])

	def test_today_daily_matches_weekly_goals(self):
		"""I10: each metric has one definition; the days add up to the weekly goal."""
		self.settings(whatsapp_mode="Simulated")
		frappe.set_user(self.manager)
		before = {g["label"]: g["done"] for g in desk.get_today()["goals"]}
		l = self.lead(mobile_no="9800000011", lead_temperature="Hot")
		desk.simulate_incoming(l, "need flanges")          # first message: not an answer to a follow-up
		desk.send_reply(l, "Which size?", "WhatsApp")
		desk.simulate_incoming(l, "DN 50")                 # answers our message
		desk.simulate_incoming(l, "and PN16")              # second reply in a row: not counted again
		tpl = frappe.get_all("Titan Spec Template", filters={"enabled": 1}, pluck="name")[0]
		fields = frappe.get_all("Titan Spec Field", filters={"parent": tpl}, fields=["fieldname"], pluck="fieldname")
		desk.update_spec(l, tpl, {f: "x" for f in fields})
		desk.update_spec(l, tpl, {fields[0]: "y"})         # still complete: no second event
		self.assertEqual(frappe.db.count("Titan Desk Event", {"lead": l, "event": "Follow-up answered"}), 1)
		self.assertEqual(frappe.db.count("Titan Desk Event", {"lead": l, "event": "Spec complete"}), 1)
		t = desk.get_today()
		after = {g["label"]: g["done"] for g in t["goals"]}
		self.assertEqual(after["Specs fully captured"] - before["Specs fully captured"], 1)
		self.assertEqual(after["Follow-ups answered"] - before["Follow-ups answered"], 1)
		days = [d for d in t["daily"] if d["hot_calls"] is not None]
		self.assertEqual(sum(d["specs_complete"] for d in days), after["Specs fully captured"])
		self.assertEqual(sum(d["followups_answered"] for d in days), after["Follow-ups answered"])
		self.assertEqual(sum(d["hot_calls"] for d in days), after["Hot leads called"])

	def test_contact_numbers_get_country_code(self):
		c = frappe.get_doc({"doctype": "Contact", "first_name": "Phone Check",
			"phone_nos": [{"phone": "09588625216", "is_primary_mobile_no": 1}, {"phone": "+1 415 555 0100", "is_primary_phone": 1}]}).insert(ignore_permissions=True)
		self.assertEqual([r.phone for r in c.phone_nos], ["+919588625216", "+14155550100"])
		self.assertEqual(c.mobile_no, "+919588625216")
		# Existing contacts saved before this release are fixed by the patch.
		frappe.db.set_value("Contact Phone", c.phone_nos[0].name, "phone", "9764692533")
		frappe.db.set_value("Contact", c.name, "mobile_no", "9764692533")
		from titan_desk.patches import normalise_contact_phones
		normalise_contact_phones.execute()
		self.assertEqual(frappe.db.get_value("Contact Phone", c.phone_nos[0].name, "phone"), "+919764692533")
		self.assertEqual(frappe.db.get_value("Contact", c.name, "mobile_no"), "+919764692533")

	def test_whatsapp_send_needs_country_code(self):
		self.settings(whatsapp_mode="Simulated")
		l = self.lead(mobile_no="9800000021")
		desk.simulate_incoming(l, "hi")
		frappe.db.set_value("CRM Lead", l, "mobile_no", "9800000021")  # old data without country code
		desk.send_reply(l, "Thanks", "WhatsApp")
		self.assertEqual(frappe.db.get_value("CRM Lead", l, "mobile_no"), "+919800000021")
		self.assertEqual(frappe.get_all("WhatsApp Message", filters={"reference_name": l, "type": "Outgoing"}, pluck="to"), ["+919800000021"])
		frappe.db.set_value("CRM Lead", l, "mobile_no", "12345")
		self.assertRaises(frappe.ValidationError, desk.send_reply, l, "Thanks", "WhatsApp")

	def test_new_lead_status_set_before_insert_and_sources_not_refilled(self):
		from titan_desk.install import ensure_defaults
		doc = frappe.get_doc({"doctype": "CRM Lead", "first_name": "S", "source": None}).insert(ignore_permissions=True)
		self.assertEqual(doc.titan_ai_status, "Paused")  # already right in the insert response
		s = self.settings()
		saved = [r.lead_source for r in s.automation_sources]
		s.set("automation_sources", [])
		s.save()
		ensure_defaults()
		self.assertEqual(frappe.get_single("Titan Desk Settings").automation_sources, [])
		s = frappe.get_single("Titan Desk Settings")
		for src in saved:
			s.append("automation_sources", {"lead_source": src})
		s.save()
