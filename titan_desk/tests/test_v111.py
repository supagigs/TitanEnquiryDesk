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
		# Owner answer (lead): managers are only notified of escalations after the go-live time; these tests backdate.
		frappe.db.set_default("titan_desk_manager_notify_since", "2000-01-01 00:00:00")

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

	def test_archived_refused_and_stopped_ai_not_changed(self):
		"""Owner answer (lead): escalating an archived lead is refused ("Restore the lead first"); nothing changes."""
		l = self.active_lead(owner=self.sales)
		frappe.set_user(self.manager)
		leads.archive_lead(l)
		self.assertRaises(frappe.ValidationError, desk.escalate_lead, l, REASON)
		v = frappe.db.get_value("CRM Lead", l, ["titan_ai_status", "titan_escalation_reason", "titan_archived"], as_dict=True)
		self.assertEqual((v.titan_ai_status, v.titan_escalation_reason, v.titan_archived), ("Stopped", None, 1))
		s = self.active_lead(owner=self.sales)
		desk.move_stage(s, "Converted")
		desk.escalate_lead(s, REASON)
		self.assertEqual(frappe.db.get_value("CRM Lead", s, "titan_ai_status"), "Stopped")
		# Archived with a person's hold (not Stopped): refused too, the hold stays
		h = self.active_lead(owner=self.sales)
		leads.archive_lead(h)
		frappe.db.set_value("CRM Lead", h, "titan_ai_status", "Paused (human)")
		self.assertRaises(frappe.ValidationError, desk.escalate_lead, h, REASON)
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



# ==================================================================== 3b. documents by email only (owner answer, 8 Dec 2026)
def ensure_email_account(test):
	acc = "V111 Email Out"
	if not frappe.db.exists("Email Account", acc):
		a = frappe.new_doc("Email Account")
		a.update({"email_account_name": acc, "email_id": "v111-out@titan.example", "enable_outgoing": 1, "default_outgoing": 1,
			"smtp_server": "smtp.invalid", "smtp_port": 587, "awaiting_password": 0})
		a.name = acc
		a.db_insert()
	frappe.local.outgoing_email_account = {}
	test.addCleanup(lambda: setattr(frappe.local, "outgoing_email_account", {}))


