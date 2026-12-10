"""1.1.2 (2): auto-send and superseded drafts (docs/releases/1.1.2__direct-chats-auto-send/plan.md section 2, owner
answers of 10 Dec 2026): each "Not auto-sent" reason, supervised mode wins, test leads only, the send itself (by AI, not
a person), a failed send stays Pending, superseding older drafts, admin-only settings, FlowForge's insert guard."""

import json
import random
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, add_to_date, now_datetime, today

from titan_desk import api, autosend, desk
from titan_desk.tests.test_desk import make_user

ACCOUNT = "V112 Auto Sim"
WA = "WhatsApp Message"
APPROVAL = "Titan Reply Approval"


def rnd():
	return random.randint(10000000, 99999999)


class TestV112AutoSend(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.sales = make_user("v112a.sales@example.com", ["Titan Sales User"])
		cls.manager = make_user("v112a.mgr@example.com", ["Titan Sales Manager"])
		cls.admin = make_user("v112a.admin@example.com", ["Titan Desk Admin", "Titan Sales Manager"])
		cls.ff = make_user("v112a.flowforge@example.com", ["Titan Desk Admin"])
		if not frappe.db.exists("WhatsApp Account", ACCOUNT):
			frappe.get_doc({"doctype": "WhatsApp Account", "account_name": ACCOUNT, "token": "v112-secret",
				"url": "https://graph.facebook.com", "version": "v23.0", "phone_id": "V112APHONE"}).insert(ignore_permissions=True)
		frappe.db.commit()

	@classmethod
	def tearDownClass(cls):
		# Leave no leads behind on staging (lead() names them "V112 Auto <n> Co").
		frappe.set_user("Administrator")
		frappe.db.rollback()
		for l in frappe.get_all("CRM Lead", filters={"organization": ["like", "V112 Auto % Co"]}, pluck="name"):
			frappe.db.delete("WhatsApp Message", {"reference_doctype": "CRM Lead", "reference_name": l})
			for dt, f in (("Titan Reply Approval", "lead"), ("Titan Desk Event", "lead"), ("ToDo", "reference_name")):
				frappe.db.delete(dt, {f: l})
			frappe.delete_doc("CRM Lead", l, force=True, ignore_permissions=True)
		frappe.db.commit()
		super().tearDownClass()

	def setUp(self):
		frappe.set_user("Administrator")
		self.settings(whatsapp_mode="Simulated", whatsapp_account=None, simulated_whatsapp_account=ACCOUNT, supervised_mode=0,
			automation_engine="FlowForge", flowforge_user=self.ff, auto_send_replies=1, auto_send_test_only=0)

	def tearDown(self):
		frappe.set_user("Administrator")

	def settings(self, **kw):
		s = frappe.get_single("Titan Desk Settings")
		s.update(kw)
		s.save(ignore_permissions=True)
		return s

	def lead(self, test=0, ai="Active", inbound_hours=1, **kw):
		name = frappe.get_doc({"doctype": "CRM Lead", "first_name": "V112 Auto", "organization": f"V112 Auto {rnd()} Co",
			"mobile_no": f"+9198{rnd()}", **kw}).insert(ignore_permissions=True).name
		values = {"titan_ai_status": ai, "titan_is_test": test}
		if inbound_hours is not None:
			values["titan_last_inbound"] = add_to_date(now_datetime(), hours=-inbound_hours)
		frappe.db.set_value("CRM Lead", name, values)
		return name

	def create(self, lead, text="Thanks, could you share the drawing?", **kw):
		"""As FlowForge does it: create_approval as the FlowForge API user."""
		frappe.set_user(self.ff)
		try:
			return desk.create_approval(lead, draft=text, **kw)
		finally:
			frappe.set_user("Administrator")

	def out(self, lead):
		return frappe.get_all(WA, filters={"reference_name": lead, "type": "Outgoing"},
			fields=["name", "status", "message", "titan_by_person", "owner"], order_by="creation asc")

	def assert_held(self, lead, reason, **kw):
		row = self.create(lead, auto_send=1, **kw)
		self.assertEqual(row["status"], "Pending")
		self.assertEqual(frappe.db.get_value(APPROVAL, row["name"], "status"), "Pending")
		self.assertEqual(frappe.db.get_value(APPROVAL, row["name"], "auto_send_hold"), reason)
		self.assertEqual(self.out(lead), [])
		return row

	# ---- the send
	def test_auto_send_sends_as_ai(self):
		lead = self.lead()
		row = self.create(lead, auto_send=1)
		self.assertEqual(row["status"], "Sent")
		doc = frappe.get_doc(APPROVAL, row["name"])
		self.assertEqual(doc.status, "Sent")
		self.assertEqual(doc.decided_by, self.ff)
		self.assertFalse(doc.auto_send_hold)
		msgs = self.out(lead)
		self.assertEqual(len(msgs), 1)
		self.assertEqual(msgs[0].name, doc.sent_message)
		self.assertEqual(msgs[0].message, "Thanks, could you share the drawing?")
		self.assertEqual(msgs[0].titan_by_person, 0)  # an AI reply, not a person's
		self.assertNotEqual(msgs[0].status, desk.HELD)
		self.assertTrue(frappe.db.exists("Titan Desk Event", {"lead": lead, "event": "Reply auto-sent"}))
		conv = desk.get_conversation(lead)
		m = next(m for m in conv["messages"] if m["name"] == doc.sent_message)
		self.assertTrue(m["auto_sent"])
		self.assertFalse(m["by_person"])
		r = desk._approval_row(doc)
		self.assertEqual(r["auto_send"], 1)

	def test_auto_send_picks_standard_option(self):
		lead = self.lead()
		frappe.set_user(self.ff)
		row = desk.create_approval(lead, options=[{"label": "Short", "text": "Short one"},
			{"label": "Standard", "text": "Standard one"}], auto_send=1)
		frappe.set_user("Administrator")
		self.assertEqual(row["status"], "Sent")
		self.assertEqual(self.out(lead)[0].message, "Standard one")
		self.assertEqual(frappe.db.get_value(APPROVAL, row["name"], "chosen_option"), "Standard")

	def test_without_auto_send_nothing_happens(self):
		lead = self.lead()
		row = self.create(lead)
		self.assertEqual(row["status"], "Pending")
		self.assertFalse(frappe.db.get_value(APPROVAL, row["name"], "auto_send_hold"))
		self.assertEqual(self.out(lead), [])

	# ---- the reasons it waits
	def test_supervised_mode_wins(self):
		self.settings(supervised_mode=1, supervised_start=today(), supervised_weeks=2)
		end = frappe.db.get_single_value("Titan Desk Settings", "supervised_end")
		lead = self.lead()
		row = self.create(lead, auto_send=1)
		hold = frappe.db.get_value(APPROVAL, row["name"], "auto_send_hold")
		self.assertTrue(hold.startswith("supervised mode is on"), hold)
		if end:
			self.assertIn(frappe.utils.getdate(end).strftime("%-d %b %Y"), hold)
		self.assertEqual(frappe.db.get_value(APPROVAL, row["name"], "status"), "Pending")
		self.assertEqual(self.out(lead), [])
		self.assertFalse(frappe.get_all(WA, filters={"reference_name": lead, "status": desk.HELD}))

	def test_auto_send_off(self):
		self.settings(auto_send_replies=0)
		self.assert_held(self.lead(), autosend.HOLD_OFF)

	def test_test_leads_only(self):
		self.settings(auto_send_test_only=1)
		self.assert_held(self.lead(test=0), autosend.HOLD_TEST_ONLY)
		lead = self.lead(test=1)
		self.assertEqual(self.create(lead, auto_send=1)["status"], "Sent")

	def test_escalated(self):
		lead = self.lead()
		frappe.db.set_value("CRM Lead", lead, {"titan_escalation_reason": "Needs a call", "titan_ai_status": "Paused (escalated)"})
		self.assert_held(lead, autosend.HOLD_ESCALATED)

	def test_outside_window(self):
		self.assert_held(self.lead(inbound_hours=25), autosend.HOLD_WINDOW)
		self.assert_held(self.lead(inbound_hours=None), autosend.HOLD_WINDOW)

	def test_price(self):
		self.assert_held(self.lead(), autosend.HOLD_PRICE, mentions_price=1)
		row = self.assert_held(self.lead(), autosend.HOLD_PRICE, contains_price=1)
		self.assertEqual(row["contains_price"], 1)

	def test_mentions_price_sets_contains_price(self):
		row = self.create(self.lead(), mentions_price=1)
		self.assertEqual(frappe.db.get_value(APPROVAL, row["name"], "contains_price"), 1)

	def test_archived_and_paused(self):
		lead = self.lead()
		frappe.db.set_value("CRM Lead", lead, "titan_archived", 1)
		self.assert_held(lead, autosend.HOLD_ARCHIVED)
		self.assert_held(self.lead(ai="Paused (human)"), "the AI is paused (human) on this lead")

	def test_email_and_template_wait(self):
		lead = self.lead(email=f"v112a{rnd()}@example.com")
		frappe.set_user(self.ff)
		row = desk.create_approval(lead, draft="Hello by email", channel="Email", auto_send=1)
		frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value(APPROVAL, row["name"], "auto_send_hold"), "auto-send is for WhatsApp replies only")

	def test_failed_send_stays_pending(self):
		lead = self.lead()
		with patch("titan_desk.desk._insert_whatsapp", side_effect=frappe.ValidationError("Meta refused it")):
			row = self.create(lead, auto_send=1)
		doc = frappe.get_doc(APPROVAL, row["name"])
		self.assertEqual(doc.status, "Pending")
		self.assertIn("the send failed", doc.auto_send_hold)
		self.assertIn("Meta refused it", doc.auto_send_hold)
		self.assertFalse(doc.decided_by)
		self.assertEqual(self.out(lead), [])
		# review 10 Dec 2026: a failed auto-send is not a decision, so no "Approval decided ... Failed" event
		self.assertFalse(frappe.db.exists("Titan Desk Event", {"lead": lead, "event": "Approval decided"}))
		# a person can still approve it
		frappe.set_user(self.manager)
		self.assertEqual(desk.decide_approval(row["name"], "Approved")["status"], "Sent")

	def test_unexpected_error_never_raises(self):
		lead = self.lead()
		with patch("titan_desk.desk._send_approved", side_effect=RuntimeError("boom")):
			row = self.create(lead, auto_send=1)
		self.assertEqual(frappe.db.get_value(APPROVAL, row["name"], "status"), "Pending")
		self.assertIn("boom", frappe.db.get_value(APPROVAL, row["name"], "auto_send_hold"))

	# ---- review 10 Dec 2026
	def test_only_flowforge_may_auto_send(self):
		"""A manager's create_approval(auto_send=1) inside the window, auto-send on, supervised off: stays Pending."""
		lead = self.lead()
		old = self.create(lead, text="Old draft")["name"]
		frappe.set_user(self.manager)
		row = desk.create_approval(lead, draft="From a person", auto_send=1, supersedes_pending=1)
		frappe.set_user("Administrator")
		self.assertEqual(row["status"], "Pending")
		doc = frappe.get_doc(APPROVAL, row["name"])
		self.assertEqual(doc.status, "Pending")
		self.assertEqual(doc.auto_send_hold, autosend.HOLD_NOT_FLOWFORGE)
		self.assertFalse(doc.decided_by)
		self.assertEqual(self.out(lead), [])
		self.assertEqual(frappe.db.get_value(APPROVAL, old, "status"), "Pending")  # a person's call retires nothing
		self.assertFalse(frappe.db.exists("Titan Desk Event", {"lead": lead, "event": ("in", ("Reply auto-sent",
			"Reply superseded", "Approval decided"))}))
		# a Titan Desk Admin who is not the FlowForge user, by REST insert: same
		frappe.set_user(self.admin)
		try:
			d = frappe.get_doc({"doctype": APPROVAL, "lead": lead, "draft": "Admin REST", "auto_send": 1}).insert()
		except frappe.PermissionError:
			d = None
		frappe.set_user("Administrator")
		if d:
			self.assertEqual(frappe.db.get_value(APPROVAL, d.name, "status"), "Pending")
			self.assertEqual(frappe.db.get_value(APPROVAL, d.name, "auto_send_hold"), autosend.HOLD_NOT_FLOWFORGE)
		self.assertEqual(self.out(lead), [])
		# the FlowForge user: sent
		self.assertEqual(self.create(self.lead(), auto_send=1)["status"], "Sent")

	def test_error_after_send_never_rolls_back(self):
		from titan_desk import events
		real = events.log_event

		def flaky(event, *a, **kw):
			if event == "Reply auto-sent":
				raise RuntimeError("event log down")
			return real(event, *a, **kw)

		lead = self.lead()
		with patch("titan_desk.events.log_event", side_effect=flaky):
			row = self.create(lead, auto_send=1)
		self.assertEqual(row["status"], "Sent")
		doc = frappe.get_doc(APPROVAL, row["name"])
		self.assertEqual(doc.status, "Sent")
		self.assertFalse(doc.auto_send_hold)
		msgs = self.out(lead)
		self.assertEqual(len(msgs), 1)
		self.assertEqual(msgs[0].name, doc.sent_message)
		self.assertFalse(frappe.get_all(APPROVAL, filters={"lead": lead, "status": "Pending"}))
		# a person can not send it again
		frappe.set_user(self.manager)
		with self.assertRaises(frappe.ValidationError):
			desk.decide_approval(row["name"], "Approved")
		frappe.set_user("Administrator")
		self.assertEqual(len(self.out(lead)), 1)

	# ---- superseding
	def test_supersede_older_pending(self):
		lead, other = self.lead(), self.lead()
		old1 = self.create(lead, text="Old draft 1")["name"]
		old2 = self.create(lead, text="Old draft 2")["name"]
		sched = self.create(lead, text="Scheduled one")["name"]
		frappe.db.set_value(APPROVAL, sched, "status", "Scheduled")
		sent = self.create(lead, text="Sent one")["name"]
		frappe.db.set_value(APPROVAL, sent, "status", "Sent")
		other_old = self.create(other, text="Other lead draft")["name"]
		new = self.create(lead, text="Newer reply", supersedes_pending=1)
		self.assertEqual(new["status"], "Pending")
		for n in (old1, old2):
			d = frappe.get_doc(APPROVAL, n)
			self.assertEqual(d.status, "Superseded")
			self.assertEqual(d.superseded_by, new["name"])
			self.assertEqual(d.send_note, autosend.SUPERSEDED_NOTE)
		self.assertEqual(frappe.db.get_value(APPROVAL, sched, "status"), "Scheduled")
		self.assertEqual(frappe.db.get_value(APPROVAL, sent, "status"), "Sent")
		self.assertEqual(frappe.db.get_value(APPROVAL, other_old, "status"), "Pending")
		self.assertTrue(frappe.db.exists("Titan Desk Event", {"lead": lead, "event": "Reply superseded"}))
		# never sent, never approved, not counted as pending or rejected
		frappe.set_user(self.manager)
		with self.assertRaises(frappe.ValidationError):
			desk.decide_approval(old1, "Approved")
		with self.assertRaises(frappe.ValidationError):
			desk.decide_approval(old1, "Rejected", reason="x")
		self.assertEqual(desk.bulk_reject([old2], "x")["rejected"], 0)
		names = [r["name"] for r in desk.get_approvals("Superseded")]
		self.assertIn(old1, names)
		self.assertNotIn(old1, [r["name"] for r in desk.get_approvals("Pending")])
		self.assertNotIn(old1, [r["name"] for r in desk.get_approvals("Rejected")])
		row = next(r for r in desk.get_approvals("Superseded") if r["name"] == old1)
		self.assertEqual(row["superseded_by"], new["name"])
		frappe.set_user("Administrator")
		self.assertEqual(self.out(lead), [])

	def test_supersede_with_auto_send(self):
		lead = self.lead()
		old = self.create(lead, text="Old draft")["name"]
		new = self.create(lead, text="Newer reply", supersedes_pending=1, auto_send=1)
		self.assertEqual(new["status"], "Sent")
		self.assertEqual(frappe.db.get_value(APPROVAL, old, "status"), "Superseded")
		self.assertEqual([m.message for m in self.out(lead)], ["Newer reply"])

	def test_supersede_leaves_holds_alone(self):
		lead = self.lead()
		hold = frappe.get_doc({"doctype": APPROVAL, "lead": lead, "draft": "Held", "source": "Follow-up scheduler"})
		hold.insert(ignore_permissions=True)
		self.create(lead, text="Newer", supersedes_pending=1)
		self.assertEqual(frappe.db.get_value(APPROVAL, hold.name, "status"), "Pending")

	# ---- settings and the insert guard
	def test_settings_admin_only(self):
		frappe.set_user(self.manager)
		with self.assertRaises(frappe.PermissionError):
			api.save_desk_settings({"auto_send_replies": 1})
		with self.assertRaises(frappe.PermissionError):
			api.save_desk_settings({"auto_send_test_only": 0})
		got = api.get_desk_settings()
		self.assertIn("auto_send_replies", got)
		self.assertIn("auto_send_test_only", got)
		frappe.set_user(self.admin)
		got = api.save_desk_settings({"auto_send_replies": 0, "auto_send_test_only": 1})
		self.assertEqual((got["auto_send_replies"], got["auto_send_test_only"]), (0, 1))
		frappe.set_user(self.sales)
		with self.assertRaises(frappe.PermissionError):
			api.save_desk_settings({"auto_send_replies": 1})

	def test_flowforge_rest_insert_flags_not_status(self):
		lead = self.lead()
		frappe.set_user(self.ff)
		ok = frappe.get_doc({"doctype": APPROVAL, "lead": lead, "draft": "Via REST", "auto_send": 1, "supersedes_pending": 1,
			"mentions_price": 0}).insert()
		self.assertEqual(ok.status, "Sent")  # the insert itself returns the auto-sent approval
		for bad in ({"status": "Sent"}, {"status": "Superseded"}, {"auto_send_hold": "x"}, {"superseded_by": ok.name}):
			with self.assertRaises(frappe.PermissionError):
				frappe.get_doc({"doctype": APPROVAL, "lead": lead, "draft": "Bad", **bad}).insert()
		pending = frappe.get_doc({"doctype": APPROVAL, "lead": lead, "draft": "Later"}).insert()
		pending.reload()
		pending.auto_send = 1
		with self.assertRaises(frappe.PermissionError):
			pending.save()
		frappe.set_user("Administrator")

	def test_superseded_can_not_be_changed_from_outside(self):
		lead = self.lead()
		old = self.create(lead, text="Old")["name"]
		self.create(lead, text="New", supersedes_pending=1)
		frappe.set_user(self.ff)
		d = frappe.get_doc(APPROVAL, old)
		d.status = "Pending"
		with self.assertRaises(frappe.PermissionError):
			d.save()
		frappe.set_user("Administrator")

	def test_held_then_approved_by_person_not_labelled_auto_sent(self):
		self.settings(supervised_mode=1, supervised_start=today(), supervised_weeks=2)
		lead = self.lead()
		row = self.create(lead, auto_send=1)
		self.assertTrue(frappe.db.get_value(APPROVAL, row["name"], "auto_send_hold"))
		self.settings(supervised_mode=0)
		frappe.set_user(self.admin)
		try:
			desk.decide_approval(row["name"], "Approved")
		finally:
			frappe.set_user("Administrator")
		doc = frappe.get_doc(APPROVAL, row["name"])
		self.assertEqual(doc.status, "Sent")
		m = next(m for m in desk.get_conversation(lead)["messages"] if m["name"] == doc.sent_message)
		self.assertFalse(m["auto_sent"])
