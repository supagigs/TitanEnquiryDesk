"""1.1.1: escalate from automation, managers notified, quote tracking, dispatch and documents, repeat buyer and
send at a set time (docs/releases/1.1.1__titan-desk-additions/plan.md, owner answers of 8 Dec 2026)."""

import json
import os
import random
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, add_to_date, get_datetime, getdate, now_datetime

from titan_desk import desk, dispatch, escalation, leads
from titan_desk.tests.test_desk import make_user
from titan_desk.tests.test_v110_a import make_template

ACCOUNT = "V111 Sim"
WA = "WhatsApp Message"
APPROVAL = "Titan Reply Approval"
REASON = "V111 needs a call"


def rnd():
	return random.randint(10000000, 99999999)


def pdf_bytes():
	"""A small valid PDF, different each time (Frappe checks uploaded PDFs)."""
	import io

	from pypdf import PdfWriter
	w = PdfWriter()
	w.add_blank_page(width=72, height=72)
	w.add_metadata({"/Title": f"v111 {rnd()}"})
	buf = io.BytesIO()
	w.write(buf)
	return buf.getvalue()


class V111Base(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.sales = make_user("v111.sales@example.com", ["Titan Sales User"])
		cls.sales2 = make_user("v111.sales2@example.com", ["Titan Sales User"])
		cls.manager = make_user("v111.mgr@example.com", ["Titan Sales Manager"])
		cls.manager2 = make_user("v111.mgr2@example.com", ["Titan Sales Manager"])
		cls.admin = make_user("v111.admin@example.com", ["Titan Desk Admin", "Titan Sales Manager"])
		cls.ff = make_user("v111.flowforge@example.com", ["Titan Desk Admin"])
		if not frappe.db.exists("WhatsApp Account", ACCOUNT):
			frappe.get_doc({"doctype": "WhatsApp Account", "account_name": ACCOUNT, "token": "v111-secret",
				"url": "https://graph.facebook.com", "version": "v23.0", "phone_id": "V111PHONE"}).insert(ignore_permissions=True)
		frappe.db.commit()

	def setUp(self):
		frappe.set_user("Administrator")
		self.settings(whatsapp_mode="Simulated", whatsapp_account=None, simulated_whatsapp_account=ACCOUNT, supervised_mode=0,
			automation_engine="FlowForge", template_purposes=[], default_escalation_user=None, flowforge_user=self.ff,
			escalation_managers=[], response_target_minutes=5)
		self.paths = []
		self.addCleanup(self.remove_files)

	def tearDown(self):
		frappe.set_user("Administrator")

	def settings(self, **kw):
		s = frappe.get_single("Titan Desk Settings")
		for table in ("template_purposes", "escalation_managers"):
			if table in kw:
				s.set(table, kw.pop(table))
		s.update(kw)
		s.save(ignore_permissions=True)
		return s

	def lead(self, label="Lead", owner=None, **kw):
		mobile = kw.pop("mobile_no", None) or f"+9197{rnd()}"
		org = kw.pop("organization", None) or f"V111 {label} {rnd()} Co"
		name = frappe.get_doc({"doctype": "CRM Lead", "first_name": f"V111 {label}", "organization": org, "mobile_no": mobile,
			"lead_owner": owner, **kw}).insert(ignore_permissions=True).name
		if not owner:
			frappe.db.set_value("CRM Lead", name, "lead_owner", None)  # Frappe CRM makes the creator the owner
		return name

	def incoming(self, lead, text="Hello"):
		user = frappe.session.user
		mode = frappe.db.get_single_value("Titan Desk Settings", "whatsapp_mode")
		if mode != "Simulated":
			frappe.db.set_single_value("Titan Desk Settings", "whatsapp_mode", "Simulated")
		frappe.set_user(self.manager)
		desk.simulate_incoming(lead, text)
		frappe.set_user(user)
		if mode != "Simulated":
			frappe.db.set_single_value("Titan Desk Settings", "whatsapp_mode", mode)
		return frappe.get_all(WA, filters={"reference_name": lead, "type": "Incoming"}, pluck="name", order_by="creation desc", limit=1)[0]

	def events(self, lead, event):
		rows = frappe.get_all("Titan Desk Event", filters={"lead": lead, "event": event}, fields=["data", "actor", "user"],
			order_by="creation asc")
		for r in rows:
			r.data = json.loads(r.data or "{}")
		return rows

	def meta_calls(self):
		"""Live mode with frappe_whatsapp's Meta call recorded, never sent."""
		from frappe_whatsapp.frappe_whatsapp.doctype.whatsapp_message.whatsapp_message import WhatsAppMessage
		calls = []

		def fake(self_, data):
			calls.append(data)
			self_.message_id = f"wamid.v111-{len(calls)}"
		self.settings(whatsapp_mode="Live", whatsapp_account=ACCOUNT)
		return calls, patch.object(WhatsAppMessage, "notify", fake)

	def outgoing(self, lead):
		return frappe.get_all(WA, filters={"reference_name": lead, "type": "Outgoing"}, fields=["name", "status", "message",
			"titan_by_person", "content_type", "attach", "template"], order_by="creation asc")

	def remove_files(self):
		for path in self.paths:
			if path and os.path.exists(path):
				os.remove(path)

	def track_files(self, *names):
		for f in frappe.get_all("File", filters={"file_name": ["like", "v111-%"]}, fields=["name", "file_url", "is_private"]):
			from frappe.utils.file_manager import get_file_path
			try:
				self.paths.append(get_file_path(f.file_url))
			except Exception:
				pass


# ==================================================================== 1. escalate from automation
class TestV111Escalation(V111Base):
	def setUp(self):
		super().setUp()
		for name, label, enabled in (("V111 rule A", REASON, 1), ("V111 rule B", REASON, 1), ("V111 rule off", "V111 disabled reason", 0)):
			if not frappe.db.exists("Titan Escalation Rule", name):
				frappe.get_doc({"doctype": "Titan Escalation Rule", "rule_name": name, "enabled": enabled, "priority": 90,
					"trigger": "Keyword", "keywords": "zzv111never", "reason_label": label, "action_assign": 1,
					"action_pause_ai": 1}).insert(ignore_permissions=True)

	def active_lead(self, owner=None):
		l = self.lead("Esc", owner=owner)
		frappe.db.set_value("CRM Lead", l, "titan_ai_status", "Active")
		return l

	def test_reasons_are_distinct_enabled_rule_labels(self):
		frappe.set_user(self.sales)
		reasons = desk.get_escalation_reasons()
		self.assertEqual(reasons.count(REASON), 1)
		self.assertNotIn("V111 disabled reason", reasons)
		self.assertEqual(reasons, escalation.escalation_reasons())

	def test_escalate_by_flowforge_user(self):
		l = self.active_lead(owner=self.sales)
		frappe.set_user(self.ff)
		c = desk.escalate_lead(l, REASON, "  Customer wants a call about the rate  ")
		frappe.set_user("Administrator")
		v = frappe.db.get_value("CRM Lead", l, ["titan_ai_status", "titan_escalation_reason"], as_dict=True)
		self.assertEqual((v.titan_ai_status, v.titan_escalation_reason), ("Paused (escalated)", REASON))
		self.assertTrue(c["state"]["escalated"])
		self.assertEqual(c["state"]["primary"], "Mark handled")
		self.assertIn(REASON, c["escalation_reasons"])
		ev = self.events(l, "Escalated")[-1]
		self.assertEqual(ev.data, {"reason": REASON, "note": "Customer wants a call about the rate", "source": "automation"})
		self.assertEqual(ev.actor, "Automation")
		# the salesperson is assigned (ToDo) and gets Frappe's in-app "assigned" notification
		self.assertTrue(frappe.db.exists("ToDo", {"reference_type": "CRM Lead", "reference_name": l, "allocated_to": self.sales,
			"status": "Open"}))
		self.assertTrue(frappe.db.exists("Notification Log", {"for_user": self.sales, "type": "Assignment", "document_name": l}))
		# Mark handled ends it and hands the lead back to the AI, as for a rule escalation
		frappe.set_user(self.sales)
		c = desk.resolve_escalation(l)
		self.assertEqual((c["lead"]["titan_ai_status"], c["lead"]["titan_escalation_reason"]), ("Active", None))

	def test_escalate_by_person_unassigned_goes_to_default_user(self):
		self.settings(default_escalation_user=self.manager)
		l = self.active_lead()
		frappe.set_user(self.sales2)
		r = desk.escalate_lead(l, REASON)
		# Frappe CRM makes the assignee the owner, so the salesperson gets the new state instead of the conversation
		self.assertTrue(r.get("access_lost"))
		self.assertEqual((r["lead"]["lead_owner"], r["lead"]["titan_escalation_reason"]), (self.manager, REASON))
		frappe.set_user("Administrator")
		self.assertTrue(frappe.db.exists("ToDo", {"reference_name": l, "allocated_to": self.manager, "status": "Open"}))
		ev = self.events(l, "Escalated")[-1]
		self.assertEqual((ev.data["source"], ev.data["note"], ev.actor), ("person", None, "Person"))
		self.assertEqual(frappe.db.get_value("CRM Lead", l, "titan_ai_status"), "Paused (escalated)")

	def test_invalid_reason_and_access_refused(self):
		l = self.active_lead(owner=self.sales)
		frappe.set_user(self.sales)
		self.assertRaises(frappe.ValidationError, desk.escalate_lead, l, "Made up reason")
		self.assertRaises(frappe.ValidationError, desk.escalate_lead, l, "V111 disabled reason")
		frappe.set_user(self.sales2)
		self.assertRaises(frappe.PermissionError, desk.escalate_lead, l, REASON)
		frappe.set_user("Administrator")
		self.assertIsNone(frappe.db.get_value("CRM Lead", l, "titan_escalation_reason"))
		t = self.active_lead()
		frappe.db.set_value("CRM Lead", t, "titan_is_test", 1)
		frappe.set_user(self.manager)
		self.assertRaises(frappe.PermissionError, desk.escalate_lead, t, REASON)
		frappe.set_user(self.admin)
		desk.escalate_lead(t, REASON)

	def test_archived_and_stopped_ai_not_changed(self):
		l = self.active_lead(owner=self.sales)
		frappe.set_user(self.manager)
		leads.archive_lead(l)
		desk.escalate_lead(l, REASON)
		v = frappe.db.get_value("CRM Lead", l, ["titan_ai_status", "titan_escalation_reason", "titan_archived"], as_dict=True)
		self.assertEqual((v.titan_ai_status, v.titan_escalation_reason, v.titan_archived), ("Stopped", REASON, 1))
		s = self.active_lead(owner=self.sales)
		desk.move_stage(s, "Converted")
		desk.escalate_lead(s, REASON)
		self.assertEqual(frappe.db.get_value("CRM Lead", s, "titan_ai_status"), "Stopped")
		# Archived with a person's hold (not Stopped): the hold stays, never "Paused (escalated)"
		h = self.active_lead(owner=self.sales)
		leads.archive_lead(h)
		frappe.db.set_value("CRM Lead", h, "titan_ai_status", "Paused (human)")
		desk.escalate_lead(h, REASON)
		self.assertEqual(frappe.db.get_value("CRM Lead", h, "titan_ai_status"), "Paused (human)")


# ==================================================================== 1. managers notified after the response target
class TestV111ManagerNotification(V111Base):
	def setUp(self):
		super().setUp()
		if not frappe.db.exists("Titan Escalation Rule", "V111 rule A"):
			frappe.get_doc({"doctype": "Titan Escalation Rule", "rule_name": "V111 rule A", "enabled": 1, "priority": 90,
				"trigger": "Keyword", "keywords": "zzv111never", "reason_label": REASON, "action_assign": 1,
				"action_pause_ai": 1}).insert(ignore_permissions=True)
		self.settings(escalation_managers=[{"user": self.manager2}], response_target_minutes=5)

	def escalate(self, owner=None, as_user=None):
		l = self.lead("Notify", owner=owner or self.sales)
		frappe.set_user(as_user or self.ff)
		desk.escalate_lead(l, REASON)
		frappe.set_user("Administrator")
		return l

	def notes(self, lead, user=None):
		return frappe.get_all("Notification Log", filters={"document_type": "CRM Lead", "document_name": lead, "type": "Alert",
			"for_user": user or self.manager2}, pluck="name")

	def test_once_per_escalation_after_the_target(self):
		l = self.escalate()
		now = now_datetime()
		escalation.notify_managers(add_to_date(now, minutes=4))
		self.assertEqual(self.notes(l), [], "not before the response target")
		escalation.notify_managers(add_to_date(now, minutes=6))
		self.assertEqual(len(self.notes(l)), 1)
		self.assertEqual(self.notes(l, self.manager), [], "only the managers chosen in Settings")
		ev = self.events(l, "Managers notified")
		self.assertEqual(len(ev), 1)
		self.assertEqual(ev[0].data["managers"], [self.manager2])
		self.assertTrue(ev[0].data["escalated_at"])
		escalation.notify_managers(add_to_date(now, minutes=8))
		self.assertEqual(len(self.notes(l)), 1, "each escalation notifies once")
		# A new escalation notifies again
		frappe.set_user(self.ff)
		desk.escalate_lead(l, REASON)
		frappe.set_user("Administrator")
		escalation.notify_managers(add_to_date(now_datetime(), minutes=6))
		self.assertEqual(len(self.notes(l)), 2)

	def test_all_sales_managers_when_none_chosen(self):
		self.settings(escalation_managers=[])
		l = self.escalate()
		escalation.notify_managers(add_to_date(now_datetime(), minutes=6))
		self.assertEqual(len(self.notes(l, self.manager)), 1)
		self.assertEqual(len(self.notes(l, self.manager2)), 1)

	def test_not_when_a_person_replied(self):
		l = self.escalate()
		self.incoming(l, "Please call")
		frappe.set_user(self.sales)
		desk.send_reply(l, "Calling you now", "WhatsApp", None, None, 0)
		frappe.set_user("Administrator")
		escalation.notify_managers(add_to_date(now_datetime(), minutes=6))
		self.assertEqual(self.notes(l), [])

	def test_test_and_archived_leads_skipped(self):
		t = self.escalate()
		frappe.db.set_value("CRM Lead", t, "titan_is_test", 1)
		a = self.escalate()
		frappe.db.set_value("CRM Lead", a, "titan_archived", 1)  # escalation reason kept: only the archive flag skips it
		escalation.notify_managers(add_to_date(now_datetime(), minutes=6))
		self.assertEqual(self.notes(t), [])
		self.assertEqual(self.notes(a), [])

	def test_scheduler_entry(self):
		from titan_desk import hooks
		every_minute = hooks.scheduler_events["cron"]["* * * * *"]
		self.assertIn("titan_desk.escalation.notify_managers", every_minute)
		self.assertIn("titan_desk.desk.run_scheduled_sends", every_minute)


# ==================================================================== 2. quotes
class TestV111Quotes(V111Base):
	def test_quote_tick_on_desk_reply(self):
		l = self.lead("Quote", owner=self.sales)
		self.incoming(l, "Rate please")
		frappe.set_user(self.sales)
		c = desk.send_reply(l, "Rate is 120/kg", "WhatsApp", None, None, 1, 1, " Q-101 ")
		self.assertEqual((c["quote"]["reference"], c["quote"]["count"], c["quote"]["no_reply"]), ("Q-101", 1, True))
		self.assertTrue(c["quote"]["sent_on"])
		desk.send_reply(l, "Revised rate 118/kg", "WhatsApp", None, None, 1, 1)
		desk.send_reply(l, "Any questions?", "WhatsApp", None, None, 1)  # not a quote
		frappe.set_user("Administrator")
		v = frappe.db.get_value("CRM Lead", l, ["titan_quote_count", "titan_quote_reference"], as_dict=True)
		self.assertEqual((v.titan_quote_count, v.titan_quote_reference), (2, None))
		self.assertEqual(len(self.events(l, "Quote sent")), 2)
		self.assertEqual(self.events(l, "Quote sent")[0].data["how"], "Desk reply")

	def test_quote_tick_on_approval(self):
		l = self.lead("QuoteAppr", owner=self.sales)
		self.incoming(l, "Rate please")
		frappe.set_user(self.ff)
		a = desk.create_approval(l, "Rate is 99/kg", is_quote=1, quote_reference="Q-9")
		self.assertEqual((a["is_quote"], a["quote_reference"]), (1, "Q-9"))
		frappe.set_user(self.manager)
		row = desk.get_approvals()
		row = next(r for r in row if r["name"] == a["name"])
		self.assertEqual((row["is_quote"], row["quote_reference"]), (1, "Q-9"))
		self.assertEqual(desk.decide_approval(a["name"], "Approved")["status"], "Sent")
		self.assertEqual(frappe.db.get_value("CRM Lead", l, ["titan_quote_count", "titan_quote_reference"]), (1, "Q-9"))
		# The approver ticks it on a reply that wasn't marked as a quote
		frappe.set_user(self.ff)
		b = desk.create_approval(l, "Final rate 97/kg")
		frappe.set_user(self.manager)
		desk.decide_approval(b["name"], "Approved", is_quote=1, quote_reference="Q-10")
		self.assertEqual(frappe.db.get_value("CRM Lead", l, ["titan_quote_count", "titan_quote_reference"]), (2, "Q-10"))
		# Rejected: no quote
		frappe.set_user(self.ff)
		r = desk.create_approval(l, "Rate 50", is_quote=1)
		frappe.set_user(self.manager)
		desk.decide_approval(r["name"], "Rejected", "Too low")
		self.assertEqual(frappe.db.get_value("CRM Lead", l, "titan_quote_count"), 2)

	def test_mark_quote_sent_by_hand(self):
		l = self.lead("QuoteHand", owner=self.sales)
		frappe.set_user(self.sales)
		day = add_days(getdate(), -2)
		c = desk.mark_quote_sent(l, f"{day} 14:35", "EM-7")
		self.assertEqual(get_datetime(c["quote"]["sent_on"]), get_datetime(f"{day} 14:35:00"), "stored as given")
		self.assertEqual((c["quote"]["count"], c["quote"]["reference"]), (1, "EM-7"))
		c = desk.mark_quote_sent(l, f"{day} 09:05:30")
		self.assertEqual(get_datetime(c["quote"]["sent_on"]), get_datetime(f"{day} 09:05:30"))
		c = desk.mark_quote_sent(l)
		self.assertEqual(c["quote"]["count"], 3)
		self.assertLess((now_datetime() - get_datetime(c["quote"]["sent_on"])).total_seconds(), 60)
		self.assertRaises(frappe.ValidationError, desk.mark_quote_sent, l, str(add_to_date(now_datetime(), minutes=5)))
		frappe.set_user(self.sales2)
		self.assertRaises(frappe.PermissionError, desk.mark_quote_sent, l)

	def test_no_reply_definition(self):
		l = self.lead("NoReply", owner=self.sales)
		self.incoming(l, "Hi")
		frappe.set_user(self.sales)
		desk.send_reply(l, "Quote attached", "WhatsApp", None, None, 1, 1, "Q-1")
		self.assertTrue(desk.get_conversation(l)["quote"]["no_reply"])
		frappe.set_user(self.manager)
		self.assertIn(l, [x["name"] for x in desk.get_pipeline(quote_no_reply=1)["leads"]])
		self.assertIn(l, [x["name"] for x in desk.get_today()["quotes_no_reply"]["leads"]])
		# An ignored message is not a reply (BR14)
		m = self.incoming(l, "ok 👍")
		frappe.set_user(self.ff)
		desk.mark_ignored(m, "Acknowledgement")
		frappe.set_user(self.sales)
		self.assertTrue(desk.get_conversation(l)["quote"]["no_reply"])
		# A real WhatsApp message is
		self.incoming(l, "Can you do 110?")
		frappe.set_user(self.sales)
		c = desk.get_conversation(l)
		self.assertFalse(c["quote"]["no_reply"])
		frappe.set_user(self.manager)
		p = desk.get_pipeline(quote_no_reply=1)["leads"]
		self.assertNotIn(l, [x["name"] for x in p])
		row = next(x for x in desk.get_pipeline()["leads"] if x["name"] == l)
		self.assertEqual((row["quote_no_reply"], bool(row["quote_sent_on"])), (False, True))
		self.assertNotIn(l, [x["name"] for x in desk.get_today()["quotes_no_reply"]["leads"]])

	def test_received_email_counts_as_reply(self):
		l = self.lead("NoReplyMail", owner=self.sales)
		frappe.set_user(self.sales)
		desk.mark_quote_sent(l, None, "Q-M")
		frappe.set_user("Administrator")
		self.assertTrue(desk.quote_no_reply(frappe.db.get_value("CRM Lead", l, ["name", "titan_quote_sent_on"], as_dict=True)))
		frappe.get_doc({"doctype": "Communication", "communication_medium": "Email", "sent_or_received": "Received",
			"reference_doctype": "CRM Lead", "reference_name": l, "subject": "Re: quote", "content": "Thanks, ordering",
			"sender": "buyer@example.com"}).insert(ignore_permissions=True)
		self.assertFalse(desk.quote_no_reply(frappe.db.get_value("CRM Lead", l, ["name", "titan_quote_sent_on"], as_dict=True)))


# ==================================================================== 3. dispatch and documents
class TestV111Dispatch(V111Base):
	def holiday_list(self, dates):
		name = f"V111 HL {rnd()}"
		frappe.get_doc({"doctype": "Holiday List", "holiday_list_name": name, "from_date": "2026-01-01", "to_date": "2027-12-31",
			"holidays": [{"holiday_date": d, "description": "Off", "weekly_off": 0} for d in dates]}).insert(ignore_permissions=True)
		return name

	def test_due_dates_without_holiday_list_mon_to_sat(self):
		with patch("titan_desk.dispatch.default_holiday_list", return_value=None):
			hol = dispatch.holidays()
			# Saturday 5 Dec 2026 → LR on Monday 7 Dec (Sunday off); Friday → Saturday
			st = dispatch.documents_status({"titan_dispatch_date": "2026-12-05"}, hol, now="2026-12-05 10:00:00")
			due = {i["doc"]: i["due_on"] for i in st["items"]}
			self.assertEqual(due, {"MTC": "2026-12-05", "LR": "2026-12-07", "Invoice": "2026-12-05"})
			self.assertEqual(dispatch.add_business_days("2026-12-04", 1, hol), getdate("2026-12-05"))

	def test_due_dates_with_company_holiday_list(self):
		# Weekly offs Saturday and Sunday, plus a holiday on Monday 7 Dec
		hl = self.holiday_list(["2026-12-05", "2026-12-06", "2026-12-07"])
		company = frappe.new_doc("Company")
		company.update({"company_name": f"V111 Co {rnd()}", "abbr": f"V{rnd()}"[:5], "default_currency": "INR", "country": "India",
			"default_holiday_list": hl})
		company.name = company.company_name
		company.db_insert()
		with patch("titan_desk.dispatch.frappe.defaults.get_global_default", return_value=company.name):
			self.assertEqual(dispatch.default_holiday_list(), hl)
			st = dispatch.documents_status({"titan_dispatch_date": "2026-12-04"}, now="2026-12-04 09:00:00")
		self.assertEqual({i["doc"]: i["due_on"] for i in st["items"]}, {"MTC": "2026-12-04", "LR": "2026-12-08", "Invoice": "2026-12-04"})
		self.assertFalse(any(i["overdue"] for i in st["items"]))

	def test_overdue(self):
		with patch("titan_desk.dispatch.default_holiday_list", return_value=None):
			row = {"titan_dispatch_date": "2026-12-01", "titan_mtc_sent_on": "2026-12-01 18:00:00"}
			st = dispatch.documents_status(row, now="2026-12-01 23:59:00")
			self.assertEqual(dispatch.overdue_labels(st), [], "not before the due day has ended")
			st = dispatch.documents_status(row, now="2026-12-02 00:01:00")
			self.assertEqual(dispatch.overdue_labels(st), ["Invoice"])
			st = dispatch.documents_status(row, now="2026-12-03 08:00:00")
			self.assertEqual(dispatch.overdue_labels(st), ["LR", "Invoice"])
			self.assertEqual(dispatch.documents_status({}, now="2026-12-03")["items"][0]["due_on"], None)

	def test_set_dispatch_date_pipeline_and_today(self):
		with patch("titan_desk.dispatch.default_holiday_list", return_value=None):
			mine = self.lead("Disp", owner=self.sales)
			other = self.lead("Disp2", owner=self.sales2)
			today_lead = self.lead("DispToday", owner=self.sales)
			frappe.set_user(self.sales)
			c = dispatch.set_dispatch_date(mine, str(add_days(getdate(), -5)))
			self.assertEqual(c["documents"]["dispatch_date"], str(add_days(getdate(), -5)))
			self.assertEqual([i["overdue"] for i in c["documents"]["items"]], [True, True, True])
			self.assertEqual(self.events(mine, "Dispatch set")[-1].data["date"], str(add_days(getdate(), -5)))
			dispatch.set_dispatch_date(today_lead, str(getdate()))
			self.assertRaises(frappe.PermissionError, dispatch.set_dispatch_date, other, str(getdate()))
			frappe.set_user(self.sales2)
			dispatch.set_dispatch_date(other, str(add_days(getdate(), -5)))
			frappe.set_user("Administrator")
			frappe.db.set_value("CRM Lead", mine, "titan_mtc_sent_on", now_datetime())
			frappe.set_user(self.sales)
			card = desk.get_today()["documents_owed"]
			self.assertEqual(card["scope"], "mine")
			by = {r["name"]: r for r in card["leads"]}
			self.assertNotIn(other, by)
			self.assertEqual(by[mine]["overdue"], ["LR", "Invoice"])
			self.assertEqual((by[today_lead]["overdue"], by[today_lead]["due"]), ([], ["MTC", "Invoice"]))
			frappe.set_user(self.manager)
			card = desk.get_today()["documents_owed"]
			self.assertEqual(card["scope"], "team")
			self.assertTrue({mine, other} <= {r["name"] for r in card["leads"]})
			p = desk.get_pipeline(documents_overdue=1)["leads"]
			names = {x["name"]: x for x in p}
			self.assertTrue({mine, other} <= set(names))
			self.assertNotIn(today_lead, names)
			self.assertEqual(names[mine]["documents_overdue"], ["LR", "Invoice"])
			# cleared
			frappe.set_user(self.sales)
			c = dispatch.set_dispatch_date(mine, None)
			self.assertIsNone(c["documents"]["dispatch_date"])

	def upload(self, lead, user, private=1, name="v111-mtc.pdf"):
		frappe.set_user(user)
		f = frappe.get_doc({"doctype": "File", "file_name": name, "content": pdf_bytes(), "is_private": private,
			"attached_to_doctype": "CRM Lead", "attached_to_name": lead}).insert(ignore_permissions=True)
		frappe.set_user("Administrator")
		self.track_files()
		return f

	def test_send_document_with_a_fresh_unattached_upload(self):
		"""The desk uploads unattached (a manager may lack Frappe CRM's edit right on the lead); send_document attaches the
		person's own file to the lead. Someone else's unattached file is refused."""
		l = self.lead("DocFresh", owner=self.sales)
		self.incoming(l, "Send the invoice please")
		frappe.set_user(self.manager)
		mine = frappe.get_doc({"doctype": "File", "file_name": "v111-inv.pdf", "content": pdf_bytes(), "is_private": 1}).insert()
		frappe.set_user(self.sales)
		theirs = frappe.get_doc({"doctype": "File", "file_name": "v111-other.pdf", "content": pdf_bytes(), "is_private": 1}).insert()
		frappe.set_user("Administrator")
		self.track_files()
		calls, patched = self.meta_calls()
		with patched:
			frappe.set_user(self.manager)
			self.assertRaises(frappe.PermissionError, dispatch.send_document, l, "Invoice", theirs.file_url, "WhatsApp")
			dispatch.send_document(l, "Invoice", mine.file_url, "WhatsApp")
		frappe.set_user("Administrator")
		self.track_files()
		self.assertEqual(frappe.db.get_value("File", mine.name, ["attached_to_doctype", "attached_to_name"]), ("CRM Lead", l))
		self.assertIsNone(frappe.db.get_value("File", theirs.name, "attached_to_name"))
		self.assertTrue(frappe.db.get_value("CRM Lead", l, "titan_invoice_sent_on"))

	def test_send_document_on_whatsapp_inside_window(self):
		l = self.lead("DocWA", owner=self.sales)
		self.incoming(l, "Send the MTC please")
		f = self.upload(l, self.sales)
		self.settings(supervised_mode=1, supervised_start=None, supervised_weeks=None)
		calls, patched = self.meta_calls()
		with patched:
			frappe.set_user(self.sales)
			c = desk.get_conversation(l)
			c = dispatch.send_document(l, "MTC", f.file_url, "WhatsApp", "MTC for PO 12")
		frappe.set_user("Administrator")
		self.track_files()
		self.assertEqual(len(calls), 1)
		self.assertEqual(calls[0]["type"], "document")
		self.assertEqual(calls[0]["document"]["caption"], "MTC for PO 12")
		# Meta fetches the document from a public link: a private upload is sent from a public copy on the lead
		link = calls[0]["document"]["link"]
		self.assertIn("/files/", link)
		self.assertNotIn("/private/", link)
		self.assertTrue(frappe.db.get_value("File", f.name, "is_private"), "the original stays private")
		m = self.outgoing(l)[-1]
		self.assertEqual((m.status, m.titan_by_person, m.content_type), ("Success", 1, "document"))
		self.assertTrue(c["documents"]["items"][0]["sent_on"])
		self.assertTrue(frappe.db.get_value("CRM Lead", l, "titan_mtc_sent_on"))
		self.assertIsNone(frappe.db.get_value("CRM Lead", l, "titan_lr_sent_on"))
		ev = self.events(l, "Document sent")[-1].data
		self.assertEqual((ev["doc"], ev["channel"], ev["message"]), ("MTC", "WhatsApp", m.name))

	def test_document_held_for_flowforge_counts_as_sent_on_release(self):
		"""Owner, 8 Dec 2026: a document FlowForge sends in supervised mode is held, and counts as sent when approved."""
		l = self.lead("DocHeld", owner=self.sales)
		self.incoming(l, "Send the LR please")
		f = self.upload(l, self.ff)
		self.settings(supervised_mode=1, supervised_start=None, supervised_weeks=None)
		calls, patched = self.meta_calls()
		with patched:
			frappe.set_user(self.ff)
			dispatch.send_document(l, "LR", f.file_url, "WhatsApp", "LR 4471")
			frappe.set_user("Administrator")
			self.assertEqual(calls, [])
			self.assertIsNone(frappe.db.get_value("CRM Lead", l, "titan_lr_sent_on"))
			m = self.outgoing(l)[-1]
			self.assertEqual(m.status, "Held")
			a = frappe.db.get_value(APPROVAL, {"held_message": m.name}, "name")
			frappe.set_user(self.manager)
			desk.decide_approval(a, "Approved")
		frappe.set_user("Administrator")
		self.track_files()
		self.assertEqual(len(calls), 1)
		self.assertTrue(frappe.db.get_value("CRM Lead", l, "titan_lr_sent_on"))
		self.assertTrue(any(e.data.get("released") for e in self.events(l, "Document sent")))

	def test_send_document_refused_outside_window_and_bad_input(self):
		l = self.lead("DocOut", owner=self.sales)
		f = self.upload(l, self.sales)
		frappe.set_user(self.sales)
		self.assertRaisesRegex(frappe.ValidationError, "24 hours", dispatch.send_document, l, "LR", f.file_url, "WhatsApp")
		self.assertRaises(frappe.ValidationError, dispatch.send_document, l, "Packing list", f.file_url, "WhatsApp")
		self.assertRaises(frappe.ValidationError, dispatch.send_document, l, "LR", f.file_url, "SMS")
		other = self.lead("DocOther", owner=self.sales)
		self.assertRaises(frappe.PermissionError, dispatch.send_document, other, "LR", f.file_url, "Email")
		frappe.set_user(self.sales2)
		self.assertRaises(frappe.PermissionError, dispatch.send_document, l, "LR", f.file_url, "Email")
		frappe.set_user("Administrator")
		self.assertIsNone(frappe.db.get_value("CRM Lead", l, "titan_lr_sent_on"))
		self.assertEqual(self.outgoing(l), [])

	def test_send_document_by_email_attachment(self):
		acc = "V111 Email Out"
		if not frappe.db.exists("Email Account", acc):
			a = frappe.new_doc("Email Account")
			a.update({"email_account_name": acc, "email_id": "v111-out@titan.example", "enable_outgoing": 1, "default_outgoing": 1,
				"smtp_server": "smtp.invalid", "smtp_port": 587, "awaiting_password": 0})
			a.name = acc
			a.db_insert()
		frappe.local.outgoing_email_account = {}
		l = self.lead("DocMail", owner=self.sales, email=f"v111.buyer.{rnd()}@example.com")
		f = self.upload(l, self.sales, name="v111-invoice.pdf")
		frappe.set_user(self.sales)
		c = dispatch.send_document(l, "Invoice", f.file_url, "Email", "Invoice 778 attached")
		frappe.set_user("Administrator")
		self.track_files()
		frappe.local.outgoing_email_account = {}
		ev = self.events(l, "Document sent")[-1].data
		comm = frappe.get_doc("Communication", ev["communication"])
		self.assertEqual((comm.sent_or_received, comm.has_attachment, comm.reference_name), ("Sent", 1, l))
		self.assertIn("Invoice 778 attached", comm.content)
		self.assertTrue(frappe.db.exists("File", {"attached_to_doctype": "Communication", "attached_to_name": comm.name,
			"file_url": f.file_url}))
		self.assertTrue(c["documents"]["items"][2]["sent_on"])
		self.assertTrue(frappe.db.get_value("CRM Lead", l, "titan_invoice_sent_on"))


# ==================================================================== 4. repeat buyer
class TestV111RepeatBuyer(V111Base):
	def won_stage(self):
		stages = frappe.get_all("CRM Lead Status", filters={"type": "Won", "name": ["!=", "Converted"]}, pluck="name")
		if stages:
			return stages[0]
		return frappe.get_doc({"doctype": "CRM Lead Status", "lead_status": "V111 Won", "type": "Won"}).insert(ignore_permissions=True).name

	def test_same_mobile_converted_to_deal(self):
		mobile = f"+9198{rnd()}"
		w = self.lead("Won", mobile_no=mobile)
		frappe.db.set_value("CRM Lead", w, "converted", 1)
		n = self.lead("Again", mobile_no=mobile)
		self.assertEqual(frappe.db.get_value("CRM Lead", n, ["titan_repeat_buyer", "titan_repeat_buyer_manual"]), (1, 0))
		self.assertEqual(self.events(n, "Repeat buyer")[0].data["how"], "Automatic")
		self.assertFalse(leads.is_repeat_buyer(w), "only an earlier lead counts")

	def test_company_name_ignoring_case_and_spaces_stage_converted(self):
		org = f"Acme Steel {rnd()} Pvt"
		self.lead("WonOrg", organization=org, status="Converted")
		n = self.lead("AgainOrg", organization="  " + org.upper().replace(" ", "  ") + " ")
		self.assertEqual(frappe.db.get_value("CRM Lead", n, "titan_repeat_buyer"), 1)

	def test_stage_of_type_won_is_not_an_order(self):
		"""Owner, 8 Dec 2026: only real orders count; a stage of type Won such as "Qualified" doesn't."""
		org = f"Beta Forge {rnd()}"
		self.lead("Open", organization=org, status="New")
		self.assertEqual(frappe.db.get_value("CRM Lead", self.lead("NotYet", organization=org), "titan_repeat_buyer"), 0)
		self.lead("WonType", organization=org, status=self.won_stage())
		self.assertEqual(frappe.db.get_value("CRM Lead", self.lead("StillNot", organization=org), "titan_repeat_buyer"), 0)
		self.lead("Ordered", organization=org, status="Converted")
		self.assertEqual(frappe.db.get_value("CRM Lead", self.lead("Now", organization=org), "titan_repeat_buyer"), 1)

	def test_test_leads_never_count(self):
		mobile = f"+9198{rnd()}"
		t = self.lead("TestWon", mobile_no=mobile)
		frappe.db.set_value("CRM Lead", t, {"converted": 1, "titan_is_test": 1})
		self.assertEqual(frappe.db.get_value("CRM Lead", self.lead("Real", mobile_no=mobile), "titan_repeat_buyer"), 0)

	def test_manual_set_sticks_and_patch(self):
		org = f"Gamma Tubes {rnd()}"
		self.lead("WonP", organization=org, status="Converted")
		a = self.lead("ExistingOpen", organization=org)
		b = self.lead("ManualOff", organization=org)
		c = self.lead("Closed", organization=org)
		frappe.db.set_value("CRM Lead", c, "status", "Junk")
		for x in (a, c):
			frappe.db.set_value("CRM Lead", x, "titan_repeat_buyer", 0)  # as before 1.1.1
		frappe.set_user(self.manager)
		conv = leads.set_repeat_buyer(b, 0)
		self.assertEqual((conv["lead"]["titan_repeat_buyer"], conv["lead"]["titan_repeat_buyer_manual"]), (0, 1))
		frappe.set_user("Administrator")
		ev = self.events(b, "Repeat buyer")[-1].data
		self.assertEqual((ev["value"], ev["how"]), (0, "Set by hand"))
		self.assertIn(a, leads.open_lead_names())
		self.assertNotIn(c, leads.open_lead_names())
		from titan_desk.patches import mark_repeat_buyers
		mark_repeat_buyers.execute()
		self.assertEqual(frappe.db.get_value("CRM Lead", a, "titan_repeat_buyer"), 1)
		self.assertEqual(frappe.db.get_value("CRM Lead", b, "titan_repeat_buyer"), 0, "a manual clear sticks")
		self.assertEqual(frappe.db.get_value("CRM Lead", c, "titan_repeat_buyer"), 0, "closed leads are not touched")
		# manual set on a new lead sticks too (insert with the manual flag)
		d = frappe.get_doc({"doctype": "CRM Lead", "first_name": "V111 Manual", "organization": org, "titan_repeat_buyer": 0,
			"titan_repeat_buyer_manual": 1}).insert(ignore_permissions=True).name
		self.assertEqual(frappe.db.get_value("CRM Lead", d, "titan_repeat_buyer"), 0)

	def test_set_repeat_buyer_access_and_shown(self):
		l = self.lead("RB", owner=self.sales)
		frappe.set_user(self.sales2)
		self.assertRaises(frappe.PermissionError, leads.set_repeat_buyer, l, 1)
		frappe.set_user(self.sales)
		c = leads.set_repeat_buyer(l, "1")
		self.assertEqual(c["lead"]["titan_repeat_buyer"], 1)
		frappe.set_user(self.manager)
		row = next(x for x in desk.get_pipeline()["leads"] if x["name"] == l)
		self.assertEqual(row["repeat_buyer"], 1)


# ==================================================================== 5. send at a set time
class TestV111Scheduling(V111Base):
	def setUp(self):
		super().setUp()
		# Records stay until the class ends: replies scheduled by earlier tests (or on the site) must not be sent here.
		frappe.db.sql("update `tabTitan Reply Approval` set status = 'Rejected' where status = 'Scheduled'")
	def approval(self, lead, draft="Will call you at 5", **kw):
		frappe.set_user(self.ff)
		a = desk.create_approval(lead, draft, **kw)
		frappe.set_user(self.manager)
		return a["name"]

	def windowed_lead(self, hours_ago=1, owner=None):
		l = self.lead("Sched", owner=owner)
		self.incoming(l, "Hi")
		last = add_to_date(now_datetime(), hours=-hours_ago)
		frappe.db.set_value("CRM Lead", l, "titan_last_inbound", last)
		return l, get_datetime(frappe.db.get_value("CRM Lead", l, "titan_last_inbound"))

	def test_scheduled_not_sent_and_listed(self):
		l, last = self.windowed_lead()
		a = self.approval(l)
		when = add_to_date(now_datetime(), hours=2)
		row = desk.decide_approval(a, "Approved", send_after=str(when))
		self.assertEqual(row["status"], "Scheduled")
		self.assertLess(abs((get_datetime(row["send_after"]) - when).total_seconds()), 1)
		self.assertIsNone(row["send_note"])
		self.assertEqual(get_datetime(row["window_closes_at"]), add_to_date(last, hours=24))
		self.assertEqual(self.outgoing(l), [], "not sent")
		self.assertEqual(self.events(l, "Reply scheduled")[-1].data["approval"], a)
		self.assertIn(a, [r["name"] for r in desk.get_approvals(status="Scheduled")])
		self.assertNotIn(a, [r["name"] for r in desk.get_approvals()])
		c = desk.get_conversation(l)
		self.assertEqual([r["name"] for r in c["scheduled"]], [a])
		self.assertEqual(get_datetime(c["window_closes_at"]), add_to_date(last, hours=24))
		self.assertIsNone(c["pending_approval"])
		# decided: a second decision is refused; the REST/form can't change it
		self.assertRaises(frappe.ValidationError, desk.decide_approval, a, "Approved")
		frappe.set_user("Administrator")
		doc = frappe.get_doc(APPROVAL, a)
		doc.send_after = add_to_date(now_datetime(), hours=5)
		self.assertRaises(frappe.PermissionError, doc.save)

	def test_brought_forward_before_window_closes(self):
		l, last = self.windowed_lead(hours_ago=1)
		a = self.approval(l)
		row = desk.decide_approval(a, "Approved", send_after=str(add_to_date(now_datetime(), hours=30)))
		closes = add_to_date(last, hours=24)
		latest = add_to_date(closes, minutes=-10)
		self.assertEqual(row["status"], "Scheduled")
		self.assertEqual(get_datetime(row["send_after"]), latest)
		self.assertEqual(row["send_note"], f"Brought forward to {latest.strftime('%H:%M')}: the WhatsApp window closes at "
			f"{closes.strftime('%H:%M')}")
		# with a delay in minutes, inside the window: kept as asked
		b = self.approval(l, "Second")
		row = desk.decide_approval(b, "Approved", send_delay_minutes=45)
		self.assertLess(abs((get_datetime(row["send_after"]) - add_to_date(now_datetime(), minutes=45)).total_seconds()), 5)
		self.assertIsNone(row["send_note"])

	def test_sent_immediately_with_less_than_10_minutes_left(self):
		l, last = self.windowed_lead(hours_ago=23.9)
		a = self.approval(l)
		row = desk.decide_approval(a, "Approved", send_after=str(add_to_date(now_datetime(), hours=1)))
		self.assertEqual(row["status"], "Sent")
		self.assertTrue(row["send_note"].startswith("Sent at once: the WhatsApp window closes at "))
		self.assertEqual(len(self.outgoing(l)), 1)

	def test_templates_not_brought_forward(self):
		tpl = make_template("v111_followup", "Hello {{1}}, any update on your enquiry?")
		self.settings(template_purposes=[{"purpose": "Follow-up", "template": tpl, "placeholder_map": json.dumps({"1": "first_name"})}])
		l, _ = self.windowed_lead(hours_ago=30)  # window closed: only a template can go
		a = self.approval(l, None, purpose="Follow-up")
		when = add_to_date(now_datetime(), hours=40)
		row = desk.decide_approval(a, "Approved", send_after=str(when))
		self.assertEqual((row["status"], row["send_note"], row["window_closes_at"]), ("Scheduled", None, None))
		self.assertLess(abs((get_datetime(row["send_after"]) - when).total_seconds()), 1)
		self.assertEqual(row["template"]["name"], tpl)
		frappe.set_user("Administrator")
		self.assertEqual(desk.run_scheduled_sends(add_to_date(now_datetime(), hours=39)), 0)
		self.assertEqual(desk.run_scheduled_sends(add_to_date(when, minutes=1)), 1)
		m = self.outgoing(l)[-1]
		self.assertEqual((m.template, m.titan_by_person), (tpl, 1))
		self.assertIn("V111 Sched", m.message)
		self.assertEqual(frappe.db.get_value(APPROVAL, a, "status"), "Sent")

	def test_job_sends_due_once_in_supervised_mode(self):
		self.settings(supervised_mode=1, supervised_start=None, supervised_weeks=None)
		l, _ = self.windowed_lead()
		a = self.approval(l, "Scheduled hello", is_quote=1, quote_reference="Q-S")
		when = add_to_date(now_datetime(), hours=2)
		self.assertEqual(desk.decide_approval(a, "Approved", send_after=str(when))["status"], "Scheduled")
		calls, patched = self.meta_calls()
		frappe.set_user("Administrator")
		with patched:
			self.assertEqual(desk.run_scheduled_sends(add_to_date(when, minutes=-1)), 0)
			self.assertEqual(calls, [])
			self.assertEqual(desk.run_scheduled_sends(add_to_date(when, minutes=1)), 1)
			self.assertEqual(desk.run_scheduled_sends(add_to_date(when, minutes=2)), 0)
		self.assertEqual(len(calls), 1)
		self.assertEqual(calls[0]["text"]["body"], "Scheduled hello")
		out = self.outgoing(l)
		self.assertEqual(len(out), 1)
		self.assertEqual((out[0].status, out[0].titan_by_person), ("Success", 1))
		v = frappe.db.get_value(APPROVAL, a, ["status", "sent_message", "decided_by"], as_dict=True)
		self.assertEqual((v.status, v.sent_message, v.decided_by), ("Sent", out[0].name, self.manager))
		self.assertEqual(frappe.db.get_value("CRM Lead", l, ["titan_quote_count", "titan_quote_reference"]), (1, "Q-S"))

	def test_send_now_and_cancel(self):
		l, _ = self.windowed_lead(owner=self.sales)
		a = self.approval(l, "Send now please")
		desk.decide_approval(a, "Approved", option="Standard", text="Send now please (edited)", send_delay_minutes=90)
		frappe.set_user(self.sales2)
		self.assertRaises(frappe.PermissionError, desk.send_scheduled_now, a)
		self.assertRaises(frappe.PermissionError, desk.cancel_scheduled, a)
		frappe.set_user(self.sales)
		row = desk.send_scheduled_now(a)
		self.assertEqual((row["status"], row["sent_text"], row["edited"]), ("Sent", "Send now please (edited)", 1))
		self.assertRaises(frappe.ValidationError, desk.cancel_scheduled, a)
		b = self.approval(l, "Cancel me")
		desk.decide_approval(b, "Approved", send_delay_minutes=90)
		frappe.set_user(self.sales)
		row = desk.cancel_scheduled(b)
		self.assertEqual((row["status"], row["send_after"], row["decided_by"], row["send_note"]), ("Pending", None, None, None))
		self.assertEqual(self.events(l, "Schedule cancelled")[-1].data, {"approval": b, "how": "Cancelled"})
		self.assertIn(b, [r["name"] for r in desk.get_approvals()])
		self.assertEqual(len(self.outgoing(l)), 1)
		# approved again without a time: sent now
		self.assertEqual(desk.decide_approval(b, "Approved")["status"], "Sent")

	def test_flowforge_send_after_on_the_draft(self):
		l, _ = self.windowed_lead()
		a = self.approval(l, "Later from FlowForge", send_delay_minutes=60)
		self.assertTrue(frappe.db.get_value(APPROVAL, a, "send_after"))
		row = desk.decide_approval(a, "Approved")
		self.assertEqual(row["status"], "Scheduled")
		# a REST insert can't carry the desk's note
		frappe.set_user("Administrator")
		self.assertRaises(frappe.PermissionError, frappe.get_doc({"doctype": APPROVAL, "lead": l, "draft": "x",
			"send_note": "Brought forward"}).insert)

	def test_window_closed_at_send_time_goes_back_to_pending(self):
		"""Owner, 8 Dec 2026: back to Pending with a note (not Failed)."""
		l, _ = self.windowed_lead()
		a = self.approval(l)
		desk.decide_approval(a, "Approved", send_delay_minutes=60)
		frappe.db.set_value("CRM Lead", l, "titan_last_inbound", add_to_date(now_datetime(), hours=-25))
		frappe.set_user("Administrator")
		self.assertEqual(desk.run_scheduled_sends(add_to_date(now_datetime(), minutes=61)), 0)
		v = frappe.db.get_value(APPROVAL, a, ["status", "send_note", "send_after"], as_dict=True)
		self.assertEqual((v.status, v.send_after), ("Pending", None))
		self.assertIn("Window closed before it was sent", v.send_note)
		self.assertEqual(self.outgoing(l), [])

	def test_archived_and_test_rules_hold(self):
		l, _ = self.windowed_lead(owner=self.sales)
		a = self.approval(l)
		desk.decide_approval(a, "Approved", send_delay_minutes=30)
		frappe.set_user(self.manager)
		leads.archive_lead(l)
		self.assertNotIn(a, [r["name"] for r in desk.get_approvals(status="Scheduled")])
		frappe.set_user("Administrator")
		self.assertEqual(desk.run_scheduled_sends(add_to_date(now_datetime(), minutes=31)), 0)
		self.assertEqual(frappe.db.get_value(APPROVAL, a, "status"), "Pending")
		self.assertEqual(self.events(l, "Schedule cancelled")[-1].data["how"], "Lead archived")
		self.assertEqual(self.outgoing(l), [])
		# test leads: admins only
		t, _ = self.windowed_lead()
		frappe.db.set_value("CRM Lead", t, "titan_is_test", 1)
		frappe.set_user(self.ff)
		b = desk.create_approval(t, "Test lead reply")["name"]
		frappe.set_user(self.admin)
		desk.decide_approval(b, "Approved", send_delay_minutes=30)
		frappe.set_user(self.manager)
		self.assertNotIn(b, [r["name"] for r in desk.get_approvals(status="Scheduled")])
		self.assertRaises(frappe.PermissionError, desk.cancel_scheduled, b)
		self.assertRaises(frappe.PermissionError, desk.send_scheduled_now, b)
		frappe.set_user(self.admin)
		self.assertIn(b, [r["name"] for r in desk.get_approvals(status="Scheduled")])

	def test_held_notification_cannot_be_scheduled(self):
		tpl = make_template("v111_notif_tpl", "Hello {{1}}, your brochure")
		l = self.lead("Notif")
		self.settings(supervised_mode=1, supervised_start=frappe.utils.today(), supervised_weeks=5)
		calls, meta = self.meta_calls()
		n = frappe.get_doc({"doctype": "WhatsApp Notification", "notification_name": f"v111-notif-{rnd()}",
			"reference_doctype": "CRM Lead", "template": tpl, "field_name": "mobile_no", "notification_type": "DocType Event",
			"doctype_event": "After Insert", "whatsapp_account": ACCOUNT, "fields": [{"field_name": "first_name"}],
			"disabled": 1}).insert(ignore_permissions=True)
		n.disabled = 0
		with meta:
			n.send_template_message(frappe.get_doc("CRM Lead", l))
		self.assertEqual(calls, [])
		frappe.db.set_value("WhatsApp Notification", n.name, "disabled", 0)
		a = frappe.db.get_value(APPROVAL, {"lead": l, "status": "Pending"}, "name")
		self.assertEqual(frappe.db.get_value(APPROVAL, a, "notification"), n.name)
		frappe.set_user(self.manager)
		self.assertRaisesRegex(frappe.ValidationError, "can't be scheduled", desk.decide_approval, a, "Approved",
			send_delay_minutes=30)
		self.assertRaises(frappe.ValidationError, desk.decide_approval, a, "Approved", send_after=str(add_to_date(now_datetime(), hours=1)))
		self.assertEqual(frappe.db.get_value(APPROVAL, a, "status"), "Pending")

	def test_flowforge_approval_not_sent_once_supervised(self):
		l, _ = self.windowed_lead()
		frappe.set_user(self.ff)
		a = desk.create_approval(l, "Auto approved")["name"]
		desk.decide_approval(a, "Approved", send_delay_minutes=30)
		self.settings(supervised_mode=1, supervised_start=None, supervised_weeks=None)
		frappe.set_user(self.ff)
		self.assertRaises(frappe.PermissionError, desk.send_scheduled_now, a)
		frappe.set_user("Administrator")
		desk.run_scheduled_sends(add_to_date(now_datetime(), minutes=31))
		self.assertEqual(frappe.db.get_value(APPROVAL, a, "status"), "Pending")
		self.assertEqual(self.outgoing(l), [])