class TestV111DocumentsByEmail(V111Base):
	def setUp(self):
		super().setUp()
		ensure_email_account(self)
		self.start = now_datetime()
		# the jobs below run at "now": no business hours, so they don't depend on the time of day (D1 has its own test)
		self.settings(business_hours_start=None, business_hours_end=None)

	def mail_lead(self, label="Doc", owner=None, window=True, **kw):
		kw.setdefault("email", f"v111.buyer.{rnd()}@example.com")
		l = self.lead(label, owner=owner or self.sales, **kw)
		if window:
			self.incoming(l, "Please send the documents")
		return l

	def fresh_upload(self, user, name="v111-doc.pdf"):
		"""As the desk does: uploaded unattached by the person; send_document attaches it to the lead."""
		frappe.set_user(user)
		f = frappe.get_doc({"doctype": "File", "file_name": name, "content": pdf_bytes(), "is_private": 1}).insert()
		frappe.set_user("Administrator")
		self.track_files()
		return f

	def public_files_since(self):
		return frappe.get_all("File", filters={"is_private": 0, "is_folder": 0, "creation": [">=", self.start]}, pluck="name")

	def receipt(self, lead, doc="MTC"):
		spec = dispatch.DOCS[doc]
		return frappe.db.get_value("CRM Lead", lead, [spec["field"], spec["received"], spec["reminders"], spec["last_reminder"]],
			as_dict=True)

	def doc_template(self, purpose="Document sent", name="v111_doc_sent", body="Hello {{1}}, we emailed you the {{2}}. Please confirm."):
		tpl = make_template(name, body)
		rows = [r.as_dict() for r in frappe.get_single("Titan Desk Settings").get("template_purposes") or [] if r.purpose != purpose]
		rows = [{"purpose": r["purpose"], "template": r["template"], "placeholder_map": r["placeholder_map"]} for r in rows]
		self.settings(template_purposes=rows + [{"purpose": purpose, "template": tpl,
			"placeholder_map": json.dumps({"1": "first_name", "2": "document_title"})}])
		return tpl

	def test_email_only_private_attachment_and_acknowledgement_inside_window(self):
		l = self.mail_lead("DocMail")
		email = frappe.db.get_value("CRM Lead", l, "email")
		f = self.fresh_upload(self.sales, "v111-invoice.pdf")
		other = self.fresh_upload(self.sales2, "v111-other.pdf")
		frappe.set_user(self.sales)
		self.assertRaises(frappe.PermissionError, dispatch.send_document, l, "Invoice", other.file_url)
		c = dispatch.send_document(l, "Invoice", f.file_url, "Invoice 778 attached")
		frappe.set_user("Administrator")
		self.track_files()
		# the email, with the private file attached as is
		ev = self.events(l, "Document sent")[-1].data
		self.assertEqual((ev["doc"], ev["channel"]), ("Invoice", "Email"))
		comm = frappe.get_doc("Communication", ev["communication"])
		self.assertEqual((comm.sent_or_received, comm.has_attachment, comm.reference_name), ("Sent", 1, l))
		self.assertIn("Invoice 778 attached", comm.content)
		att = frappe.get_all("File", filters={"attached_to_doctype": "Communication", "attached_to_name": comm.name},
			fields=["file_url", "is_private"])
		self.assertEqual([(a.file_url, a.is_private) for a in att], [(f.file_url, 1)])
		self.assertEqual(frappe.db.get_value("File", f.name, ["is_private", "attached_to_name"]), (1, l))
		self.assertEqual(self.public_files_since(), [], "no File is made public")
		# marked sent; the acknowledgement went at once on WhatsApp, as free text inside the window
		r = self.receipt(l, "Invoice")
		self.assertTrue(r.titan_invoice_sent_on and r.titan_invoice_last_reminder)
		self.assertEqual((r.titan_invoice_reminders, r.titan_invoice_received_on), (0, None))
		out = self.outgoing(l)
		self.assertEqual(len(out), 1, "no document goes on WhatsApp, only the acknowledgement")
		self.assertEqual(out[0].message, f"We've emailed you the Invoice at {email}. Please confirm you received it.")
		self.assertEqual((out[0].content_type, out[0].attach, out[0].titan_by_person), ("text", None, 0))
		item = c["documents"]["items"][2]
		self.assertTrue(item["sent_on"])
		self.assertEqual((item["reminders"], item["received_on"], item["receipt_not_confirmed"], item["waiting_reason"]),
			(0, None, False, None))
		self.assertTrue(item["next_reminder_on"])
		self.assertNotIn("note", c)

	def test_bad_input_and_access(self):
		l = self.mail_lead("DocBad")
		f = self.fresh_upload(self.sales)
		frappe.set_user(self.sales)
		self.assertRaises(frappe.ValidationError, dispatch.send_document, l, "Packing list", f.file_url)
		self.assertRaisesRegex(frappe.ValidationError, "Choose the file", dispatch.send_document, l, "LR", None)
		self.assertRaises(TypeError, dispatch.send_document, l, "LR", f.file_url, channel="WhatsApp")
		frappe.set_user(self.sales2)
		self.assertRaises(frappe.PermissionError, dispatch.send_document, l, "LR", f.file_url)
		self.assertRaises(frappe.PermissionError, dispatch.mark_received, l, "LR")
		frappe.set_user(self.sales)
		self.assertRaisesRegex(frappe.ValidationError, "hasn't been sent", dispatch.mark_received, l, "LR")
		frappe.set_user("Administrator")
		frappe.db.set_value("CRM Lead", l, "titan_lr_sent_on", now_datetime())
		frappe.set_user(self.ff)
		self.assertRaisesRegex(frappe.PermissionError, "Only a person", dispatch.mark_received, l, "LR")
		frappe.set_user("Administrator")
		self.assertIsNone(frappe.db.get_value("CRM Lead", l, "titan_lr_received_on"))
		frappe.db.set_value("CRM Lead", l, "titan_lr_sent_on", None)
		self.assertIsNone(frappe.db.get_value("CRM Lead", l, "titan_lr_sent_on"))

	def test_acknowledgement_outside_window_uses_the_document_sent_template(self):
		tpl = self.doc_template()
		l = self.mail_lead("DocTpl", window=False, first_name="Ravi")
		f = self.fresh_upload(self.sales, "v111-mtc.pdf")
		frappe.set_user(self.sales)
		dispatch.send_document(l, "MTC", f.file_url)
		frappe.set_user("Administrator")
		self.track_files()
		m = frappe.get_all(WA, filters={"reference_name": l, "type": "Outgoing"}, fields=["template", "body_param", "message",
			"titan_by_person", "status"])
		self.assertEqual(len(m), 1)
		self.assertEqual((m[0].template, m[0].titan_by_person), (tpl, 0))
		self.assertEqual(json.loads(m[0].body_param), {"1": "Ravi", "2": "Test certificate (MTC)"})
		self.assertEqual(m[0].message, "Hello Ravi, we emailed you the Test certificate (MTC). Please confirm.")
		self.assertTrue(self.receipt(l).titan_mtc_last_reminder)

	def test_no_template_email_goes_and_the_reminder_waits(self):
		l = self.mail_lead("DocWait", window=False)
		f = self.fresh_upload(self.sales)
		frappe.set_user(self.sales)
		c = dispatch.send_document(l, "MTC", f.file_url)
		frappe.set_user("Administrator")
		self.track_files()
		self.assertTrue(self.events(l, "Document sent"))
		r = self.receipt(l)
		self.assertTrue(r.titan_mtc_sent_on)
		self.assertIsNone(r.titan_mtc_last_reminder, "the acknowledgement waits")
		self.assertEqual(self.outgoing(l), [])
		self.assertIn("Document sent", c["note"])
		item = c["documents"]["items"][0]
		self.assertIn("Document sent", item["waiting_reason"])
		self.assertTrue(item["next_reminder_on"])
		# retried by the job: still waiting, then sent once a template is set
		dispatch.send_document_reminders(leads=[l])
		self.assertEqual(self.outgoing(l), [])
		self.doc_template()
		dispatch.send_document_reminders(leads=[l])
		self.assertEqual(len(self.outgoing(l)), 1)
		r = self.receipt(l)
		self.assertTrue(r.titan_mtc_last_reminder)
		self.assertEqual(r.titan_mtc_reminders, 0)
		frappe.set_user(self.sales)
		self.assertIsNone(desk.get_conversation(l)["documents"]["items"][0]["waiting_reason"])

	def test_only_a_person_sends_documents(self):
		"""Owner answer (8 Dec 2026): the FlowForge API user can't send a document."""
		l = self.mail_lead("DocFF")
		f = self.fresh_upload(self.ff)
		frappe.set_user(self.ff)
		self.assertRaisesRegex(frappe.PermissionError, "sent by a person", dispatch.send_document, l, "MTC", f.file_url)
		frappe.set_user("Administrator")
		self.assertIsNone(self.receipt(l).titan_mtc_sent_on)
		self.assertFalse(self.events(l, "Document sent"))
		self.assertEqual(self.outgoing(l), [])

	def test_supervised_mode_sends_the_acknowledgement_directly_and_holds_other_automation(self):
		from titan_desk import reports
		l = self.mail_lead("DocSup")
		f = self.fresh_upload(self.sales)
		self.settings(supervised_mode=1, supervised_start=None, supervised_weeks=None)
		calls, patched = self.meta_calls()
		with patched:
			frappe.set_user(self.sales)
			dispatch.send_document(l, "LR", f.file_url)
			frappe.set_user("Administrator")
			self.assertEqual(len(calls), 1, "the acknowledgement reached Meta in supervised mode")
			ack = self.outgoing(l)[-1]
			self.assertEqual((ack.status, ack.titan_by_person), ("Success", 0))
			# any other automated message is still held (BR13)
			desk._insert_whatsapp(l, text="An automated follow-up")
			self.assertEqual(self.outgoing(l)[-1].status, "Held")
			self.assertEqual(len(calls), 1)
			# the reminders too go out directly
			frappe.db.set_value("CRM Lead", l, "titan_last_inbound", add_to_date(now_datetime(), days=6, hours=-1))
			with patch("titan_desk.dispatch.default_holiday_list", return_value=None):
				dispatch.send_document_reminders(add_to_date(now_datetime(), days=6), leads=[l])
			self.assertEqual(len(calls), 2)
			self.assertEqual(self.outgoing(l)[-1].status, "Success")
		self.assertEqual(self.receipt(l, "LR").titan_lr_reminders, 1, "late: one reminder, never a jump to the last")
		replies = reports._person_replies([l], add_to_date(self.start, hours=-1), reports._desk_users() | {self.ff})
		self.assertEqual(len(replies.get(l, [])), 1, "only the person's email counts; the acknowledgements are not a person's reply")
		self.assertFalse(frappe.db.exists(APPROVAL, {"lead": l, "held_message": ack.name}))

	def holiday_list(self, dates):
		return TestV111Dispatch.holiday_list(self, dates)

	def at(self, lead, when):
		"""Run the job at `when`, with the customer's last message an hour before (inside the window)."""
		frappe.db.set_value("CRM Lead", lead, "titan_last_inbound", add_to_date(get_datetime(when), hours=-1))
		before = len(self.outgoing(lead))
		dispatch.send_document_reminders(when, leads=[lead])
		return len(self.outgoing(lead)) - before

	def test_reminders_keep_to_business_hours(self):
		# Owner, D1 (8 Dec 2026): reminders go only within Titan Desk Settings' business hours, on business days.
		import datetime as _d
		hours = (_d.time(9, 0), _d.time(19, 0))
		hl = self.holiday_list(["2026-12-06"])
		l = self.mail_lead("DocHours", window=False)
		# acknowledgement Fri 4 Dec 22:00 → reminder 1 due Sat 5 22:00, after hours; Sun 6 is off → Mon 7 09:00
		frappe.db.set_value("CRM Lead", l, {"titan_mtc_sent_on": "2026-12-04 22:00:00",
			"titan_mtc_last_reminder": "2026-12-04 22:00:00", "titan_mtc_reminders": 0})
		with patch("titan_desk.dispatch.default_holiday_list", return_value=hl), \
				patch("titan_desk.dispatch.business_hours", return_value=hours):
			row = lambda: frappe.db.get_value("CRM Lead", l, ["name"] + dispatch.LEAD_FIELDS, as_dict=True)
			self.assertEqual(dispatch.documents_status(row(), now="2026-12-05 10:00:00")["items"][0]["next_reminder_on"],
				get_datetime("2026-12-07 09:00:00"))
			self.assertEqual(self.at(l, "2026-12-05 22:00:00"), 0, "not after business hours")
			self.assertEqual(self.at(l, "2026-12-06 10:00:00"), 0, "not on a holiday")
			self.assertEqual(self.at(l, "2026-12-07 08:00:00"), 0, "not before business hours")
			self.assertEqual(self.at(l, "2026-12-07 09:00:00"), 1)
			self.assertEqual(self.receipt(l).titan_mtc_reminders, 1)
		# a due time inside the hours is kept; one before the start moves to the start of that day
		self.assertEqual(dispatch.into_reminder_hours("2026-12-08 10:00:00", hours=hours), get_datetime("2026-12-08 10:00:00"))
		self.assertEqual(dispatch.into_reminder_hours("2026-12-08 07:30:00", hours=hours), get_datetime("2026-12-08 09:00:00"))
		self.assertEqual(dispatch.into_reminder_hours("2026-12-08 19:30:00", hours=hours), get_datetime("2026-12-09 09:00:00"))
		# no business hours set: any time of day on a business day
		self.assertTrue(dispatch.in_reminder_hours("2026-12-08 23:30:00", hours=()))

	def test_reminder_schedule_1_2_4_business_days_with_holiday_list(self):
		# Friday 4 Dec 2026 10:00; the list marks Sat 5, Sun 6 and Mon 7 off → Tue 8 (1), Wed 9 (2), Fri 11 (4)
		hl = self.holiday_list(["2026-12-05", "2026-12-06", "2026-12-07"])
		l = self.mail_lead("DocSched", window=False)
		frappe.db.set_value("CRM Lead", l, {"titan_mtc_sent_on": "2026-12-04 10:00:00", "titan_mtc_last_reminder": "2026-12-04 10:00:00",
			"titan_mtc_reminders": 0})
		with patch("titan_desk.dispatch.default_holiday_list", return_value=hl):
			self.assertEqual(dispatch.reminder_times("2026-12-04 10:00:00"), [get_datetime("2026-12-08 10:00:00"),
				get_datetime("2026-12-09 10:00:00"), get_datetime("2026-12-11 10:00:00")])
			self.assertEqual(self.at(l, "2026-12-07 23:00:00"), 0)
			self.assertEqual(self.at(l, "2026-12-08 09:59:00"), 0)
			self.assertEqual(self.at(l, "2026-12-08 10:00:00"), 1)
			self.assertEqual(self.at(l, "2026-12-08 11:00:00"), 0, "once per reminder")
			self.assertEqual(self.receipt(l).titan_mtc_reminders, 1)
			st = dispatch.documents_status(frappe.db.get_value("CRM Lead", l, ["name"] + dispatch.LEAD_FIELDS, as_dict=True),
				now="2026-12-08 11:00:00")["items"][0]
			self.assertEqual((st["reminders"], st["next_reminder_on"]), (1, get_datetime("2026-12-09 10:00:00")))
			self.assertEqual(self.at(l, "2026-12-09 10:30:00"), 1)
			self.assertEqual(self.at(l, "2026-12-10 12:00:00"), 0)
			# reminder 3: 2 business days after reminder 2 actually went (Wed 9 10:30 → Fri 11 10:30)
			self.assertEqual(self.at(l, "2026-12-11 10:00:00"), 0)
			self.assertEqual(self.at(l, "2026-12-11 10:30:00"), 1)
			self.assertEqual(self.receipt(l).titan_mtc_reminders, 3)
			self.assertEqual(self.at(l, "2026-12-20 10:00:00"), 0, "at most 3 reminders")
			msg = self.outgoing(l)[-1]
			self.assertEqual((msg.titan_by_person, msg.content_type), (0, "text"))
			row = frappe.db.get_value("CRM Lead", l, ["name"] + dispatch.LEAD_FIELDS, as_dict=True)
			st = dispatch.documents_status(row)["items"][0]
			self.assertEqual((st["receipt_not_confirmed"], st["next_reminder_on"]), (True, None))
		# listed on Today (Documents owed) and in the Pipeline's Documents overdue filter
		frappe.set_user(self.sales)
		card = {r["name"]: r for r in desk.get_today()["documents_owed"]["leads"]}
		self.assertEqual(card[l]["receipt_not_confirmed"], ["MTC"])
		rows = {r["name"]: r for r in desk.get_pipeline(documents_overdue=1)["leads"]}
		self.assertEqual((rows[l]["receipt_not_confirmed"], rows[l]["documents_overdue"]), (["MTC"], []))
		frappe.set_user(self.manager)
		self.assertIn(l, {r["name"] for r in desk.get_today()["documents_owed"]["leads"]})
		# a person marks it received: off the lists
		frappe.set_user(self.sales)
		dispatch.mark_received(l, "MTC")
		self.assertNotIn(l, {r["name"] for r in desk.get_today()["documents_owed"]["leads"]})
		self.assertNotIn(l, {r["name"] for r in desk.get_pipeline(documents_overdue=1)["leads"]})

	def test_mark_received_stops_the_reminders_and_a_new_send_starts_again(self):
		l = self.mail_lead("DocRecv")
		f = self.fresh_upload(self.sales)
		frappe.set_user(self.sales)
		dispatch.send_document(l, "MTC", f.file_url)
		c = dispatch.mark_received(l, "MTC")
		frappe.set_user("Administrator")
		self.track_files()
		item = c["documents"]["items"][0]
		self.assertTrue(item["received_on"])
		self.assertEqual((item["next_reminder_on"], item["receipt_not_confirmed"]), (None, False))
		ev = self.events(l, "Document received")
		self.assertEqual((len(ev), ev[0].data["doc"], ev[0].actor), (1, "MTC", "Person"))
		frappe.set_user(self.sales)
		dispatch.mark_received(l, "MTC")  # again: nothing changes
		frappe.set_user("Administrator")
		self.assertEqual(len(self.events(l, "Document received")), 1)
		self.assertEqual(self.at(l, add_to_date(now_datetime(), days=10)), 0, "no reminder once received")
		# sending it again starts the tracking again
		frappe.set_user(self.sales)
		dispatch.send_document(l, "MTC", f.file_url)
		frappe.set_user("Administrator")
		r = self.receipt(l)
		self.assertEqual((r.titan_mtc_received_on, r.titan_mtc_reminders), (None, 0))

	def test_archived_leads_get_no_reminders_test_leads_do(self):
		"""Lead (review, 8 Dec 2026): test leads are included so admins can test the flow end to end."""
		t = self.mail_lead("DocTest", titan_is_test=1, window=False)
		a = self.mail_lead("DocArch")
		for l in (t, a):
			frappe.db.set_value("CRM Lead", l, {"titan_lr_sent_on": add_to_date(now_datetime(), days=-10),
				"titan_lr_last_reminder": add_to_date(now_datetime(), days=-10)})
		frappe.db.set_value("CRM Lead", a, "titan_archived", 1)
		self.assertEqual((self.at(t, now_datetime()), self.at(a, now_datetime())), (1, 0))
		self.assertEqual([self.receipt(l, "LR").titan_lr_reminders for l in (t, a)], [1, 0])

	def test_a_late_acknowledgement_is_reminder_0_and_the_timing_starts_from_it(self):
		with patch("titan_desk.dispatch.default_holiday_list", return_value=None):
			l = self.mail_lead("DocLateAck", window=False)
			# emailed Mon 30 Nov 10:00; the acknowledgement could only go on Fri 4 Dec 15:00 (e.g. no template until then)
			frappe.db.set_value("CRM Lead", l, {"titan_invoice_sent_on": "2026-11-30 10:00:00"})
			self.assertEqual(self.at(l, "2026-12-04 15:00:00"), 1)
			r = self.receipt(l, "Invoice")
			self.assertEqual((r.titan_invoice_reminders, get_datetime(r.titan_invoice_last_reminder)), (0, get_datetime("2026-12-04 15:00:00")))
			# reminder 1: one business day after it (Sat 5 Dec 15:00; Mon to Sat with no Holiday List)
			self.assertEqual(self.at(l, "2026-12-05 14:59:00"), 0)
			self.assertEqual(self.at(l, "2026-12-05 15:00:00"), 1)
			self.assertEqual(self.receipt(l, "Invoice").titan_invoice_reminders, 1)
			# reminder 2: Mon 7 (Sunday off), reminder 3: two business days later, Wed 9
			self.assertEqual(self.at(l, "2026-12-07 15:00:00"), 1)
			self.assertEqual(self.at(l, "2026-12-09 14:00:00"), 0)
			self.assertEqual(self.at(l, "2026-12-09 15:00:00"), 1)
			self.assertEqual(self.receipt(l, "Invoice").titan_invoice_reminders, 3)

	def test_no_email_asks_for_it_on_whatsapp(self):
		l = self.mail_lead("DocNoMail", email=None)
		frappe.set_user(self.sales)
		c = dispatch.send_document(l, "MTC", None)
		frappe.set_user("Administrator")
		out = self.outgoing(l)
		self.assertEqual(len(out), 1)
		self.assertEqual(out[0].message, "Please share your email address so we can send you the Test certificate (MTC).")
		self.assertEqual(out[0].titan_by_person, 1, "a person's send from the desk")
		self.assertIn("no email address", c["note"])
		self.assertIsNone(self.receipt(l).titan_mtc_sent_on)
		self.assertFalse(self.events(l, "Document sent"))
		# outside the window: the "Ask for email" template; none set → a clear message
		o = self.mail_lead("DocNoMailOut", email=None, window=False)
		frappe.set_user(self.sales)
		self.assertRaisesRegex(frappe.ValidationError, "Ask for email", dispatch.send_document, o, "LR", None)
		frappe.set_user("Administrator")
		self.assertEqual(self.outgoing(o), [])
		tpl = self.doc_template("Ask for email", "v111_ask_email", "Hello {{1}}, please share your email for the {{2}}.")
		frappe.set_user(self.sales)
		dispatch.send_document(o, "LR", None)
		frappe.set_user("Administrator")
		m = self.outgoing(o)
		self.assertEqual((len(m), m[0].template), (1, tpl))
		self.assertIn("Lorry receipt (LR)", m[0].message)

	def test_template_purposes_and_the_document_field(self):
		from titan_desk import wa_templates
		frappe.set_user(self.manager)
		got = wa_templates.get_template_purposes()
		self.assertTrue({"Document sent", "Ask for email"} <= {p["purpose"] for p in got["purposes"]})
		field = next(x for x in got["fields"] if x["value"] == "document_title")
		self.assertEqual(field["purposes"], ["Document sent", "Ask for email"])
		tpl = make_template("v111_doc_field", "Hi {{1}}, the {{2}}")
		self.assertRaisesRegex(frappe.ValidationError, "can only be used", wa_templates.save_template_purpose, "Welcome", tpl,
			json.dumps({"1": "first_name", "2": "document_title"}))
		wa_templates.save_template_purpose("Document sent", tpl, json.dumps({"1": "first_name", "2": "document_title"}))
		frappe.set_user("Administrator")
		self.assertEqual(wa_templates.purpose_rows()["Document sent"]["template"], tpl)
		# FlowForge approvals keep their own purposes
		l = self.mail_lead("DocPurpose")
		frappe.set_user(self.ff)
		self.assertRaises(frappe.ValidationError, desk.create_approval, l, "x", purpose="Document sent")
		frappe.set_user("Administrator")

	def test_a_held_document_from_before_is_not_sent_on_whatsapp(self):
		"""Every held document message on a lead (private or public file) is refused at release; nothing goes out."""
		l = self.mail_lead("DocOldHeld")
		f = TestV111Dispatch.upload(self, l, self.sales, name="v111-oldheld.pdf")
		self.settings(supervised_mode=1, supervised_start=None, supervised_weeks=None)
		calls, patched = self.meta_calls()
		with patched:
			for attach in (f.file_url, "/files/v111-already-public.pdf"):
				name = desk._insert_whatsapp(l, text="MTC", attach=attach, content_type="document")
				self.assertEqual(frappe.db.get_value(WA, name, "status"), "Held")
				a = frappe.db.get_value(APPROVAL, {"held_message": name}, "name")
				frappe.set_user(self.manager)
				row = desk.decide_approval(a, "Approved")
				frappe.set_user("Administrator")
				self.assertEqual(row["status"], "Failed")
				self.assertIn("email only", row["reject_reason"])
				self.assertEqual(frappe.db.get_value(WA, name, "status"), "Held")
		self.assertEqual(calls, [])
		self.assertEqual(frappe.db.get_value("File", f.name, "is_private"), 1)
		self.assertEqual(self.public_files_since(), [])


