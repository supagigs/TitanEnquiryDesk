"""1.1.3: bell alerts for unattended work (titan_desk/alerts.py; docs/releases/1.1.3__unattended-alerts/plan.md)."""

import random
import time
from datetime import timedelta
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_to_date, get_datetime

from titan_desk import alerts
from titan_desk.tests.test_desk import make_user

WA = "WhatsApp Message"
MON = get_datetime("2026-12-14 11:00:00")  # a Monday, inside 09:00-18:00
TEST_LAST_RUN_KEY = "titan_desk_unattended_alerts_last_run_v113_test"  # never the live job's key
GO_LIVE = get_datetime("2026-01-01 00:00:00")  # go-live long before the test times
SETTINGS = ("business_hours_start", "business_hours_end", "working_days", "default_escalation_user", "alert_draft_minutes",
	"alert_unanswered_minutes", "alert_manager_minutes", "alert_check_minutes")


def rnd():
	return random.randint(10000000, 99999999)


class TestV113Alerts(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		cls.esc = make_user("v113.esc@example.com", ["Titan Sales User"])
		cls.sales = make_user("v113.sales@example.com", ["Titan Sales User"])
		cls.mgr = make_user("v113.mgr@example.com", ["Titan Sales Manager"])
		s = frappe.get_single("Titan Desk Settings")
		cls._old = {k: s.get(k) for k in SETTINGS}
		cls._old_mgrs = [r.user for r in s.get("escalation_managers") or []]
		cls._old_last = frappe.cache.get_value(alerts.LAST_RUN_KEY, use_local_cache=False)
		cls._old_start = frappe.db.get_default(alerts.START_KEY)
		frappe.db.commit()
		# Staging's live scheduler must not send real alerts while this runs: hold the job's named lock for the whole
		# class (MariaDB named locks are re-entrant within a session, so this test's own runs still get it; the live
		# job's run() returns 0). Settings changed by the tests are never committed (frappe.db.commit is patched out of
		# alerts.run), go-live is patched (START_KEY untouched) and the last-run time uses a test-only Redis key.
		cls._held_lock = cls._take_lock()
		cls._patches = [patch.object(alerts, "LAST_RUN_KEY", TEST_LAST_RUN_KEY),
			patch.object(frappe.local.db, "commit", lambda *a, **k: None)]
		for p in cls._patches:
			p.start()

	@classmethod
	def _take_lock(cls, wait=60):
		if frappe.db.db_type != "mariadb":
			return False
		end = time.monotonic() + wait
		while time.monotonic() < end:  # the live job holds it for a moment at most
			if frappe.db.sql("select get_lock(%s, 0)", alerts.lock_name())[0][0]:
				return True
			time.sleep(0.5)
		return False

	@classmethod
	def tearDownClass(cls):
		# Only this test's own records go (V113 Co leads, v113.* users' notifications); staging is left as it was.
		frappe.set_user("Administrator")
		for p in reversed(cls._patches):
			p.stop()
		frappe.db.rollback()
		leads = frappe.get_all("CRM Lead", filters={"organization": ["like", "V113 Co %"]}, pluck="name")
		for l in leads:
			frappe.db.delete(WA, {"reference_doctype": "CRM Lead", "reference_name": l})
			frappe.db.delete("Communication", {"reference_doctype": "CRM Lead", "reference_name": l})
			approvals = frappe.get_all("Titan Reply Approval", filters={"lead": l}, pluck="name")
			if approvals:
				frappe.db.delete("Notification Log", {"document_type": "Titan Reply Approval", "document_name": ["in", approvals]})
			frappe.db.delete("Notification Log", {"document_type": "CRM Lead", "document_name": l})
			for dt, f in (("Titan Reply Approval", "lead"), ("Titan Desk Event", "lead"), ("ToDo", "reference_name")):
				frappe.db.delete(dt, {f: l})
			frappe.delete_doc("CRM Lead", l, force=True, ignore_permissions=True)
		queued = frappe.get_all("Email Queue Recipient", filters={"recipient": ["like", "v113.%"]}, pluck="parent")
		if queued:
			frappe.db.delete("Email Queue Recipient", {"parent": ["in", queued]})
			frappe.db.delete("Email Queue", {"name": ["in", queued]})
		s = frappe.get_single("Titan Desk Settings")
		s.update(cls._old)
		s.set("escalation_managers", [{"user": u} for u in cls._old_mgrs])
		s.save(ignore_permissions=True)
		frappe.db.commit()
		frappe.clear_document_cache("Titan Desk Settings", "Titan Desk Settings")
		# START_KEY and the live last-run time are never changed by these tests; put them back if anything did.
		if cls._old_start and frappe.db.get_default(alerts.START_KEY) != cls._old_start:
			frappe.db.set_default(alerts.START_KEY, cls._old_start)
			frappe.db.commit()
		if cls._old_last and frappe.cache.get_value(alerts.LAST_RUN_KEY, use_local_cache=False) != cls._old_last:
			frappe.cache.set_value(alerts.LAST_RUN_KEY, cls._old_last, expires_in_sec=alerts.LAST_RUN_EXPIRES)
		frappe.cache.delete_value([TEST_LAST_RUN_KEY] + cls._no_recipient_keys())
		if cls._held_lock:
			frappe.db.sql("select release_lock(%s)", alerts.lock_name())
		super().tearDownClass()

	@staticmethod
	def _no_recipient_keys():
		return [f"{alerts.NO_RECIPIENT_KEY}:{k}:{d}" for k in ("draft", "message")
			for d in ("2026-12-12", "2026-12-13", "2026-12-14", "2026-12-15")]

	def setUp(self):
		frappe.set_user("Administrator")
		s = frappe.get_single("Titan Desk Settings")
		s.update({"business_hours_start": "09:00:00", "business_hours_end": "18:00:00", "working_days": "Mon,Tue,Wed,Thu,Fri,Sat",
			"default_escalation_user": self.esc, "alert_draft_minutes": 30, "alert_unanswered_minutes": 30,
			"alert_manager_minutes": 0, "alert_check_minutes": 5})
		s.set("escalation_managers", [{"user": self.mgr}])
		s.save(ignore_permissions=True)
		frappe.cache.delete_value([TEST_LAST_RUN_KEY] + self._no_recipient_keys())
		self.start = GO_LIVE
		p = patch.object(alerts, "alerts_start", lambda: self.start)
		p.start()
		self.addCleanup(p.stop)

	# ---------------------------------------------------------------- helpers
	def lead(self, test=True, owner=None, **kw):
		name = frappe.get_doc({"doctype": "CRM Lead", "first_name": "V113", "organization": f"V113 Co {rnd()}",
			"mobile_no": f"+9195{rnd()}", "lead_owner": owner}).insert(ignore_permissions=True).name
		frappe.db.set_value("CRM Lead", name, {"titan_is_test": 1 if test else 0, **kw}, update_modified=False)
		return name

	def message(self, lead, at, out=False, status=None, ignored=False, content_type="text"):
		d = frappe.get_doc({"doctype": WA, "type": "Outgoing" if out else "Incoming", "message": "V113 hello",
			"content_type": content_type, "reference_doctype": "CRM Lead", "reference_name": lead, "status": status,
			"titan_ignored": 1 if ignored else 0, "message_id": f"wamid.v113{rnd()}"})
		d.name = frappe.generate_hash(length=12)
		d.creation = d.modified = at
		d.db_insert()  # straight to the table: no webhook / send hooks (the job only reads the table)
		return d.name

	def email(self, lead, at, communication_type="Communication"):
		d = frappe.get_doc({"doctype": "Communication", "communication_medium": "Email", "sent_or_received": "Sent",
			"subject": "V113 reply", "content": "Hello", "reference_doctype": "CRM Lead", "reference_name": lead,
			"recipients": "customer@example.invalid", "communication_type": communication_type})
		d.name = frappe.generate_hash(length=12)
		d.creation = d.modified = at
		d.db_insert()
		return d.name

	def approval(self, lead, at, purpose="Reply", status="Pending"):
		d = frappe.get_doc({"doctype": "Titan Reply Approval", "lead": lead, "channel": "WhatsApp", "draft": "V113 draft",
			"purpose": purpose, "status": status})
		d.name = frappe.generate_hash(length=12)
		d.creation = d.modified = at
		d.db_insert()  # no after_insert (auto-send) hook
		return d.name

	def alert(self, now, *leads):
		# The class holds the job's lock; should it have been lost (reconnect), wait briefly for a live run to finish.
		for _ in range(20):
			if frappe.db.db_type != "mariadb" or frappe.db.sql(
					"select ifnull(is_used_lock(%s), connection_id()) = connection_id()", alerts.lock_name())[0][0]:
				break
			time.sleep(0.5)
		return alerts.run(now=now, leads=list(leads))

	def sent_event(self, lead, message, at):
		"""The "Message out" event events.on_whatsapp_message logs when a (released) message actually goes out."""
		from titan_desk.events import log_event

		log_event("Message out", lead, {"message": message})
		name = frappe.get_all("Titan Desk Event", filters={"lead": lead, "event": "Message out"}, order_by="creation desc",
			limit=1, pluck="name")[0]
		frappe.db.set_value("Titan Desk Event", name, {"creation": at, "modified": at}, update_modified=False)

	def logs(self, *leads, approvals=()):
		"""This job's alerts only (CRM itself logs e.g. "assigned to you" notifications on a lead with an owner)."""
		f = ["for_user", "subject", "document_type", "document_name"]
		subj = ["Reply waiting for approval:%", "Customer waiting for a reply:%"]
		out = [x for x in frappe.get_all("Notification Log", filters={"document_type": "CRM Lead",
			"document_name": ["in", list(leads) or [""]]}, fields=f) if any(x.subject.startswith(p[:-1]) for p in subj)]
		if approvals:
			out += frappe.get_all("Notification Log", filters={"document_type": "Titan Reply Approval",
				"document_name": ["in", list(approvals)]}, fields=f)
		return out

	def state(self, lead):
		return (frappe.db.get_value("CRM Lead", lead, ["titan_escalation_reason", "titan_ai_status", "status", "lead_owner"]),
			frappe.db.count("ToDo", {"reference_type": "CRM Lead", "reference_name": lead}))

	def tick(self, minutes=5):
		return add_to_date(MON, minutes=minutes)

	# ---------------------------------------------------------------- draft alert
	def test_draft_alert_once_to_default_user_for_test_lead(self):
		l = self.lead(owner=self.sales)  # test lead: default escalation user only, not the owner
		a = self.approval(l, add_to_date(MON, minutes=-31), purpose="Follow-up")
		before = self.state(l)
		self.assertEqual(self.alert(MON, l), 1)
		logs = self.logs(l, approvals=[a])
		self.assertEqual(len(logs), 1)
		self.assertEqual(logs[0].for_user, self.esc)
		self.assertEqual((logs[0].document_type, logs[0].document_name), ("Titan Reply Approval", a))
		self.assertTrue(logs[0].subject.startswith("Reply waiting for approval: V113 Co "))
		self.assertTrue(logs[0].subject.endswith("(Follow-up)"))
		self.assertEqual(self.state(l), before)  # no reason, AI status, stage, owner or ToDo change
		self.assertEqual(self.alert(self.tick(10), l), 0)  # never repeats
		self.assertEqual(len(self.logs(l, approvals=[a])), 1)

	def test_draft_not_due_or_decided(self):
		l = self.lead()
		a = self.approval(l, add_to_date(MON, minutes=-20))
		b = self.approval(self.lead(), add_to_date(MON, minutes=-60), status="Approved")
		self.assertEqual(self.alert(MON, l), 0)
		frappe.db.set_value("Titan Reply Approval", a, "status", "Rejected")
		self.assertEqual(self.alert(self.tick(30), l), 0)
		self.assertFalse(self.logs(l, approvals=[a, b]))

	def test_real_lead_goes_to_owner(self):
		l = self.lead(test=False, owner=self.sales)
		a = self.approval(l, add_to_date(MON, minutes=-45))
		self.alert(MON, l)
		self.assertEqual([x.for_user for x in self.logs(l, approvals=[a])], [self.sales])

	# ---------------------------------------------------------------- customer waiting alert
	def test_customer_waiting_once(self):
		l = self.lead(owner=self.sales)
		self.message(l, add_to_date(MON, minutes=-31))
		before = self.state(l)
		self.assertEqual(self.alert(MON, l), 1)
		logs = self.logs(l)
		self.assertEqual(len(logs), 1)
		self.assertEqual(logs[0].for_user, self.esc)
		self.assertTrue(logs[0].subject.startswith("Customer waiting for a reply: V113 Co "))
		self.assertTrue(logs[0].subject.endswith(", 31 min"))
		self.assertEqual(self.state(l), before)
		self.assertEqual(self.alert(self.tick(10), l), 0)
		# a new customer message starts a new one
		self.message(l, add_to_date(MON, minutes=2))
		self.assertEqual(self.alert(self.tick(40), l), 1)
		self.assertEqual(len(self.logs(l)), 2)

	def test_reply_within_interval_gives_none(self):
		l = self.lead()
		self.message(l, add_to_date(MON, minutes=-40))
		self.message(l, add_to_date(MON, minutes=-25), out=True, status="Simulated")
		self.assertEqual(self.alert(MON, l), 0)
		self.assertFalse(self.logs(l))

	def test_email_reply_counts(self):
		l = self.lead()
		self.message(l, add_to_date(MON, minutes=-40))
		self.email(l, add_to_date(MON, minutes=-20))
		self.assertEqual(self.alert(MON, l), 0)

	def test_held_or_failed_message_is_not_a_reply(self):
		l = self.lead()
		self.message(l, add_to_date(MON, minutes=-40))
		self.message(l, add_to_date(MON, minutes=-30), out=True, status="Held")
		self.message(l, add_to_date(MON, minutes=-29), out=True, status="Failed")
		self.assertEqual(self.alert(MON, l), 1)

	def test_released_held_reply_counts_from_send_time(self):
		# supervised mode: the reply is held at 10:00 (same row is sent later), the customer writes at 10:05 and the
		# reply is approved and sent at 10:10 (its "Message out" event): answered, no customer-waiting alert.
		l = self.lead()
		held = self.message(l, add_to_date(MON, minutes=-60), out=True, status="Held")
		self.message(l, add_to_date(MON, minutes=-55))
		frappe.db.set_value(WA, held, "status", "Sent", update_modified=False)
		self.sent_event(l, held, add_to_date(MON, minutes=-50))
		self.assertEqual(self.alert(MON, l), 0)
		self.assertFalse(self.logs(l))

	def test_released_reply_sent_before_message_does_not_count(self):
		# released before the customer's message: still waiting
		l = self.lead()
		held = self.message(l, add_to_date(MON, minutes=-60), out=True, status="Held")
		frappe.db.set_value(WA, held, "status", "Sent", update_modified=False)
		self.sent_event(l, held, add_to_date(MON, minutes=-58))
		self.message(l, add_to_date(MON, minutes=-55))
		self.assertEqual(self.alert(MON, l), 1)

	def test_still_held_reply_with_event_for_other_message_does_not_count(self):
		l = self.lead()
		held = self.message(l, add_to_date(MON, minutes=-60), out=True, status="Held")
		self.message(l, add_to_date(MON, minutes=-55))
		self.sent_event(l, held, add_to_date(MON, minutes=-50))  # its row still Held (e.g. Meta failed it later)
		self.assertEqual(self.alert(MON, l), 1)

	def test_message_out_event_for_another_leads_message_does_not_count(self):
		# the event branch joins the message by name: a "Message out" event on this lead pointing at another lead's
		# message (or a missing one) is not a reply to this customer
		l, other = self.lead(), self.lead()
		theirs = self.message(other, add_to_date(MON, minutes=-60), out=True, status="Sent")
		self.message(l, add_to_date(MON, minutes=-55))
		self.sent_event(l, theirs, add_to_date(MON, minutes=-50))
		self.sent_event(l, "no-such-message", add_to_date(MON, minutes=-49))
		self.assertEqual(self.alert(MON, l), 1)

	def test_lock_name_is_scoped_to_the_site(self):
		name = alerts.lock_name()
		self.assertEqual(name, f"{frappe.conf.db_name}:titan_desk_unattended_alerts")
		self.assertLessEqual(len(name), 64, "MariaDB's limit for named locks")

	def test_automated_email_is_not_a_reply(self):
		l = self.lead()
		self.message(l, add_to_date(MON, minutes=-40))
		self.email(l, add_to_date(MON, minutes=-20), communication_type="Automated Message")  # a Notification email
		self.assertEqual(self.alert(MON, l), 1)

	def test_reaction_never_starts_or_resets_an_alert(self):
		l, r = self.lead(), self.lead()
		self.message(r, add_to_date(MON, minutes=-40), content_type="reaction")  # only a reaction: nothing to answer
		self.message(l, add_to_date(MON, minutes=-40))
		self.message(l, add_to_date(MON, minutes=-10), content_type="reaction")  # does not reset the 40-minute wait
		self.assertEqual(self.alert(MON, l, r), 1)
		self.assertEqual(len(self.logs(l)), 1)
		self.assertFalse(self.logs(r))

	def test_our_reaction_is_not_a_reply(self):
		# 3rd review (11 Dec 2026): a 👍 sent to the customer doesn't answer them
		l = self.lead()
		self.message(l, add_to_date(MON, minutes=-40))
		self.message(l, add_to_date(MON, minutes=-20), out=True, content_type="reaction")
		self.assertEqual(self.alert(MON, l), 1)

	def test_ignored_message_gives_none(self):
		l = self.lead()
		self.message(l, add_to_date(MON, minutes=-40), ignored=True)
		self.assertEqual(self.alert(MON, l), 0)

	def test_pending_draft_gives_only_draft_alert(self):
		l = self.lead()
		self.message(l, add_to_date(MON, minutes=-45))
		a = self.approval(l, add_to_date(MON, minutes=-44))
		self.assertEqual(self.alert(MON, l), 1)
		logs = self.logs(l, approvals=[a])
		self.assertEqual([x.document_type for x in logs], ["Titan Reply Approval"])

	def test_pending_draft_with_draft_alerts_off_still_alerts_customer_waiting(self):
		frappe.db.set_single_value("Titan Desk Settings", "alert_draft_minutes", 0)
		l = self.lead()
		self.message(l, add_to_date(MON, minutes=-45))
		a = self.approval(l, add_to_date(MON, minutes=-44))
		self.assertEqual(self.alert(MON, l), 1)
		self.assertEqual([x.document_type for x in self.logs(l, approvals=[a])], ["CRM Lead"])

	def test_pre_go_live_draft_does_not_silence_new_message(self):
		self.start = MON - timedelta(hours=1)
		l = self.lead()
		a = self.approval(l, MON - timedelta(hours=3))  # pending since before go-live: never alerts itself
		self.message(l, MON - timedelta(minutes=40))
		self.assertEqual(self.alert(MON, l), 1)
		self.assertEqual([x.document_type for x in self.logs(l, approvals=[a])], ["CRM Lead"])

	def test_last_run_in_redis_not_defaults(self):
		l = self.lead()
		with patch.object(frappe.local.db, "set_default") as set_default, patch("frappe.clear_cache") as clear_cache:
			self.assertEqual(self.alert(MON, l), 0)
		set_default.assert_not_called()
		clear_cache.assert_not_called()
		self.assertEqual(frappe.cache.get_value(TEST_LAST_RUN_KEY, use_local_cache=False), str(MON))
		frappe.cache.delete_value(TEST_LAST_RUN_KEY)  # lost (Redis flushed): only one early run
		self.assertTrue(alerts._due(self.tick(1), 5))

	# ---------------------------------------------------------------- hours, managers, off, leads, cadence
	def test_overnight_alerts_once_next_working_day(self):
		l = self.lead()
		sat_night = get_datetime("2026-12-12 21:00:00")  # Saturday evening; Sunday is not a working day
		self.message(l, sat_night)
		a = self.approval(l if False else self.lead(), sat_night)
		leads = [l, frappe.db.get_value("Titan Reply Approval", a, "lead")]
		self.assertEqual(self.alert(get_datetime("2026-12-12 23:00:00"), *leads), 0)  # outside hours
		self.assertEqual(self.alert(get_datetime("2026-12-13 11:00:00"), *leads), 0)  # Sunday
		self.assertEqual(self.alert(get_datetime("2026-12-14 08:55:00"), *leads), 0)  # before opening
		self.assertEqual(self.alert(get_datetime("2026-12-14 09:00:00"), *leads), 2)  # first check in hours
		self.assertEqual(self.alert(get_datetime("2026-12-14 09:05:00"), *leads), 0)
		self.assertEqual(len(self.logs(*leads, approvals=[a])), 2)

	def test_manager_alert_once(self):
		frappe.db.set_single_value("Titan Desk Settings", "alert_manager_minutes", 60)
		l = self.lead(test=False, owner=self.sales)
		self.message(l, add_to_date(MON, minutes=-31))
		before = self.state(l)
		self.assertEqual(self.alert(MON, l), 1)  # owner only
		self.assertEqual(self.alert(self.tick(30), l), 1)  # 61 min: managers
		self.assertEqual(self.alert(self.tick(60), l), 0)
		users = sorted(x.for_user for x in self.logs(l))
		self.assertEqual(users, sorted([self.sales, self.mgr]))
		self.assertEqual(self.state(l), before)

	def test_test_lead_never_alerts_managers(self):
		frappe.db.set_single_value("Titan Desk Settings", "alert_manager_minutes", 60)
		l = self.lead()
		self.message(l, add_to_date(MON, minutes=-90))
		self.alert(MON, l)
		self.assertEqual([x.for_user for x in self.logs(l)], [self.esc])

	def test_interval_zero_is_off(self):
		frappe.db.set_single_value("Titan Desk Settings", {"alert_draft_minutes": 0, "alert_unanswered_minutes": 0})
		l = self.lead()
		self.message(l, add_to_date(MON, minutes=-90))
		a = self.approval(l, add_to_date(MON, minutes=-90))
		self.assertEqual(self.alert(MON, l), 0)
		frappe.db.set_single_value("Titan Desk Settings", {"alert_draft_minutes": 0, "alert_unanswered_minutes": 30})
		frappe.db.set_value("Titan Reply Approval", a, "status", "Sent")
		self.assertEqual(self.alert(self.tick(5), l), 1)  # only the message alert is on
		self.assertEqual([x.document_type for x in self.logs(l, approvals=[a])], ["CRM Lead"])

	def test_archived_won_lost_skipped(self):
		if not frappe.db.exists("CRM Lead Status", "Unqualified"):
			frappe.get_doc({"doctype": "CRM Lead Status", "lead_status": "Unqualified", "type": "Lost"}).insert(
				ignore_permissions=True)
		elif frappe.db.get_value("CRM Lead Status", "Unqualified", "type") != "Lost":
			frappe.db.set_value("CRM Lead Status", "Unqualified", "type", "Lost")
		leads = [self.lead(titan_archived=1), self.lead(status="Converted"), self.lead(status="Lost"),
			self.lead(status="Unqualified")]  # a stage of type Lost (leads.closed_stages)
		for l in leads:
			self.message(l, add_to_date(MON, minutes=-60))
			self.approval(l, add_to_date(MON, minutes=-60))
		self.assertEqual(self.alert(MON, *leads), 0)

	def test_check_every_respected(self):
		l = self.lead()
		self.assertEqual(self.alert(MON, l), 0)  # runs (nothing due) and records the time
		self.message(l, add_to_date(MON, minutes=-40))
		self.assertEqual(self.alert(self.tick(2), l), 0)  # 2 < 5 minutes: skipped
		self.assertEqual(self.alert(self.tick(5), l), 1)

	def test_no_recipient_skips_and_logs_once(self):
		frappe.db.set_single_value("Titan Desk Settings", "default_escalation_user", None)
		l, l2 = self.lead(), self.lead()
		self.message(l, add_to_date(MON, minutes=-40))
		self.message(l2, add_to_date(MON, minutes=-35))
		errors = frappe.db.count("Error Log", {"method": "Titan Desk: unattended alert not sent"})
		self.assertEqual(self.alert(MON, l, l2), 0)
		self.assertEqual(self.alert(self.tick(5), l, l2), 0)
		# one Error Log per kind per day, however many items and runs
		self.assertEqual(frappe.db.count("Error Log", {"method": "Titan Desk: unattended alert not sent"}), errors + 1)
		self.assertFalse(frappe.db.exists("Titan Desk Event", {"lead": ["in", [l, l2]], "event": alerts.EVENT}))
		# not recorded, so it fires once the default escalation user is set
		frappe.db.set_single_value("Titan Desk Settings", "default_escalation_user", self.esc)
		self.assertEqual(self.alert(self.tick(10), l, l2), 2)
		self.assertEqual(len(self.logs(l, l2)), 2)

	def test_items_before_go_live_never_alert(self):
		# owner D1 (11 Dec 2026): start fresh at go-live
		self.start = MON - timedelta(minutes=20)
		old, new = self.lead(), self.lead()
		self.approval(old, MON - timedelta(hours=2))  # waiting before go-live
		self.message(new, MON - timedelta(minutes=15))  # after go-live, but not yet 30 min
		self.assertEqual(self.alert(MON, old, new), 0)
		self.assertEqual(self.alert(MON + timedelta(minutes=20), old, new), 1)  # only the message, once it is due
		self.assertEqual(len(self.logs(new)), 1)

	def test_holiday_in_holiday_list_waits(self):
		# owner D2 (11 Dec 2026): no alerts on a holiday in the Holiday List; once on the next working day
		from unittest.mock import patch

		l = self.lead()
		self.approval(l, MON - timedelta(hours=1))
		with patch("titan_desk.dispatch.is_business_day", side_effect=lambda day, hol=None: day != MON.date()):
			self.assertEqual(self.alert(MON, l), 0)
			self.assertEqual(self.alert(MON + timedelta(days=1), l), 1)
