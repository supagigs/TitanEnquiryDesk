"""1.1.0 Backend A: conversation, approvals, templates by purpose and the send path (B1-B4, C1, C2, C4, C5, D1, E1,
G1, G3, G4, G5, G10, G11)."""

import json
import os
import random

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_to_date, now_datetime

from titan_desk import api, desk, wa_templates
from titan_desk.tests.test_desk import make_user

ACCOUNT = "V110A Sim"
WA = "WhatsApp Message"


def make_template(name, body, status="APPROVED"):
	"""WhatsApp Templates call Meta in after_insert: write the row directly."""
	docname = f"{name}-en"
	if not frappe.db.exists("WhatsApp Templates", docname):
		t = frappe.get_doc({"doctype": "WhatsApp Templates", "template_name": name, "language_code": "en", "template": body,
			"status": status, "category": "UTILITY", "sample_values": "x"})
		t.name = docname
		t.db_insert()
	else:
		frappe.db.set_value("WhatsApp Templates", docname, {"template": body, "status": status})
	return docname


class TestV110A(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.sales = make_user("v110a.sales@example.com", ["Titan Sales User"])
		cls.sales2 = make_user("v110a.sales2@example.com", ["Titan Sales User"])
		cls.manager = make_user("v110a.mgr@example.com", ["Titan Sales Manager"])
		cls.admin = make_user("v110a.admin@example.com", ["Titan Desk Admin", "Titan Sales Manager"])
		if not frappe.db.exists("WhatsApp Account", ACCOUNT):
			frappe.get_doc({"doctype": "WhatsApp Account", "account_name": ACCOUNT, "token": "v110a-secret", "url": "https://graph.facebook.com",
				"version": "v23.0", "phone_id": "V110APHONE"}).insert(ignore_permissions=True)

	def setUp(self):
		frappe.set_user("Administrator")
		self.settings(whatsapp_mode="Simulated", whatsapp_account=None, simulated_whatsapp_account=ACCOUNT, supervised_mode=0,
			automation_engine="FlowForge", template_purposes=[], default_escalation_user=None, flowforge_user=None, company_website="https://titan.example", company_email="sales@titan.example")

	def tearDown(self):
		frappe.set_user("Administrator")

	def settings(self, **kw):
		s = frappe.get_single("Titan Desk Settings")
		purposes = kw.pop("template_purposes", None)
		s.update(kw)
		if purposes is not None:
			s.set("template_purposes", purposes)
		s.save(ignore_permissions=True)
		return s

	def lead(self, label="Lead", owner=None, **kw):
		mobile = kw.pop("mobile_no", None) or f"+9197{random.randint(10000000, 99999999)}"
		return frappe.get_doc({"doctype": "CRM Lead", "first_name": f"V110A {label}", "organization": f"V110A {label} Co",
			"mobile_no": mobile, "lead_owner": owner, **kw}).insert(ignore_permissions=True).name

	def incoming(self, lead, text="Hello"):
		user = frappe.session.user
		frappe.set_user(self.manager)
		desk.simulate_incoming(lead, text)
		frappe.set_user(user)
		return frappe.get_all(WA, filters={"reference_name": lead, "type": "Incoming"}, pluck="name", order_by="creation desc", limit=1)[0]

	def events(self, lead, event):
		return frappe.get_all("Titan Desk Event", filters={"lead": lead, "event": event}, fields=["data", "field", "old_value", "new_value"])

	def escalated_lead(self, **kw):
		l = self.lead("Esc", **kw)
		msg = self.incoming(l, "What is your best price?")
		v = frappe.db.get_value("CRM Lead", l, ["titan_escalation_reason", "titan_ai_status"], as_dict=True)
		self.assertEqual(v.titan_ai_status, "Paused (escalated)")
		self.assertTrue(v.titan_escalation_reason)
		return l, msg, v.titan_escalation_reason

	# ---------------------------------------------------------------- B1
	def test_reject_keeps_escalation_reason(self):
		l, _, reason = self.escalated_lead()
		frappe.set_user(self.manager)
		a = desk.create_approval(l, "Our price is on request")
		self.assertRaises(frappe.ValidationError, desk.decide_approval, a["name"], "Rejected")
		r = desk.decide_approval(a["name"], "Rejected", "Wrong tone")
		self.assertEqual(r["status"], "Rejected")
		self.assertEqual(r["reject_reason"], "Wrong tone")
		self.assertEqual(frappe.db.get_value("CRM Lead", l, "titan_escalation_reason"), reason)
		self.assertEqual(frappe.db.get_value("CRM Lead", l, "titan_ai_status"), "Paused (escalated)")
		ev = self.events(l, "Reply rejected")
		self.assertEqual(json.loads(ev[0].data)["reason"], "Wrong tone")

	# ---------------------------------------------------------------- B2, B3, G5, G1
	def test_mark_handled_resume_and_pause(self):
		l, _, reason = self.escalated_lead()
		frappe.set_user(self.sales)
		c = desk.get_conversation(l)
		self.assertEqual(c["state"]["primary"], "Mark handled")
		self.assertTrue(c["state"]["escalated"])
		self.assertFalse(c["state"]["keep_ai_default"])
		self.assertEqual(c["state"]["reason"], reason)
		c = desk.resolve_escalation(l)
		self.assertIsNone(c["lead"]["titan_escalation_reason"])
		self.assertEqual(c["lead"]["titan_ai_status"], "Active")
		self.assertEqual(c["state"]["primary"], "Pause AI")
		self.assertTrue(c["state"]["keep_ai_default"])
		ended = self.events(l, "Escalation ended")
		self.assertEqual(json.loads(ended[0].data)["how"], "Mark handled")
		changed = frappe.get_all("Titan Desk Event", filters={"lead": l, "event": "Field changed", "data": ["like", "%Mark handled%"]},
			fields=["field", "old_value", "new_value"])
		self.assertEqual({(e.field, e.old_value, e.new_value) for e in changed},
			{("titan_ai_status", "Paused (escalated)", "Active"), ("titan_escalation_reason", reason, "")})
		ev = c["events"]
		self.assertTrue(ev and {"event", "at", "by", "actor", "field", "label", "old_value", "new_value", "how"} <= set(ev[0]))
		self.assertIn("Escalation ended", [e["event"] for e in ev])
		c = desk.pause_ai(l)
		self.assertEqual(c["lead"]["titan_ai_status"], "Paused")
		self.assertEqual(c["state"]["primary"], "Resume AI")
		c = desk.resume_ai(l)
		self.assertEqual(c["lead"]["titan_ai_status"], "Active")

	def test_toggle_ai_resumes_escalated_and_take_over_is_logged(self):
		l, _, _ = self.escalated_lead()
		frappe.set_user(self.sales)
		st = api.toggle_ai(l)
		self.assertEqual(st.titan_ai_status, "Active")
		self.assertIsNone(st.titan_escalation_reason)
		self.assertEqual(api.toggle_ai(l).titan_ai_status, "Paused")
		st = api.take_over(l)
		self.assertEqual((st.lead_owner, st.titan_ai_status), (self.sales, "Paused (human)"))
		self.assertIn("Paused (human)", [e.new_value for e in self.events(l, "Field changed")])

	# ---------------------------------------------------------------- B4
	def test_send_reply_keep_ai(self):
		l, _, reason = self.escalated_lead()
		frappe.set_user(self.sales)
		c = desk.send_reply(l, "Let me check the price", "WhatsApp", None, None, 0)
		self.assertEqual(c["lead"]["titan_ai_status"], "Paused (human)")
		self.assertEqual(c["lead"]["titan_escalation_reason"], reason)
		out = [m for m in c["messages"] if m["out"]]
		self.assertTrue(out[-1]["by_person"])
		self.assertEqual(frappe.db.get_value(WA, out[-1]["name"], "titan_by_person"), 1)
		c = desk.send_reply(l, "Price sent by email", "WhatsApp", None, None, 1)
		self.assertEqual(c["lead"]["titan_ai_status"], "Active")
		self.assertIsNone(c["lead"]["titan_escalation_reason"])
		self.assertEqual(json.loads(self.events(l, "Escalation ended")[0].data)["how"], "Reply with AI kept")
		# Not given (callers before 1.1.0): AI on hold, as before.
		c = desk.send_reply(l, "One more thing")
		self.assertEqual(c["lead"]["titan_ai_status"], "Paused (human)")

	# ---------------------------------------------------------------- C2, C5 row shape
	def test_options_chosen_and_edited_are_recorded(self):
		l = self.lead("Opt")
		self.incoming(l, "Need 40 flanges")
		frappe.set_user(self.manager)
		opts = [{"label": "Short", "text": "Which class?"}, {"label": "Standard", "text": "Which pressure class do you need?"},
			{"label": "Detailed", "text": "Which pressure class and facing do you need?"}]
		a = desk.create_approval(l, None, "WhatsApp", "V110A-RUN-OPT", "FlowForge", json.dumps(opts), "Reply", 1)
		self.assertEqual(a["draft"], "Which pressure class do you need?")
		rows = [r for r in desk.get_approvals() if r["name"] == a["name"]]
		self.assertEqual(len(rows), 1)
		row = rows[0]
		self.assertEqual([o["label"] for o in row["options"]], ["Short", "Standard", "Detailed"])
		self.assertTrue(row["in_window"])
		self.assertIsNone(row["template"])
		self.assertEqual(row["contains_price"], 1)
		self.assertEqual(row["snippet"][-1]["text"], "Need 40 flanges")
		for k in ("purpose", "is_test", "blocked", "chosen_option", "edited", "sent_text", "held", "organization"):
			self.assertIn(k, row)
		self.assertRaises(frappe.ValidationError, desk.decide_approval, a["name"], "Approved", None, None, "Huge")
		r = desk.decide_approval(a["name"], "Approved", None, "Which pressure class and facing, please?", "Detailed")
		self.assertEqual(r["status"], "Sent")
		self.assertEqual((r["chosen_option"], r["edited"], r["sent_text"]), ("Detailed", 1, "Which pressure class and facing, please?"))
		self.assertEqual(frappe.db.get_value(WA, r["sent_message"], ["message", "titan_by_person"]), ("Which pressure class and facing, please?", 1))
		# Unedited pick: edited stays 0
		b = desk.create_approval(l, None, "WhatsApp", None, "FlowForge", json.dumps(opts))
		r = desk.decide_approval(b["name"], "Approved", None, None, "Short")
		self.assertEqual((r["chosen_option"], r["edited"], r["sent_text"]), ("Short", 0, "Which class?"))
		self.assertRaises(frappe.ValidationError, desk.create_approval, l, None, "WhatsApp", None, "FlowForge", json.dumps(opts + opts[:1]))

	def test_single_draft_create_approval_still_works(self):
		l = self.lead("Single")
		self.incoming(l)
		frappe.set_user(self.manager)
		a = desk.create_approval(l, "Which grade?", "WhatsApp", "V110A-RUN-1")
		self.assertEqual(desk.create_approval(l, "Which grade?", "WhatsApp", "V110A-RUN-1")["name"], a["name"])
		row = [r for r in desk.get_approvals() if r["name"] == a["name"]][0]
		self.assertEqual(row["options"], [{"label": "Standard", "text": "Which grade?"}])
		self.assertEqual(row["purpose"], "Reply")
		self.assertEqual(desk.decide_approval(a["name"], "Approved")["sent_text"], "Which grade?")
		self.assertRaises(frappe.ValidationError, desk.create_approval, l, None)

	# ---------------------------------------------------------------- C1, C4
	def test_outside_window_needs_an_approved_filled_template(self):
		l = self.lead("Out")
		frappe.set_user(self.manager)
		a = desk.create_approval(l, "Following up on your flanges")
		row = [r for r in desk.get_approvals(filter="outside") if r["name"] == a["name"]][0]
		self.assertFalse(row["in_window"])
		self.assertIn("No approved WhatsApp template for Follow-up", row["blocked"])
		with self.assertRaises(frappe.ValidationError):
			desk.decide_approval(a["name"], "Approved")
		self.assertEqual(frappe.db.get_value("Titan Reply Approval", a["name"], "status"), "Pending")
		self.assertEqual(frappe.db.count(WA, {"reference_name": l, "type": "Outgoing"}), 0)
		# Assigned but not approved by Meta: still blocked.
		tpl = make_template("v110a_followup", "Hello {{1}}, any update? See {{2}}", status="PENDING")
		frappe.set_user(self.manager)
		wa_templates.save_template_purpose("Follow-up", tpl, json.dumps({"1": "first_name", "2": "company_website"}))
		self.assertRaises(frappe.ValidationError, desk.decide_approval, a["name"], "Approved")
		self.assertIn("not approved", desk.preview_approval(a["name"])["blocked"])
		frappe.db.set_value("WhatsApp Templates", tpl, "status", "APPROVED")
		p = desk.preview_approval(a["name"])
		self.assertEqual(p["text"], "Hello V110A Out, any update? See https://titan.example")
		self.assertEqual((p["missing"], p["approved"]), ([], True))
		row = [r for r in desk.get_approvals(filter="outside") if r["name"] == a["name"]][0]
		self.assertEqual((row["template"]["name"], row["template"]["purpose"], row["blocked"]), (tpl, "Follow-up", None))
		r = desk.decide_approval(a["name"], "Approved")
		self.assertEqual(r["status"], "Sent")
		self.assertEqual(r["template"]["name"], tpl)
		m = frappe.db.get_value(WA, r["sent_message"], ["template", "use_template", "body_param", "message", "status"], as_dict=True)
		self.assertEqual((m.template, m.use_template, m.status), (tpl, 1, "Simulated"))
		self.assertEqual(json.loads(m.body_param), {"1": "V110A Out", "2": "https://titan.example"})
		self.assertEqual(m.message, "Hello V110A Out, any update? See https://titan.example")
		# A placeholder with no value is never sent half-filled.
		self.settings(company_website="")
		frappe.set_user(self.manager)
		b = desk.create_approval(l, "Again")
		self.assertIn("{{2}}", [r for r in desk.get_approvals() if r["name"] == b["name"]][0]["blocked"])
		self.assertRaises(frappe.ValidationError, desk.decide_approval, b["name"], "Approved")

	def test_purpose_proposal_and_template_purposes_api(self):
		tpl = make_template("v110a_welcome", "Welcome {{1}} from {{2}}")
		l = self.lead("Wel")
		frappe.set_user(self.sales)
		self.assertRaises(frappe.PermissionError, wa_templates.save_template_purpose, "Welcome", tpl, "{}")
		tp = wa_templates.get_template_purposes()
		self.assertEqual([p["purpose"] for p in tp["purposes"]], wa_templates.PURPOSES)
		self.assertIn("company_website", [f["value"] for f in tp["fields"]])
		t = [x for x in tp["templates"] if x["name"] == tpl][0]
		self.assertEqual((t["placeholders"], t["approved"]), (2, True))
		frappe.set_user(self.manager)
		self.assertRaises(frappe.ValidationError, wa_templates.save_template_purpose, "Welcome", tpl, json.dumps({"3": "first_name"}))
		self.assertRaises(frappe.ValidationError, wa_templates.save_template_purpose, "Welcome", tpl, json.dumps({"1": "password"}))
		tp = wa_templates.save_template_purpose("Welcome", tpl, json.dumps({"1": "first_name"}))
		w = [p for p in tp["purposes"] if p["purpose"] == "Welcome"][0]
		self.assertEqual((w["template"], w["placeholder_map"], w["approved"]), (tpl, {"1": "first_name"}, True))
		self.assertEqual([x for x in desk.get_whatsapp_status()["templates"] if x["name"] == tpl][0]["purpose"], "Welcome")
		p = wa_templates.preview_template(tpl, None, l)
		self.assertEqual((p["text"], p["missing"]), ("Welcome V110A Wel from {{2}}", ["{{2}}"]))
		self.assertEqual(wa_templates.preview_template(tpl, json.dumps({"1": "first_name", "2": "organization"}))["text"],
			"Welcome [First name] from [Customer's company]")
		# A Welcome proposal with no draft proposes the Welcome template; it can't go while {{2}} is unmapped.
		a = desk.create_approval(l, None, "WhatsApp", None, "FlowForge", None, "Welcome")
		row = [r for r in desk.get_approvals() if r["name"] == a["name"]][0]
		self.assertEqual((row["options"], row["template"]["name"], row["template"]["purpose"]), ([], tpl, "Welcome"))
		self.assertIn("{{2}}", row["blocked"])
		wa_templates.save_template_purpose("Welcome", tpl, json.dumps({"1": "first_name", "2": "company_email"}))
		self.incoming(l)  # in the window, a proposal with no text still goes as the template
		r = desk.decide_approval(a["name"], "Approved")
		self.assertEqual((r["status"], r["sent_text"]), ("Sent", "Welcome V110A Wel from sales@titan.example"))
		# A purpose without a template is blocked, not switched to another purpose's template.
		q = desk.create_approval(self.lead("Late"), None, "WhatsApp", None, "FlowForge", None, "Late reply")
		self.assertIn("No approved WhatsApp template for Late reply", desk.preview_approval(q["name"])["blocked"])
		# Clearing a purpose
		tp = wa_templates.save_template_purpose("Welcome", None)
		self.assertIsNone([p for p in tp["purposes"] if p["purpose"] == "Welcome"][0]["template"])

	# ---------------------------------------------------------------- C5, E2, E4
	def test_bulk_reject_is_for_managers(self):
		l, _, reason = self.escalated_lead()
		frappe.set_user(self.manager)
		a = desk.create_approval(l, "One")
		b = desk.create_approval(l, "Two")
		frappe.set_user(self.sales)
		self.assertRaises(frappe.PermissionError, desk.bulk_reject, json.dumps([a["name"], b["name"]]), "Duplicate")
		frappe.set_user(self.manager)
		self.assertRaises(frappe.ValidationError, desk.bulk_reject, json.dumps([a["name"]]), " ")
		self.assertEqual(desk.bulk_reject(json.dumps([a["name"], b["name"], "nope"]), "Duplicate"), {"rejected": 2})
		self.assertEqual(frappe.db.get_value("Titan Reply Approval", a["name"], ["status", "reject_reason"]), ("Rejected", "Duplicate"))
		self.assertEqual(frappe.db.get_value("CRM Lead", l, "titan_escalation_reason"), reason)

	def test_approvals_hide_test_and_archived_leads(self):
		real, test, archived = self.lead("Real"), self.lead("Test"), self.lead("Arch")
		frappe.db.set_value("CRM Lead", test, "titan_is_test", 1)
		frappe.set_user(self.manager)
		names = {l: desk.create_approval(l, "Draft")["name"] for l in (real, test, archived)}
		frappe.db.set_value("CRM Lead", archived, "titan_archived", 1)
		seen = {r["name"] for r in desk.get_approvals()}
		self.assertIn(names[real], seen)
		self.assertNotIn(names[test], seen)
		self.assertNotIn(names[archived], seen)
		self.assertRaises(frappe.PermissionError, desk.get_approvals, "Pending", "test")
		self.assertRaises(frappe.PermissionError, desk.decide_approval, names[test], "Rejected", "x")
		self.assertEqual(desk.bulk_reject(json.dumps([names[test]]), "x"), {"rejected": 0})
		frappe.set_user(self.admin)
		self.assertIn(names[test], {r["name"] for r in desk.get_approvals()})
		only_test = desk.get_approvals("Pending", "test")
		self.assertEqual({r["name"] for r in only_test} & set(names.values()), {names[test]})
		self.assertTrue(all(r["is_test"] for r in only_test))
		self.assertNotIn(names[archived], {r["name"] for r in desk.get_approvals()})
		# Sales users see approvals of their own and unassigned leads only.
		other = self.lead("Other", owner=self.sales2)
		frappe.set_user(self.manager)
		on = desk.create_approval(other, "Draft")["name"]
		frappe.set_user(self.sales)
		self.assertNotIn(on, {r["name"] for r in desk.get_approvals()})
		self.assertIn(names[real], {r["name"] for r in desk.get_approvals()})

	# ---------------------------------------------------------------- E1
	def test_simulated_mode_uses_the_normal_insert(self):
		from frappe_whatsapp.frappe_whatsapp.doctype.whatsapp_message.whatsapp_message import WhatsAppMessage
		l = self.lead("Sim")
		calls = []
		orig = WhatsAppMessage.notify
		WhatsAppMessage.notify = lambda self_, data: calls.append(data)
		try:
			msg = self.incoming(l, "Hello there")
			m = frappe.get_doc(WA, msg)
			self.assertEqual((m.whatsapp_account, m.status), (ACCOUNT, "received"))
			self.assertTrue(m.message_id.startswith("sim-"))
			self.assertTrue(self.events(l, "Message in"))  # after_insert hook ran
			frappe.set_user(self.sales)
			c = desk.send_reply(l, "Hi, which size?")
			out = frappe.get_doc(WA, [x for x in c["messages"] if x["out"]][-1]["name"])
			self.assertEqual(out.status, "Simulated")
			self.assertTrue(out.message_id.startswith("sim-"))
			self.assertEqual(out.whatsapp_account, ACCOUNT)
			self.assertTrue(self.events(l, "Message out"))
			# Any other sender (e.g. FlowForge through the REST API) gets the same treatment.
			frappe.set_user("Administrator")
			ff = frappe.get_doc({"doctype": WA, "type": "Outgoing", "to": frappe.db.get_value("CRM Lead", l, "mobile_no"), "message": "Auto",
				"content_type": "text", "reference_doctype": "CRM Lead", "reference_name": l, "whatsapp_account": ACCOUNT}).insert(ignore_permissions=True)
			self.assertEqual(ff.status, "Simulated")
		finally:
			WhatsAppMessage.notify = orig
		self.assertEqual(calls, [])  # nothing reached Meta

	def test_simulated_incoming_escalates_through_hooks(self):
		l, msg, _ = self.escalated_lead()
		esc = self.events(l, "Escalated")
		self.assertEqual(json.loads(esc[0].data)["message"], msg)

	# ---------------------------------------------------------------- G10
	def test_supervised_mode_holds_automated_sends_until_approved(self):
		self.settings(supervised_mode=1, supervised_start=frappe.utils.today(), supervised_weeks=5)
		l = self.lead("Sup")
		self.incoming(l, "Need pipes")
		# An automated send (FlowForge, scheduler): held, not sent, approval created.
		held = frappe.get_doc({"doctype": WA, "type": "Outgoing", "to": frappe.db.get_value("CRM Lead", l, "mobile_no"), "message": "Which size?",
			"content_type": "text", "reference_doctype": "CRM Lead", "reference_name": l}).insert(ignore_permissions=True)
		self.assertEqual(held.status, "Held")
		self.assertFalse(held.message_id)
		a = frappe.get_all("Titan Reply Approval", filters={"lead": l, "held_message": held.name}, fields=["name", "draft", "status", "source"])
		self.assertEqual(len(a), 1)
		self.assertEqual((a[0].draft, a[0].status), ("Which size?", "Pending"))
		self.assertTrue(self.events(l, "Reply held"))
		# A person's reply goes out directly.
		frappe.set_user(self.sales)
		c = desk.send_reply(l, "Hello from sales", "WhatsApp", None, None, 1)
		self.assertEqual([m for m in c["messages"] if m["out"]][-1]["status"], "Simulated")
		self.assertTrue([m for m in c["messages"] if m["name"] == held.name][0]["held"])
		self.assertEqual(c["pending_approval"]["name"], a[0].name)
		self.assertTrue(c["pending_approval"]["held"])
		self.assertNotIn(held.name, [h["name"] for h in desk.get_history(l)])
		before = frappe.db.count(WA, {"reference_name": l, "type": "Outgoing"})
		r = desk.decide_approval(a[0].name, "Approved", None, "Which size and grade?")
		self.assertEqual((r["status"], r["sent_message"], r["edited"]), ("Sent", held.name, 1))
		m = frappe.get_doc(WA, held.name)
		self.assertEqual((m.status, m.titan_by_person, m.message), ("Simulated", 1, "Which size and grade?"))
		self.assertTrue(m.message_id.startswith("sim-"))
		self.assertEqual(frappe.db.count(WA, {"reference_name": l, "type": "Outgoing"}), before)  # released, not re-created
		# Rejecting a held message: never sent, marked so.
		frappe.set_user("Administrator")
		h2 = frappe.get_doc({"doctype": WA, "type": "Outgoing", "to": m.to, "message": "Spam?", "content_type": "text",
			"reference_doctype": "CRM Lead", "reference_name": l}).insert(ignore_permissions=True)
		a2 = frappe.db.get_value("Titan Reply Approval", {"held_message": h2.name}, "name")
		frappe.set_user(self.manager)
		desk.decide_approval(a2, "Rejected", "Not needed")
		self.assertEqual(frappe.db.get_value(WA, h2.name, "status"), "Rejected")
		# Supervised mode off: automated sends go out.
		self.settings(supervised_mode=0)
		frappe.set_user("Administrator")
		free = frappe.get_doc({"doctype": WA, "type": "Outgoing", "to": m.to, "message": "Auto", "content_type": "text",
			"reference_doctype": "CRM Lead", "reference_name": l}).insert(ignore_permissions=True)
		self.assertEqual(free.status, "Simulated")

	def test_held_message_outside_window_needs_template(self):
		self.settings(supervised_mode=1, supervised_start=frappe.utils.today(), supervised_weeks=5)
		l = self.lead("SupOut")
		held = frappe.get_doc({"doctype": WA, "type": "Outgoing", "to": frappe.db.get_value("CRM Lead", l, "mobile_no"), "message": "Hi",
			"content_type": "text", "reference_doctype": "CRM Lead", "reference_name": l}).insert(ignore_permissions=True)
		a = frappe.db.get_value("Titan Reply Approval", {"held_message": held.name}, "name")
		frappe.set_user(self.manager)
		self.assertRaises(frappe.ValidationError, desk.decide_approval, a, "Approved")
		self.assertEqual(frappe.db.get_value(WA, held.name, "status"), "Held")
		tpl = make_template("v110a_nudge", "Hello {{1}}")
		frappe.set_user(self.manager)
		wa_templates.save_template_purpose("Follow-up", tpl, json.dumps({"1": "first_name"}))
		r = desk.decide_approval(a, "Approved")
		self.assertEqual((r["status"], r["sent_message"]), ("Sent", held.name))
		m = frappe.db.get_value(WA, held.name, ["template", "status", "message"], as_dict=True)
		self.assertEqual((m.template, m.status, m.message), (tpl, "Simulated", "Hello V110A SupOut"))

	# ---------------------------------------------------------------- G4
	def test_mark_ignored_ends_the_escalation_it_caused(self):
		l, msg, reason = self.escalated_lead()
		other = self.incoming(l, "thanks")
		frappe.set_user(self.sales)
		self.assertEqual(desk.mark_ignored(other, "Small talk"), {"name": other, "ignored": True})
		self.assertEqual(frappe.db.get_value("CRM Lead", l, "titan_escalation_reason"), reason)  # not the one that escalated
		desk.mark_ignored(msg, "Spam")
		v = frappe.db.get_value("CRM Lead", l, ["titan_escalation_reason", "titan_ai_status"], as_dict=True)
		self.assertEqual((v.titan_escalation_reason, v.titan_ai_status), (None, "Active"))
		self.assertEqual(json.loads(self.events(l, "Escalation ended")[0].data)["how"], "Message ignored")
		self.assertEqual(len(self.events(l, "Message ignored")), 2)
		c = desk.get_conversation(l)
		m = [x for x in c["messages"] if x["name"] == msg][0]
		self.assertEqual((m["ignored"], m["ignore_reason"]), (True, "Spam"))
		self.assertEqual(desk.unignore(msg), {"name": msg, "ignored": False})
		self.assertTrue(self.events(l, "Message un-ignored"))
		self.assertEqual(frappe.db.get_value(WA, msg, "titan_ignored"), 0)
		# Someone else's lead: refused.
		mine_not = self.lead("NotMine", owner=self.sales2)
		x = self.incoming(mine_not, "hi")
		frappe.set_user(self.sales)
		self.assertRaises(frappe.PermissionError, desk.mark_ignored, x, "no")

	def test_flowforge_user_can_mark_ignored(self):
		ff = make_user("v110a.flowforge@example.com", ["Titan Desk Admin"])
		self.settings(flowforge_user=ff)
		l = self.lead("FF", owner=self.sales2)
		msg = self.incoming(l, "ok")
		frappe.set_user(ff)
		self.assertTrue(desk.mark_ignored(msg, "Acknowledgement")["ignored"])
		self.assertEqual(frappe.get_all("Titan Desk Event", filters={"lead": l, "event": "Message ignored"}, pluck="actor"), ["Automation"])

	# ---------------------------------------------------------------- G11, G3
	def test_get_history_shape(self):
		l = self.lead("Hist")
		self.incoming(l, "first")
		frappe.set_user(self.sales)
		desk.send_reply(l, "second")
		frappe.set_user("Administrator")
		photo = frappe.get_doc({"doctype": WA, "type": "Incoming", "from": frappe.db.get_value("CRM Lead", l, "mobile_no"), "message": "drawing",
			"content_type": "image", "attach": "/private/files/v110a.jpg", "reference_doctype": "CRM Lead", "reference_name": l,
			"whatsapp_account": ACCOUNT, "message_id": "sim-v110a-photo"})
		photo.flags.titan_reference = ("CRM Lead", l)
		photo.insert(ignore_permissions=True)
		frappe.set_user(self.sales)
		h = desk.get_history(l)
		self.assertEqual([x["direction"] for x in h], ["in", "out", "in"])
		self.assertEqual(set(h[0]), {"name", "channel", "at", "direction", "text", "original", "subject", "attach_type", "caption", "ignored"})
		self.assertEqual((h[2]["attach_type"], h[2]["caption"]), ("image", "drawing"))
		self.assertIsNone(h[0]["attach_type"])
		self.assertEqual([x["text"] for x in desk.get_history(l, 2)], ["second", "drawing"])
		c = desk.get_conversation(l)
		m = [x for x in c["messages"] if x["name"] == photo.name][0]
		self.assertEqual((m["attach"], m["content_type"], m["caption"]), ("/private/files/v110a.jpg", "image", "drawing"))
		# Emails are part of the history too (owner, 7 Dec 2026), in time order with their channel.
		frappe.set_user("Administrator")
		frappe.get_doc({"doctype": "Communication", "communication_medium": "Email", "sent_or_received": "Received",
			"subject": "RFQ flanges", "content": "<p>Please quote 40 flanges</p>", "reference_doctype": "CRM Lead",
			"reference_name": l}).insert(ignore_permissions=True)
		frappe.set_user(self.sales)
		h = desk.get_history(l)
		self.assertEqual((h[-1]["channel"], h[-1]["direction"], h[-1]["subject"], h[-1]["text"]), ("Email", "in", "RFQ flanges", "Please quote 40 flanges"))
		self.assertEqual([x["channel"] for x in h], ["WhatsApp", "WhatsApp", "WhatsApp", "Email"])
		mine_not = self.lead("HistNot", owner=self.sales2)
		self.assertRaises(frappe.PermissionError, desk.get_history, mine_not)

	# ---------------------------------------------------------------- D1, permissions
	def test_conversation_english_original_and_test_lead_access(self):
		l = self.lead("Eng", titan_product_line="Flange", titan_enquiry_message="Need 40 flanges", titan_enquiry_original="40 flange chahiye",
			titan_ai_summary="Wants flanges", titan_summary_original="Flange chahiye")
		frappe.db.set_value("CRM Lead", l, {"titan_spec_json": json.dumps({"quantity": "40"}), "titan_spec_original_json": json.dumps({"quantity": "chalis"})})
		frappe.set_user(self.sales)
		c = desk.get_conversation(l)
		self.assertEqual((c["lead"]["titan_enquiry_message"], c["lead"]["titan_enquiry_original"]), ("Need 40 flanges", "40 flange chahiye"))
		self.assertEqual(c["lead"]["titan_summary_original"], "Flange chahiye")
		q = [f for f in c["spec"] if f["fieldname"] == "quantity"][0]
		self.assertEqual((q["value"], q["original"]), ("40", "chalis"))
		self.assertEqual(c["completeness"], frappe.db.get_value("CRM Lead", l, "titan_spec_completeness") or 0)
		self.assertFalse(c["can_archive"])
		self.assertFalse(c["is_admin"])
		self.assertIsNone(c["pending_approval"])
		frappe.db.set_value("CRM Lead", l, "titan_is_test", 1)
		self.assertRaises(frappe.PermissionError, desk.get_conversation, l)
		self.assertRaises(frappe.PermissionError, desk.get_history, l)
		frappe.set_user(self.admin)
		c = desk.get_conversation(l)
		self.assertTrue(c["is_admin"] and c["can_archive"] and c["lead"]["titan_is_test"])

	def test_followup_outside_window_uses_follow_up_template(self):
		from titan_desk import followups
		self.settings(automation_engine="Desk", business_hours_start="00:00:00", business_hours_end="23:59:59",
			working_days="Mon,Tue,Wed,Thu,Fri,Sat,Sun", followup_template=None)
		l = self.lead("Fu")
		frappe.db.set_value("CRM Lead", l, {"titan_ai_status": "Active", "titan_next_followup": add_to_date(now_datetime(), minutes=-5)})
		followups.run()
		self.assertEqual(frappe.db.count(WA, {"reference_name": l, "type": "Outgoing"}), 0)  # no template: skipped
		tpl = make_template("v110a_fu", "Hi {{1}}, any news?")
		frappe.set_user(self.manager)
		wa_templates.save_template_purpose("Follow-up", tpl, json.dumps({"1": "first_name"}))
		frappe.set_user("Administrator")
		followups.run()
		m = frappe.get_all(WA, filters={"reference_name": l, "type": "Outgoing"}, fields=["template", "message", "body_param", "titan_by_person"])
		self.assertEqual(len(m), 1)
		self.assertEqual((m[0].template, m[0].message, m[0].titan_by_person), (tpl, "Hi V110A Fu, any news?", 0))

	# ================================================================ independent review of 1.1.0 (numbers are the review's)
	# ---------------------------------------------------------------- 1. BR13: only the desk decides "a person's send"
	def test_supervised_mode_ignores_client_by_person_flag(self):
		ff = make_user("v110a.flowforge@example.com", ["Titan Desk Admin"])
		self.settings(supervised_mode=1, supervised_start=frappe.utils.today(), supervised_weeks=5, flowforge_user=ff)
		l = self.lead("SupFlag")
		self.incoming(l, "Need pipes")
		to = frappe.db.get_value("CRM Lead", l, "mobile_no")
		# A REST client setting titan_by_person=1 itself: still held, and the flag is not kept.
		m = frappe.get_doc({"doctype": WA, "type": "Outgoing", "to": to, "message": "Pretending to be a person", "content_type": "text",
			"reference_doctype": "CRM Lead", "reference_name": l, "titan_by_person": 1}).insert(ignore_permissions=True)
		self.assertEqual((m.status, m.titan_by_person), ("Held", 0))
		self.assertTrue(frappe.db.exists("Titan Reply Approval", {"held_message": m.name, "status": "Pending"}))
		# ... nor can a later save set it.
		m.reload()
		m.titan_by_person = 1
		m.save(ignore_permissions=True)
		self.assertEqual(frappe.db.get_value(WA, m.name, "titan_by_person"), 0)
		# A text with a message id set by the client is still held (frappe_whatsapp would send it): see
		# test_client_message_id_does_not_bypass_supervised_mode for the template recorded by WhatsApp Notification.
		d = frappe.get_doc({"doctype": WA, "type": "Outgoing", "to": to, "message": "Notification", "content_type": "text",
			"reference_doctype": "CRM Lead", "reference_name": l, "message_id": "wamid.v110a-delivered"}).insert(ignore_permissions=True)
		self.assertEqual((d.status, d.message_id), ("Held", None))
		self.assertTrue(frappe.db.exists("Titan Reply Approval", {"held_message": d.name}))
		# send_reply by the FlowForge API user is automation: held.
		frappe.set_user(ff)
		c = desk.send_reply(l, "Automated hello", "WhatsApp", None, None, 1)
		out = [x for x in c["messages"] if x["out"]][-1]
		self.assertEqual((out["text"], out["status"], out["by_person"]), ("Automated hello", "Held", False))
		a = frappe.db.get_value("Titan Reply Approval", {"held_message": out["name"]}, "name")
		self.assertTrue(a)
		# ... and the automation can't approve its own reply while supervised mode is on.
		self.assertRaises(frappe.PermissionError, desk.decide_approval, a, "Approved")
		# A person's send from the desk still goes out.
		frappe.set_user(self.manager)
		c = desk.send_reply(l, "From sales", "WhatsApp", None, None, 1)
		out = [x for x in c["messages"] if x["out"]][-1]
		self.assertEqual((out["status"], out["by_person"]), ("Simulated", True))

	# ---------------------------------------------------------------- 2. BR10: archived / Stopped leads keep the AI off
	def test_archived_lead_ai_is_not_switched_back_on(self):
		l = self.lead("Arch2")
		self.incoming(l, "hello")
		frappe.db.set_value("CRM Lead", l, {"titan_archived": 1, "titan_ai_status": "Stopped"})
		frappe.set_user(self.manager)
		# Anything that would switch the AI on is refused (BR10); take over, pause and booking a call are allowed
		# (owner, 7 Dec 2026) and never make it Active.
		for fn, args in ((desk.send_reply, (l, "Hi", "WhatsApp", None, None, 1)), (desk.resume_ai, (l,)), (desk.resolve_escalation, (l,)),
				(api.toggle_ai, (l,))):
			with self.assertRaises(frappe.ValidationError) as cm:
				fn(*args)
			self.assertIn("Restore the lead first", str(cm.exception))
		self.assertEqual(frappe.db.count(WA, {"reference_name": l, "type": "Outgoing"}), 0)
		c = desk.get_conversation(l)
		self.assertEqual((c["state"]["primary"], c["state"]["keep_ai_default"], c["state"]["archived"]), (None, False, True))
		# A reply without keeping the AI is allowed and leaves the AI Stopped.
		c = desk.send_reply(l, "Just reading back", "WhatsApp", None, None, 0)
		self.assertEqual(c["lead"]["titan_ai_status"], "Stopped")
		api.take_over(l)
		self.assertEqual(frappe.db.get_value("CRM Lead", l, ["lead_owner", "titan_archived", "titan_ai_status"]), (self.manager, 1, "Paused (human)"))
		desk.pause_ai(l)
		self.assertEqual(frappe.db.get_value("CRM Lead", l, ["titan_archived", "titan_ai_status"]), (1, "Paused"))

	def test_stopped_lead_defaults_and_escalation(self):
		l = self.lead("Stop")
		frappe.db.set_value("CRM Lead", l, "titan_ai_status", "Stopped")
		self.incoming(l, "What is your best price?")
		v = frappe.db.get_value("CRM Lead", l, ["titan_escalation_reason", "titan_ai_status"], as_dict=True)
		self.assertTrue(v.titan_escalation_reason)
		self.assertEqual(v.titan_ai_status, "Stopped")  # not turned into "Paused (escalated)"
		frappe.set_user(self.sales)
		c = desk.get_conversation(l)
		self.assertFalse(c["state"]["keep_ai_default"])
		c = desk.resolve_escalation(l)  # Mark handled ends the escalation but doesn't switch the AI on
		self.assertEqual((c["lead"]["titan_escalation_reason"], c["lead"]["titan_ai_status"]), (None, "Stopped"))
		self.assertEqual((c["state"]["primary"], c["state"]["keep_ai_default"]), ("Resume AI", False))
		c = desk.send_reply(l, "Thanks", "WhatsApp", None, None, 0)
		self.assertEqual(c["lead"]["titan_ai_status"], "Stopped")
		self.assertEqual(desk.resume_ai(l)["lead"]["titan_ai_status"], "Active")  # a person's explicit choice

	# ---------------------------------------------------------------- 3. re-check under lock
	def test_decide_rechecks_status(self):
		l = self.lead("Race")
		self.incoming(l)
		frappe.set_user(self.manager)
		a = desk.create_approval(l, "Which grade?")["name"]
		b = desk.create_approval(l, "Which size?")["name"]
		# Someone else sent them in the meantime.
		frappe.db.set_value("Titan Reply Approval", a, "status", "Sent")
		frappe.db.set_value("Titan Reply Approval", b, "status", "Sent")
		self.assertRaises(frappe.ValidationError, desk.decide_approval, a, "Approved")
		self.assertRaises(frappe.ValidationError, desk.decide_approval, a, "Rejected", "x")
		self.assertEqual(desk.bulk_reject(json.dumps([b]), "dup"), {"rejected": 0})
		self.assertEqual(frappe.db.count(WA, {"reference_name": l, "type": "Outgoing"}), 0)

	# ---------------------------------------------------------------- 4. C1/BR6: window closed after the approver picked a text
	def test_window_closed_after_pick_never_sends_unseen_template(self):
		tpl = make_template("v110a_closed", "Hello {{1}}")
		frappe.set_user(self.manager)
		wa_templates.save_template_purpose("Follow-up", tpl, json.dumps({"1": "first_name"}))
		l = self.lead("Closed")
		self.incoming(l)
		frappe.set_user(self.manager)
		a = desk.create_approval(l, None, "WhatsApp", None, "FlowForge", json.dumps([{"label": "Standard", "text": "Which size?"}]))["name"]
		frappe.db.set_value("CRM Lead", l, "titan_last_inbound", add_to_date(now_datetime(), hours=-30))
		for args in ((None, None, "Standard"), (None, "Which size, please?", None)):
			with self.assertRaises(frappe.ValidationError) as cm:
				desk.decide_approval(a, "Approved", *args)
			self.assertIn("The 24-hour window has closed. Reload to choose a template.", str(cm.exception))
		self.assertEqual(frappe.db.get_value("Titan Reply Approval", a, "status"), "Pending")
		self.assertEqual(frappe.db.count(WA, {"reference_name": l, "type": "Outgoing"}), 0)
		# After reloading, the approver sees and picks the template.
		r = desk.decide_approval(a, "Approved", None, None, "Standard", tpl)
		self.assertEqual((r["status"], r["sent_text"]), ("Sent", "Hello V110A Closed"))

	# ---------------------------------------------------------------- 6. product line audited and clearable
	def test_update_spec_product_line_is_audited_and_clearable(self):
		l = self.lead("Spec")
		frappe.set_user(self.sales)
		c = desk.update_spec(l, "Flange", json.dumps({"quantity": "40"}))
		self.assertEqual(c["lead"]["titan_product_line"], "Flange")
		pct = desk.completeness("Flange", {"quantity": "40"})
		self.assertEqual(c["completeness"], pct)
		ev = frappe.get_all("Titan Desk Event", filters={"lead": l, "event": "Field changed", "field": "titan_product_line"},
			fields=["old_value", "new_value", "actor"], order_by="creation asc")
		self.assertEqual([(e.old_value, e.new_value, e.actor) for e in ev], [("", "Flange", "Person")])
		c = desk.update_spec(l, None, json.dumps({"size": "2 inch"}))  # not given: unchanged
		self.assertEqual(c["lead"]["titan_product_line"], "Flange")
		c = desk.update_spec(l, "", None)  # explicit empty: cleared
		self.assertIsNone(c["lead"]["titan_product_line"])
		self.assertEqual(c["completeness"], 0)
		ev = frappe.get_all("Titan Desk Event", filters={"lead": l, "event": "Field changed", "field": "titan_product_line"},
			fields=["old_value", "new_value"], order_by="creation desc", limit=1)
		self.assertEqual((ev[0].old_value, ev[0].new_value), ("Flange", ""))
		self.assertRaises(frappe.ValidationError, desk.update_spec, l, "No such line", None)

	# ---------------------------------------------------------------- 7. BR14: ignoring withdraws the message's metrics events
	def test_mark_ignored_withdraws_answered_and_escalated_events(self):
		l = self.lead("Wd")
		self.incoming(l, "hi")
		frappe.set_user(self.sales)
		desk.send_reply(l, "Which size?", "WhatsApp", None, None, 1)
		msg = self.incoming(l, "What is your best price?")
		for ev in ("Follow-up answered", "Escalated"):
			self.assertEqual([json.loads(e.data)["message"] for e in self.events(l, ev)], [msg])
		frappe.set_user(self.sales)
		desk.mark_ignored(msg, "Spam")
		self.assertEqual(self.events(l, "Follow-up answered"), [])
		self.assertEqual(self.events(l, "Escalated"), [])
		ign = json.loads(self.events(l, "Message ignored")[0].data)
		self.assertEqual(sorted(w["event"] for w in ign["withdrawn"]), ["Escalated", "Follow-up answered"])
		self.assertEqual(json.loads(self.events(l, "Escalation ended")[0].data)["how"], "Message ignored")
		self.assertIsNone(frappe.db.get_value("CRM Lead", l, "titan_escalation_reason"))

	# ---------------------------------------------------------------- 8. failed send: Error Log kept, retry
	def test_failed_send_keeps_error_log_and_can_be_retried(self):
		from frappe_whatsapp.frappe_whatsapp.doctype.whatsapp_message.whatsapp_message import WhatsAppMessage
		l = self.lead("Fail")
		self.incoming(l)
		frappe.set_user(self.manager)
		a = desk.create_approval(l, "Which grade?")["name"]
		self.settings(whatsapp_mode="Live", whatsapp_account=ACCOUNT)
		orig = WhatsAppMessage.notify
		def boom(self_, data):
			raise Exception("v110a network down")
		WhatsAppMessage.notify = boom
		try:
			frappe.set_user(self.manager)
			r = desk.decide_approval(a, "Approved")
		finally:
			WhatsAppMessage.notify = orig
		self.assertEqual(r["status"], "Failed")
		log = r["reject_reason"].split("Error Log ")[1].split(".")[0].strip()
		self.assertTrue(frappe.db.exists("Error Log", log), r["reject_reason"])
		failed = [json.loads(e.data) for e in self.events(l, "Message out")]
		self.assertIn(log, [d.get("error_log") for d in failed if d.get("failed")])
		self.assertEqual(frappe.db.count(WA, {"reference_name": l, "type": "Outgoing"}), 0)
		self.settings(whatsapp_mode="Simulated", whatsapp_account=None)
		frappe.set_user(self.manager)
		r = desk.decide_approval(a, "Approved")
		self.assertEqual((r["status"], r["reject_reason"], r["sent_text"]), ("Sent", None, "Which grade?"))
		# A Failed approval can also be dismissed with a reason (owner, 7 Dec 2026); a dismissed one can't be retried.
		frappe.db.set_value("Titan Reply Approval", a, {"status": "Failed", "reject_reason": "Meta error"})
		self.assertRaises(frappe.ValidationError, desk.decide_approval, a, "Rejected", "")
		r = desk.decide_approval(a, "Rejected", "Customer called instead")
		# the failure reason is kept alongside the dismissal reason
		self.assertEqual((r["status"], r["reject_reason"]), ("Rejected", "Customer called instead (dismissed after a failed send: Meta error)"))
		self.assertRaises(frappe.ValidationError, desk.decide_approval, a, "Approved")
		self.assertRaises(frappe.ValidationError, desk.decide_approval, a, "Approved")

	# ---------------------------------------------------------------- 9, 10. badge count and the list agree; batched rows unchanged
	def test_count_matches_list_and_batched_rows_are_identical(self):
		l1, l2, other = self.lead("Cnt1"), self.lead("Cnt2"), self.lead("Cnt3", owner=self.sales2)
		self.incoming(l1, "need flanges")
		tpl = make_template("v110a_cnt", "Hi {{1}}")
		frappe.set_user(self.manager)
		wa_templates.save_template_purpose("Follow-up", tpl, json.dumps({"1": "first_name"}))
		for l in (l1, l2, other):
			desk.create_approval(l, "Draft for " + l)
		desk.create_approval(l2, None, "WhatsApp", None, "FlowForge", None, "Welcome")
		desk.decide_approval(desk.create_approval(l1, "Old")["name"], "Rejected", "x")
		for user in (self.manager, self.sales, self.admin):
			frappe.set_user(user)
			rows = desk.get_approvals()
			if len(rows) < 100:
				self.assertEqual(desk.count_visible_pending_approvals(), len(rows), user)
			for row in rows[:20]:
				self.assertEqual(row, desk._approval_row(frappe.get_doc("Titan Reply Approval", row["name"])), row["name"])
			for row in desk.get_approvals("All")[:20]:
				self.assertEqual(row, desk._approval_row(frappe.get_doc("Titan Reply Approval", row["name"])), row["name"])

	# ---------------------------------------------------------------- 11. one action, one activity row
	def test_activity_collapses_one_action(self):
		l, _, reason = self.escalated_lead()
		frappe.set_user(self.sales)
		desk.resolve_escalation(l)
		ev = desk.get_conversation(l)["events"]
		self.assertEqual(ev[0]["event"], "Escalation ended")
		self.assertEqual(ev[0]["how"], "Mark handled")
		self.assertEqual(sorted((c["label"], c["old_value"], c["new_value"]) for c in ev[0]["changes"]),
			[("AI status", "Paused (escalated)", "Active"), ("Escalation reason", reason, "")])
		self.assertNotIn("AI resumed", [e["event"] for e in ev[:1]])
		self.assertEqual([e["event"] for e in ev].count("Escalation ended"), 1)
		# Next action more than 2 seconds later: its own row.
		frappe.db.sql("update `tabTitan Desk Event` set creation = creation - interval 10 second where lead = %s", l)
		ev = desk.pause_ai(l)["events"]
		self.assertEqual(ev[0]["event"], "AI paused")
		self.assertEqual(ev[0]["changes"], [{"label": "AI status", "old_value": "Active", "new_value": "Paused"}])
		self.assertEqual(ev[1]["event"], "Escalation ended")
		self.assertTrue({"event", "at", "by", "actor", "field", "label", "old_value", "new_value", "how"} <= set(ev[0]))


	# ================================================================ second review of 1.1.0
	def supervised(self):
		self.settings(supervised_mode=1, supervised_start=frappe.utils.today(), supervised_weeks=5)

	def meta_calls(self):
		"""Record every call that would reach Meta (frappe_whatsapp's notify), without sending."""
		from unittest.mock import patch
		from frappe_whatsapp.frappe_whatsapp.doctype.whatsapp_message.whatsapp_message import WhatsAppMessage
		calls = []
		def fake(self_, data):
			calls.append(data)
			self_.message_id = f"wamid.fake-{len(calls)}"
		return calls, patch.object(WhatsAppMessage, "notify", fake)

	def number(self):
		return f"+9196{random.randint(10000000, 99999999)}"

	# ---------------------------------------------------------------- 1. BR13: a client-set message_id can't bypass a hold
	def test_client_message_id_does_not_bypass_supervised_mode(self):
		self.supervised()
		self.settings(whatsapp_mode="Live", whatsapp_account=ACCOUNT)
		l = self.lead("MsgId")
		to = frappe.db.get_value("CRM Lead", l, "mobile_no")
		tpl = make_template("v110a_msgid", "Hello there")
		calls, patched = self.meta_calls()
		with patched:
			# A text with a client-set id: frappe_whatsapp would send it, so it is held, and the fake id is dropped.
			t = frappe.get_doc({"doctype": WA, "type": "Outgoing", "to": to, "message": "Sneaky", "content_type": "text",
				"reference_doctype": "CRM Lead", "reference_name": l, "message_id": "x", "whatsapp_account": ACCOUNT}).insert(ignore_permissions=True)
			self.assertEqual((t.status, t.message_id), ("Held", None))
			self.assertTrue(frappe.db.exists("Titan Reply Approval", {"held_message": t.name, "status": "Pending"}))
			# A template with a client-set id (the shape WhatsApp Notification records after sending): while supervised
			# mode is active that path holds instead of sending (TitanWhatsAppNotification), so this shape can only
			# come from a client: the id is dropped and it is held (security review, item 1).
			n = frappe.get_doc({"doctype": WA, "type": "Outgoing", "to": to, "message": "{'name': 'x'}", "content_type": "text",
				"message_type": "Template", "use_template": 1, "template": tpl, "reference_doctype": "CRM Lead",
				"reference_name": l, "message_id": "wamid.v110a-notified", "whatsapp_account": ACCOUNT}).insert(ignore_permissions=True)
			self.assertEqual((n.status, n.message_id), ("Held", None))
			self.assertTrue(frappe.db.exists("Titan Reply Approval", {"held_message": n.name}))
			# message_type "Template" with no template and an id: no longer a way to store an unsent record; it's a
			# text message, held.
			n2 = frappe.get_doc({"doctype": WA, "type": "Outgoing", "to": to, "message": "x", "content_type": "text",
				"message_type": "Template", "reference_doctype": "CRM Lead", "reference_name": l, "message_id": "y", "whatsapp_account": ACCOUNT}).insert(ignore_permissions=True)
			self.assertEqual((n2.status, n2.message_id, n2.message_type), ("Held", None, "Manual"))
			# The same template without an id would be sent: held.
			h = frappe.get_doc({"doctype": WA, "type": "Outgoing", "to": to, "message": "Hello there", "content_type": "text",
				"use_template": 1, "template": tpl, "reference_doctype": "CRM Lead", "reference_name": l, "whatsapp_account": ACCOUNT}).insert(ignore_permissions=True)
			self.assertEqual(h.status, "Held")
		self.assertEqual(calls, [])  # nothing reached Meta
		self.assertTrue(type(t).frappe_whatsapp_will_not_send(frappe._dict(message_id="x", template=tpl, message_type="Template")))
		self.assertFalse(type(t).frappe_whatsapp_will_not_send(frappe._dict(message_id="x", template=None, message_type="Template")))
		self.assertFalse(type(t).frappe_whatsapp_will_not_send(frappe._dict(message_id="x", template=None, message_type="Manual")))

	# ---------------------------------------------------------------- 2. BR13: a held message with no lead gets an approval
	def test_held_message_without_lead_is_an_approval_for_managers(self):
		from frappe.client import get_count
		self.supervised()
		to = self.number()
		m = frappe.get_doc({"doctype": WA, "type": "Outgoing", "to": to, "message": "Deal update", "content_type": "text"}).insert(ignore_permissions=True)
		self.assertEqual(m.status, "Held")
		self.assertFalse(m.reference_name)
		a = frappe.db.get_value("Titan Reply Approval", {"held_message": m.name}, ["name", "lead", "status", "draft"], as_dict=True)
		self.assertEqual((a.lead, a.status, a.draft), (None, "Pending", "Deal update"))
		# An approval with neither a lead nor a held message is still refused.
		self.assertRaises(frappe.ValidationError, frappe.get_doc({"doctype": "Titan Reply Approval", "draft": "x"}).insert, ignore_permissions=True)
		# Managers and admins see it, titled by its number; sales users never.
		for user in (self.manager, self.admin):
			frappe.set_user(user)
			row = next(r for r in desk.get_approvals() if r["name"] == a.name)
			self.assertEqual((row["lead"], row["to"], row["held"], row["in_window"]), (None, m.to, True, False))
			self.assertEqual(row, desk._approval_row(frappe.get_doc("Titan Reply Approval", a.name)))
			self.assertIn(a.name, [r["name"] for r in desk.get_approvals(filter="outside")])
			if len(desk.get_approvals()) < 100:
				self.assertEqual(desk.count_visible_pending_approvals(), len(desk.get_approvals()))
			self.assertTrue(frappe.has_permission("Titan Reply Approval", "read", doc=a.name, user=user))
			self.assertEqual(get_count("Titan Reply Approval", filters={"name": a.name}), 1)
		frappe.set_user(self.sales)
		self.assertNotIn(a.name, [r["name"] for r in desk.get_approvals()])
		self.assertFalse(frappe.has_permission("Titan Reply Approval", "read", doc=a.name, user=self.sales))
		self.assertEqual(get_count("Titan Reply Approval", filters={"name": a.name}), 0)
		self.assertRaises(frappe.PermissionError, desk.decide_approval, a.name, "Approved")
		# Outside the window (no incoming message from that number): a template is required.
		frappe.set_user(self.manager)
		self.assertRaises(frappe.ValidationError, desk.decide_approval, a.name, "Approved")
		with_lead_field = make_template("v110a_nolead_name", "Hi {{1}}")
		plain = make_template("v110a_nolead_plain", "We have an update for you.")
		wa_templates.save_template_purpose("Follow-up", with_lead_field, json.dumps({"1": "first_name"}))
		with self.assertRaises(frappe.ValidationError) as cm:
			desk.decide_approval(a.name, "Approved")
		self.assertIn("has no lead", str(cm.exception))
		self.assertEqual(frappe.db.get_value(WA, m.name, "status"), "Held")
		r = desk.decide_approval(a.name, "Approved", None, None, None, plain)
		self.assertEqual((r["status"], r["sent_message"], r["sent_text"]), ("Sent", m.name, "We have an update for you."))
		sent = frappe.db.get_value(WA, m.name, ["status", "template", "titan_by_person"], as_dict=True)
		self.assertEqual((sent.status, sent.template, sent.titan_by_person), ("Simulated", plain, 1))
		# The customer writes from that number: the window is open, so the draft goes as text.
		frappe.get_doc({"doctype": WA, "type": "Incoming", "from": to.lstrip("+"), "message": "hi", "content_type": "text",
			"whatsapp_account": ACCOUNT}).insert(ignore_permissions=True)
		frappe.set_user("Administrator")
		m2 = frappe.get_doc({"doctype": WA, "type": "Outgoing", "to": to, "message": "Your order ships today", "content_type": "text"}).insert(ignore_permissions=True)
		a2 = frappe.db.get_value("Titan Reply Approval", {"held_message": m2.name}, "name")
		frappe.set_user(self.manager)
		self.assertTrue(next(r for r in desk.get_approvals() if r["name"] == a2)["in_window"])
		r = desk.decide_approval(a2, "Approved")
		self.assertEqual((r["status"], r["sent_text"]), ("Sent", "Your order ships today"))
		self.assertEqual(frappe.db.get_value(WA, m2.name, "status"), "Simulated")
		# Reject: marked Rejected, never sent.
		frappe.set_user("Administrator")
		m3 = frappe.get_doc({"doctype": WA, "type": "Outgoing", "to": to, "message": "Spam", "content_type": "text"}).insert(ignore_permissions=True)
		a3 = frappe.db.get_value("Titan Reply Approval", {"held_message": m3.name}, "name")
		frappe.set_user(self.manager)
		self.assertEqual(desk.decide_approval(a3, "Rejected", "Not needed")["status"], "Rejected")
		self.assertEqual(frappe.db.get_value(WA, m3.name, "status"), "Rejected")

	# ---------------------------------------------------------------- 3. a template chosen inside the window is what is sent
	def test_template_chosen_inside_window_is_sent_not_the_draft(self):
		tpl = make_template("v110a_inwin", "Hello {{1}}, we will call you.")
		frappe.set_user(self.manager)
		wa_templates.save_template_purpose("Follow-up", tpl, json.dumps({"1": "first_name"}))
		l = self.lead("InWin")
		self.incoming(l)
		self.assertTrue(desk.in_session_window(l))
		frappe.set_user(self.manager)
		a = desk.create_approval(l, "Which size do you need?")["name"]
		r = desk.decide_approval(a, "Approved", None, None, "Standard", tpl)
		self.assertEqual((r["status"], r["template"]["name"], r["sent_text"], r["chosen_option"]),
			("Sent", tpl, "Hello V110A InWin, we will call you.", None))
		msg = frappe.db.get_value(WA, r["sent_message"], ["template", "message"], as_dict=True)
		self.assertEqual((msg.template, msg.message), (tpl, "Hello V110A InWin, we will call you."))

	# ---------------------------------------------------------------- 4. a failure after the send keeps the approval Sent
	def test_failure_after_send_keeps_the_approval_sent(self):
		from unittest.mock import patch
		l = self.lead("After")
		self.incoming(l)
		frappe.set_user(self.manager)
		a = desk.create_approval(l, "Which grade?")["name"]
		logs = frappe.db.count("Error Log", {"method": "Titan Desk: approval sent, a later step failed"})
		with patch("titan_desk.events.on_whatsapp_message", side_effect=Exception("v110a hook down")):
			r = desk.decide_approval(a, "Approved")
		self.assertEqual((r["status"], r["sent_text"], r["reject_reason"]), ("Sent", "Which grade?", None))
		m = frappe.db.get_value(WA, r["sent_message"], ["status", "message_id", "titan_by_person", "message"], as_dict=True)
		self.assertEqual((m.status, m.titan_by_person, m.message), ("Simulated", 1, "Which grade?"))
		self.assertTrue(m.message_id.startswith("sim-"))
		self.assertEqual(frappe.db.count("Error Log", {"method": "Titan Desk: approval sent, a later step failed"}), logs + 1)
		self.assertEqual(frappe.db.get_value("Titan Reply Approval", a, "status"), "Sent")
		# A held message released by the approval: the same.
		self.supervised()
		frappe.set_user("Administrator")
		held = frappe.get_doc({"doctype": WA, "type": "Outgoing", "to": frappe.db.get_value("CRM Lead", l, "mobile_no"), "message": "Size?",
			"content_type": "text", "reference_doctype": "CRM Lead", "reference_name": l}).insert(ignore_permissions=True)
		a2 = frappe.db.get_value("Titan Reply Approval", {"held_message": held.name}, "name")
		frappe.set_user(self.manager)
		with patch("titan_desk.events.on_whatsapp_message", side_effect=Exception("v110a hook down")):
			r = desk.decide_approval(a2, "Approved")
		self.assertEqual((r["status"], r["sent_message"]), ("Sent", held.name))
		m = frappe.db.get_value(WA, held.name, ["status", "message_id", "titan_by_person"], as_dict=True)
		self.assertEqual((m.status, m.titan_by_person), ("Simulated", 1))
		self.assertTrue(m.message_id.startswith("sim-"))
		# The send itself failing still marks it Failed (test_failed_send_keeps_error_log_and_can_be_retried).

	def test_decide_loads_the_approval_under_the_lock(self):
		from unittest.mock import patch
		l = self.lead("Lock")
		self.incoming(l)
		frappe.set_user(self.manager)
		a = desk.create_approval(l, "Which grade?")["name"]
		seen = []
		orig = frappe.get_doc
		def spy(*args, **kw):
			if args[:2] == ("Titan Reply Approval", a):
				seen.append(kw.get("for_update"))
			return orig(*args, **kw)
		with patch("frappe.get_doc", spy):
			desk.decide_approval(a, "Approved")
		self.assertIn(True, seen)

	# ---------------------------------------------------------------- 5. retention removes the options with the approval
	def test_retention_deletes_options_with_old_approvals(self):
		from titan_desk.retention import purge_old_records
		l = self.lead("Ret")
		frappe.set_user(self.manager)
		opts = json.dumps([{"label": "Short", "text": "a"}, {"label": "Standard", "text": "b"}])
		old = desk.create_approval(l, None, "WhatsApp", None, "FlowForge", opts)["name"]
		pending = desk.create_approval(l, None, "WhatsApp", None, "FlowForge", opts)["name"]
		frappe.set_user("Administrator")
		frappe.db.set_value("Titan Reply Approval", old, "status", "Rejected")
		long_ago = add_to_date(now_datetime(), days=-4000)
		frappe.db.sql("update `tabTitan Reply Approval` set creation = %s where name in %s", (long_ago, (old, pending)))
		purge_old_records()
		self.assertFalse(frappe.db.exists("Titan Reply Approval", old))
		self.assertEqual(frappe.db.count("Titan Reply Option", {"parent": old}), 0)
		self.assertTrue(frappe.db.exists("Titan Reply Approval", pending))
		self.assertEqual(frappe.db.count("Titan Reply Option", {"parent": pending}), 2)

	# ---------------------------------------------------------------- 6a. archived lead: booking a call is allowed (owner, 7 Dec)
	def test_book_call_on_archived_lead_keeps_it_archived(self):
		l = self.lead("ArchCall")
		frappe.db.set_value("CRM Lead", l, {"titan_archived": 1, "titan_ai_status": "Stopped"})
		frappe.set_user(self.manager)
		desk.book_call(l, add_to_date(now_datetime(), days=2))
		self.assertEqual(frappe.db.get_value("CRM Lead", l, ["titan_archived", "titan_ai_status"]), (1, "Paused (call booked)"))

	# ---------------------------------------------------------------- 6b, 6c. held and rejected messages were never sent
	def test_held_and_rejected_are_not_sent_messages(self):
		l = self.lead("NotSent")
		self.incoming(l, "Any news?")
		frappe.set_user(self.manager)
		before = desk.get_whatsapp_status()["today"]["out"]
		frappe.set_user("Administrator")
		for st in ("Held", "Rejected"):
			d = frappe.get_doc({"doctype": WA, "type": "Outgoing", "to": frappe.db.get_value("CRM Lead", l, "mobile_no"), "message": st,
				"content_type": "text", "reference_doctype": "CRM Lead", "reference_name": l, "status": st})
			d.db_insert()
		frappe.set_user(self.manager)
		self.assertEqual(desk.get_whatsapp_status()["today"]["out"], before)
		last = desk._last_messages([l])[l]
		self.assertEqual((last.type, last.message), ("Incoming", "Any news?"))
		desk.send_reply(l, "Sent for real", "WhatsApp", None, None, 1)
		self.assertEqual(desk.get_whatsapp_status()["today"]["out"], before + 1)
		self.assertEqual(desk._last_messages([l])[l].message, "Sent for real")

	# ---------------------------------------------------------------- 6e. WhatsApp messages follow CRM's own lead permissions
	def test_whatsapp_messages_follow_crm_lead_permission(self):
		from frappe.client import get_count
		crm_sales = make_user("v110a.crmsales@example.com", ["Titan Sales User", "Sales User"])
		l = self.lead("CrmPerm", owner=self.sales2)
		msg = self.incoming(l, "photo please")
		f = frappe.get_doc({"doctype": "File", "file_name": "v110a-crm.jpg", "is_private": 1,
			"file_url": f"/private/files/v110a-crm-{frappe.generate_hash(length=6)}.jpg", "attached_to_doctype": WA, "attached_to_name": msg})
		f.db_insert()

		def can(user):
			frappe.set_user(user)
			listed = msg in frappe.get_list(WA, filters={"name": msg}, pluck="name")
			perm = frappe.has_permission(WA, "read", doc=msg, user=user)
			self.assertEqual(listed, perm)
			self.assertEqual(get_count(WA, filters={"name": msg}), int(perm))
			self.assertEqual(frappe.has_permission("File", "read", doc=f.name, user=user), perm)
			frappe.set_user("Administrator")
			return perm

		# Owned by someone else, not assigned: neither CRM nor the desk lets this sales user open it.
		self.assertFalse(can(crm_sales))
		# CRM assigns it to them (ToDo): CRM opens the lead, so its messages (and their files) follow, and CRM's panel works.
		frappe.get_doc({"doctype": "ToDo", "allocated_to": crm_sales, "reference_type": "CRM Lead", "reference_name": l,
			"description": "v110a", "status": "Open"}).insert(ignore_permissions=True)
		self.assertTrue(frappe.has_permission("CRM Lead", "read", doc=l, user=crm_sales))
		self.assertTrue(can(crm_sales))
		from crm.api.whatsapp import react_on_whatsapp_message
		frappe.set_user(crm_sales)
		r = react_on_whatsapp_message("👍", msg)
		frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value(WA, r, "content_type"), "reaction")
		# Managers keep the desk rule (every non-test lead).
		self.assertTrue(can(self.manager))
		# Never on a test lead, even one CRM gives them.
		t = self.lead("CrmPermTest", owner=crm_sales)
		frappe.set_user(self.admin)
		from titan_desk import leads
		leads.set_test_lead(t, 1)  # as an admin does it (CRM's share with the owner is revoked)
		frappe.set_user("Administrator")
		tm = frappe.get_doc({"doctype": WA, "type": "Incoming", "from": "919000000001", "message": "t", "content_type": "text",
			"reference_doctype": "CRM Lead", "reference_name": t, "status": "received"})
		tm.db_insert()
		frappe.set_user(crm_sales)
		self.assertFalse(frappe.has_permission(WA, "read", doc=tm.name, user=crm_sales))
		self.assertNotIn(tm.name, frappe.get_list(WA, filters={"name": tm.name}, pluck="name"))
		frappe.set_user(self.manager)
		self.assertFalse(frappe.has_permission(WA, "read", doc=tm.name, user=self.manager))


	# ================================================================ security review of 1.1.0 (items 1-5)
	def live_meta(self):
		"""Live mode with frappe_whatsapp's Meta call mocked (meta_calls)."""
		self.settings(whatsapp_mode="Live", whatsapp_account=ACCOUNT)
		return self.meta_calls()

	def forged(self, lead, **kw):
		to = frappe.db.get_value("CRM Lead", lead, "mobile_no")
		row = {"doctype": WA, "type": "Outgoing", "to": to, "reference_doctype": "CRM Lead", "reference_name": lead, "message": "x",
			"content_type": "text", "message_type": "Template", "message_id": "wamid.forged", "status": "Simulated",
			"whatsapp_account": ACCOUNT}
		row.update(kw)
		return frappe.get_doc(row).insert(ignore_permissions=True)

	# ---------------------------------------------------------------- 1. no forged "sent" records, no unapproved sends
	def test_sec1_titan_roles_cannot_create_whatsapp_messages(self):
		from titan_desk import install
		install.ensure_permissions()  # migrate must not add create back
		for role in install.ROLES:
			p = frappe.db.get_value("Custom DocPerm", {"parent": WA, "role": role, "permlevel": 0}, ["read", "create", "write"], as_dict=True)
			self.assertEqual((p.read, p.create, p.write), (1, 0, 0), role)
		for user in (self.sales, self.manager, self.admin):
			self.assertFalse(frappe.has_permission(WA, "create", user=user), user)
			self.assertTrue(frappe.has_permission(WA, "read", user=user), user)
		# The desk still sends for them (server-side insert).
		l = self.lead("NoCreate", owner=self.sales)
		self.incoming(l, "Hi")
		frappe.set_user(self.sales)
		c = desk.send_reply(l, "Hello from sales", "WhatsApp", None, None, 1)
		self.assertEqual([x for x in c["messages"] if x["out"]][-1]["status"], "Simulated")

	def test_sec1_client_send_state_is_ignored_on_insert(self):
		l = self.lead("Forge")
		calls, patched = self.live_meta()
		with patched:
			# The tester's request: Template type without a template, a Meta id and status Simulated. It is a text
			# message like any other: actually sent (outside supervised mode), with Meta's id, never stored as "sent".
			m = self.forged(l)
			self.assertEqual((m.message_type, m.status, m.message_id), ("Manual", "Success", "wamid.fake-1"))
			# Status "Failed" + a bulk reference: the status is the send's, not the client's.
			f = self.forged(l, status="Failed", bulk_message_reference="BULK-WA-FORGED", message_id=None)
			self.assertEqual(f.status, "Success")
			# frappe_whatsapp's own bulk status "Queued" is the one a client may give (it means "not sent yet").
			tpl = make_template("v110a_sec_q", "Hello")
			q = self.forged(l, template=tpl, use_template=1, body_param="{}", message_id=None, status="Queued")
			self.assertEqual(q.status, "Queued")
			self.assertEqual(len(calls), 3)
			# WhatsApp Notification's shape (template + Meta id, already sent by that path) stays as it is, unsent again.
			n = self.forged(l, template=tpl, use_template=1, message_id="wamid.notified", status="sent")
			self.assertEqual((n.message_id, n.status), ("wamid.notified", None))
			self.assertEqual(len(calls), 3)
		# Supervised mode: the same forged request is held as an approval, nothing reaches Meta.
		self.supervised()
		calls, patched = self.meta_calls()
		with patched:
			h = self.forged(l)
			self.assertEqual((h.status, h.message_id, h.message_type), ("Held", None, "Manual"))
			self.assertTrue(frappe.db.exists("Titan Reply Approval", {"held_message": h.name, "status": "Pending"}))
		self.assertEqual(calls, [])

	def test_sec1_no_send_reaches_meta_unreleased_in_supervised_mode(self):
		from frappe_whatsapp.frappe_whatsapp.doctype.bulk_whatsapp_message.bulk_whatsapp_message import BulkWhatsAppMessage
		l = self.lead("Retry")
		self.incoming(l, "Hi")  # opens the 24-hour window (Simulated mode only)
		to = frappe.db.get_value("CRM Lead", l, "mobile_no")
		m = frappe.get_doc({"doctype": WA, "type": "Outgoing", "to": to, "message": "forged", "content_type": "text",
			"message_type": "Manual", "reference_doctype": "CRM Lead", "reference_name": l, "status": "Failed",
			"bulk_message_reference": "BULK-WA-V110A", "whatsapp_account": ACCOUNT})
		m.db_insert()  # as a forged / failed bulk row stored before this release
		self.supervised()
		calls, patched = self.live_meta()
		with patched:
			# frappe_whatsapp's bulk retry (retry_failed queues resend_single_message): refused, stays Failed, logged.
			BulkWhatsAppMessage.resend_single_message(frappe._dict(name="BULK-WA-V110A"), m.name)
			self.assertEqual(frappe.db.get_value(WA, m.name, "status"), "Failed")
			self.assertTrue(frappe.db.exists("Error Log", {"reference_name": m.name}))
			# Any direct call to the send methods is refused as well, in Live and Simulated mode.
			doc = frappe.get_doc(WA, m.name)
			self.assertRaises(frappe.PermissionError, doc.send_outgoing)
			self.assertRaises(frappe.PermissionError, doc.notify, {})
			self.settings(whatsapp_mode="Simulated")
			self.assertRaises(frappe.PermissionError, frappe.get_doc(WA, m.name).send_outgoing)
		self.assertEqual(calls, [])
		# An approved release and a person's send still go out.
		self.settings(whatsapp_mode="Live")
		calls, patched = self.meta_calls()
		with patched:
			frappe.set_user(self.manager)
			desk.send_reply(l, "From a person", "WhatsApp", None, None, 1)
			frappe.set_user("Administrator")
			h = self.forged(l, message="Held text", message_type="Manual", message_id=None, status=None)
			a = frappe.db.get_value("Titan Reply Approval", {"held_message": h.name}, "name")
			frappe.set_user(self.manager)
			self.assertEqual(desk.decide_approval(a, "Approved")["status"], "Sent")
			frappe.set_user("Administrator")
		self.assertEqual(len(calls), 2)
		# Outside supervised mode frappe_whatsapp's bulk retry works as before.
		self.settings(supervised_mode=0)
		calls, patched = self.meta_calls()
		with patched:
			BulkWhatsAppMessage.resend_single_message(frappe._dict(name="BULK-WA-V110A"), m.name)
		self.assertEqual((len(calls), frappe.db.get_value(WA, m.name, "status")), (1, "Success"))

	# ---------------------------------------------------------------- 2. status webhook can't change held / simulated messages
	def test_sec2_saves_and_status_webhook_keep_held_rejected_simulated(self):
		from frappe_whatsapp.utils.webhook import update_message_status
		self.supervised()
		l = self.lead("Hook")
		self.incoming(l, "Hello")
		held = self.forged(l, message="Held one", message_type="Manual", message_id=None, status=None)
		self.assertEqual(held.status, "Held")
		rej = self.forged(l, message="Rejected one", message_type="Manual", message_id=None, status=None)
		ra = frappe.db.get_value("Titan Reply Approval", {"held_message": rej.name}, "name")
		frappe.set_user(self.manager)
		desk.decide_approval(ra, "Rejected", reason="no")
		frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value(WA, rej.name, "status"), "Rejected")
		# The tester's unsigned request: {"id": null, "status": "Simulated"} → the newest message with no id.
		update_message_status({"statuses": [{"id": None, "status": "Simulated", "conversation": {"id": "c1"}}]})
		for name, status in ((held.name, "Held"), (rej.name, "Rejected")):
			self.assertEqual(frappe.db.get_value(WA, name, ["status", "message_id", "conversation_id"]), (status, None, None))
		self.assertEqual(frappe.db.get_value("Titan Reply Approval", {"held_message": held.name}, "status"), "Pending")
		# Any save (REST / CRM form) of each one directly.
		for name, status in ((held.name, "Held"), (rej.name, "Rejected")):
			d = frappe.get_doc(WA, name)
			d.update({"status": "sent", "message_id": "wamid.x", "bulk_message_reference": "BULK-WA-X"})
			d.save(ignore_permissions=True)
			self.assertEqual(frappe.db.get_value(WA, name, ["status", "message_id", "bulk_message_reference"]), (status, None, None))
		# A Simulated message keeps "Simulated" (Meta never saw it) and its sim- id.
		frappe.set_user(self.manager)
		c = desk.send_reply(l, "Simulated send", "WhatsApp", None, None, 1)
		frappe.set_user("Administrator")
		sim = [x for x in c["messages"] if x["out"]][-1]["name"]
		sim_id = frappe.db.get_value(WA, sim, "message_id")
		update_message_status({"statuses": [{"id": sim_id, "status": "failed"}]})
		self.assertEqual(frappe.db.get_value(WA, sim, ["status", "message_id"]), ("Simulated", sim_id))
		# The desk's release still changes a held message.
		a = frappe.db.get_value("Titan Reply Approval", {"held_message": held.name}, "name")
		frappe.set_user(self.manager)
		self.assertEqual(desk.decide_approval(a, "Approved")["status"], "Sent")
		frappe.set_user("Administrator")
		v = frappe.db.get_value(WA, held.name, ["status", "message_id"], as_dict=True)
		self.assertEqual(v.status, "Simulated")
		self.assertTrue(v.message_id.startswith("sim-"))
		# A real (Live) message still takes Meta's delivery statuses.
		self.settings(supervised_mode=0)
		calls, patched = self.live_meta()
		with patched:
			frappe.set_user(self.manager)
			c = desk.send_reply(l, "Live send", "WhatsApp", None, None, 1)
			frappe.set_user("Administrator")
		live = [x for x in c["messages"] if x["out"]][-1]["name"]
		update_message_status({"statuses": [{"id": frappe.db.get_value(WA, live, "message_id"), "status": "delivered"}]})
		self.assertEqual(frappe.db.get_value(WA, live, "status"), "delivered")

	# ---------------------------------------------------------------- 3. WhatsApp Notification is held in supervised mode
	def notification(self, tpl):
		n = frappe.get_doc({"doctype": "WhatsApp Notification", "notification_name": "v110a-sec", "reference_doctype": "CRM Lead",
			"template": tpl, "field_name": "mobile_no", "notification_type": "DocType Event", "doctype_event": "After Insert",
			"whatsapp_account": ACCOUNT, "fields": [{"field_name": "first_name"}]})
		from titan_desk.overrides import TitanWhatsAppNotification
		self.assertIsInstance(n, TitanWhatsAppNotification)
		return n

	def post_mock(self):
		from unittest.mock import MagicMock, patch
		posts = []
		def fake(url, headers=None, data=None):
			posts.append(json.loads(data))
			return {"messages": [{"id": f"wamid.notif-{len(posts)}"}]}
		frappe.flags.integration_request = MagicMock(json=lambda: {})
		return posts, patch("frappe_whatsapp.frappe_whatsapp.doctype.whatsapp_notification.whatsapp_notification.make_post_request", fake)

	def test_sec3_whatsapp_notification_is_held_in_supervised_mode(self):
		tpl = make_template("v110a_sec_notif", "Hello {{1}}, thanks for your enquiry")
		l = self.lead("Notif")
		lead_doc = frappe.get_doc("CRM Lead", l)
		self.supervised()
		posts, patched = self.post_mock()
		calls, meta_patched = self.meta_calls()
		with patched, meta_patched:
			self.notification(tpl).send_template_message(lead_doc)
		self.assertEqual((posts, calls), ([], []))  # nothing reached Meta
		m = frappe.get_all(WA, filters={"reference_name": l, "type": "Outgoing"}, fields=["name", "status", "template",
			"message_id", "body_param", "message", "to"])
		self.assertEqual(len(m), 1)
		m = m[0]
		self.assertEqual((m.status, m.template, m.message_id), ("Held", tpl, None))
		self.assertEqual(json.loads(m.body_param), {"1": lead_doc.first_name})
		self.assertEqual(m.message, f"Hello {lead_doc.first_name}, thanks for your enquiry")
		a = frappe.get_doc("Titan Reply Approval", {"held_message": m.name})
		self.assertEqual((a.status, a.lead, a.template, a.draft), ("Pending", l, tpl, m.message))
		self.assertTrue(a.source.startswith("WhatsApp Notification"))
		# Outside supervised mode, in Live mode, it sends straight to Meta as before (and its record is not held).
		self.settings(supervised_mode=0, whatsapp_mode="Live", whatsapp_account=ACCOUNT)
		posts, patched = self.post_mock()
		with patched:
			self.notification(tpl).send_template_message(lead_doc)
		self.assertEqual(len(posts), 1)
		sent = frappe.get_all(WA, filters={"reference_name": l, "type": "Outgoing", "name": ["!=", m.name]},
			fields=["status", "message_id"])
		self.assertEqual([(x.status, x.message_id) for x in sent], [(None, "wamid.notif-1")])

	# ---------------------------------------------------------------- 4. customer media is private
	def webhook_media(self, lead, content=b"\x89PNG\r\n\x1a\n v110a media", **file_kw):
		"""frappe_whatsapp's webhook order: insert the incoming message, then the File, then set attach and save."""
		number = frappe.db.get_value("CRM Lead", lead, "mobile_no").lstrip("+")
		msg = frappe.get_doc({"doctype": WA, "type": "Incoming", "from": number, "message_id": f"wamid.in-{frappe.generate_hash(length=8)}",
			"message": "photo", "content_type": "image", "whatsapp_account": ACCOUNT}).insert(ignore_permissions=True)
		f = frappe.get_doc({"doctype": "File", "file_name": f"{frappe.generate_hash(length=10)}.png", "attached_to_doctype": WA,
			"attached_to_name": msg.name, "content": content, "attached_to_field": "attach", **file_kw}).save(ignore_permissions=True)
		msg.attach = f.file_url
		msg.save()
		return msg, f

	def test_sec4_incoming_media_is_private_and_follows_the_lead(self):
		from frappe.utils import get_files_path
		l = self.lead("Media", owner=self.sales)
		msg, f = self.webhook_media(l, content=b"\x89PNG\r\n\x1a\n v110a media " + frappe.generate_hash().encode())
		self.assertEqual(frappe.db.get_value(WA, msg.name, "reference_name"), l)
		self.assertTrue(f.is_private)
		self.assertTrue(f.file_url.startswith("/private/files/"))
		self.assertEqual(frappe.db.get_value(WA, msg.name, "attach"), f.file_url)
		name = f.file_url.rsplit("/", 1)[1]
		self.assertTrue(os.path.exists(get_files_path(name, is_private=1)))
		self.assertFalse(os.path.exists(get_files_path(name, is_private=0)))
		# Readable by people who work the lead (desk thumbnails), not by others, not by Guest.
		self.assertTrue(frappe.has_permission("File", "read", doc=f.name, user=self.sales))
		self.assertTrue(frappe.has_permission("File", "read", doc=f.name, user=self.manager))
		self.assertFalse(frappe.has_permission("File", "read", doc=f.name, user=self.sales2))
		self.assertFalse(frappe.has_permission("File", "read", doc=f.name, user="Guest"))
		# Test lead media: admins only.
		frappe.db.set_value("CRM Lead", l, "titan_is_test", 1)
		self.assertFalse(frappe.has_permission("File", "read", doc=f.name, user=self.manager))
		self.assertTrue(frappe.has_permission("File", "read", doc=f.name, user=self.admin))
		# The same content again (a duplicate public copy exists elsewhere): still a private file, the other copy untouched.
		pub = frappe.get_doc({"doctype": "File", "file_name": "v110a-pub.png", "content": b"v110a shared bytes"}).save(ignore_permissions=True)
		_m2, f2 = self.webhook_media(l, content=b"v110a shared bytes")
		self.assertTrue(f2.file_url.startswith("/private/files/"))
		self.assertTrue(os.path.exists(get_files_path(pub.file_url.rsplit("/", 1)[1], is_private=0)))
		# Outgoing messages' files stay public (Meta fetches them by link).
		out = frappe.get_doc({"doctype": WA, "type": "Outgoing", "to": "+919800000000", "message": "doc", "content_type": "document",
			"status": "Success"})
		out.db_insert()
		fo = frappe.get_doc({"doctype": "File", "file_name": "v110a-out.txt", "attached_to_doctype": WA, "attached_to_name": out.name,
			"content": b"v110a outgoing " + frappe.generate_hash().encode()}).save(ignore_permissions=True)
		self.assertFalse(fo.is_private)

	def test_sec4_patch_makes_existing_media_private(self):
		from frappe.utils import get_files_path
		from titan_desk.patches import make_whatsapp_media_private
		l = self.lead("MediaPatch")
		rows = []
		for i, shared in enumerate((False, True)):
			name = f"v110a-old-{frappe.generate_hash(length=8)}.jpg"
			with open(get_files_path(name, is_private=0), "wb") as fh:
				fh.write(b"old media %d" % i)
			url = f"/files/{name}"
			msg = frappe.get_doc({"doctype": WA, "type": "Incoming", "from": "919811111111", "message_id": f"wamid.old-{name}",
				"content_type": "image", "reference_doctype": "CRM Lead", "reference_name": l, "attach": url, "status": "received"})
			msg.db_insert()
			f = frappe.get_doc({"doctype": "File", "file_name": name, "file_url": url, "is_private": 0, "attached_to_doctype": WA,
				"attached_to_name": msg.name, "attached_to_field": "attach"})
			f.name = frappe.generate_hash(length=10)
			f.db_insert()
			other = None
			if shared:
				other = frappe.get_doc({"doctype": "File", "file_name": name, "file_url": url, "is_private": 0})
				other.name = frappe.generate_hash(length=10)
				other.db_insert()
			rows.append((msg.name, f.name, name, other))
		make_whatsapp_media_private.execute()
		for msg, fname, name, other in rows:
			v = frappe.db.get_value("File", fname, ["is_private", "file_url"], as_dict=True)
			self.assertEqual(v.is_private, 1)
			self.assertTrue(v.file_url.startswith("/private/files/"))
			self.assertEqual(frappe.db.get_value(WA, msg, "attach"), v.file_url)
			self.assertTrue(os.path.exists(get_files_path(v.file_url.rsplit("/", 1)[1], is_private=1)))
			# Moved, unless another record uses the public file (then copied and the other record keeps working).
			self.assertEqual(os.path.exists(get_files_path(name, is_private=0)), bool(other))
			if other:
				self.assertEqual(frappe.db.get_value("File", other.name, ["is_private", "file_url"]), (0, f"/files/{name}"))

	# ---------------------------------------------------------------- 5. approvals can't be tampered with
	def test_sec5_approval_permissions(self):
		A = "Titan Reply Approval"
		for user in (self.sales, self.manager):
			for ptype in ("write", "create", "delete", "share"):
				self.assertFalse(frappe.has_permission(A, ptype, user=user), (user, ptype))
			self.assertTrue(frappe.has_permission(A, "read", user=user))
		self.assertFalse(frappe.has_permission(A, "delete", user=self.admin))
		self.assertFalse(frappe.has_permission(A, "share", user=self.admin))

	def test_sec5_decided_fields_only_change_through_the_desk(self):
		A = "Titan Reply Approval"
		l = self.lead("Tamper")
		self.incoming(l, "Hi")
		frappe.set_user(self.manager)
		sent = desk.create_approval(l, draft="First reply")["name"]
		self.assertEqual(desk.decide_approval(sent, "Approved")["status"], "Sent")
		pending = desk.create_approval(l, options=json.dumps([{"label": "Short", "text": "A"}, {"label": "Standard", "text": "B"}]))["name"]
		frappe.set_user("Administrator")
		self.supervised()
		other = self.forged(l, message="Never seen", message_type="Manual", message_id=None, status=None)
		changes = {"status": "Pending", "held_message": other.name, "sent_message": "x", "decided_by": self.manager,
			"decided_on": now_datetime(), "chosen_option": "Short", "sent_text": "changed", "template": make_template("v110a_t5", "Hi"),
			"edited": 1, "lead": self.lead("Tamper2")}
		for user in (self.admin, "Administrator"):  # Titan Desk Admin (write permission) and System Manager
			frappe.set_user(user)
			for field, value in changes.items():
				for name in (sent, pending):
					d = frappe.get_doc(A, name)
					if d.get(field) == value:
						continue
					d.set(field, value)
					self.assertRaises(frappe.PermissionError, d.save, ignore_permissions=user == "Administrator")
			d = frappe.get_doc(A, pending)
			d.options[0].text = "Swapped"
			self.assertRaises(frappe.PermissionError, d.save)
			# A new approval can't arrive decided or pointing at a held message.
			for field, value in (("status", "Sent"), ("held_message", other.name), ("sent_message", "x"), ("decided_by", self.admin)):
				n = frappe.get_doc({"doctype": A, "lead": l, "channel": "WhatsApp", "draft": "d", field: value})
				self.assertRaises(frappe.PermissionError, n.insert)
		frappe.set_user(self.admin)
		# Free fields still save (e.g. the draft of a pending proposal); a plain pending proposal can be inserted (FlowForge 1.0 REST).
		d = frappe.get_doc(A, pending)
		d.draft = "Updated draft"
		d.save()
		frappe.get_doc({"doctype": A, "lead": l, "channel": "WhatsApp", "draft": "proposal", "source": "FlowForge"}).insert()
		frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value(A, sent, "status"), "Sent")
		# The desk still decides: approve releases only the approval's own held message, reject and bulk reject work.
		held_a = frappe.db.get_value(A, {"held_message": other.name}, "name")
		frappe.set_user(self.manager)
		self.assertEqual(desk.decide_approval(held_a, "Approved")["status"], "Sent")
		self.assertEqual(desk.decide_approval(pending, "Rejected", reason="no")["status"], "Rejected")
		self.assertEqual(desk.bulk_reject(json.dumps([frappe.db.get_value(A, {"draft": "proposal", "lead": l}, "name")]), "x"), {"rejected": 1})
		frappe.set_user("Administrator")

	# ---------------------------------------------------------------- 5b. a decided approval is a record: frozen outside the desk
	def approval_admin_cannot_change(self, name, changes, users=None):
		"""Each change, saved without the desk's flag by a Titan Desk Admin (write permission) and by Administrator,
		is refused and nothing is stored."""
		A = "Titan Reply Approval"
		stored = frappe.get_doc(A, name).as_dict()
		for user in users or (self.admin, "Administrator"):
			frappe.set_user(user)
			for field, value in changes.items():
				d = frappe.get_doc(A, name)
				self.assertNotEqual(d.get(field), value, field)
				d.set(field, value)
				self.assertRaises(frappe.PermissionError, d.save, ignore_permissions=user == "Administrator")
		frappe.set_user("Administrator")
		now = frappe.get_doc(A, name).as_dict()
		for field in list(changes) + ["status", "sent_text", "decided_by"]:
			self.assertEqual(now.get(field), stored.get(field), (name, field))

	def test_sec5b_sent_and_rejected_approvals_cannot_be_edited(self):
		A = "Titan Reply Approval"
		l = self.lead("Frozen")
		self.incoming(l, "Hi")
		frappe.set_user(self.manager)
		sent = desk.create_approval(l, draft="The reply that went out")["name"]
		self.assertEqual(desk.decide_approval(sent, "Approved")["status"], "Sent")
		rejected = desk.create_approval(l, options=json.dumps([{"label": "Short", "text": "A"}, {"label": "Standard", "text": "B"}]))["name"]
		self.assertEqual(desk.decide_approval(rejected, "Rejected", "Wrong tone")["status"], "Rejected")
		frappe.set_user("Administrator")
		for name in (sent, rejected):
			draft = frappe.db.get_value(A, name, "draft")
			self.approval_admin_cannot_change(name, {"draft": "Rewritten after the fact", "channel": "Email",
				"reject_reason": "A different reason", "purpose": "Welcome", "source": "Tampered", "contains_price": 1,
				"flowforge_run_id": f"v110a-run-{frappe.generate_hash(length=6)}"})
			self.approval_admin_cannot_change(name, {"draft": draft + " "})  # whitespace too
			for user in (self.admin, "Administrator"):
				frappe.set_user(user)
				d = frappe.get_doc(A, name)
				d.append("options", {"label": "Detailed", "text": "Added later"})
				self.assertRaises(frappe.PermissionError, d.save, ignore_permissions=user == "Administrator")
			frappe.set_user(self.admin)
			frappe.get_doc(A, name).save()  # a save that changes nothing is not refused
		frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value(A, rejected, ["status", "reject_reason", "channel"]), ("Rejected", "Wrong tone", "WhatsApp"))
		self.assertEqual([o.text for o in frappe.get_doc(A, rejected).options], ["A", "B"])
		self.assertEqual(frappe.db.get_value(A, sent, ["status", "draft", "sent_text"]),
			("Sent", "The reply that went out", "The reply that went out"))

	def test_sec5b_held_pending_approval_text_cannot_be_edited(self):
		A = "Titan Reply Approval"
		l = self.lead("HeldFrozen")
		self.incoming(l, "Hi")
		frappe.set_user("Administrator")
		self.supervised()
		held = self.forged(l, message="Automated reply", message_type="Manual", message_id=None, status=None)
		self.assertEqual(held.status, "Held")
		a = frappe.db.get_value(A, {"held_message": held.name}, "name")
		self.assertTrue(a)  # the hold created its approval (desk flow)
		self.approval_admin_cannot_change(a, {"draft": "Swapped text"})
		self.approval_admin_cannot_change(a, {"channel": "Email"})  # a held WhatsApp message is released on WhatsApp only
		for user in (self.admin, "Administrator"):
			frappe.set_user(user)
			d = frappe.get_doc(A, a)
			d.append("options", {"label": "Short", "text": "Swapped option"})
			self.assertRaises(frappe.PermissionError, d.save, ignore_permissions=user == "Administrator")
		# The other fields of a pending approval save as before.
		frappe.set_user(self.admin)
		d = frappe.get_doc(A, a)
		d.contains_price = 1
		d.save()
		# Approving sends the held text itself.
		frappe.set_user(self.manager)
		r = desk.decide_approval(a, "Approved")
		frappe.set_user("Administrator")
		self.assertEqual((r["status"], r["sent_text"], r["sent_message"]), ("Sent", "Automated reply", held.name))
		self.assertEqual(frappe.db.get_value(WA, held.name, ["status", "message"]), ("Simulated", "Automated reply"))

	def test_sec5b_desk_flows_still_write_approvals(self):
		from frappe_whatsapp.frappe_whatsapp.doctype.whatsapp_message.whatsapp_message import WhatsAppMessage
		A = "Titan Reply Approval"
		l = self.lead("Flows")
		self.incoming(l, "Hi")
		frappe.set_user(self.manager)
		# create_approval is idempotent on the run id, also once that approval was decided.
		run = f"v110a-flow-{frappe.generate_hash(length=8)}"
		a = desk.create_approval(l, draft="First", flowforge_run_id=run)["name"]
		self.assertEqual(desk.create_approval(l, draft="Again", flowforge_run_id=run)["name"], a)
		# decide_approval with an edited text.
		r = desk.decide_approval(a, "Approved", text="First, edited")
		self.assertEqual((r["status"], r["sent_text"], r["edited"]), ("Sent", "First, edited", 1))
		self.assertEqual(desk.create_approval(l, draft="Again", flowforge_run_id=run)["name"], a)
		self.assertEqual(frappe.db.get_value(A, a, "draft"), "First")
		# bulk_reject.
		b1 = desk.create_approval(l, draft="Bulk 1")["name"]
		b2 = desk.create_approval(l, draft="Bulk 2")["name"]
		self.assertEqual(desk.bulk_reject(json.dumps([b1, b2, a]), "Not needed"), {"rejected": 2})
		self.assertEqual({frappe.db.get_value(A, n, "reject_reason") for n in (b1, b2)}, {"Not needed"})
		# A failed send (Failed approval) is retried by approving again.
		f = desk.create_approval(l, draft="Retry me")["name"]
		self.settings(whatsapp_mode="Live", whatsapp_account=ACCOUNT)
		def boom(self_, data):
			raise Exception("v110a network down")
		from unittest.mock import patch
		with patch.object(WhatsAppMessage, "notify", boom):
			frappe.set_user(self.manager)
			self.assertEqual(desk.decide_approval(f, "Approved")["status"], "Failed")
		frappe.set_user("Administrator")
		self.settings(whatsapp_mode="Simulated", whatsapp_account=None)
		frappe.set_user(self.manager)
		r = desk.decide_approval(f, "Approved")
		self.assertEqual((r["status"], r["reject_reason"], r["sent_text"]), ("Sent", None, "Retry me"))
		# A Failed approval is frozen outside the desk as well.
		frappe.set_user("Administrator")
		self.settings(whatsapp_mode="Live", whatsapp_account=ACCOUNT)
		frappe.set_user(self.manager)
		g = desk.create_approval(l, draft="Fails again")["name"]
		with patch.object(WhatsAppMessage, "notify", boom):
			self.assertEqual(desk.decide_approval(g, "Approved")["status"], "Failed")
		frappe.set_user("Administrator")
		self.settings(whatsapp_mode="Simulated", whatsapp_account=None)
		self.approval_admin_cannot_change(g, {"draft": "Different text", "reject_reason": "cleared"})

	# ---------------------------------------------------------------- 3b. WhatsApp Notification in Simulated mode
	def test_sec3b_whatsapp_notification_simulated_mode_never_calls_meta(self):
		tpl = make_template("v110a_sim_notif", "Hello {{1}}, your enquiry is with us")
		l = self.lead("SimNotif")
		lead_doc = frappe.get_doc("CRM Lead", l)
		logs = frappe.db.count("WhatsApp Notification Log")
		posts, patched = self.post_mock()
		calls, meta_patched = self.meta_calls()
		with patched, meta_patched:
			self.notification(tpl).send_template_message(lead_doc)
		self.assertEqual((posts, calls), ([], []))  # no POST to the account URL, no Meta call
		m = frappe.get_all(WA, filters={"reference_name": l, "type": "Outgoing"}, fields=["name", "status", "template",
			"message_id", "body_param", "message", "titan_by_person"])
		self.assertEqual(len(m), 1)
		m = m[0]
		self.assertEqual((m.status, m.template, m.titan_by_person), ("Simulated", tpl, 0))
		self.assertTrue(m.message_id.startswith("sim-"), m.message_id)
		self.assertEqual(json.loads(m.body_param), {"1": lead_doc.first_name})
		self.assertEqual(m.message, f"Hello {lead_doc.first_name}, your enquiry is with us")
		# Normal insert path: the desk's events fired; no approval (not supervised); the notification log is written.
		self.assertIn(m.name, [json.loads(e.data).get("message") for e in self.events(l, "Message out")])
		self.assertFalse(frappe.db.exists("Titan Reply Approval", {"held_message": m.name}))
		self.assertEqual(frappe.db.count("WhatsApp Notification Log"), logs + 1)
		log = frappe.get_last_doc("WhatsApp Notification Log")
		meta = log.meta_data if isinstance(log.meta_data, dict) else json.loads(log.meta_data)
		self.assertEqual((log.template, meta.get("message"), meta.get("status")), (tpl, m.name, "Simulated"))
		# Live mode outside supervised mode: frappe_whatsapp's notify, one POST, as before.
		self.settings(whatsapp_mode="Live", whatsapp_account=ACCOUNT)
		posts, patched = self.post_mock()
		calls, meta_patched = self.meta_calls()
		with patched, meta_patched:
			self.notification(tpl).send_template_message(lead_doc)
		self.assertEqual((len(posts), calls), (1, []))
		self.assertEqual(posts[0]["template"]["components"][0]["parameters"][0]["text"], lead_doc.first_name)
		sent = frappe.get_all(WA, filters={"reference_name": l, "type": "Outgoing", "name": ["!=", m.name]},
			fields=["status", "message_id"])
		self.assertEqual([(x.status, x.message_id) for x in sent], [(None, "wamid.notif-1")])


	# ================================================================ owner decision 7 Dec 2026: held WhatsApp Notification sends
	def saved_notification(self, tpl, **kw):
		"""A stored WhatsApp Notification (disabled in the database, so no other insert triggers it), enabled in memory to
		send for one document. Sets job_title after the alert; header image from a custom attachment."""
		row = {"doctype": "WhatsApp Notification", "notification_name": f"v110a-notif-{frappe.generate_hash(length=6)}",
			"reference_doctype": "CRM Lead", "template": tpl, "field_name": "mobile_no", "notification_type": "DocType Event",
			"doctype_event": "After Insert", "whatsapp_account": ACCOUNT, "fields": [{"field_name": "first_name"}],
			"custom_attachment": 1, "attach": "https://cdn.example/v110a-brochure.png", "set_property_after_alert": "job_title",
			"property_value": "Notified v110a", "disabled": 1}
		row.update(kw)
		n = frappe.get_doc(row).insert(ignore_permissions=True)
		n.disabled = 0
		return n

	def notif_template(self):
		tpl = make_template("v110a_notif_tpl", "Hello {{1}}, your brochure is attached")
		frappe.db.set_value("WhatsApp Templates", tpl, {"actual_name": "v110a_notif_tpl", "header_type": "IMAGE"})
		# The desk's own rules would send this purpose template outside the window: it must never be used here.
		other = make_template("v110a_notif_purpose", "Hi {{1}}, any update?")
		self.settings(template_purposes=[{"purpose": "Follow-up", "template": other, "placeholder_map": json.dumps({"1": "lead_name"})}])
		return tpl, other

	def held_notification(self, label, tpl, in_window=False, **kw):
		"""A lead (with a customer message in the last 24 hours if in_window), then the notification's send held in
		supervised mode, Live mode. Returns (lead, notification, approval name, held message name)."""
		l = self.lead(label)
		if in_window:
			self.incoming(l, "Please send the brochure")
		self.settings(whatsapp_mode="Live", whatsapp_account=ACCOUNT)
		self.supervised()
		n = self.saved_notification(tpl, **kw)
		posts, patched = self.post_mock()
		calls, meta_patched = self.meta_calls()
		with patched, meta_patched:
			n.send_template_message(frappe.get_doc("CRM Lead", l))
		self.assertEqual((posts, calls), ([], []))  # held: nothing reached Meta
		m = frappe.get_all(WA, filters={"reference_name": l, "type": "Outgoing", "status": "Held"}, pluck="name")
		self.assertEqual(len(m), 1)
		a = frappe.get_doc("Titan Reply Approval", {"held_message": m[0]})
		# Stored switched off so no other insert triggers it; it's on from here, or the approval would be refused
		# (owner, 8 Dec 2026: a notification switched off since the hold isn't sent).
		frappe.db.set_value("WhatsApp Notification", n.name, "disabled", 0)
		return l, n, a.name, m[0]

	def set_property_spy(self):
		from unittest.mock import patch
		from titan_desk.overrides import TitanWhatsAppNotification as TWN
		orig, applied = TWN._set_property_after_alert, []
		def spy(self_, doc_data):
			applied.append((self_.name, doc_data.get("doctype"), doc_data.get("name")))
			return orig(self_, doc_data)
		return applied, patch.object(TWN, "_set_property_after_alert", spy)

	def assert_sent_as_notification(self, a, n, l, m, calls, other):
		A = "Titan Reply Approval"
		self.assertEqual(len(calls), 1)
		sent = calls[0]
		stored = json.loads(frappe.db.get_value(A, a, "notification_send"))
		# Exactly the request the notification built when it was held (its number is the held message's, the same).
		self.assertEqual(sent, stored["data"])
		self.assertEqual(stored["reference"], {"doctype": "CRM Lead", "name": l})
		first = frappe.db.get_value("CRM Lead", l, "first_name")
		self.assertEqual(sent["type"], "template")
		self.assertNotIn("text", sent)  # never the draft as a text message
		self.assertEqual(sent["template"]["name"], "v110a_notif_tpl")  # its own template, not the purpose template
		self.assertNotEqual(sent["template"]["name"], frappe.db.get_value("WhatsApp Templates", other, "actual_name") or other)
		comps = {c["type"]: c for c in sent["template"]["components"]}
		self.assertEqual(comps["body"]["parameters"], [{"type": "text", "text": first}])
		self.assertEqual(comps["header"]["parameters"][0]["image"]["link"], "https://cdn.example/v110a-brochure.png")
		self.assertEqual(sent["to"], frappe.db.get_value("CRM Lead", l, "mobile_no").lstrip("+"))
		r = frappe.get_doc(A, a)
		self.assertEqual((r.status, r.template, r.notification, r.chosen_option, r.edited, r.sent_message),
			("Sent", n.template, n.name, None, 0, m))
		self.assertEqual(r.sent_text, f"Hello {first}, your brochure is attached")
		msg = frappe.db.get_value(WA, m, ["status", "message_id", "template", "titan_by_person", "message", "template_parameters"], as_dict=True)
		self.assertEqual((msg.status, msg.message_id, msg.template, msg.titan_by_person), ("Success", "wamid.fake-1", n.template, 1))
		self.assertEqual(msg.message, r.sent_text)
		self.assertEqual(json.loads(msg.template_parameters), [first])
		self.assertEqual(frappe.db.get_value("CRM Lead", l, "job_title"), "Notified v110a")

	def test_notification_hold_records_its_notification(self):
		tpl, _other = self.notif_template()
		l, n, a, m = self.held_notification("NotifRow", tpl)
		doc = frappe.get_doc("Titan Reply Approval", a)
		self.assertEqual((doc.notification, doc.template, doc.status), (n.name, tpl, "Pending"))
		self.assertEqual(json.loads(doc.notification_send)["data"]["template"]["name"], "v110a_notif_tpl")
		self.assertNotEqual(frappe.db.get_value("CRM Lead", l, "job_title"), "Notified v110a")  # nothing sent yet
		frappe.set_user(self.manager)
		row = next(r for r in desk.get_approvals() if r["name"] == a)
		self.assertEqual(row["notification"], n.name)
		self.assertEqual((row["options"], row["blocked"], row["in_window"]), ([], None, False))
		self.assertEqual((row["template"]["name"], row["template"]["preview"]), (tpl, doc.draft))
		p = desk.preview_approval(a, template=_other)  # another template can't be previewed in its place
		self.assertEqual((p["template"], p["text"], p["notification"]), (tpl, doc.draft, n.name))
		self.assertEqual(desk.get_conversation(l)["pending_approval"]["notification"], n.name)
		# Protected: only the hold sets it; it can't be changed or cleared outside the desk, nor set on a new approval.
		frappe.set_user("Administrator")
		self.approval_admin_cannot_change(a, {"notification": "", "notification_send": "{}"})
		frappe.set_user(self.admin)
		for field, value in (("notification", n.name), ("notification_send", json.dumps({"data": {}}))):
			self.assertRaises(frappe.PermissionError, frappe.get_doc({"doctype": "Titan Reply Approval", "lead": l,
				"draft": "x", field: value}).insert)
		frappe.set_user("Administrator")

	def test_notification_approved_inside_window_sends_its_template(self):
		tpl, other = self.notif_template()
		l, n, a, m = self.held_notification("NotifIn", tpl, in_window=True)
		frappe.set_user(self.manager)
		row = next(r for r in desk.get_approvals() if r["name"] == a)
		self.assertTrue(row["in_window"])
		calls, meta_patched = self.meta_calls()
		applied, spied = self.set_property_spy()
		with meta_patched, spied:
			r = desk.decide_approval(a, "Approved")
		self.assertEqual((r["status"], r["notification"]), ("Sent", n.name))
		self.assert_sent_as_notification(a, n, l, m, calls, other)
		self.assertEqual(applied, [(n.name, "CRM Lead", l)])  # once
		self.assertIn(m, [json.loads(e.data).get("message") for e in self.events(l, "Message out")])
		# Decided: approving again is refused, nothing more is sent or set.
		with meta_patched, spied:
			self.assertRaises(frappe.ValidationError, desk.decide_approval, a, "Approved")
		self.assertEqual((len(calls), len(applied)), (1, 1))

	def test_notification_approved_outside_window_sends_its_template(self):
		tpl, other = self.notif_template()
		l, n, a, m = self.held_notification("NotifOut", tpl)
		frappe.set_user(self.manager)
		self.assertFalse(desk.in_session_window(l))
		calls, meta_patched = self.meta_calls()
		applied, spied = self.set_property_spy()
		with meta_patched, spied:
			r = desk.decide_approval(a, "Approved")
		self.assertEqual(r["status"], "Sent")
		self.assert_sent_as_notification(a, n, l, m, calls, other)
		self.assertEqual(applied, [(n.name, "CRM Lead", l)])

	def test_notification_approval_refuses_text_option_and_template(self):
		tpl, other = self.notif_template()
		for in_window in (True, False):
			l, n, a, m = self.held_notification(f"NotifRefuse{int(in_window)}", tpl, in_window=in_window)
			frappe.set_user(self.manager)
			calls, meta_patched = self.meta_calls()
			applied, spied = self.set_property_spy()
			with meta_patched, spied:
				for kw in ({"text": "Edited text"}, {"option": "Standard"}, {"template": other}, {"template": tpl},
						{"text": "x", "option": "Standard", "template": other}):
					with self.assertRaisesRegex(frappe.ValidationError, "comes from a WhatsApp Notification and is sent as its template"):
						desk.decide_approval(a, "Approved", **kw)
			self.assertEqual((calls, applied), ([], []))
			self.assertEqual(frappe.db.get_value("Titan Reply Approval", a, "status"), "Pending")
			self.assertEqual(frappe.db.get_value(WA, m, "status"), "Held")
			frappe.set_user("Administrator")

	def test_notification_approval_reject(self):
		tpl, _other = self.notif_template()
		l, n, a, m = self.held_notification("NotifRej", tpl)
		frappe.set_user(self.manager)
		calls, meta_patched = self.meta_calls()
		applied, spied = self.set_property_spy()
		with meta_patched, spied:
			self.assertRaises(frappe.ValidationError, desk.decide_approval, a, "Rejected")  # reason required
			r = desk.decide_approval(a, "Rejected", "Not now")
		self.assertEqual((r["status"], r["reject_reason"], r["notification"]), ("Rejected", "Not now", n.name))
		self.assertEqual((calls, applied), ([], []))
		self.assertEqual(frappe.db.get_value(WA, m, "status"), "Rejected")
		self.assertNotEqual(frappe.db.get_value("CRM Lead", l, "job_title"), "Notified v110a")
		self.assertEqual(json.loads(self.events(l, "Reply rejected")[0].data)["reason"], "Not now")

	def test_notification_switched_off_since_hold_is_not_sent(self):
		"""Owner decision (8 Dec 2026): a notification switched off since the hold isn't sent; it can be dismissed."""
		tpl, _other = self.notif_template()
		l, n, a, m = self.held_notification("NotifOff", tpl)
		frappe.db.set_value("WhatsApp Notification", n.name, "disabled", 1)
		frappe.set_user(self.manager)
		calls, meta_patched = self.meta_calls()
		applied, spied = self.set_property_spy()
		with meta_patched, spied:
			with self.assertRaisesRegex(frappe.ValidationError, "switched off, renamed or removed since this"):
				desk.decide_approval(a, "Approved")
			self.assertEqual((calls, applied), ([], []))
			self.assertEqual(frappe.db.get_value(WA, m, "status"), "Held")
			r = desk.decide_approval(a, "Rejected", "Notification switched off")
		self.assertEqual(r["status"], "Rejected")
		self.assertEqual(frappe.db.get_value(WA, m, "status"), "Rejected")
		frappe.set_user("Administrator")

	def test_notification_approval_failed_then_retry(self):
		from unittest.mock import patch
		from frappe_whatsapp.frappe_whatsapp.doctype.whatsapp_message.whatsapp_message import WhatsAppMessage
		tpl, other = self.notif_template()
		l, n, a, m = self.held_notification("NotifFail", tpl)
		def boom(self_, data):
			raise Exception("v110a network down")
		applied, spied = self.set_property_spy()
		frappe.set_user(self.manager)
		with patch.object(WhatsAppMessage, "notify", boom), spied:
			r = desk.decide_approval(a, "Approved")
		self.assertEqual(r["status"], "Failed")
		self.assertIn("v110a network down", r["reject_reason"])
		self.assertEqual(applied, [])  # not sent: no property set
		self.assertEqual(frappe.db.get_value(WA, m, ["status", "message_id"]), ("Held", None))
		self.assertNotEqual(frappe.db.get_value("CRM Lead", l, "job_title"), "Notified v110a")
		# Retry: the same request is sent, the property is set once.
		calls, meta_patched = self.meta_calls()
		with meta_patched, spied:
			self.assertRaisesRegex(frappe.ValidationError, "comes from a WhatsApp Notification", desk.decide_approval, a,
				"Approved", text="Changed on retry")
			r = desk.decide_approval(a, "Approved")
		self.assertEqual((r["status"], r["reject_reason"]), ("Sent", None))
		self.assert_sent_as_notification(a, n, l, m, calls, other)
		self.assertEqual(applied, [(n.name, "CRM Lead", l)])

	def test_notification_set_property_failure_keeps_approval_sent(self):
		from unittest.mock import patch
		from titan_desk.overrides import TitanWhatsAppNotification as TWN
		tpl, _other = self.notif_template()
		l, n, a, m = self.held_notification("NotifProp", tpl)
		def broken(self_, doc_data):
			frappe.db.set_value("CRM Lead", doc_data.get("name"), "job_title", "half-written")
			raise Exception("v110a property failed")
		calls, meta_patched = self.meta_calls()
		frappe.set_user(self.manager)
		with meta_patched, patch.object(TWN, "_set_property_after_alert", broken):
			r = desk.decide_approval(a, "Approved")
		self.assertEqual((r["status"], len(calls)), ("Sent", 1))
		self.assertEqual(frappe.db.get_value(WA, m, "status"), "Success")
		self.assertNotEqual(frappe.db.get_value("CRM Lead", l, "job_title"), "half-written")  # its partial write undone
		frappe.set_user("Administrator")
		logs = frappe.get_all("Error Log", filters={"reference_doctype": "Titan Reply Approval", "reference_name": a},
			fields=["method", "error"])
		self.assertTrue(any(x.method == "Titan Desk: approval sent, a later step failed" and "v110a property failed" in x.error
			for x in logs), logs)

	def test_notification_approved_in_simulated_mode(self):
		"""Simulated mode: the release is simulated like every desk send (nothing reaches Meta) and the property is set,
		as TitanWhatsAppNotification._simulate does for an unsupervised notification."""
		tpl, other = self.notif_template()
		l, n, a, m = self.held_notification("NotifSim", tpl)
		self.settings(whatsapp_mode="Simulated", whatsapp_account=None)
		calls, meta_patched = self.meta_calls()
		applied, spied = self.set_property_spy()
		frappe.set_user(self.manager)
		with meta_patched, spied:
			r = desk.decide_approval(a, "Approved")
		self.assertEqual((r["status"], calls), ("Sent", []))
		msg = frappe.db.get_value(WA, m, ["status", "message_id", "template"], as_dict=True)
		self.assertEqual((msg.status, msg.template), ("Simulated", tpl))
		self.assertTrue(msg.message_id.startswith("sim-"))
		self.assertEqual(applied, [(n.name, "CRM Lead", l)])
		self.assertEqual(frappe.db.get_value("CRM Lead", l, "job_title"), "Notified v110a")