# ==================================================================== owner decisions D2 and D5b (8 Dec 2026)
class TestV111ReminderWaitingAndEmailOpen(V111Base):
	"""D2: a due reminder that can't go shows as "Reminder waiting" (Today, Pipeline, chat) until it goes, the document is
	received or sent again. D5b: document emails ask for a read receipt and carry Frappe's open tracking; opening the email
	marks that document received ("Email opened")."""
	def setUp(self):
		super().setUp()
		ensure_email_account(self)
		self.start = now_datetime()

	mail_lead = TestV111DocumentsByEmail.mail_lead
	fresh_upload = TestV111DocumentsByEmail.fresh_upload
	receipt = TestV111DocumentsByEmail.receipt
	doc_template = TestV111DocumentsByEmail.doc_template
	at = TestV111DocumentsByEmail.at

	def send(self, lead, doc="MTC", user=None):
		f = self.fresh_upload(user or self.sales, f"v111-{doc.lower()}.pdf")
		frappe.set_user(user or self.sales)
		c = dispatch.send_document(lead, doc, f.file_url)
		frappe.set_user("Administrator")
		self.track_files()
		return c

	def comm_of(self, lead, doc="MTC"):
		return frappe.db.get_value("CRM Lead", lead, dispatch.DOCS[doc]["email"])

	def lists(self, lead, user=None):
		"""(Today's Documents owed row, Pipeline documents_overdue row) for the lead, as `user` (the salesperson)."""
		frappe.set_user(user or self.sales)
		today = {r["name"]: r for r in desk.get_today()["documents_owed"]["leads"]}.get(lead)
		pipe = {r["name"]: r for r in desk.get_pipeline(documents_overdue=1)["leads"]}.get(lead)
		frappe.set_user("Administrator")
		return today, pipe

	def item(self, lead, doc="MTC", user=None):
		frappe.set_user(user or self.sales)
		c = desk.get_conversation(lead)
		frappe.set_user("Administrator")
		return next(i for i in c["documents"]["items"] if i["doc"] == doc)

	def later(self, weeks=1):
		"""A Monday 10:00 after now: a business day inside any business hours."""
		import datetime as _d
		day = getdate(add_days(getdate(), 7 * weeks - getdate().weekday()))
		return _d.datetime.combine(day, _d.time(10, 0))

	def job(self, lead, when=None, window=False):
		"""Run the hourly job at `when` (default: next Monday 10:00), no Holiday List or business hours to depend on;
		window=True opens the 24-hour window first (as TestV111DocumentsByEmail.at). Returns the messages sent."""
		with patch("titan_desk.dispatch.default_holiday_list", return_value=None), \
				patch("titan_desk.dispatch.business_hours", return_value=None):
			if window:
				return self.at(lead, when or self.later())
			return dispatch.send_document_reminders(when or self.later(), leads=[lead])

	def open_email(self, comm):
		"""What the customer's mail app does: load the tracking image, anonymously."""
		frappe.set_user("Guest")
		try:
			dispatch.mark_email_as_seen(comm)
		finally:
			frappe.set_user("Administrator")

	# ---------------------------------------------------------------- D2
	def test_reminder_waiting_shows_on_today_pipeline_and_chat_and_clears_when_sent(self):
		l = self.mail_lead("Waiting", window=False)
		c = self.send(l)
		self.assertIn("Document sent", c["note"])
		waiting = frappe.db.get_value("CRM Lead", l, "titan_mtc_waiting")
		self.assertIn("Document sent", waiting, "the send stores why it couldn't go")
		today, pipe = self.lists(l)
		self.assertEqual((today["reminder_waiting"], today["overdue"], today["receipt_not_confirmed"]), (["MTC"], [], []))
		self.assertEqual(today["waiting_reasons"], [{"label": "MTC", "reason": waiting}])
		self.assertEqual((pipe["reminder_waiting"], pipe["documents_overdue"]), (["MTC"], []))
		it = self.item(l)
		self.assertTrue(it["reminder_waiting"])
		self.assertIn("Document sent", it["waiting_reason"])
		# a manager sees it too (team scope)
		frappe.set_user(self.manager)
		self.assertIn(l, {r["name"] for r in desk.get_today()["documents_owed"]["leads"]})
		frappe.set_user("Administrator")
		# the job retries: still blocked, still waiting; once a template is set it goes and the marker is cleared
		self.assertEqual(self.job(l), 0)
		self.assertTrue(frappe.db.get_value("CRM Lead", l, "titan_mtc_waiting"))
		self.doc_template()
		self.assertEqual(self.job(l), 1)
		self.assertEqual(len(self.outgoing(l)), 1)
		self.assertIsNone(frappe.db.get_value("CRM Lead", l, "titan_mtc_waiting"))
		self.assertEqual(self.lists(l), (None, None))
		it = self.item(l)
		self.assertEqual((it["reminder_waiting"], it["waiting_reason"]), (False, None))

	def test_a_failed_send_waits_with_its_error_and_lists_need_no_send(self):
		l = self.mail_lead("WaitFail")
		self.send(l)  # inside the window: the acknowledgement goes
		frappe.db.set_value("CRM Lead", l, {"titan_mtc_last_reminder": add_to_date(now_datetime(), days=-10)})
		with patch("titan_desk.dispatch._send_document_message", side_effect=frappe.ValidationError("Meta said no")):
			self.assertEqual(self.job(l, window=True), 0)
		self.assertIn("Meta said no", frappe.db.get_value("CRM Lead", l, "titan_mtc_waiting"))
		self.assertEqual(self.receipt(l).titan_mtc_reminders, 0, "nothing counted as sent")
		# Today and the Pipeline read the stored marker: no WhatsApp send or template lookup per lead
		with patch("titan_desk.dispatch.ack_message", side_effect=AssertionError("not for lists")), \
				patch("titan_desk.dispatch.send_acknowledgement", side_effect=AssertionError("not for lists")):
			today, pipe = self.lists(l)
		self.assertEqual((today["reminder_waiting"], pipe["reminder_waiting"]), (["MTC"], ["MTC"]))
		self.assertIn("Meta said no", today["waiting_reasons"][0]["reason"])

	def test_reminder_waiting_clears_when_received_or_sent_again(self):
		l = self.mail_lead("WaitClear", window=False)
		self.send(l, "MTC")
		self.send(l, "LR")
		self.assertTrue(frappe.db.get_value("CRM Lead", l, "titan_mtc_waiting"))
		self.assertTrue(frappe.db.get_value("CRM Lead", l, "titan_lr_waiting"))
		self.assertEqual(self.lists(l)[0]["reminder_waiting"], ["MTC", "LR"])
		# received by a person: cleared
		frappe.set_user(self.sales)
		dispatch.mark_received(l, "MTC")
		frappe.set_user("Administrator")
		self.assertIsNone(frappe.db.get_value("CRM Lead", l, "titan_mtc_waiting"))
		self.assertEqual(self.lists(l)[0]["reminder_waiting"], ["LR"])
		# sent again once the customer has written (window open): the new acknowledgement goes, cleared
		self.incoming(l, "Got it?")
		c = self.send(l, "LR")
		self.assertNotIn("note", c)
		self.assertIsNone(frappe.db.get_value("CRM Lead", l, "titan_lr_waiting"))
		self.assertEqual(self.lists(l), (None, None))
		# the marker never outlives the tracking: a new send resets it before trying again
		frappe.db.set_value("CRM Lead", l, "titan_lr_waiting", "old reason")
		self.send(l, "LR")
		self.assertIsNone(frappe.db.get_value("CRM Lead", l, "titan_lr_waiting"))

	# ---------------------------------------------------------------- D5b
	def test_document_email_asks_for_a_read_receipt_and_carries_open_tracking(self):
		import quopri

		from frappe.email.doctype.email_queue.email_queue import SendMailContext
		l = self.mail_lead("Receipt")
		self.send(l, "Invoice")
		comm = self.comm_of(l, "Invoice")
		self.assertTrue(comm)
		self.assertEqual(comm, self.events(l, "Document sent")[-1].data["communication"])
		self.assertEqual(frappe.db.get_value("Communication", comm, "read_receipt"), 1)
		q = frappe.get_doc("Email Queue", {"communication": comm})
		self.assertIn("Disposition-Notification-To", q.message)
		self.assertIn("<!--email_open_check-->", q.message, "Frappe's footer has the tracking image's place")
		ctx = SendMailContext(q)
		ctx.email_account_doc = q.get_email_account(raise_error=True)
		ctx.email_account_doc.track_email_status = 1
		pixel = quopri.decodestring(ctx.get_tracker_str(q.recipients[0].recipient).encode()).decode()
		self.assertIn(f"frappe.core.doctype.communication.email.mark_email_as_seen?name={comm}", pixel)
		# the anonymous image request reaches our handler, which runs Frappe's own
		self.assertEqual(frappe.override_whitelisted_method("frappe.core.doctype.communication.email.mark_email_as_seen"),
			"titan_desk.dispatch.mark_email_as_seen")
		self.assertIn(dispatch.mark_email_as_seen, frappe.guest_methods)
		# other emails to the lead don't ask for a read receipt
		frappe.set_user(self.sales)
		desk.send_reply(l, "Any questions?", channel="Email", keep_ai=0)
		frappe.set_user("Administrator")
		other = frappe.get_all("Communication", filters={"reference_name": l, "name": ["!=", comm], "communication_medium": "Email"},
			pluck="read_receipt")
		self.assertEqual(other, [0])

	def test_opening_the_email_shows_on_its_document_only(self):
		l = self.mail_lead("Opened", window=False)
		self.send(l, "MTC")
		self.send(l, "Invoice")
		mtc, inv = self.comm_of(l, "MTC"), self.comm_of(l, "Invoice")
		self.assertNotEqual(mtc, inv)
		self.assertTrue(frappe.db.get_value("CRM Lead", l, "titan_mtc_waiting"))
		# an unrelated email to the lead is opened: nothing changes
		frappe.set_user(self.sales)
		desk.send_reply(l, "Our catalogue", channel="Email", keep_ai=0)
		frappe.set_user("Administrator")
		other = frappe.get_all("Communication", filters={"reference_name": l, "name": ["not in", [mtc, inv]],
			"communication_medium": "Email"}, pluck="name")[0]
		self.open_email(other)
		self.assertTrue(frappe.db.get_value("Communication", other, "read_by_recipient"))
		self.assertEqual((self.receipt(l).titan_mtc_received_on, self.receipt(l, "Invoice").titan_invoice_received_on), (None, None))
		self.assertIsNone(frappe.db.get_value("CRM Lead", l, "titan_mtc_opened_on"))
		# the MTC email is opened (as Guest): Frappe marks it read and the MTC shows "Email opened"; owner E1: it is not
		# marked received and its reminders keep going
		self.open_email(mtc)
		c = frappe.db.get_value("Communication", mtc, ["read_by_recipient", "read_by_recipient_on", "delivery_status"], as_dict=True)
		self.assertEqual((c.read_by_recipient, c.delivery_status), (1, "Read"))
		r = frappe.db.get_value("CRM Lead", l, ["titan_mtc_received_on", "titan_mtc_opened_on", "titan_mtc_waiting",
			"titan_invoice_received_on", "titan_invoice_opened_on"], as_dict=True)
		self.assertEqual(get_datetime(r.titan_mtc_opened_on), get_datetime(c.read_by_recipient_on))
		self.assertEqual((r.titan_mtc_received_on, r.titan_invoice_received_on, r.titan_invoice_opened_on), (None, None, None))
		self.assertTrue(r.titan_mtc_waiting, "an open doesn't clear a waiting reminder")
		self.assertFalse(self.events(l, "Document received"), "an open is not a receipt")
		it = self.item(l)
		self.assertEqual(get_datetime(it["email_opened_on"]), get_datetime(c.read_by_recipient_on))
		self.assertEqual((it["received_on"], bool(it["next_reminder_on"])), (None, True))
		self.assertIsNone(self.item(l, "Invoice")["email_opened_on"])
		# idempotent: opened again later, the first open is kept; both acknowledgements still go
		first = r.titan_mtc_opened_on
		self.open_email(mtc)
		self.assertEqual(frappe.db.get_value("CRM Lead", l, "titan_mtc_opened_on"), first)
		self.doc_template()
		self.assertEqual(self.job(l, self.later(2)), 2, "reminders continue after an open")
		# guest-safe: unknown, empty and odd names do nothing and raise nothing
		for bad in ("not-a-communication", "", None, "' or 1=1 --"):
			self.open_email(bad)
		self.assertEqual(dispatch.record_email_open(["x"]), [])
		frappe.set_user("Administrator")

	def test_a_person_marking_received_first_keeps_their_record(self):
		l = self.mail_lead("PersonFirst")
		self.send(l)
		frappe.set_user(self.sales)
		dispatch.mark_received(l, "MTC")
		frappe.set_user("Administrator")
		before = self.receipt(l).titan_mtc_received_on
		self.open_email(self.comm_of(l))
		self.assertEqual(self.receipt(l).titan_mtc_received_on, before)
		ev = self.events(l, "Document received")
		self.assertEqual((len(ev), ev[0].actor), (1, "Person"))
		self.assertTrue(self.item(l)["email_opened_on"], "the open is still shown")

	def test_sending_again_tracks_the_new_email_only(self):
		l = self.mail_lead("Resend")
		self.send(l, "LR")
		first = self.comm_of(l, "LR")
		self.send(l, "LR")
		second = self.comm_of(l, "LR")
		self.assertNotEqual(first, second)
		self.open_email(first)
		self.assertIsNone(frappe.db.get_value("CRM Lead", l, "titan_lr_opened_on"), "an open of the earlier email no longer counts")
		self.open_email(second)
		self.assertTrue(frappe.db.get_value("CRM Lead", l, "titan_lr_opened_on"))
		self.assertIsNone(self.receipt(l, "LR").titan_lr_received_on)
		# a third send restarts the tracking: not received, not opened, pointing at the new email
		self.send(l, "LR")
		r = frappe.db.get_value("CRM Lead", l, ["titan_lr_received_on", "titan_lr_opened_on", "titan_lr_email"], as_dict=True)
		self.assertEqual((r.titan_lr_received_on, r.titan_lr_opened_on), (None, None))
		self.assertNotIn(r.titan_lr_email, (first, second))

	def test_archived_lead_and_reads_from_other_paths(self):
		# archived: the email open is still recorded (it's only a date; no reminders go anyway)
		a = self.mail_lead("OpenArch")
		frappe.db.set_value("CRM Lead", a, "titan_archived", 1)
		self.send(a)
		self.open_email(self.comm_of(a))
		self.assertTrue(frappe.db.get_value("CRM Lead", a, "titan_mtc_opened_on"))
		# marked read some other way (no tracking image through our handler): the Communication hook on a save ...
		l = self.mail_lead("OpenSave")
		self.send(l, "Invoice")
		doc = frappe.get_doc("Communication", self.comm_of(l, "Invoice"))
		doc.read_by_recipient = 1
		doc.read_by_recipient_on = now_datetime()
		doc.save(ignore_permissions=True)
		self.assertTrue(frappe.db.get_value("CRM Lead", l, "titan_invoice_opened_on"))
		# ... and the hourly job's sweep after Frappe's own handler (frappe.db.set_value: no doc event)
		from frappe.core.doctype.communication.email import update_communication_as_read
		m = self.mail_lead("OpenSweep")
		self.send(m, "MTC")
		update_communication_as_read(self.comm_of(m))
		self.assertIsNone(frappe.db.get_value("CRM Lead", m, "titan_mtc_opened_on"))
		self.job(m)
		self.assertTrue(frappe.db.get_value("CRM Lead", m, "titan_mtc_opened_on"))
		self.assertIsNone(self.receipt(m).titan_mtc_received_on)


