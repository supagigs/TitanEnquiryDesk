"""1.1.2 part 1: Direct chats (WhatsApp from numbers with no lead; docs/releases/1.1.2__direct-chats-auto-send/plan.md §1)."""

import random

import frappe
from frappe.tests import IntegrationTestCase

from titan_desk import direct
from titan_desk.tests.test_desk import make_user

ACCOUNT = "V112 Sim"
WA = "WhatsApp Message"


def rnd():
	return random.randint(10000000, 99999999)


MADE = set()  # every number the tests make: the clean-up deletes only these (3rd review, 10 Dec 2026)


def new_number():
	n = f"9196{rnd()}"  # +91 96xxxxxxxx, digits only as frappe_whatsapp's webhook stores "from"
	MADE.add(n[-10:])
	return n


def new_mobile():
	n = f"+9198{rnd()}"
	MADE.add(n[-10:])
	return n


class TestV112Direct(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls._started = frappe.utils.now_datetime()
		cls.sales = make_user("v112.sales@example.com", ["Titan Sales User"])
		cls.sales2 = make_user("v112.sales2@example.com", ["Titan Sales User"])
		cls.manager = make_user("v112.mgr@example.com", ["Titan Sales Manager"])
		cls.admin = make_user("v112.admin@example.com", ["Titan Desk Admin"])
		cls.outsider = make_user("v112.outsider@example.com", [])
		cls.ff = make_user("v112.flowforge@example.com", [])  # FlowForge API user with no desk role
		if not frappe.db.exists("WhatsApp Account", ACCOUNT):
			frappe.get_doc({"doctype": "WhatsApp Account", "account_name": ACCOUNT, "token": "v112-secret",
				"url": "https://graph.facebook.com", "version": "v23.0", "phone_id": "V112PHONE"}).insert(ignore_permissions=True)
		frappe.db.commit()

	@classmethod
	def tearDownClass(cls):
		# Leave no leads behind on staging, even when another test module commits the shared transaction (full suite runs).
		frappe.set_user("Administrator")
		frappe.db.rollback()
		leads = set(frappe.get_all("CRM Lead", or_filters={"lead_owner": ["like", "v112.%"], "owner": ["like", "v112.%"],
			"organization": ["like", "V112 Co %"]}, pluck="name"))
		for l in leads:
			frappe.db.delete("WhatsApp Message", {"reference_doctype": "CRM Lead", "reference_name": l})
			for dt, f in (("Titan Reply Approval", "lead"), ("Titan Desk Event", "lead"), ("ToDo", "reference_name")):
				frappe.db.delete(dt, {f: l})
			frappe.delete_doc("CRM Lead", l, force=True, ignore_permissions=True)
		# and the test's own messages that are still unlinked (Direct chats), so staging's Direct tab stays clean
		frappe.db.delete("WhatsApp Message", {"message_id": ["like", "wamid.v112%"]})
		# Spam numbers the tests marked (new_number(): +91 96..., and the refused +91 98... mobiles) and the lead-less
		# "Marked spam" / "Spam restored" events they logged.
		for n in frappe.get_all("Titan Spam Number", filters={"creation": [">=", cls._started]}, pluck="name"):
			if direct.digits(n)[-10:] in MADE:
				frappe.db.delete("Titan Spam Number", {"name": n})
		ev = {"event": ["in", ["Marked spam", "Spam restored"]], "creation": [">=", cls._started]}
		for e in frappe.get_all("Titan Desk Event", filters=ev, fields=["name", "lead", "user", "data"]):
			if not e.lead and ((e.user or "").startswith("v112.") or any(m in direct.digits(e.data or "") for m in MADE)):
				frappe.db.delete("Titan Desk Event", {"name": e.name})
		frappe.db.commit()
		super().tearDownClass()

	def setUp(self):
		frappe.set_user("Administrator")
		s = frappe.get_single("Titan Desk Settings")
		self._old = {k: s.get(k) for k in ("whatsapp_mode", "simulated_whatsapp_account", "supervised_mode", "flowforge_user",
			"test_phone_numbers")}
		s.update({"whatsapp_mode": "Simulated", "simulated_whatsapp_account": ACCOUNT, "supervised_mode": 0,
			"flowforge_user": self.ff})
		s.save(ignore_permissions=True)

	def tearDown(self):
		frappe.set_user("Administrator")
		s = frappe.get_single("Titan Desk Settings")
		s.update(self._old)
		s.save(ignore_permissions=True)

	def set_test_numbers(self, value):
		frappe.db.set_single_value("Titan Desk Settings", "test_phone_numbers", value)

	def incoming(self, number, text="Hi", profile=None):
		doc = frappe.get_doc({"doctype": WA, "type": "Incoming", "from": number, "message": text, "content_type": "text",
			"profile_name": profile, "message_id": f"wamid.v112{rnd()}", "whatsapp_account": ACCOUNT})
		doc.insert(ignore_permissions=True)
		return doc

	def lead(self, mobile=None, owner=None, **kw):
		return frappe.get_doc({"doctype": "CRM Lead", "first_name": "V112", "organization": f"V112 Co {rnd()}",
			"mobile_no": mobile or f"+9197{rnd()}", "lead_owner": owner, **kw}).insert(ignore_permissions=True).name

	def chats(self, user, search=None):
		frappe.set_user(user)
		try:
			return {c.key: c for c in direct.get_direct_chats(search)}
		finally:
			frappe.set_user("Administrator")

	def ref(self, name):
		return frappe.db.get_value(WA, name, ["reference_doctype", "reference_name"])

	# ---------------------------------------------------------------- listing
	def test_unlinked_message_is_a_direct_chat(self):
		num = new_number()
		m1 = self.incoming(num, "Hi", profile="Ramesh Patil")
		self.incoming(num, "Rate for 800 mm auger?")
		self.assertFalse(frappe.db.get_value(WA, m1.name, "reference_name"))
		key = direct.number_key(num)
		for user in (self.sales, self.manager, self.admin):
			c = self.chats(user).get(key)
			self.assertTrue(c, user)
			self.assertEqual(c.count, 2)
			self.assertEqual(c.profile_name, "Ramesh Patil")
			self.assertEqual(c.last.message, "Rate for 800 mm auger?")
			self.assertEqual(c.first_message, "Hi")
		self.assertIn(key, self.chats(self.sales, search="ramesh"))
		self.assertIn(key, self.chats(self.sales, search=num[-6:]))
		self.assertNotIn(key, self.chats(self.sales, search="nobody-matches-this"))
		frappe.set_user(self.sales)
		chat = direct.get_direct_chat(num)
		self.assertEqual([m.message for m in chat["messages"]], ["Hi", "Rate for 800 mm auger?"])
		self.assertIsNone(chat["lead"])

	def test_non_desk_user_refused(self):
		num = new_number()
		self.incoming(num)
		for user in (self.outsider, "Guest"):
			frappe.set_user(user)
			for call in (lambda: direct.get_direct_chats(), lambda: direct.get_direct_chat(num),
					lambda: direct.create_direct_lead(num, "X"), lambda: direct.list_spam_numbers(),
					lambda: direct.restore_spam(num)):
				self.assertRaises(frappe.PermissionError, call)
		frappe.set_user("Guest")
		self.assertRaises(frappe.PermissionError, direct.mark_spam, num)

	def test_test_numbers_admin_only(self):
		num = new_number()
		self.set_test_numbers(f"+{num}")
		try:
			self.incoming(num)
			key = direct.number_key(num)
			self.assertNotIn(key, self.chats(self.sales))
			self.assertNotIn(key, self.chats(self.manager))
			self.assertIn(key, self.chats(self.admin))
			frappe.set_user(self.sales)
			self.assertRaises(frappe.PermissionError, direct.get_direct_chat, num)
		finally:
			frappe.set_user("Administrator")
			self.set_test_numbers(self._old.get("test_phone_numbers"))

	def test_message_from_lead_number_is_linked_not_direct(self):
		mobile = new_mobile()
		lead = self.lead(mobile)
		m = self.incoming(mobile.lstrip("+"))
		self.assertEqual(self.ref(m.name), ("CRM Lead", lead))
		self.assertNotIn(direct.number_key(mobile), self.chats(self.sales))

	# ---------------------------------------------------------------- create lead
	def test_create_lead_moves_chat(self):
		num = new_number()
		m1, m2 = self.incoming(num, "Hi", profile="Suresh B"), self.incoming(num, "Need flanges")
		frappe.set_user(self.sales)
		out = direct.create_direct_lead(num, "Suresh", "V112 Test Valves", ai_active=0)
		frappe.set_user("Administrator")
		lead = frappe.db.get_value("CRM Lead", out["lead"], ["lead_owner", "titan_ai_status", "mobile_no", "source",
			"organization"], as_dict=True)
		self.assertEqual(lead.lead_owner, self.sales)
		self.assertEqual(lead.titan_ai_status, "Paused (human)")
		self.assertEqual(direct.number_key(lead.mobile_no), direct.number_key(num))
		self.assertEqual(lead.source, "WhatsApp")
		self.assertEqual(out["moved"], 2)
		for m in (m1, m2):
			self.assertEqual(self.ref(m.name), ("CRM Lead", out["lead"]))
		self.assertTrue(frappe.db.exists("Titan Desk Event", {"lead": out["lead"], "event": "Lead created from chat"}))
		self.assertTrue(frappe.db.get_value("CRM Lead", out["lead"], "titan_last_inbound"))
		self.assertNotIn(direct.number_key(num), self.chats(self.sales))
		# AI ticked: Active
		num2 = new_number()
		self.incoming(num2)
		frappe.set_user(self.sales)
		out2 = direct.create_direct_lead(num2, "Other", ai_active=1)
		frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value("CRM Lead", out2["lead"], "titan_ai_status"), "Active")

	def test_create_lead_for_someone_else_managers_only(self):
		num = new_number()
		self.incoming(num)
		frappe.set_user(self.sales)
		self.assertRaises(frappe.PermissionError, direct.create_direct_lead, num, "X", owner=self.sales2)
		frappe.set_user(self.manager)
		out = direct.create_direct_lead(num, "X", owner=self.sales2)
		self.assertEqual(frappe.db.get_value("CRM Lead", out["lead"], "lead_owner"), self.sales2)

	# ---------------------------------------------------------------- link
	def test_link_chat_to_lead(self):
		lead = self.lead(owner=self.sales)
		num = new_number()
		m1 = self.incoming(num, "Suresh here, my other number")
		frappe.set_user(self.sales2)  # someone else's lead
		self.assertRaises(frappe.PermissionError, direct.link_direct_chat, num, lead)
		frappe.set_user(self.sales)
		out = direct.link_direct_chat(num, lead)
		frappe.set_user("Administrator")
		self.assertEqual(out["moved"], 1)
		self.assertEqual(self.ref(m1.name), ("CRM Lead", lead))
		self.assertIn(num, frappe.db.get_value("CRM Lead", lead, "titan_other_numbers"))
		self.assertTrue(frappe.db.exists("Titan Desk Event", {"lead": lead, "event": "Chat linked"}))
		later = self.incoming(f"+{num}", "Please send the drawing here")
		self.assertEqual(self.ref(later.name), ("CRM Lead", lead))
		self.assertNotIn(direct.number_key(num), self.chats(self.sales))

	def test_lead_inserted_elsewhere_takes_earlier_chats(self):
		num = new_number()
		m = self.incoming(num, "Hello")
		lead = self.lead(f"+{num}")  # e.g. FlowForge or CRM creates the lead
		self.assertEqual(self.ref(m.name), ("CRM Lead", lead))
		# a lead whose mobile is changed to the number takes it too
		num2 = new_number()
		m2 = self.incoming(num2, "Hello again")
		doc = frappe.get_doc("CRM Lead", self.lead())
		doc.mobile_no = f"+{num2}"
		doc.save(ignore_permissions=True)
		self.assertEqual(self.ref(m2.name), ("CRM Lead", doc.name))

	# ---------------------------------------------------------------- spam
	def test_spam_and_restore(self):
		num = new_number()
		self.incoming(num, "Buy cheap followers")
		key = direct.number_key(num)
		frappe.set_user(self.sales)
		direct.mark_spam(num, "Advertising")
		frappe.set_user("Administrator")
		self.assertTrue(frappe.db.exists("Titan Spam Number", num))
		self.assertNotIn(key, self.chats(self.sales))
		self.incoming(num, "Later message")
		self.assertNotIn(key, self.chats(self.manager))
		frappe.set_user(self.sales)
		listed = direct.list_spam_numbers()
		self.assertIn(key, [direct.number_key(r.number) for r in listed["numbers"]])
		self.assertFalse(listed["can_restore"])
		self.assertRaises(frappe.PermissionError, direct.restore_spam, num)
		self.assertRaises(frappe.ValidationError, direct.create_direct_lead, num, "X")
		frappe.set_user(self.manager)
		self.assertTrue(direct.list_spam_numbers()["can_restore"])
		direct.restore_spam(num)
		frappe.set_user("Administrator")
		self.assertFalse(frappe.db.exists("Titan Spam Number", num))
		c = self.chats(self.sales).get(key)
		self.assertTrue(c)
		self.assertEqual(c.count, 2)

	def test_flowforge_user_marks_spam_admin_restores(self):
		num = new_number()
		self.incoming(num)
		frappe.set_user(self.outsider)
		self.assertRaises(frappe.PermissionError, direct.mark_spam, num)
		frappe.set_user(self.ff)
		out = direct.mark_spam(f"+{num}", "FlowForge: spam")
		self.assertEqual(out["already"], 0)
		self.assertRaises(frappe.PermissionError, direct.get_direct_chats)  # FlowForge only marks spam here
		frappe.set_user(self.admin)
		direct.restore_spam(num)
		frappe.set_user("Administrator")
		self.assertFalse(frappe.db.exists("Titan Spam Number", num))

	def test_number_on_lead_cannot_be_spam(self):
		mobile = new_mobile()
		self.lead(mobile)
		frappe.set_user(self.sales)
		self.assertRaises(frappe.ValidationError, direct.mark_spam, mobile)

	# ---------------------------------------------------------------- review fixes (10 Dec 2026): 24-hour window vs
	# linked numbers, cross-country numbers, stragglers, BR9 test numbers, archived leads

	def _straggler(self, number, text="Sent while the lead was being saved"):
		m = self.incoming(number, text)
		frappe.db.set_value(WA, m.name, {"reference_doctype": None, "reference_name": None}, update_modified=False)
		return m.name

	def test_window_only_from_lead_mobile(self):
		from frappe.utils import add_days, now_datetime
		from titan_desk.desk import in_session_window
		a, b = new_number(), new_number()
		lead = self.lead(f"+{a}", owner=self.sales)
		frappe.db.set_value("CRM Lead", lead, "titan_last_inbound", add_days(now_datetime(), -3), update_modified=False)
		self.incoming(b, "Other number")
		frappe.set_user(self.sales)
		direct.link_direct_chat(b, lead)
		frappe.set_user("Administrator")
		self.assertFalse(in_session_window(lead))  # move_messages: B's message doesn't open A's window
		later = self.incoming(b, "Again from B")
		self.assertEqual(self.ref(later.name), ("CRM Lead", lead))
		self.assertFalse(in_session_window(lead))  # on_whatsapp_message: nor does a new one
		self.assertTrue(frappe.db.exists("Titan Desk Event", {"lead": lead, "event": "Message in", "data": ["like", f"%{later.name}%"]}))
		self.incoming(a, "From the mobile")
		self.assertTrue(in_session_window(lead))

	def test_cross_country_numbers_differ(self):
		ten = f"98{random.randint(10000000, 99999999)}"
		self.assertFalse(direct.same_number(f"+1 {ten}", f"+91 {ten}"))
		self.assertTrue(direct.same_number(ten, f"+91 {ten}"))
		self.assertTrue(direct.same_number(f"91{ten}", f"+91 {ten[:5]} {ten[5:]}"))
		lead = self.lead(f"+91{ten}")
		self.assertIsNone(direct.lead_for_number(f"+1{ten}"))
		self.assertEqual(direct.lead_for_number(ten), lead)
		self.assertEqual(direct.lead_for_number(f"91{ten}"), lead)
		m = self.incoming(f"1{ten}", "From the US")
		self.assertFalse(self.ref(m.name)[1])  # not linked to the Indian lead
		self.assertIn(direct.number_key(ten), self.chats(self.sales))

	def test_straggler_rehomed(self):
		num = new_number()
		lead = self.lead(f"+{num}")
		m = self._straggler(num)
		self.assertFalse(self.ref(m)[1])
		self.assertNotIn(direct.number_key(num), self.chats(self.sales))
		self.assertEqual(self.ref(m), ("CRM Lead", lead))
		m2 = self._straggler(num, "Another")
		self.assertEqual(direct.sweep_lead_numbers(lead), 1)
		self.assertEqual(self.ref(m2), ("CRM Lead", lead))

	def test_test_number_direct_messages_admins_only(self):
		num, other = new_number(), new_number()
		self.set_test_numbers(f"+{num}")
		m = self.incoming(num, "Test message")
		n = self.incoming(other, "Real message")
		for user, sees in ((self.sales, False), (self.manager, False), (self.admin, True)):
			frappe.set_user(user)
			try:
				got = set(frappe.get_list(WA, filters={"name": ["in", [m.name, n.name]]}, pluck="name"))
				self.assertEqual(m.name in got, sees, user)
				self.assertIn(n.name, got)
				self.assertEqual(bool(frappe.has_permission(WA, "read", doc=frappe.get_doc(WA, m.name), user=user)), sees, user)
			finally:
				frappe.set_user("Administrator")
		frappe.set_user(self.admin)
		direct.mark_spam(num, "test")
		direct.restore_spam(num)
		frappe.set_user("Administrator")
		for ev in ("Marked spam", "Spam restored"):
			data = frappe.get_all("Titan Desk Event", filters={"event": ev}, fields=["data"], order_by="creation desc", limit=1)[0].data
			self.assertNotIn(direct.number_key(num), data)

	def test_link_to_archived_lead_refused(self):
		lead = self.lead(owner=self.sales)
		frappe.db.set_value("CRM Lead", lead, "titan_archived", 1)
		num = new_number()
		self.incoming(num)
		frappe.set_user(self.sales)
		try:
			with self.assertRaises(frappe.ValidationError) as e:
				direct.link_direct_chat(num, lead)
			self.assertIn("archived", str(e.exception))
		finally:
			frappe.set_user("Administrator")

	# ---------------------------------------------------------------- review fixes (10 Dec 2026, second round)
	def test_move_is_conditional_and_counts_changed_rows(self):
		num = new_number()
		self.incoming(num, "One")
		self.incoming(num, "Two")
		lead = self.lead(owner=self.sales)
		key = direct.number_key(num)
		self.assertEqual(direct.move_messages(key, lead, num), 2)
		self.assertEqual(direct.move_messages(key, lead, num), 0)  # already moved: nothing changed, nothing to log
		other = self.lead(owner=self.sales)
		self.assertEqual(direct.move_messages(key, other, num), 0)  # never steals rows another mover linked

	def test_rehome_logs_automation(self):
		num = new_number()
		lead = self.lead(f"+{num}")
		self._straggler(num)
		self.chats(self.sales)
		ev = frappe.get_all("Titan Desk Event", filters={"lead": lead, "event": "Chat linked"}, fields=["actor", "user"])
		self.assertTrue(ev)
		self.assertTrue(all(e.actor == "Automation" for e in ev), ev)

	def test_link_logs_person(self):
		num = new_number()
		self.incoming(num)
		lead = self.lead(owner=self.sales)
		frappe.set_user(self.sales)
		try:
			direct.link_direct_chat(num, lead)
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value("Titan Desk Event", {"lead": lead, "event": "Chat linked"}, "actor"), "Person")

	def test_direct_count(self):
		num, spam, test = new_number(), new_number(), new_number()
		for n in (num, spam, test):
			self.incoming(n)
		frappe.set_user(self.admin)
		direct.mark_spam(spam, "test")
		frappe.set_user("Administrator")
		self.set_test_numbers(f"+{test}")
		frappe.set_user(self.sales)
		try:
			base = direct.direct_count()
			self.assertEqual(base, len(direct.get_direct_chats()))
		finally:
			frappe.set_user("Administrator")
		frappe.set_user(self.admin)
		try:
			self.assertEqual(direct.direct_count(), base + 1)  # the test number, for admins only
		finally:
			frappe.set_user("Administrator")
		frappe.set_user(self.outsider)
		try:
			self.assertRaises(frappe.PermissionError, direct.direct_count)
		finally:
			frappe.set_user("Administrator")

	def test_followup_answered_once_from_other_number(self):
		a, b = new_number(), new_number()
		lead = self.lead(f"+{a}", owner=self.sales)
		direct.add_other_number(lead, f"+{b}")
		hello = self.incoming(a, "Hello")
		frappe.db.sql("update `tabWhatsApp Message` set creation = now() - interval 2 minute where name = %s", hello.name)
		frappe.get_doc({"doctype": WA, "type": "Outgoing", "to": f"+{a}", "message": "Follow-up", "content_type": "text",
			"message_id": f"wamid.v112{rnd()}", "whatsapp_account": ACCOUNT, "reference_doctype": "CRM Lead",
			"reference_name": lead}).insert(ignore_permissions=True)
		self.incoming(b, "Answer from B")
		self.incoming(b, "Another from B")
		n = frappe.db.count("Titan Desk Event", {"lead": lead, "event": "Follow-up answered"})
		self.assertEqual(n, 1)


	def test_archived_lead_number_shows_as_direct_chat(self):
		# owner, 10 Dec 2026: a customer of an archived lead who writes again shows in the Direct tab
		num = new_number()
		lead = self.lead(mobile=num)
		frappe.db.set_value("CRM Lead", lead, "titan_archived", 1)
		self.assertIsNone(direct.lead_for_number(num))
		msg = self.incoming(num, "Hello again")
		self.assertFalse(frappe.db.get_value(WA, msg.name, "reference_name"), "not filed on the archived lead")
		frappe.set_user(self.sales)
		self.assertIn(direct.number_key(num), {d["key"] for d in direct.get_direct_chats()})
		frappe.set_user("Administrator")
		# a second save of the same message (frappe_whatsapp sets a media file after insert; CRM re-links by number) keeps
		# it off the archived lead
		doc = frappe.get_doc(WA, msg.name)
		doc.reference_doctype, doc.reference_name = "CRM Lead", lead  # what CRM's validate does on that save
		doc.save(ignore_permissions=True)
		self.assertFalse(frappe.db.get_value(WA, msg.name, "reference_name"))
		# the sweep never moves chats onto an archived lead
		self.assertEqual(direct.sweep_lead_numbers(lead), 0)
		# restored (Pipeline › Archived › Restore): the chat goes back onto the lead
		from titan_desk.leads import restore_lead
		restore_lead(lead)
		self.assertEqual(direct.lead_for_number(num), lead)
		self.assertEqual(frappe.db.get_value(WA, msg.name, "reference_name"), lead)

	def test_archived_test_lead_keeps_its_messages(self):
		# BR9: an archived TEST lead keeps new messages (a Direct chat would show them to every sales user)
		num = new_number()
		lead = self.lead(mobile=num)
		frappe.db.set_value("CRM Lead", lead, {"titan_archived": 1, "titan_is_test": 1})
		msg = self.incoming(num, "Hello again")
		msg.reference_doctype, msg.reference_name = "CRM Lead", lead  # as CRM links it
		# on insert CRM links first; simulate its link then our validate
		direct.on_message_validate(msg)
		self.assertEqual(msg.reference_name, lead)

	def test_lead_created_elsewhere_moves_chat_at_once(self):
		# 3rd review: the move happens inline (no worker, no Direct tab visit needed)
		num = new_number()
		m = self.incoming(num, "Need flanges")
		lead = self.lead(mobile="+" + num)
		self.assertEqual(frappe.db.get_value(WA, m.name, "reference_name"), lead)


class TestV112NumberFormats(IntegrationTestCase):
	def test_same_number_formats(self):
		# review, 10 Dec 2026: international "00" prefix and a trunk 0 match; other countries with the same 10 digits don't
		self.assertTrue(direct.same_number("0091 98221 40517", "+91 98221 40517"))
		self.assertTrue(direct.same_number("09822140517", "919822140517"))
		self.assertTrue(direct.same_number("98221 40517", "+919822140517"))
		self.assertFalse(direct.same_number("+1 982 214 0517", "+91 98221 40517"))
		self.assertFalse(direct.same_number("", "+919822140517"))
		self.assertFalse(direct.same_number(None, None))