class TestV110EmailReplyCommunication(IntegrationTestCase):
	"""Review, 8 Dec 2026: Titan's own email replies (Inbox reply and approved email reply) are recorded as a sent
	Communication on the lead, so get_conversation and FlowForge's get_history show them; the email is still queued."""

	ACCOUNT = "V110A Email Out"

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.manager = make_user("v110a.mailmgr@example.com", ["Titan Sales Manager"])

	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.set_single_value("Titan Desk Settings", "supervised_mode", 0)
		if not frappe.db.exists("Email Account", self.ACCOUNT):
			# Written directly: inserting an outgoing account would try to log in to the SMTP server.
			acc = frappe.new_doc("Email Account")
			acc.update({"email_account_name": self.ACCOUNT, "email_id": "desk-out@titan.example", "enable_outgoing": 1,
				"default_outgoing": 1, "smtp_server": "smtp.invalid", "smtp_port": 587, "awaiting_password": 0})
			acc.name = self.ACCOUNT
			acc.db_insert()
		self.addCleanup(self.cleanup)
		frappe.local.outgoing_email_account = {}

	def cleanup(self):
		frappe.set_user("Administrator")
		frappe.db.delete("Email Queue", {"reference_doctype": "CRM Lead", "sender": ["like", "%desk-out@titan.example%"]})
		frappe.db.delete("Email Account", self.ACCOUNT)
		frappe.local.outgoing_email_account = {}

	def lead(self, label):
		return frappe.get_doc({"doctype": "CRM Lead", "first_name": f"V110A Mail {label}", "organization": f"V110A Mail {label} Co",
			"email": f"v110a.mail.{label.lower()}.{random.randint(10000, 99999)}@example.com"}).insert(ignore_permissions=True).name

	def assert_one_sent_email(self, lead, text):
		comms = frappe.get_all("Communication", filters={"reference_doctype": "CRM Lead", "reference_name": lead},
			fields=["name", "communication_medium", "sent_or_received", "recipients", "content", "sender"])
		self.assertEqual(len(comms), 1)
		c = comms[0]
		self.assertEqual((c.communication_medium, c.sent_or_received, c.content), ("Email", "Sent", text))
		self.assertEqual(c.recipients, frappe.db.get_value("CRM Lead", lead, "email"))
		self.assertEqual(c.sender, "desk-out@titan.example")  # From: the outgoing account, as frappe.sendmail used
		# Still queued for sending, linked to the Communication.
		self.assertTrue(frappe.db.exists("Email Queue", {"communication": c.name, "reference_doctype": "CRM Lead", "reference_name": lead}))
		hist = [r for r in desk.get_history(lead) if r["channel"] == "Email"]
		self.assertEqual([(r["name"], r["direction"], r["text"]) for r in hist], [(c.name, "out", text)])
		conv = [m for m in desk.get_conversation(lead)["messages"] if m["channel"] == "Email"]
		self.assertEqual([(m["name"], m["out"]) for m in conv], [(c.name, True)])

	def test_desk_email_reply_creates_communication(self):
		l = self.lead("Reply")
		frappe.set_user(self.manager)
		desk.send_reply(l, text="Thanks, the quote follows today.", channel="Email", subject="Your enquiry")
		self.assert_one_sent_email(l, "Thanks, the quote follows today.")

	def test_approved_email_reply_creates_communication(self):
		l = self.lead("Approval")
		frappe.set_user(self.manager)
		a = desk.create_approval(l, "Please find the details attached.", "Email")
		r = desk.decide_approval(a["name"], "Approved")
		self.assertEqual(r["status"], "Sent")
		self.assert_one_sent_email(l, "Please find the details attached.")

	def test_approved_email_reply_send_failure_marks_failed_and_records_nothing(self):
		from unittest.mock import patch as mpatch
		l = self.lead("Fail")
		frappe.set_user(self.manager)
		a = desk.create_approval(l, "This one fails.", "Email")
		with mpatch("frappe.sendmail", side_effect=frappe.OutgoingEmailError("SMTP down")):
			r = desk.decide_approval(a["name"], "Approved")
		self.assertEqual(r["status"], "Failed")
		self.assertIn("SMTP down", r["reject_reason"])
		self.assertFalse(frappe.get_all("Communication", filters={"reference_doctype": "CRM Lead", "reference_name": l}))


class TestV110FollowupPurposePatch(IntegrationTestCase):
	"""Owner decision 7 Dec 2026 (question 2): the 1.0 Follow-up template is carried over to the Follow-up purpose."""

	def test_patch_seeds_followup_purpose_once(self):
		from titan_desk.patches import seed_followup_template_purpose as patch

		frappe.set_user("Administrator")
		tpl = make_template("v110_patch_followup", "Hello {{1}}, any update on your enquiry?")
		s = frappe.get_single("Titan Desk Settings")
		s.set("template_purposes", [])
		s.followup_template = tpl
		s.save(ignore_permissions=True)
		patch.execute()
		rows = [r for r in frappe.get_single("Titan Desk Settings").template_purposes if r.purpose == "Follow-up"]
		self.assertEqual([(r.template, r.placeholder_map) for r in rows], [(tpl, "{}")])
		patch.execute()  # idempotent; an existing Follow-up row wins
		self.assertEqual(len([r for r in frappe.get_single("Titan Desk Settings").template_purposes if r.purpose == "Follow-up"]), 1)
		# Until a manager maps {{1}}, the template can't be sent half-filled.
		from titan_desk import wa_templates
		self.assertEqual(wa_templates.fill(tpl, {})["missing"], ["{{1}}"])