# ==================================================================== verification findings (8 Dec 2026)
class TestV111VerificationFixes(V111Base):
	def test_hot_rule_and_every_path_skip_an_archived_lead(self):
		rule = "V111 hot rule"
		if not frappe.db.exists("Titan Escalation Rule", rule):
			frappe.get_doc({"doctype": "Titan Escalation Rule", "rule_name": rule, "enabled": 1, "priority": 1,
				"trigger": "Lead temperature", "temperature": "Hot", "reason_label": "V111 hot lead", "action_assign": 1,
				"action_pause_ai": 1}).insert(ignore_permissions=True)
		frappe.db.set_value("Titan Escalation Rule", rule, "enabled", 1)
		self.addCleanup(lambda: frappe.db.set_value("Titan Escalation Rule", rule, "enabled", 0))
		l = self.lead("ArchHot", owner=self.sales)
		todo = {"reference_type": "CRM Lead", "reference_name": l, "status": "Open"}
		todos = frappe.db.count("ToDo", todo)
		frappe.db.set_value("CRM Lead", l, {"titan_archived": 1, "titan_ai_status": "Paused", "lead_temperature": "Warm"})
		doc = frappe.get_doc("CRM Lead", l)
		doc.lead_temperature = "Hot"
		doc.save(ignore_permissions=True)
		self.assertIsNone(escalation.apply_rules_for_temperature(l, "Hot"))
		self.assertIs(escalation.apply_escalation(l, "Anything"), escalation.SKIPPED_ARCHIVED)
		self.assertEqual(frappe.db.get_value("CRM Lead", l, ["titan_escalation_reason", "titan_ai_status"]), (None, "Paused"))
		self.assertFalse(self.events(l, "Escalated"))
		self.assertEqual(frappe.db.count("ToDo", todo), todos)
		frappe.set_user(self.sales)
		self.assertRaisesRegex(frappe.ValidationError, "restore it before escalating", desk.escalate_lead, l, "V111 hot lead")
		frappe.set_user("Administrator")
		# a lead that isn't archived is still escalated by the same rule
		n = self.lead("LiveHot", owner=self.sales)
		self.assertEqual(escalation.apply_rules_for_temperature(n, "Hot"), rule)
		self.assertEqual(frappe.db.get_value("CRM Lead", n, "titan_escalation_reason"), "V111 hot lead")

	def test_parse_minutes_refuses_nan_inf_and_huge(self):
		for bad in ("nan", "NaN", "inf", "-inf", "Infinity", "1e400", "43201", 43201, 1e9, float("nan"), "1.5", "ten", "-1"):
			self.assertRaises(frappe.ValidationError, desk.parse_minutes, bad)
		self.assertEqual(desk.parse_minutes("43200"), 60 * 24 * 30)
		self.assertEqual(desk.parse_minutes(" 15 "), 15)
		self.assertIsNone(desk.parse_minutes(""))

	def test_send_now_email_is_recorded_as_the_person_pressing_it(self):
		ensure_email_account(self)
		l = self.lead("SendNowMail", email=f"v111.now.{rnd()}@example.com")
		frappe.set_user(self.ff)
		a = desk.create_approval(l, "Automation email", channel="Email")["name"]
		desk.decide_approval(a, "Approved", send_delay_minutes=30)
		b = desk.create_approval(l, "Person email", channel="Email")["name"]
		frappe.set_user(self.manager)
		desk.decide_approval(b, "Approved", send_delay_minutes=30)
		frappe.set_user(self.manager2)
		desk.send_scheduled_now(a)
		desk.send_scheduled_now(b)
		frappe.set_user("Administrator")
		owners = {frappe.utils.strip_html(c.content).strip(): c.owner for c in frappe.get_all("Communication",
			filters={"reference_doctype": "CRM Lead", "reference_name": l, "sent_or_received": "Sent"}, fields=["content", "owner"])}
		self.assertEqual(owners, {"Automation email": self.manager2, "Person email": self.manager2})
		self.assertEqual(frappe.db.get_value(APPROVAL, a, "status"), "Sent")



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


# ==================================================================== independent review fixes (8 Dec 2026)
class TestV111ReviewFixes(V111Base):
	def setUp(self):
		super().setUp()
		frappe.db.sql("update `tabTitan Reply Approval` set status = 'Rejected' where status = 'Scheduled'")

	def windowed_lead(self, hours_ago=1, owner=None, **kw):
		l = self.lead("Rev", owner=owner, **kw)
		self.incoming(l, "Hi")
		frappe.db.set_value("CRM Lead", l, "titan_last_inbound", add_to_date(now_datetime(), hours=-hours_ago))
		return l

	def approval(self, lead, draft="Review reply", **kw):
		frappe.set_user(self.ff)
		a = desk.create_approval(lead, draft, **kw)["name"]
		frappe.set_user(self.manager)
		return a

	def email_account(self):
		acc = "V111 Email Out"
		if not frappe.db.exists("Email Account", acc):
			a = frappe.new_doc("Email Account")
			a.update({"email_account_name": acc, "email_id": "v111-out@titan.example", "enable_outgoing": 1, "default_outgoing": 1,
				"smtp_server": "smtp.invalid", "smtp_port": 587, "awaiting_password": 0})
			a.name = acc
			a.db_insert()
		frappe.local.outgoing_email_account = {}
		self.addCleanup(lambda: setattr(frappe.local, "outgoing_email_account", {}))

	# ---------------------------------------------------------------- 1. client datetimes
	def test_parse_client_datetime(self):
		from zoneinfo import ZoneInfo

		from frappe.utils import get_system_timezone
		tz = ZoneInfo(get_system_timezone())
		import datetime as dt
		utc = dt.datetime(2026, 12, 9, 6, 0, tzinfo=dt.UTC)
		self.assertEqual(desk.parse_client_datetime("2026-12-09T06:00:00Z"), utc.astimezone(tz).replace(tzinfo=None))
		ist = dt.datetime(2026, 12, 9, 11, 30, tzinfo=dt.timezone(dt.timedelta(hours=5, minutes=30)))
		self.assertEqual(desk.parse_client_datetime("2026-12-09T11:30:00+05:30"), ist.astimezone(tz).replace(tzinfo=None))
		self.assertEqual(desk.parse_client_datetime("2026-12-09 14:30"), dt.datetime(2026, 12, 9, 14, 30))
		self.assertEqual(desk.parse_client_datetime("2026-12-09"), dt.datetime(2026, 12, 9))
		self.assertIsNone(desk.parse_client_datetime("  "))
		self.assertIsNone(desk.parse_client_datetime("2026-12-09T06:00:00Z").tzinfo)
		for bad in ("garbage", "tomorrow", "2026-13-40 10:00", "9 Dec"):
			self.assertRaises(frappe.ValidationError, desk.parse_client_datetime, bad)
		for bad in ("abc", "1.5", "-5"):
			self.assertRaises(frappe.ValidationError, desk.parse_minutes, bad)
		self.assertEqual((desk.parse_minutes("30"), desk.parse_minutes(None), desk.parse_minutes("")), (30, None, None))

	def test_aware_and_bad_datetimes_in_the_apis(self):
		from zoneinfo import ZoneInfo

		from frappe.utils import get_system_timezone
		import datetime as dt
		tz = ZoneInfo(get_system_timezone())
		l = self.windowed_lead()
		later_utc = (dt.datetime.now(dt.UTC) + dt.timedelta(hours=2)).replace(microsecond=0)
		expected = later_utc.astimezone(tz).replace(tzinfo=None)
		# create_approval: an aware send_after is stored in the system time zone
		a = self.approval(l, "Aware", send_after=later_utc.isoformat().replace("+00:00", "Z"))
		self.assertEqual(get_datetime(frappe.db.get_value(APPROVAL, a, "send_after")), expected)
		frappe.set_user(self.ff)
		self.assertRaises(frappe.ValidationError, desk.create_approval, l, "Bad", send_after="garbage")
		self.assertRaises(frappe.ValidationError, desk.create_approval, l, "Bad", send_delay_minutes="soon")
		# decide_approval: bad text is a clean error and nothing is decided
		b = self.approval(l, "Decide")
		self.assertRaises(frappe.ValidationError, desk.decide_approval, b, "Approved", send_after="not a time")
		self.assertRaises(frappe.ValidationError, desk.decide_approval, b, "Approved", send_delay_minutes="ten")
		self.assertEqual(frappe.db.get_value(APPROVAL, b, "status"), "Pending")
		offset = (dt.datetime.now(dt.UTC) + dt.timedelta(hours=3)).astimezone(dt.timezone(dt.timedelta(hours=5, minutes=30)))
		row = desk.decide_approval(b, "Approved", send_after=offset.replace(microsecond=0).isoformat())
		self.assertEqual(row["status"], "Scheduled")
		self.assertEqual(get_datetime(row["send_after"]), offset.replace(microsecond=0).astimezone(tz).replace(tzinfo=None))
		# mark_quote_sent: aware converted, garbage refused
		frappe.set_user(self.manager)
		sent = (dt.datetime.now(dt.UTC) - dt.timedelta(hours=1)).replace(microsecond=0)
		desk.mark_quote_sent(l, sent.isoformat().replace("+00:00", "Z"), "Q-TZ")
		self.assertEqual(get_datetime(frappe.db.get_value("CRM Lead", l, "titan_quote_sent_on")), sent.astimezone(tz).replace(tzinfo=None))
		self.assertRaises(frappe.ValidationError, desk.mark_quote_sent, l, "yesterday-ish")
		# dispatch date: a clean error too
		self.assertRaises(frappe.ValidationError, dispatch.set_dispatch_date, l, "soon")

	def test_mark_quote_allows_two_minutes_of_clock_skew(self):
		l = self.lead("Skew", owner=self.sales)
		frappe.set_user(self.sales)
		ahead = add_to_date(now_datetime(), seconds=60)
		desk.mark_quote_sent(l, ahead.strftime("%Y-%m-%d %H:%M:%S"))
		self.assertLessEqual(get_datetime(frappe.db.get_value("CRM Lead", l, "titan_quote_sent_on")), now_datetime(),
			"a time within the skew is stored as now, never in the future")
		self.assertRaisesRegex(frappe.ValidationError, "future", desk.mark_quote_sent, l,
			add_to_date(now_datetime(), minutes=5).strftime("%Y-%m-%d %H:%M:%S"))

	# ---------------------------------------------------------------- 2. by_person follows who approved, not who sends
	def test_scheduled_reply_approved_by_flowforge_is_not_a_persons_reply(self):
		l = self.windowed_lead()
		frappe.set_user(self.ff)
		a = desk.create_approval(l, "Auto approved later")["name"]
		desk.decide_approval(a, "Approved", send_delay_minutes=30)  # supervised mode off: FlowForge may approve
		b = self.approval(l, "Person approved later")
		desk.decide_approval(b, "Approved", send_delay_minutes=30)
		frappe.set_user("Administrator")
		self.assertEqual(desk.run_scheduled_sends(add_to_date(now_datetime(), minutes=31)), 2)
		by = {m.message: m.titan_by_person for m in self.outgoing(l)}
		self.assertEqual(by, {"Auto approved later": 0, "Person approved later": 1})
		from titan_desk import reports
		replies = reports._person_replies([l], add_to_date(now_datetime(), hours=-1), reports._desk_users())
		self.assertEqual(len(replies.get(l, [])), 1, "only the person's approval counts as a reply")

	def test_scheduled_email_is_recorded_as_the_approvers(self):
		self.email_account()
		l = self.lead("RevMail", email=f"v111.rev.{rnd()}@example.com")
		frappe.set_user(self.ff)
		a = desk.create_approval(l, "Email from automation", channel="Email")["name"]
		desk.decide_approval(a, "Approved", send_delay_minutes=30)
		b = self.approval(l, "Email from a person", channel="Email")
		desk.decide_approval(b, "Approved", send_delay_minutes=30)
		frappe.set_user("Administrator")
		self.assertEqual(desk.run_scheduled_sends(add_to_date(now_datetime(), minutes=31)), 2)
		owners = {frappe.utils.strip_html(c.content).strip(): c.owner for c in frappe.get_all("Communication",
			filters={"reference_doctype": "CRM Lead", "reference_name": l, "sent_or_received": "Sent"}, fields=["content", "owner"])}
		self.assertEqual(owners, {"Email from automation": self.ff, "Email from a person": self.manager})
		from titan_desk import reports
		replies = reports._person_replies([l], add_to_date(now_datetime(), hours=-1), reports._desk_users() | {self.ff})
		self.assertEqual(len(replies.get(l, [])), 1)

	# ---------------------------------------------------------------- run_scheduled_sends checks the window at its own time
	def test_job_checks_the_window_at_the_simulated_time(self):
		l = self.windowed_lead(hours_ago=1)  # the window closes 23 hours from now
		a = self.approval(l, "Due later")
		desk.decide_approval(a, "Approved", send_delay_minutes=60)
		b = self.approval(l, "Due soon")
		desk.decide_approval(b, "Approved", send_delay_minutes=60)
		frappe.set_user("Administrator")
		# at now + 24 hours the window has closed: back to Pending with the note, nothing sent
		frappe.db.set_value(APPROVAL, b, "send_after", add_to_date(now_datetime(), hours=30))
		self.assertEqual(desk.run_scheduled_sends(add_to_date(now_datetime(), hours=24)), 0)
		v = frappe.db.get_value(APPROVAL, a, ["status", "send_note"], as_dict=True)
		self.assertEqual(v.status, "Pending")
		self.assertIn("Window closed before it was sent", v.send_note)
		self.assertEqual(self.outgoing(l), [])
		# at now + 61 minutes it is still open: sent
		frappe.set_user(self.manager)
		desk.decide_approval(a, "Approved", send_delay_minutes=60)
		frappe.set_user("Administrator")
		self.assertEqual(desk.run_scheduled_sends(add_to_date(now_datetime(), minutes=61)), 1)
		self.assertEqual(frappe.db.get_value(APPROVAL, a, "status"), "Sent")

	# ---------------------------------------------------------------- 3. Today and Pipeline filter in SQL before a limit
	def test_today_and_pipeline_filter_in_sql_without_truncation(self):
		with patch("titan_desk.dispatch.default_holiday_list", return_value=None):
			q = self.lead("OldQuote", owner=self.sales)
			frappe.db.set_value("CRM Lead", q, "titan_quote_sent_on", add_to_date(now_datetime(), days=-3))
			d = self.lead("OldDispatch", owner=self.sales)
			frappe.db.set_value("CRM Lead", d, "titan_dispatch_date", add_days(getdate(), -5))
			done = self.lead("AllSent", owner=self.sales)
			frappe.db.set_value("CRM Lead", done, {"titan_dispatch_date": add_days(getdate(), -5), "titan_mtc_sent_on": now_datetime(),
				"titan_lr_sent_on": now_datetime(), "titan_invoice_sent_on": now_datetime()})
			# the oldest "modified" of all: the first rows any modified-ordered limit would drop
			frappe.db.sql("update `tabCRM Lead` set modified = '2001-01-01' where name in %s", ((q, d, done),))
			calls = []
			real = desk._leads

			def spy(*args, **kw):
				calls.append((args, kw))
				return real(*args, **kw)
			frappe.set_user(self.sales)
			with patch.object(desk, "_leads", spy):
				today = desk.get_today()
			self.assertIn(q, [r["name"] for r in today["quotes_no_reply"]["leads"]])
			self.assertIn(d, [r["name"] for r in today["documents_owed"]["leads"]])
			self.assertNotIn(done, [r["name"] for r in today["documents_owed"]["leads"]])
			card_calls = [c for c in calls if c[1].get("limit") == 0]
			self.assertEqual(len(card_calls), 3, "both cards read their leads with no limit (documents: owed, and receipt not confirmed)")
			flat = json.dumps([c[0] for c in card_calls] + [c[1].get("or_filters") for c in card_calls], default=str)
			self.assertIn("titan_quote_sent_on", flat)
			self.assertIn("titan_mtc_sent_on", flat)
			frappe.set_user(self.manager)
			rows = desk.get_pipeline(quote_no_reply=1)
			self.assertIn(q, [r["name"] for r in rows["leads"]])
			self.assertTrue(all(r["quote_no_reply"] for r in rows["leads"]))
			self.assertEqual(rows["total"], len(rows["leads"]))
			rows = desk.get_pipeline(documents_overdue=1)["leads"]
			self.assertIn(d, [r["name"] for r in rows])
			self.assertNotIn(done, [r["name"] for r in rows])
			self.assertTrue(all(r["documents_overdue"] for r in rows))

	def test_sales_scope_is_applied_before_the_limit(self):
		mine = self.lead("Scope", owner=self.sales)
		frappe.db.sql("update `tabCRM Lead` set modified = '2001-01-01' where name = %s", mine)
		frappe.set_user(self.sales)
		rows = desk._leads(limit=1, order_by="modified asc")
		self.assertTrue(rows and all(not r.lead_owner or r.lead_owner == self.sales for r in rows))

	# ---------------------------------------------------------------- 4. FlowForge's send time on the draft
	def test_flowforge_send_after_schedules_on_plain_approve(self):
		l = self.windowed_lead()
		when = add_to_date(now_datetime(), hours=2)
		a = self.approval(l, "At FlowForge's time", send_after=str(when))
		row = next(r for r in desk.get_approvals() if r["name"] == a)
		self.assertLess(abs((get_datetime(row["send_after"]) - when).total_seconds()), 1)
		self.assertTrue(row["window_closes_at"])
		row = desk.decide_approval(a, "Approved")
		self.assertEqual(row["status"], "Scheduled")
		self.assertEqual(self.outgoing(l), [])

	# ---------------------------------------------------------------- 6. retention and the template before scheduling
	def test_retention_keeps_scheduled_and_template_before_is_stored(self):
		from titan_desk.retention import purge_old_records
		tpl_a = make_template("v111_before_a", "Hello {{1}}, checking in")
		tpl_b = make_template("v111_before_b", "Hello {{1}}, any update?")
		self.settings(template_purposes=[{"purpose": "Follow-up", "template": tpl_b, "placeholder_map": json.dumps({"1": "first_name"})}])
		l = self.windowed_lead(hours_ago=30)  # closed: templates only
		a = self.approval(l, None, purpose="Follow-up")
		frappe.db.set_value(APPROVAL, a, "template", tpl_a)
		row = desk.decide_approval(a, "Approved", template=tpl_b, send_delay_minutes=60)
		self.assertEqual(row["status"], "Scheduled")
		self.assertEqual(frappe.db.get_value(APPROVAL, a, ["template", "template_before"]), (tpl_b, tpl_a))
		# protected like the other decision fields
		frappe.set_user("Administrator")
		self.assertRaises(frappe.PermissionError, frappe.get_doc({"doctype": APPROVAL, "lead": l, "draft": "x",
			"template_before": tpl_a}).insert)
		# old: the Scheduled approval survives retention; its "Reply scheduled" event is purged
		long_ago = add_to_date(now_datetime(), days=-4000)
		sent = self.approval(l, None, purpose="Follow-up")
		frappe.set_user("Administrator")
		frappe.db.set_value(APPROVAL, sent, "status", "Sent")
		frappe.db.sql("update `tabTitan Reply Approval` set creation = %s where name in %s", (long_ago, (a, sent)))
		frappe.db.sql("update `tabTitan Desk Event` set creation = %s where event = 'Reply scheduled' and lead = %s", (long_ago, l))
		purge_old_records()
		self.assertTrue(frappe.db.exists(APPROVAL, a))
		self.assertFalse(frappe.db.exists(APPROVAL, sent))
		self.assertEqual(self.events(l, "Reply scheduled"), [])
		frappe.set_user(self.manager)
		row = desk.cancel_scheduled(a)
		self.assertEqual(row["status"], "Pending")
		self.assertEqual(frappe.db.get_value(APPROVAL, a, ["template", "template_before"]), (tpl_a, None))

	# ---------------------------------------------------------------- 9. outside the Holiday List's dates
	def test_business_days_outside_the_holiday_list_dates(self):
		hl = TestV111Dispatch.holiday_list(self, ["2026-12-05", "2026-12-06", "2026-12-07"])  # list covers 2026-2027
		with patch("titan_desk.dispatch.default_holiday_list", return_value=hl):
			hol = dispatch.holidays()
			self.assertEqual((hol["from"], hol["to"]), (getdate("2026-01-01"), getdate("2027-12-31")))
			self.assertFalse(dispatch.is_business_day("2026-12-07", hol), "inside: the list decides")
			self.assertTrue(dispatch.is_business_day("2026-12-13", hol), "inside: a Sunday the list doesn't mark is a business day")
			self.assertFalse(dispatch.is_business_day("2028-01-02", hol), "outside: Sunday off")
			self.assertTrue(dispatch.is_business_day("2028-01-01", hol), "outside: Saturday works")
			self.assertTrue(dispatch.is_business_day("2025-12-29", hol), "before the list: Monday works")
			self.assertEqual(dispatch.add_business_days("2027-12-31", 1, hol), getdate("2028-01-01"))
			self.assertEqual(dispatch.add_business_days("2028-01-01", 1, hol), getdate("2028-01-03"))

	# ---------------------------------------------------------------- 10. repeat buyer: one matching rule, fast patch, manual tick
	def test_repeat_buyer_number_matching_is_digits_only(self):
		digits = f"9198{rnd()}"
		w = self.lead("WonFmt")
		frappe.db.set_value("CRM Lead", w, {"converted": 1, "mobile_no": f"+{digits[:2]} ({digits[2:5]}) {digits[5:8]}.{digits[8:]}"})
		n = self.lead("NewFmt", mobile_no=f"+{digits}")
		self.assertEqual(frappe.db.get_value("CRM Lead", n, "titan_repeat_buyer"), 1)
		self.assertTrue(leads.is_repeat_buyer(n))
		# the patch matches the same way
		frappe.db.set_value("CRM Lead", n, "titan_repeat_buyer", 0)
		self.assertIn(n, leads.mark_repeat_buyers([n]))
		self.assertEqual(frappe.db.get_value("CRM Lead", n, "titan_repeat_buyer"), 1)

	def test_repeat_buyer_patch_reads_won_leads_once(self):
		org = f"Delta Pipes {rnd()}"
		self.lead("WonOnce", organization=org, status="Converted")
		names = [self.lead(f"Open{i}", organization=org) for i in range(3)]
		frappe.db.sql("update `tabCRM Lead` set titan_repeat_buyer = 0 where name in %s", (tuple(names),))
		real = leads._won_lead_rows
		calls = []

		def spy(*a, **kw):
			calls.append(1)
			return real(*a, **kw)
		with patch.object(leads, "_won_lead_rows", spy):
			from titan_desk.patches import mark_repeat_buyers
			mark_repeat_buyers.execute()
		self.assertEqual(len(calls), 1)
		self.assertEqual([frappe.db.get_value("CRM Lead", n, "titan_repeat_buyer") for n in names], [1, 1, 1])

	def test_repeat_buyer_ticked_on_create_is_manual(self):
		n = frappe.get_doc({"doctype": "CRM Lead", "first_name": "V111 Ticked", "organization": f"Nobody Bought {rnd()}",
			"titan_repeat_buyer": 1}).insert(ignore_permissions=True).name
		self.assertEqual(frappe.db.get_value("CRM Lead", n, ["titan_repeat_buyer", "titan_repeat_buyer_manual"]), (1, 1))
		u = self.lead("Unticked")
		self.assertEqual(frappe.db.get_value("CRM Lead", u, ["titan_repeat_buyer", "titan_repeat_buyer_manual"]), (0, 0))

Dispatchy = TestV111Dispatch  # its upload helper, reused above
