"""1.1.0 Backend B: requirement %, test leads, delete/archive, audit, pipeline, knowledge, settings, reports, FlowForge page."""

import json

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, add_to_date, now_datetime, nowdate

from titan_desk import api, desk, flowforge, knowledge, leads, reports, zoho
from titan_desk.events import log_event, set_lead
from titan_desk.permissions import require_lead_access
from titan_desk.tests.test_desk import make_user

TEST_NUMBER = "+919000110110"
LINE = "V110B Line"


def wa(lead, type_="Incoming", text="hi", at=None, **kw):
	"""A WhatsApp Message stored directly (no send path): these tests are about what the desk reads."""
	at = at or now_datetime()
	d = frappe.get_doc({"doctype": "WhatsApp Message", "type": type_, "message": text, "content_type": "text",
		"reference_doctype": "CRM Lead", "reference_name": lead, "from": TEST_NUMBER if type_ == "Incoming" else None,
		"to": None if type_ == "Incoming" else TEST_NUMBER, "status": "received" if type_ == "Incoming" else "Simulated", **kw})
	d.creation = d.modified = at
	d.db_insert()
	return d.name


def set_test_numbers(value):
	"""Committed straight away, retried: other test modules may be saving Titan Desk Settings at the same moment."""
	import time
	for attempt in range(5):
		try:
			frappe.db.set_single_value("Titan Desk Settings", "test_phone_numbers", value)
			frappe.db.commit()
			return
		except (frappe.QueryDeadlockError, frappe.QueryTimeoutError):
			frappe.db.rollback()
			time.sleep(1 + attempt)
	raise RuntimeError("Could not set the test phone numbers")


class TestV110B(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		cls.sales = make_user("titan.sales@example.com", ["Titan Sales User"])
		cls.sales2 = make_user("titan.sales2@example.com", ["Titan Sales User"])
		cls.manager = make_user("titan.mgr@example.com", ["Titan Sales Manager"])
		cls.admin = make_user("titan.admin@example.com", ["Titan Desk Admin", "Titan Sales Manager"])
		# The test number is committed so the lead validate hook sees it; tearDownClass puts the old value back.
		cls._old_numbers = frappe.db.get_single_value("Titan Desk Settings", "test_phone_numbers")
		if "90001 10110" not in (cls._old_numbers or ""):
			set_test_numbers("\n".join(filter(None, [cls._old_numbers, "90001 10110"])))
		if not frappe.db.exists("Titan Spec Template", LINE):
			frappe.get_doc({"doctype": "Titan Spec Template", "product_line": LINE, "enabled": 1, "fields": [
				{"fieldname": "size", "label": "Size", "required": 1, "ask_order": 1},
				{"fieldname": "grade", "label": "Grade", "required": 1, "ask_order": 2}]}).insert(ignore_permissions=True)

	@classmethod
	def tearDownClass(cls):
		frappe.db.rollback()
		frappe.set_user("Administrator")
		if "90001 10110" not in (cls._old_numbers or ""):
			set_test_numbers(cls._old_numbers)
		super().tearDownClass()

	def tearDown(self):
		frappe.set_user("Administrator")

	def lead(self, name="V110B Lead", owner=None, mobile="+919811000001", **kw):
		d = frappe.get_doc({"doctype": "CRM Lead", "first_name": name, "organization": f"{name} Co", "mobile_no": mobile,
			"lead_owner": owner, **kw})
		d.insert(ignore_permissions=True)
		return d.name

	def events(self, lead, event=None):
		f = {"lead": lead}
		if event:
			f["event"] = event
		return frappe.get_all("Titan Desk Event", filters=f, fields=["event", "field", "old_value", "new_value", "data"], order_by="creation asc")

	# ------------------------------------------------------------ A1
	def test_a1_completeness_saved_on_every_save_and_on_template_change(self):
		l = self.lead("V110B Spec", titan_product_line=LINE, titan_spec_json=json.dumps({"size": "DN50"}))
		self.assertEqual(frappe.db.get_value("CRM Lead", l, "titan_spec_completeness"), 50)
		doc = frappe.get_doc("CRM Lead", l)
		doc.titan_spec_json = {"size": "DN50", "grade": "A105"}  # dict form, as an API client may send it
		doc.save(ignore_permissions=True)
		self.assertEqual(frappe.db.get_value("CRM Lead", l, "titan_spec_completeness"), 100)
		self.assertTrue(self.events(l, "Spec complete"))
		tpl = frappe.get_doc("Titan Spec Template", LINE)
		tpl.append("fields", {"fieldname": "qty", "label": "Quantity", "required": 1, "ask_order": 3})
		tpl.save(ignore_permissions=True)  # enqueued job runs at once in tests
		self.assertEqual(frappe.db.get_value("CRM Lead", l, "titan_spec_completeness"), 67)
		self.assertEqual(leads.recalculate_product_line(LINE), 0)

	# ------------------------------------------------------------ E2
	def test_e2_test_lead_flagged_by_number_and_hidden_from_non_admins(self):
		t = self.lead("V110B Test", owner=self.sales, mobile="+91 90001 10110")
		real = self.lead("V110B Real", owner=self.sales)
		self.assertEqual(frappe.db.get_value("CRM Lead", t, "titan_is_test"), 1)
		self.assertEqual(frappe.db.get_value("CRM Lead", real, "titan_is_test"), 0)
		for user in (self.sales, self.manager):
			frappe.set_user(user)
			names = frappe.get_list("CRM Lead", filters={"name": ["in", [t, real]]}, pluck="name")
			self.assertNotIn(t, names)
			self.assertFalse(frappe.has_permission("CRM Lead", "read", doc=t, user=user))
			self.assertRaises(frappe.PermissionError, require_lead_access, t)
			self.assertRaises(frappe.PermissionError, desk.get_conversation, t)
			self.assertNotIn(t, [x.name for x in desk.get_inbox("All")])
			self.assertNotIn(t, [x.name for x in desk.get_pipeline()["leads"]])
			self.assertRaises(frappe.PermissionError, leads.set_test_lead, real, 1)
		frappe.set_user(self.sales)
		self.assertIn(real, frappe.get_list("CRM Lead", filters={"name": ["in", [t, real]]}, pluck="name"))  # CRM list still works
		self.assertTrue(frappe.has_permission("CRM Lead", "read", doc=real, user=self.sales))
		from titan_desk.permissions import lead_has_permission, lead_query_conditions
		frappe.set_user("Administrator")
		self.assertIn(t, frappe.get_list("CRM Lead", filters={"name": t}, pluck="name"))
		# Titan's hooks never hide a test lead from an admin (Frappe CRM's own owner rules still apply in CRM's list)
		self.assertEqual(lead_query_conditions(self.admin), "")
		self.assertTrue(lead_has_permission(frappe.get_doc("CRM Lead", t), "read", self.admin))
		self.assertFalse(lead_has_permission(frappe.get_doc("CRM Lead", t), "read", self.manager))
		for user in (self.admin, "Administrator"):
			frappe.set_user(user)
			require_lead_access(t)
			self.assertIn(t, [x.name for x in desk.get_inbox("All")])
			p = [x for x in desk.get_pipeline()["leads"] if x.name == t][0]
			self.assertEqual(p.titan_is_test, 1)

	def test_e2_flag_set_by_admin_only_and_zoho_skips_test_leads(self):
		l = self.lead("V110B Flag", owner=self.sales, titan_zoho_id=f"V110B-{frappe.generate_hash(length=6)}")
		frappe.set_user(self.sales)
		doc = frappe.get_doc("CRM Lead", l)
		doc.titan_is_test = 1
		doc.save()
		self.assertEqual(frappe.db.get_value("CRM Lead", l, "titan_is_test"), 0)  # a non-admin's change is undone
		frappe.set_user(self.admin)
		a = frappe.get_doc({"doctype": "Titan Reply Approval", "lead": l, "channel": "WhatsApp", "draft": "x"}).insert(ignore_permissions=True)
		self.assertEqual(leads.set_test_lead(l, 1), {"name": l, "is_test": True})
		self.assertEqual(frappe.db.get_value("Titan Reply Approval", a.name, "is_test"), 1)
		self.assertTrue([e for e in self.events(l, "Field changed") if e.field == "titan_is_test"])
		before = frappe.db.count("Titan Zoho Sync Log", {"lead": l})
		zoho.push_lead(l)
		self.assertEqual(frappe.db.count("Titan Zoho Sync Log", {"lead": l}), before)
		leads.set_test_lead(l, 0)
		self.assertEqual(frappe.db.get_value("CRM Lead", l, "titan_is_test"), 0)

	# ------------------------------------------------------------ E3
	def test_e3_delete_in_crm_unlinks_titan_records_and_keeps_label(self):
		l = self.lead("V110B Delete")
		log_event("Escalated", l, {"reason": "x"})
		a = frappe.get_doc({"doctype": "Titan Reply Approval", "lead": l, "channel": "WhatsApp", "draft": "x"}).insert(ignore_permissions=True)
		zoho._log("Push", "Success", "Z-V110B", l)
		m = wa(l)
		ev = frappe.get_all("Titan Desk Event", filters={"lead": l}, pluck="name")
		sl = frappe.get_all("Titan Zoho Sync Log", filters={"lead": l}, pluck="name")
		self.assertTrue(ev and sl)
		frappe.delete_doc("CRM Lead", l)
		self.assertFalse(frappe.db.exists("CRM Lead", l))
		for name in ev:
			self.assertEqual(frappe.db.get_value("Titan Desk Event", name, ["lead", "lead_label"]), (None, "V110B Delete Co"))
		for name in sl:
			self.assertEqual(frappe.db.get_value("Titan Zoho Sync Log", name, ["lead", "lead_label"]), (None, "V110B Delete Co"))
		self.assertEqual(frappe.db.get_value("Titan Reply Approval", a.name, ["lead", "lead_name"]), (None, "V110B Delete"))
		self.assertTrue(frappe.db.exists("WhatsApp Message", m))
		self.assertIsNone(frappe.db.get_value("WhatsApp Message", m, "reference_name"))

	# ------------------------------------------------------------ E4
	def test_e4_archive_hides_and_restore_puts_back_ai_status(self):
		l = self.lead("V110B Archive", owner=self.sales)
		set_lead(l, {"titan_ai_status": "Active", "titan_escalation_reason": "Asked for price"})
		wa(l, text="price?")
		frappe.set_user(self.sales)
		self.assertRaises(frappe.PermissionError, leads.archive_lead, l)
		self.assertIn(l, [x.name for x in desk.get_inbox("Needs human")])
		frappe.set_user(self.manager)
		open_before = desk.get_today()["open_count"]
		self.assertEqual(leads.archive_lead(l), {"name": l, "archived": True})
		v = frappe.db.get_value("CRM Lead", l, ["titan_archived", "titan_archived_on", "titan_ai_status", "titan_escalation_reason"], as_dict=True)
		self.assertEqual((v.titan_archived, v.titan_ai_status, v.titan_escalation_reason), (1, "Stopped", None))
		self.assertTrue(v.titan_archived_on)
		self.assertNotIn(l, [x.name for x in desk.get_inbox("All")])
		self.assertNotIn(l, [x.name for x in desk.get_pipeline()["leads"]])
		self.assertIn(l, [x.name for x in desk.get_pipeline(archived=1)["leads"]])
		self.assertTrue(all(x.titan_archived for x in desk.get_pipeline(archived=1)["leads"]))
		today = desk.get_today()
		self.assertEqual(today["open_count"], open_before - 1)
		self.assertNotIn(l, [x["name"] for x in today["needs"]])
		self.assertTrue(self.events(l, "Escalation ended"))
		self.assertEqual(json.loads(self.events(l, "Archived")[0].data)["ai_status"], "Active")
		self.assertEqual(leads.restore_lead(l), {"name": l, "archived": False})
		self.assertEqual(frappe.db.get_value("CRM Lead", l, ["titan_archived", "titan_ai_status"]), (0, "Active"))
		self.assertTrue(self.events(l, "Restored"))
		self.assertIn(l, [x.name for x in desk.get_pipeline()["leads"]])
		# An escalated lead comes back on hold, not "Paused (escalated)" with no reason (owner, 7 Dec 2026).
		set_lead(l, {"titan_ai_status": "Paused (escalated)", "titan_escalation_reason": "Asked for price"})
		leads.archive_lead(l)
		leads.restore_lead(l)
		self.assertEqual(frappe.db.get_value("CRM Lead", l, ["titan_ai_status", "titan_escalation_reason"]), ("Paused", None))

	# ------------------------------------------------------------ E5
	def test_e5_delete_and_reset_test_lead_admin_only_real_leads_refused(self):
		real = self.lead("V110B Real5")
		t = self.lead("V110B Test5", mobile=TEST_NUMBER, titan_product_line=LINE, titan_spec_json=json.dumps({"size": "1"}))
		frappe.set_user(self.manager)
		self.assertRaises(frappe.PermissionError, leads.delete_test_lead, t)
		self.assertRaises(frappe.PermissionError, leads.reset_test_lead, t)
		frappe.set_user(self.admin)
		self.assertRaises(frappe.PermissionError, leads.delete_test_lead, real)
		self.assertRaises(frappe.PermissionError, leads.reset_test_lead, real)
		self.assertTrue(frappe.db.exists("CRM Lead", real))
		# reset
		m = wa(t, text="need price")
		frappe.db.set_value("CRM Lead", t, {"titan_escalation_reason": "Asked for price", "titan_ai_status": "Paused (escalated)", "status": "Qualified"})
		frappe.get_doc({"doctype": "Titan Reply Approval", "lead": t, "channel": "WhatsApp", "draft": "x"}).insert(ignore_permissions=True)
		self.assertEqual(leads.reset_test_lead(t), {"ok": True})
		v = frappe.db.get_value("CRM Lead", t, ["titan_spec_json", "titan_spec_completeness", "titan_escalation_reason", "titan_ai_status", "status"], as_dict=True)
		self.assertEqual((v.titan_spec_json, v.titan_spec_completeness, v.titan_escalation_reason, v.status), (None, 0, None, "New"))
		self.assertIn(v.titan_ai_status, ("Active", "Paused"))
		self.assertFalse(frappe.db.exists("WhatsApp Message", m))
		self.assertFalse(frappe.db.exists("Titan Reply Approval", {"lead": t}))
		self.assertEqual([e.event for e in self.events(t)], ["Test lead reset"])
		# delete
		m2 = wa(t)
		frappe.get_doc({"doctype": "Titan Reply Approval", "lead": t, "channel": "WhatsApp", "draft": "x"}).insert(ignore_permissions=True)
		zoho._log("Push", "Success", "Z-V110B5", t)
		self.assertEqual(leads.delete_test_lead(t), {"ok": True})
		self.assertFalse(frappe.db.exists("CRM Lead", t))
		self.assertFalse(frappe.db.exists("WhatsApp Message", m2))
		for dt in ("Titan Reply Approval", "Titan Desk Event", "Titan Zoho Sync Log"):
			self.assertFalse(frappe.db.exists(dt, {"lead": t}))

	# ------------------------------------------------------------ F1, F2
	def test_f1_f2_catalogue_state_and_item_fields(self):
		frappe.set_user(self.sales)
		st = knowledge.get_catalogue_state()
		self.assertEqual(set(st), {"erpnext", "groups", "items_in_groups", "item_list_link"})
		if not knowledge.erpnext_installed():
			self.assertFalse(st["erpnext"])
			return
		frappe.set_user("Administrator")
		groups = [r.item_group for r in frappe.get_single("Titan Desk Settings").get("knowledge_item_groups") or []]
		self.assertEqual(st["groups"], groups)
		if groups:
			self.assertTrue(st["item_list_link"].startswith("/app/item?item_group="))
			self.assertEqual(st["items_in_groups"], frappe.db.count("Item", {"item_group": ["in", knowledge.allowed_groups()], "disabled": 0, "is_sales_item": 1}))
		if not frappe.db.exists("UOM", "Nos"):
			frappe.get_doc({"doctype": "UOM", "uom_name": "Nos"}).insert(ignore_permissions=True)
		group = frappe.get_all("Item Group", filters={"is_group": 0}, pluck="name", limit=1)[0]
		code = "V110B-ITEM-1"
		if not frappe.db.exists("Item", code):
			frappe.get_doc({"doctype": "Item", "item_code": code, "item_name": code, "item_group": group, "stock_uom": "Nos",
				"is_stock_item": 0, "titan_product_line": LINE, "titan_size_range": "DN15 to DN600",
				"titan_grade_equivalents": "A105 = C22.8"}).insert(ignore_permissions=True)
		d = knowledge.item_details(code)
		self.assertEqual((d["titan_size_range"], d["titan_product_line"], d["titan_grade_equivalents"]), ("DN15 to DN600", LINE, "A105 = C22.8"))
		self.assertIn("titan_testing_documents", d)

	# ------------------------------------------------------------ G1
	def test_g1_saves_log_audited_changes_once(self):
		l = self.lead("V110B Audit")
		frappe.set_user(self.manager)
		doc = frappe.get_doc("CRM Lead", l)
		doc.lead_temperature = "Warm"
		doc.save(ignore_permissions=True)
		ev = [e for e in self.events(l, "Field changed") if e.field == "lead_temperature"]
		self.assertEqual(len(ev), 1)
		self.assertEqual((ev[0].old_value, ev[0].new_value), ("", "Warm"))
		set_lead(l, {"lead_temperature": "Cold"})  # db.set_value path: logged by set_lead, not again by on_update
		self.assertEqual(len([e for e in self.events(l, "Field changed") if e.field == "lead_temperature"]), 2)
		desk.move_stage(l, "Contacted")
		st = [e for e in self.events(l, "Field changed") if e.field == "status"]
		self.assertEqual(len(st), 1)
		self.assertEqual(st[0].new_value, "Contacted")
		self.assertFalse(self.events(l, "Stage changed"))

	# ------------------------------------------------------------ G2, G4
	def test_g2_pipeline_filters_and_card_fields_ignore_ignored_messages(self):
		hot = self.lead("V110B Hot", owner=self.sales2, lead_temperature="Hot", titan_product_line=LINE)
		cold = self.lead("V110B Cold", lead_temperature="Cold")
		wa(hot, text="real question", at=add_to_date(now_datetime(), minutes=-5))
		wa(hot, text="ok thanks", titan_ignored=1, titan_ignore_reason="Thanks")
		frappe.set_user(self.manager)
		p = desk.get_pipeline(temperature="Hot", owner=self.sales2, product_line=LINE)
		names = [x.name for x in p["leads"]]
		self.assertIn(hot, names)
		self.assertNotIn(cold, names)
		card = [x for x in p["leads"] if x.name == hot][0]
		self.assertEqual(card.last_in["text"], "real question")
		self.assertEqual(card.owner_name, frappe.utils.get_fullname(self.sales2))
		for k in ("spec_pct", "titan_next_followup", "titan_is_test", "titan_archived", "titan_escalation_reason"):
			self.assertIn(k, card)
		self.assertIn(LINE, p["product_lines"])
		self.assertTrue(all(set(o) >= {"name", "full_name"} for o in p["owners"]))
		set_lead(hot, {"titan_escalation_reason": "Asked for price"})
		self.assertIn(hot, [x.name for x in desk.get_pipeline(escalated=1)["leads"]])
		self.assertNotIn(hot, [x.name for x in desk.get_pipeline(escalated=0)["leads"]])
		inbox = [x for x in desk.get_inbox("All") if x.name == hot][0]
		self.assertEqual(inbox.last.message, "real question")

	# ------------------------------------------------------------ G6, G7, G8
	def entry(self, title, **kw):
		frappe.set_user(self.manager)
		e = knowledge.save_entry("FAQ", title, content="Answer", **kw)
		frappe.set_user("Administrator")
		return e

	def test_g6_g7_knowledge_fields_filters_and_listing(self):
		since = add_to_date(now_datetime(), seconds=-1)
		e = self.entry("V110B Internal FAQ", keywords="v110bkeyword", entry_owner=self.sales, source="Owner call",
			customer_facing=0, last_reviewed_on=nowdate())
		self.assertEqual((e.keywords, e.entry_owner, e.source, e.owner_name), ("v110bkeyword", self.sales, "Owner call",
			frappe.utils.get_fullname(self.sales)))
		self.assertFalse(e.review_due)
		frappe.set_user(self.sales)
		self.assertIn(e.name, [r.name for r in knowledge.get_entries(search="v110bkeyword")])
		self.assertIn(e.name, [r.name for r in knowledge.get_entries(audience="Internal")])
		self.assertNotIn(e.name, [r.name for r in knowledge.get_entries(audience="Customer")])
		self.assertRaises(frappe.PermissionError, knowledge.list_knowledge)
		frappe.set_user(self.manager)
		out = knowledge.list_knowledge(modified_since=str(since))
		row = [r for r in out["entries"] if r.name == e.name][0]
		self.assertEqual((row.audience, row.keywords), ("Internal", "v110bkeyword"))
		self.assertTrue(out["as_of"])
		knowledge.save_entry("FAQ", e.title, content="Answer", name=e.name, active=0, customer_facing=0)
		self.assertIn(e.name, knowledge.list_knowledge(modified_since=str(since))["removed"])

	def test_g8_review_reminders_notify_owner_or_managers_once(self):
		old = add_days(nowdate(), -200)
		owned = self.entry("V110B Old owned", entry_owner=self.sales, last_reviewed_on=old)
		orphan = self.entry("V110B Old orphan", last_reviewed_on=old)
		self.assertTrue(owned.review_due)
		frappe.set_user(self.sales)
		self.assertIn(owned.name, [r.name for r in knowledge.get_entries(review_due=1)])
		frappe.set_user("Administrator")
		knowledge.send_review_reminders()
		self.assertTrue(frappe.db.exists("Notification Log", {"for_user": self.sales, "document_name": owned.name}))
		self.assertTrue(frappe.db.exists("Notification Log", {"for_user": self.manager, "document_name": orphan.name}))
		self.assertFalse(frappe.db.exists("Notification Log", {"for_user": self.manager, "document_name": owned.name}))
		n = frappe.db.count("Notification Log", {"document_name": ["in", [owned.name, orphan.name]]})
		knowledge.send_review_reminders()
		self.assertEqual(frappe.db.count("Notification Log", {"document_name": ["in", [owned.name, orphan.name]]}), n)
		self.assertTrue(frappe.db.exists("Titan Desk Event", {"event": "Review due", "data": ["like", f"%{owned.name}%"]}))
		frappe.set_user(self.sales2)
		self.assertRaises(frappe.PermissionError, knowledge.mark_reviewed, owned.name)
		frappe.set_user(self.sales)  # the entry's owner may mark it reviewed
		r = knowledge.mark_reviewed(owned.name)
		self.assertFalse(r.review_due)
		self.assertNotIn(owned.name, [x.name for x in knowledge.get_entries(review_due=1)])

	# ------------------------------------------------------------ G9, G12, G16
	def test_g16_settings_validation_and_manager_fallback(self):
		s = frappe.get_single("Titan Desk Settings")
		s.set("escalation_managers", [{"user": self.sales}])
		self.assertRaises(frappe.ValidationError, s.save)
		s.set("escalation_managers", [])
		self.assertIn(self.manager, api.escalation_manager_users(s))
		self.assertNotIn(self.sales, api.escalation_manager_users(s))
		self.assertNotIn("Administrator", api.escalation_manager_users(s))
		s.set("escalation_managers", [{"user": self.manager}])
		s.validate_escalation_managers()
		self.assertEqual(api.escalation_manager_users(s), [self.manager])
		frappe.set_user(self.manager)
		out = api.get_automation_settings()
		for k in ("user_timing", "template_purposes", "test_phone_numbers", "company_website", "company_email",
				"escalation_managers", "response_target_minutes", "knowledge_review_days"):
			self.assertIn(k, out)
		self.assertIn(TEST_NUMBER, out["test_phone_numbers"])
		ds = api.get_desk_settings()
		self.assertTrue(ds["can_edit"])
		self.assertFalse(ds["is_admin"])
		self.assertIsNone(ds["test_phone_numbers"])
		self.assertIn(self.manager, [u.name for u in ds["manager_candidates"]])
		self.assertRaises(frappe.PermissionError, api.save_desk_settings, json.dumps({"test_phone_numbers": "1"}))
		frappe.set_user(self.sales)
		self.assertFalse(api.get_desk_settings()["can_edit"])
		self.assertRaises(frappe.PermissionError, api.save_desk_settings, json.dumps({"company_email": "a@b.c"}))

	def test_zz_save_desk_settings(self):
		# Saves Titan Desk Settings (row locks until the class rolls back), so it runs last.
		frappe.set_user(self.manager)
		out = api.save_desk_settings(json.dumps({"company_website": "https://titan.example", "escalation_managers": [self.manager],
			"response_target_minutes": 7}))
		self.assertEqual((out["company_website"], out["escalation_managers"], out["response_target_minutes"]),
			("https://titan.example", [self.manager], 7))
		self.assertRaises(frappe.ValidationError, api.save_desk_settings, json.dumps({"escalation_managers": [self.sales]}))
		self.assertRaises(frappe.ValidationError, api.save_desk_settings, json.dumps({"retention_days": 1}))
		frappe.set_user(self.admin)
		out = api.save_desk_settings(json.dumps({"test_phone_numbers": "90001 10110\n90001 10111"}))
		self.assertIn("90001 10111", out["test_phone_numbers"])
		self.assertEqual(api.get_automation_settings()["escalation_managers"], [self.manager])

	# ------------------------------------------------------------ G13
	def test_g13_shape_escalations(self):
		now = "2026-12-07 12:00:00"
		rows = [
			{"reason": "Asked for price", "escalated_at": "2026-12-07 10:00:00", "replied_at": "2026-12-07 10:03:00"},
			{"reason": "Asked for price", "escalated_at": "2026-12-07 10:00:00", "replied_at": "2026-12-07 10:12:00"},
			{"reason": "Complaint", "escalated_at": "2026-12-07 11:00:00", "replied_at": None},  # past target: missed
			{"reason": "Complaint", "escalated_at": "2026-12-07 11:58:00", "replied_at": None},  # still within target
		]
		out = reports.shape_escalations(rows, 5, now=now)
		self.assertEqual(out["count"], 4)
		self.assertEqual(out["by_reason"], [{"reason": "Asked for price", "count": 2}, {"reason": "Complaint", "count": 2}])
		self.assertEqual((out["median_minutes"], out["worst_minutes"]), (7.5, 12.0))
		self.assertEqual(out["within_target_pct"], 33)
		self.assertEqual((out["answered"], out["waiting"]), (2, 2))
		self.assertIsNone(reports.shape_escalations([], 5)["median_minutes"])

	def test_g13_escalation_stats_scope_and_person_replies(self):
		t0 = "2001-01-01 03:00:00"
		mine = self.lead("V110B Esc mine", owner=self.sales)
		other = self.lead("V110B Esc other", owner=self.sales2)
		for lead, reply_after in ((mine, 3), (other, 12)):
			ev = frappe.get_doc({"doctype": "Titan Desk Event", "event": "Escalated", "lead": lead, "user": "Administrator",
				"data": json.dumps({"reason": "Asked for price"})}).insert(ignore_permissions=True)
			frappe.db.set_value("Titan Desk Event", ev.name, "creation", t0, update_modified=False)
			wa(lead, "Outgoing", "automated", at=add_to_date(t0, minutes=1))  # not by a person: doesn't stop the clock
			wa(lead, "Outgoing", "from sales", at=add_to_date(t0, minutes=reply_after), titan_by_person=1)
		start, end = "2001-01-01 00:00:00", "2001-01-01 23:59:59"
		frappe.set_user(self.manager)
		team = reports.escalation_stats(start, end)
		self.assertEqual((team["scope"], team["count"], team["median_minutes"], team["worst_minutes"], team["within_target_pct"]),
			("team", 2, 7.5, 12.0, 50))
		frappe.set_user(self.sales)
		own = reports.escalation_stats(start, end)
		self.assertEqual((own["scope"], own["count"], own["worst_minutes"], own["within_target_pct"]), ("mine", 1, 3.0, 100))
		self.assertIn("escalations", desk.get_today())
		frappe.set_user("Administrator")
		leads.archive_lead(other)
		frappe.set_user(self.manager)
		self.assertEqual(reports.escalation_stats(start, end)["count"], 1)

	# ------------------------------------------------------------ G14, boot
	def test_g14_flowforge_overview_and_boot(self):
		frappe.set_user(self.sales)
		self.assertRaises(frappe.PermissionError, flowforge.get_flowforge_overview)
		b = api.get_boot()
		self.assertEqual((b["is_admin"], b["flowforge_page"]), (False, False))
		frappe.set_user(self.manager)
		out = flowforge.get_flowforge_overview()
		installed = "flowforge" in frappe.get_installed_apps()
		self.assertEqual((out["installed"], out["configured"]), (installed, True))
		self.assertNotIn("agents", out)  # owner, 7 Dec: workflows only
		if not installed:
			self.assertEqual((out["workflows"], out["notice"]), ([], "FlowForge isn't installed on this site."))
		self.assertTrue(api.get_boot()["flowforge_page"])
		frappe.set_user(self.admin)
		self.assertTrue(api.get_boot()["is_admin"])

	def test_g14_shape_overview_with_fake_rows(self):
		mapping = {
			"workflow": {"doctype": "FF Workflow", "id": "wid", "name": "title", "trigger": "trig", "enabled": "on"},
			"run": {"doctype": "FF Run", "workflow": "wf", "at": "started", "status": "state", "success": ["Done"], "link": "/app/ff-run/{name}"},
		}
		now = "2026-12-07 12:00:00"
		workflows = [{"wid": "W1", "title": "Welcome", "trig": "Lead created", "on": 1}, {"wid": "W2", "title": "Idle", "trig": "Daily", "on": 0}]
		runs = [
			{"name": "R1", "wf": "W1", "started": "2026-12-07 11:00:00", "state": "Done"},
			{"name": "R2", "wf": "W1", "started": "2026-12-06 11:00:00", "state": "Failed"},
			{"name": "R3", "wf": "W1", "started": "2026-12-05 11:00:00", "state": "Done"},
			{"name": "R4", "wf": "W1", "started": "2026-11-01 11:00:00", "state": "Failed"},  # older than 7 days
			{"name": "R5", "wf": "W1", "started": "2026-12-07 11:30:00", "state": "Running"},  # not finished: not counted as a failure
		]
		mapping["run"]["pending"] = ["Running"]
		out = flowforge.shape_overview(workflows, runs, mapping, now=now)
		w1, w2 = out["workflows"]
		self.assertEqual((w1["id"], w1["name"], w1["trigger"], w1["enabled"]), ("W1", "Welcome", "Lead created", True))
		self.assertEqual((w1["last_run"], w1["last_result"], w1["runs_7d"], w1["success_rate_7d"]), ("2026-12-07 11:30:00", "Running", 4, 67))
		self.assertEqual(w1["failures"], [{"run": "R2", "at": "2026-12-06 11:00:00", "link": "/app/ff-run/R2"}])
		self.assertEqual((w2["enabled"], w2["runs_7d"], w2["success_rate_7d"], w2["last_run"]), (False, 0, None, None))
		self.assertEqual(list(out), ["workflows"])

	def test_g14_reader_with_flowforge_records(self):
		"""FlowForge isn't installed on staging: feed _read() rows shaped like FF Workflow / FF Execution."""
		from unittest.mock import patch
		now = now_datetime()
		rows = {
			"FF Workflow": [frappe._dict(name="WF-001", workflow_name="Welcome", status="Active",
				graph='{"nodes": [{"kind": "trigger", "cfg": {"type": "doctype_event", "doctype": "CRM Lead", "event": "after_insert"}}]}'),
				frappe._dict(name="WF-002", workflow_name="Follow-up", status="Paused", graph="{}")],
			"FF Execution": [frappe._dict(name="RUN-000002", workflow="WF-001", status="Failed", started_at=now, creation=now),
				frappe._dict(name="RUN-000001", workflow="WF-001", status="Succeeded", started_at=None, creation=add_days(now, -1))],
		}
		calls = []
		def fake_get_all(doctype, filters=None, fields=None, order_by=None, limit=None, **kw):
			calls.append(doctype)
			if doctype == "FF Execution" and (filters or {}).get("workflow") == "WF-002":
				return []
			return [frappe._dict(r) for r in rows.get(doctype, [])]
		with patch("titan_desk.flowforge.frappe.get_all", side_effect=fake_get_all):
			workflows, runs = flowforge._read(flowforge.MAPPING)
		self.assertNotIn("FF Agent", calls)
		out = flowforge.shape_overview(workflows, runs, flowforge.MAPPING)["workflows"]
		w1 = next(w for w in out if w["id"] == "WF-001")
		self.assertEqual((w1["name"], w1["enabled"], w1["trigger"], w1["runs_7d"], w1["success_rate_7d"], w1["last_result"]),
			("Welcome", True, "Record event: CRM Lead (after insert)", 2, 50, "Failed"))
		self.assertEqual(w1["failures"][0]["link"], "/flowforge/executions?run=RUN-000002")
		w2 = next(w for w in out if w["id"] == "WF-002")
		self.assertEqual((w2["enabled"], w2["runs_7d"], w2["trigger"]), (False, 0, None))

	def test_g14_trigger_label_from_graph(self):
		g = {"nodes": [{"kind": "trigger", "cfg": {"type": "doctype_event", "doctype": "CRM Lead", "event": "after_insert"}},
			{"kind": "agent", "cfg": {}}]}
		self.assertEqual(flowforge.trigger_label(g), "Record event: CRM Lead (after insert)")
		self.assertEqual(flowforge.trigger_label('{"nodes": [{"kind": "trigger", "cfg": {"type": "schedule", "cron": "0 9 * * *"}}]}'), "Schedule: 0 9 * * *")
		self.assertIsNone(flowforge.trigger_label("not json"))

	# ------------------------------------------------------------ counts
	def test_today_and_calendar_leave_out_archived_and_test_leads(self):
		t = self.lead("V110B TestCal", mobile=TEST_NUMBER, titan_escalation_reason="Asked for price")
		frappe.set_user(self.manager)
		cal = desk.get_calendar(nowdate(), add_days(nowdate(), 7))
		self.assertNotIn(t, [x["lead"] for x in cal["to_schedule"]])
		self.assertNotIn(t, [x["name"] for x in desk.get_today()["needs"]])
		frappe.set_user(self.admin)
		self.assertIn(t, [x["lead"] for x in desk.get_calendar(nowdate(), add_days(nowdate(), 7))["to_schedule"]])


	# ============================================================ independent-review fixes (1.1.0)
	# Related records follow their lead, delete with a booked call, metrics count only sent messages, actor,
	# Approvals badge, test-lead leaks, no orphan options, batched Today queries.
	def approval(self, lead, options=None):
		return frappe.get_doc({"doctype": "Titan Reply Approval", "lead": lead, "channel": "WhatsApp", "draft": "x",
			"options": options or []}).insert(ignore_permissions=True).name

	# ------------------------------------------------------------ 1. WhatsApp Message / approvals / events follow the lead
	def test_r1_related_records_follow_lead_permissions(self):
		test = self.lead("V110R Test", owner=self.sales, mobile=TEST_NUMBER)
		mine = self.lead("V110R Mine", owner=self.sales)
		other = self.lead("V110R Other", owner=self.sales2)
		free = self.lead("V110R Free")
		leads = {"test": test, "mine": mine, "other": other, "free": free}
		msgs = {k: wa(l, text=f"r1 {k}") for k, l in leads.items()}
		loose = frappe.get_doc({"doctype": "WhatsApp Message", "type": "Incoming", "message": "r1 loose", "content_type": "text",
			"from": "+919800000099", "status": "received"})
		loose.db_insert()
		apps = {k: self.approval(l) for k, l in leads.items()}
		for l in leads.values():
			log_event("Message in", l)
		evs = {k: frappe.get_all("Titan Desk Event", filters={"lead": l}, pluck="name") for k, l in leads.items()}
		files = {}
		for k in ("test", "mine"):
			f = frappe.get_doc({"doctype": "File", "file_name": f"r1-{k}.jpg", "file_url": f"/private/files/r1-{k}-{frappe.generate_hash(length=6)}.jpg",
				"is_private": 1, "attached_to_doctype": "WhatsApp Message", "attached_to_name": msgs[k]})
			f.owner = "Administrator"
			f.db_insert()
			files[k] = f.name

		def visible(doctype, names, user):
			frappe.set_user(user)
			from frappe.client import get_count
			got = set(frappe.get_list(doctype, filters={"name": ["in", list(names.values())]}, pluck="name", limit=0))
			count = get_count(doctype, filters={"name": ["in", list(names.values())]})  # REST get_count
			perm = {k for k, n in names.items() if frappe.has_permission(doctype, "read", doc=n, user=user)}
			self.assertEqual(count, len(got))
			self.assertEqual({k for k, n in names.items() if n in got}, perm)
			return perm

		msgs_all = {**msgs, "loose": loose.name}
		self.assertEqual(visible("WhatsApp Message", msgs_all, self.sales), {"mine", "free", "loose"})
		self.assertEqual(visible("WhatsApp Message", msgs_all, self.manager), {"mine", "other", "free", "loose"})
		self.assertEqual(visible("WhatsApp Message", msgs_all, self.admin), {"test", "mine", "other", "free", "loose"})
		self.assertEqual(visible("Titan Reply Approval", apps, self.sales), {"mine", "free"})
		self.assertEqual(visible("Titan Reply Approval", apps, self.manager), {"mine", "other", "free"})
		self.assertEqual(visible("Titan Reply Approval", apps, self.admin), set(leads))
		ev_one = {k: v[0] for k, v in evs.items()}
		self.assertEqual(visible("Titan Desk Event", ev_one, self.manager), {"mine", "other", "free"})
		self.assertEqual(visible("Titan Desk Event", ev_one, self.admin), set(leads))
		frappe.set_user(self.sales)  # sales have no Titan Desk Event access at all
		self.assertRaises(frappe.PermissionError, frappe.get_list, "Titan Desk Event")
		# frappe.client.get_count (REST) applies the same conditions
		from frappe.client import get_count
		self.assertEqual(get_count("Titan Reply Approval", filters={"name": ["in", list(apps.values())]}), 2)
		# approvals: sales keep read, lose write (the desk APIs use ignore_permissions)
		self.assertTrue(frappe.has_permission("Titan Reply Approval", "read", doc=apps["mine"], user=self.sales))
		self.assertFalse(frappe.has_permission("Titan Reply Approval", "write", doc=apps["mine"], user=self.sales))
		# security review (item 5): managers decide through the desk only; no write on the record itself
		self.assertFalse(frappe.has_permission("Titan Reply Approval", "write", doc=apps["mine"], user=self.manager))
		self.assertTrue(frappe.has_permission("Titan Reply Approval", "read", doc=apps["mine"], user=self.manager))
		# private files attached to a message follow the message
		self.assertFalse(frappe.has_permission("File", "read", doc=files["test"], user=self.sales))
		self.assertFalse(frappe.has_permission("File", "read", doc=files["test"], user=self.manager))
		self.assertTrue(frappe.has_permission("File", "read", doc=files["mine"], user=self.sales))
		self.assertTrue(frappe.has_permission("File", "read", doc=files["test"], user=self.admin))
		# the desk APIs (get_all / ignore_permissions) keep working for the people who may act on the lead
		frappe.set_user(self.sales)
		self.assertEqual(len(desk.get_conversation(mine)["messages"]), 1)
		self.assertIn(apps["mine"], [a["name"] for a in desk.get_approvals()])

	def test_r1_webhook_as_guest_still_saves_messages_of_test_leads(self):
		test = self.lead("V110R Hook", mobile=TEST_NUMBER)
		frappe.set_user("Guest")
		number = "+9198" + frappe.generate_hash(length=8).translate(str.maketrans("abcdef", "123456"))[:8]
		m = frappe.get_doc({"doctype": "WhatsApp Message", "type": "Incoming", "from": number, "message": "photo",
			"content_type": "image", "reference_doctype": "CRM Lead", "reference_name": test}).insert(ignore_permissions=True)
		m.attach = "/private/files/r1-hook.jpg"
		m.save()  # as frappe_whatsapp's webhook does after storing the media (no ignore_permissions argument)
		frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value("WhatsApp Message", m.name, "attach"), "/private/files/r1-hook.jpg")
		if frappe.db.get_value("WhatsApp Message", m.name, "reference_name") == test:
			self.assertEqual(frappe.get_all("Titan Desk Event", filters={"lead": test, "event": "Message in"}, pluck="actor"), ["Automation"])

	def test_r1_whatsapp_fields_not_copied(self):
		meta = frappe.get_meta("WhatsApp Message")
		self.assertTrue(meta.get_field("titan_by_person").no_copy)
		self.assertTrue(meta.get_field("titan_ignored").no_copy)

	# ------------------------------------------------------------ 2. delete in CRM with a desk-booked call (BR11)
	def test_r2_delete_lead_with_booked_call(self):
		l = self.lead("V110R Call", owner=self.sales)
		keep = self.lead("V110R Call keep", owner=self.sales)
		frappe.set_user(self.sales)
		ev = desk.book_call(l, add_to_date(now_datetime(), days=2))["event"]
		frappe.set_user("Administrator")
		shared = frappe.get_doc({"doctype": "Event", "subject": "Call both", "starts_on": add_to_date(now_datetime(), days=3),
			"event_type": "Private", "event_participants": [{"reference_doctype": "CRM Lead", "reference_docname": l},
			{"reference_doctype": "CRM Lead", "reference_docname": keep}]}).insert(ignore_permissions=True)
		# The booking's assignment makes Frappe CRM create its own CRM Notification for the lead. A direct delete (not
		# CRM's dialog) must still go through: on_trash unlinks it (owner, 7 Dec 2026) and removes the lead from Events.
		notes = frappe.get_all("CRM Notification", filters={"reference_doctype": "CRM Lead", "reference_name": l}, pluck="name")
		frappe.delete_doc("CRM Lead", l)
		for n in notes:
			self.assertTrue(frappe.db.exists("CRM Notification", n))  # kept, unlinked
			self.assertFalse(frappe.db.get_value("CRM Notification", n, "reference_name"))
		self.assertFalse(frappe.db.exists("CRM Lead", l))
		self.assertFalse(frappe.db.exists("Event", ev))
		self.assertTrue(frappe.db.exists("Event", shared.name))
		self.assertEqual(frappe.get_all("Event Participants", filters={"parent": shared.name}, pluck="reference_docname"), [keep])
		self.assertFalse(frappe.db.exists("Event Participants", {"reference_doctype": "CRM Lead", "reference_docname": l}))

	# ------------------------------------------------------------ 3. metrics count only messages actually sent (BR14, G10)
	def test_r3_held_and_rejected_messages_are_not_replies(self):
		before = desk._response_stats()
		l = self.lead("V110R Held")
		wa(l, "Incoming", "need flanges", at=add_to_date(now_datetime(), minutes=-60))
		wa(l, "Outgoing", "held reply", at=add_to_date(now_datetime(), minutes=-50), status="Held")
		wa(l, "Outgoing", "rejected reply", at=add_to_date(now_datetime(), minutes=-45), status="Rejected")
		mid = desk._response_stats()
		self.assertEqual((mid["count"], mid["answered"]), (before["count"] + 1, before["answered"]))
		wa(l, "Outgoing", "sent reply", at=add_to_date(now_datetime(), minutes=-30))
		self.assertEqual(desk._response_stats()["answered"], before["answered"] + 1)
		# Follow-up answered: only after a message that was really sent
		from titan_desk.events import on_whatsapp_message
		f = self.lead("V110R Followup")
		frappe.db.set_value("CRM Lead", f, "titan_last_inbound", add_to_date(now_datetime(), minutes=-30))
		wa(f, "Outgoing", "held follow-up", at=add_to_date(now_datetime(), minutes=-20), status="Held")
		wa(f, "Outgoing", "rejected follow-up", at=add_to_date(now_datetime(), minutes=-15), status="Rejected")
		on_whatsapp_message(frappe.get_doc("WhatsApp Message", wa(f, "Incoming", "hello", at=add_to_date(now_datetime(), minutes=-10))))
		self.assertFalse(self.events(f, "Follow-up answered"))
		wa(f, "Outgoing", "sent follow-up", at=add_to_date(now_datetime(), minutes=-5))
		on_whatsapp_message(frappe.get_doc("WhatsApp Message", wa(f, "Incoming", "hello again")))
		self.assertTrue(self.events(f, "Follow-up answered"))

	def test_r3_escalation_first_person_reply_ignores_held(self):
		t0 = "2003-01-01 03:00:00"
		l = self.lead("V110R Esc", owner=self.sales)
		ev = frappe.get_doc({"doctype": "Titan Desk Event", "event": "Escalated", "lead": l, "user": "Administrator",
			"data": json.dumps({"reason": "Asked for price"})}).insert(ignore_permissions=True)
		frappe.db.set_value("Titan Desk Event", ev.name, "creation", t0, update_modified=False)
		wa(l, "Outgoing", "held", at=add_to_date(t0, minutes=1), titan_by_person=1, status="Held")
		wa(l, "Outgoing", "rejected", at=add_to_date(t0, minutes=2), titan_by_person=1, status="Rejected")
		wa(l, "Outgoing", "sent", at=add_to_date(t0, minutes=4), titan_by_person=1)
		frappe.set_user(self.manager)
		out = reports.escalation_stats("2003-01-01 00:00:00", "2003-01-01 23:59:59")
		self.assertEqual((out["count"], out["worst_minutes"]), (1, 4.0))

	# ------------------------------------------------------------ 4. actor (G1)
	def test_r4_actor_for(self):
		from types import SimpleNamespace
		from titan_desk.events import actor_for
		self.assertEqual(actor_for("Guest"), "Automation")
		self.assertEqual(actor_for("Administrator"), "Automation")  # no web request: console, job, test
		self.assertEqual(actor_for(self.sales), "Person")
		old_req = getattr(frappe.local, "request", None)
		old_job = getattr(frappe.local, "job", None)
		frappe.local.request = SimpleNamespace(path="/api/method/x")
		try:
			self.assertEqual(actor_for("Administrator"), "Person")
			# A scheduled job (Frappe 16 sets frappe.local.job; never frappe.flags.in_scheduler), whoever enqueued it.
			from titan_desk.events import SCHEDULED_JOB_RUNNER
			frappe.local.job = frappe._dict(method=SCHEDULED_JOB_RUNNER, user=self.sales)
			self.assertEqual(actor_for("Administrator"), "Automation")
			self.assertEqual(actor_for(self.sales), "Automation")
			frappe.local.job = frappe._dict(method="frappe.some.job", frequency="Cron", user=self.sales)
			self.assertEqual(actor_for(self.sales), "Automation")
			# A background job a person enqueued (not scheduled) stays theirs.
			frappe.local.job = frappe._dict(method="titan_desk.something", user=self.sales)
			self.assertEqual(actor_for(self.sales), "Person")
		finally:
			frappe.local.job = old_job
			frappe.local.request = old_req
		for flag in ("in_migrate", "in_patch"):
			frappe.flags[flag] = True
			try:
				self.assertEqual(actor_for(self.sales), "Automation")
			finally:
				frappe.flags[flag] = False

	# ------------------------------------------------------------ 5. Approvals badge (BR8)
	def test_r5_badge_equals_visible_approvals(self):
		mine = self.lead("V110R Badge mine", owner=self.sales)
		other = self.lead("V110R Badge other", owner=self.sales2)
		free = self.lead("V110R Badge free")
		test = self.lead("V110R Badge test", owner=self.sales, mobile=TEST_NUMBER)
		for l in (mine, other, free, test):
			self.approval(l)
		for user in (self.sales, self.sales2, self.manager, self.admin):
			frappe.set_user(user)
			self.assertEqual(desk.get_today()["pending_approvals"], len(desk.get_approvals()), user)
		frappe.set_user(self.sales)
		names = {a["lead"] for a in desk.get_approvals()}
		self.assertTrue({mine, free} <= names)
		self.assertFalse({other, test} & names)

	# ------------------------------------------------------------ 6. test-lead leaks
	def test_r6_whatsapp_counts_and_realtime_leave_out_test_leads(self):
		from unittest.mock import patch
		from titan_desk.events import admin_users
		test = self.lead("V110R Count test", mobile=TEST_NUMBER)
		real = self.lead("V110R Count real")
		frappe.set_user(self.manager)
		m0 = desk.get_whatsapp_status()["today"]
		frappe.set_user(self.admin)
		a0 = desk.get_whatsapp_status()["today"]
		frappe.set_user("Administrator")
		wa(test, "Incoming", "t")
		wa(test, "Outgoing", "t", status="failed")
		wa(real, "Incoming", "r")
		frappe.set_user(self.manager)
		m1 = desk.get_whatsapp_status()["today"]
		self.assertEqual((m1["in"], m1["out"], m1["failed"]), (m0["in"] + 1, m0["out"], m0["failed"]))
		frappe.set_user(self.admin)
		a1 = desk.get_whatsapp_status()["today"]
		self.assertEqual((a1["in"], a1["out"], a1["failed"]), (a0["in"] + 2, a0["out"] + 1, a0["failed"] + 1))
		frappe.set_user("Administrator")
		with patch("frappe.publish_realtime") as pub:
			log_event("Message in", test)
		users = [c.kwargs.get("user") for c in pub.call_args_list if c.args and c.args[0] == "titan_desk_update"]
		self.assertTrue(users)
		self.assertNotIn(None, users)  # never site-wide
		self.assertEqual(sorted(users), admin_users())
		self.assertIn(self.admin, users)
		self.assertNotIn(self.manager, users)
		with patch("frappe.publish_realtime") as pub:
			log_event("Message in", real)
		self.assertEqual([c.kwargs.get("user") for c in pub.call_args_list if c.args and c.args[0] == "titan_desk_update"], [None])

	# ------------------------------------------------------------ 7. no orphan options
	def test_r7_delete_and_reset_remove_option_rows(self):
		t = self.lead("V110R Options", mobile=TEST_NUMBER)
		opts = [{"label": "Short", "text": "a"}, {"label": "Detailed", "text": "b"}]
		a = self.approval(t, opts)
		self.assertEqual(frappe.db.count("Titan Reply Option", {"parent": a}), 2)
		frappe.set_user(self.admin)
		leads.reset_test_lead(t)
		self.assertFalse(frappe.db.exists("Titan Reply Approval", a))
		self.assertEqual(frappe.db.count("Titan Reply Option", {"parent": a}), 0)
		frappe.set_user("Administrator")
		b = self.approval(t, opts)
		frappe.set_user(self.admin)
		leads.delete_test_lead(t)
		self.assertEqual(frappe.db.count("Titan Reply Option", {"parent": b}), 0)

	# ------------------------------------------------------------ 8. batched Today counts == the per-day queries
	def test_r8_batched_week_counts_match_per_day_queries(self):
		from frappe.utils import getdate
		monday = getdate("2002-01-07")
		hot = self.lead("V110R Week hot", lead_temperature="Hot")
		hot2 = self.lead("V110R Week hot2", lead_temperature="Hot")
		test = self.lead("V110R Week test", lead_temperature="Hot", mobile=TEST_NUMBER)
		for lead, at in ((hot, "2002-01-07 09:00:00"), (hot, "2002-01-07 23:59:59.500000"), (hot2, "2002-01-08 10:00:00"),
				(test, "2002-01-08 11:00:00"), (hot, "2002-01-13 23:00:00")):
			frappe.get_doc({"doctype": "Event", "subject": "Call x", "starts_on": at, "event_type": "Private",
				"event_participants": [{"reference_doctype": "CRM Lead", "reference_docname": lead}]}).insert(ignore_permissions=True)
		for lead, event, at in ((hot, "Spec complete", "2002-01-07 08:00:00"), (hot, "Spec complete", "2002-01-08 08:00:00"),
				(hot2, "Spec complete", "2002-01-08 09:00:00"), (hot2, "Follow-up answered", "2002-01-09 23:59:59.700000"),
				(test, "Follow-up answered", "2002-01-09 10:00:00")):
			e = frappe.get_doc({"doctype": "Titan Desk Event", "event": event, "lead": lead, "user": "Administrator"}).insert(ignore_permissions=True)
			frappe.db.set_value("Titan Desk Event", e.name, "creation", at, update_modified=False)
		for lead, at in ((hot, "2002-01-07 10:00:00"), (hot2, "2002-01-09 23:59:59.900000"), (test, "2002-01-09 10:00:00")):
			frappe.db.set_value("CRM Lead", lead, "creation", at, update_modified=False)
		days = [getdate(add_days(monday, i)) for i in range(7)]
		bounds = lambda d: (f"{d} 00:00:00", f"{d} 23:59:59")
		wk = (f"{days[0]} 00:00:00", f"{days[-1]} 23:59:59")
		from titan_desk.permissions import lead_filters
		for user in (self.manager, self.admin):
			frappe.set_user(user)
			total, by_day = desk._week_hot_calls(monday)
			self.assertEqual(total, desk._hot_calls(*wk))
			self.assertEqual([by_day.get(d, 0) for d in days], [desk._hot_calls(*bounds(d)) for d in days])
			ev = desk._week_leads_with_events(("Spec complete", "Follow-up answered"), monday)
			for name in ("Spec complete", "Follow-up answered"):
				self.assertEqual(ev[name][0], desk._leads_with_event(name, *wk))
				# I10: the days add up to the week: a lead is counted once, on its first day in the week
				self.assertEqual(sum(ev[name][1].values()), ev[name][0])
			# "hot" has Spec complete on Monday and Tuesday: counted on Monday only; hot2 on Tuesday
			self.assertEqual([ev["Spec complete"][1].get(d, 0) for d in days], [1, 1, 0, 0, 0, 0, 0])
			self.assertEqual([w["count"] for w in desk._week_lead_counts(monday)],
				[frappe.db.count("CRM Lead", {**lead_filters(), "creation": ["between", list(bounds(d))]}) for d in days])
		frappe.set_user(self.manager)
		self.assertEqual(desk._week_hot_calls(monday)[0], 4)  # the test lead's call is left out
		self.assertEqual(desk._week_leads_with_events(("Spec complete",), monday)["Spec complete"][0], 2)


class TestV110CrmRoleLock(IntegrationTestCase):
	"""Owner, 7 Dec 2026 (question 7): Frappe CRM's Sales User / Sales Manager roles get WhatsApp Message read only."""

	def test_crm_roles_read_only_on_whatsapp_message(self):
		from titan_desk.install import ensure_permissions

		ensure_permissions()
		for role in ("Sales User", "Sales Manager"):
			row = frappe.db.get_value("Custom DocPerm", {"parent": "WhatsApp Message", "role": role, "permlevel": 0},
				["read", "create", "write", "delete"], as_dict=True)
			if row:  # only rows Frappe CRM created are changed
				self.assertEqual((row.read, row.create, row.write, row.delete), (1, 0, 0, 0))

	def test_crm_panel_send_still_works_for_crm_sales_user(self):
		"""Frappe CRM's WhatsApp panel inserts server-side, so read-only permissions don't stop a CRM Sales User."""
		from crm.api.whatsapp import create_whatsapp_message
		from titan_desk.install import ensure_permissions
		from titan_desk.tests.test_desk import make_user

		ensure_permissions()
		user = make_user("v110.crm.sales@titan.test", ["Sales User"])
		frappe.set_user("Administrator")
		s = frappe.get_single("Titan Desk Settings")
		was = (s.supervised_mode, s.whatsapp_mode)
		frappe.db.set_single_value("Titan Desk Settings", {"supervised_mode": 0, "whatsapp_mode": "Simulated"})
		lead = frappe.get_doc({"doctype": "CRM Lead", "first_name": "V110 CRM panel", "mobile_no": "+919800055501",
			"lead_owner": user}).insert(ignore_permissions=True)
		frappe.db.set_value("CRM Lead", lead.name, "titan_last_inbound", frappe.utils.now_datetime())
		try:
			frappe.set_user(user)
			self.assertFalse(frappe.has_permission("WhatsApp Message", "create", user=user))
			name = create_whatsapp_message("CRM Lead", lead.name, "Hello from the CRM panel", lead.mobile_no, "", "", "text")
			frappe.set_user("Administrator")
			self.assertEqual(frappe.db.get_value("WhatsApp Message", name, "status"), "Simulated")
		finally:
			frappe.set_user("Administrator")
			frappe.db.set_single_value("Titan Desk Settings", {"supervised_mode": was[0], "whatsapp_mode": was[1]})


class TestV110WebhookSignature(IntegrationTestCase):
	"""Owner, 7 Dec 2026 (question 8): Titan checks Meta's signature on the WhatsApp webhook once the app secret is set."""

	def test_signature_check(self):
		import hashlib
		import hmac

		from titan_desk import webhook

		body = b'{"entry": []}'
		good = "sha256=" + hmac.new(b"s3cret", body, hashlib.sha256).hexdigest()
		self.assertTrue(webhook.signature_ok(body, good, "s3cret"))
		self.assertFalse(webhook.signature_ok(body, good, "other"))
		self.assertFalse(webhook.signature_ok(body + b" ", good, "s3cret"))
		self.assertFalse(webhook.signature_ok(body, None, "s3cret"))
		self.assertFalse(webhook.signature_ok(body, "sha1=abc", "s3cret"))

	def test_hook_registered_and_setup_step(self):
		self.assertEqual(frappe.get_hooks("override_whitelisted_methods").get("frappe_whatsapp.utils.webhook.webhook"),
			["titan_desk.webhook.webhook"])
		frappe.set_user("Administrator")
		steps = {s["key"]: s for s in desk.get_setup_progress()["steps"]}
		self.assertEqual(steps["webhook"]["done"], desk._meta_secret_set())

	# Review, 8 Dec 2026: webhook() itself, with a fake request and frappe_whatsapp's webhook patched.
	BODY = b'{"object": "whatsapp_business_account", "entry": []}'

	def setUp(self):
		frappe.set_user("Administrator")
		self._had_request = hasattr(frappe.local, "request")
		self._old_request = getattr(frappe.local, "request", None)
		self._old_ip = getattr(frappe.local, "request_ip", None)
		self._old_status = frappe.local.response.get("http_status_code")
		# Keep a secret the site already has (its encrypted row, never decrypted) and put it back afterwards.
		self._saved_auth = frappe.db.sql("""select `password`, `encrypted` from `__Auth` where doctype='Titan Desk Settings'
			and name='Titan Desk Settings' and fieldname='meta_app_secret'""", as_dict=True)
		self.clear_secret()

	def tearDown(self):
		self.clear_secret()
		for row in self._saved_auth:
			frappe.db.sql("""insert into `__Auth` (doctype, name, fieldname, `password`, `encrypted`)
				values ('Titan Desk Settings', 'Titan Desk Settings', 'meta_app_secret', %s, %s)""", (row.password, row.encrypted))
		if self._had_request:
			frappe.local.request = self._old_request
		elif hasattr(frappe.local, "request"):
			del frappe.local.request
		frappe.local.request_ip = self._old_ip
		frappe.local.response.pop("http_status_code", None)
		if self._old_status is not None:
			frappe.local.response.http_status_code = self._old_status

	def clear_secret(self):
		from frappe.utils.password import remove_encrypted_password
		remove_encrypted_password("Titan Desk Settings", "Titan Desk Settings", "meta_app_secret")

	def set_secret(self):
		from frappe.utils.password import set_encrypted_password
		set_encrypted_password("Titan Desk Settings", "Titan Desk Settings", "s3cret", "meta_app_secret")

	def post(self, signature=None, method="POST", body=None):
		"""Call titan_desk.webhook.webhook() as a request; returns (result, upstream mock, status code)."""
		from unittest.mock import MagicMock, patch as mpatch

		from titan_desk import webhook
		body = self.BODY if body is None else body
		headers = {"X-Hub-Signature-256": signature} if signature else {}
		frappe.local.request = MagicMock(method=method, headers=headers)
		frappe.local.request.get_data.return_value = body
		frappe.local.request_ip = "203.0.113.9"
		frappe.local.response.pop("http_status_code", None)
		with mpatch("frappe_whatsapp.utils.webhook.webhook", return_value="upstream") as upstream:
			result = webhook.webhook()
		return result, upstream, frappe.local.response.get("http_status_code")

	def good_signature(self, body=None):
		import hashlib
		import hmac
		return "sha256=" + hmac.new(b"s3cret", self.BODY if body is None else body, hashlib.sha256).hexdigest()

	def assert_refused(self, result, upstream, status):
		self.assertEqual(result, {"ok": False})
		self.assertEqual(status, 401)
		upstream.assert_not_called()

	def assert_passed(self, result, upstream, status):
		self.assertEqual(result, "upstream")
		upstream.assert_called_once_with()
		self.assertNotEqual(status, 401)

	def test_webhook_no_secret_lets_posts_through(self):
		self.assert_passed(*self.post())  # unsigned
		self.assert_passed(*self.post(signature="sha256=whatever"))

	def test_webhook_secret_refuses_missing_or_wrong_signature(self):
		self.set_secret()
		errors = frappe.db.count("Error Log")
		self.assert_refused(*self.post())  # no signature
		self.assert_refused(*self.post(signature="sha256=" + "0" * 64))  # wrong
		self.assert_refused(*self.post(signature=self.good_signature(b"other body")))  # signature of another body
		self.assert_refused(*self.post(signature=self.good_signature().replace("sha256=", "sha1=")))  # wrong scheme
		# Refused posts go to the app log, not the Error Log.
		self.assertEqual(frappe.db.count("Error Log"), errors)

	def test_webhook_valid_signature_passes(self):
		self.set_secret()
		self.assert_passed(*self.post(signature=self.good_signature()))

	def test_webhook_get_passes_without_signature(self):
		self.set_secret()
		self.assert_passed(*self.post(method="GET"))

	def test_webhook_undecryptable_secret_refuses(self):
		from unittest.mock import patch as mpatch
		self.set_secret()
		self.assertTrue(frappe.db.exists("__Auth", {"doctype": "Titan Desk Settings", "name": "Titan Desk Settings",
			"fieldname": "meta_app_secret"}))
		target = "frappe.utils.password.get_decrypted_password"
		for how in ({"side_effect": frappe.AuthenticationError("Encryption key is invalid")}, {"return_value": None}):
			with mpatch(target, **how):
				# Even a signature made with the real secret is refused: the stored secret can't be read.
				self.assert_refused(*self.post(signature=self.good_signature()))
				self.assert_refused(*self.post())
			with mpatch(target, **how):
				self.assert_passed(*self.post(method="GET"))


class TestV110ReviewFixes(IntegrationTestCase):
	"""Fixes from the review of 8 Dec 2026."""

	def setUp(self):
		frappe.set_user("Administrator")
		self.l = frappe.get_doc({"doctype": "CRM Lead", "first_name": "V110 review fix", "titan_ai_status": "Active"}).insert(ignore_permissions=True).name

	def test_archived_lead_ai_never_made_active(self):
		from titan_desk.escalation import end_escalation
		leads.archive_lead(self.l)
		set_lead(self.l, {"titan_ai_status": "Paused (escalated)", "titan_escalation_reason": "Asked for price"})
		end_escalation(self.l, "Message ignored", ai_status="Active")
		self.assertEqual(frappe.db.get_value("CRM Lead", self.l, ["titan_archived", "titan_ai_status", "titan_escalation_reason"]), (1, "Paused", None))

	def test_restore_keeps_a_hold_set_while_archived(self):
		leads.archive_lead(self.l)  # Active -> Stopped
		set_lead(self.l, {"titan_ai_status": "Paused (human)"})  # someone took it over while archived
		leads.restore_lead(self.l)
		self.assertEqual(frappe.db.get_value("CRM Lead", self.l, ["titan_archived", "titan_ai_status"]), (0, "Paused (human)"))
		leads.archive_lead(self.l)
		leads.restore_lead(self.l)  # nothing changed while archived: back to what it was before
		self.assertEqual(frappe.db.get_value("CRM Lead", self.l, "titan_ai_status"), "Paused (human)")

	def test_followup_patch_does_not_revalidate_settings(self):
		from unittest.mock import patch as mpatch
		from titan_desk.patches import seed_followup_template_purpose as seed
		from titan_desk.tests.test_v110_a import make_template
		tpl = make_template("v110b_patch_noval", "Hi {{1}}")
		frappe.db.delete("Titan Template Purpose", {"parent": "Titan Desk Settings"})
		frappe.db.set_single_value("Titan Desk Settings", "followup_template", tpl)
		frappe.clear_document_cache("Titan Desk Settings", "Titan Desk Settings")
		boom = mpatch("titan_desk.titan_desk.doctype.titan_desk_settings.titan_desk_settings.TitanDeskSettings.validate",
			side_effect=frappe.ValidationError("leftover data"))
		with boom:
			seed.execute()
		self.assertEqual(frappe.get_all("Titan Template Purpose", filters={"parent": "Titan Desk Settings", "purpose": "Follow-up"}, pluck="template"), [tpl])


class TestV110ReviewFixes2(IntegrationTestCase):
	"""Fixes from the review of f345df2 (8 Dec 2026)."""

	def setUp(self):
		frappe.set_user("Administrator")
		self.l = frappe.get_doc({"doctype": "CRM Lead", "first_name": "V110 review fix 2", "titan_ai_status": "Active"}).insert(ignore_permissions=True).name

	def test_restore_closed_stage_stays_stopped(self):
		leads.archive_lead(self.l)
		frappe.db.set_value("CRM Lead", self.l, "status", "Converted")
		leads.restore_lead(self.l)
		self.assertEqual(frappe.db.get_value("CRM Lead", self.l, ["titan_archived", "titan_ai_status"]), (0, "Stopped"))

	def test_record_save_cannot_switch_archived_ai_on(self):
		leads.archive_lead(self.l)
		doc = frappe.get_doc("CRM Lead", self.l)
		doc.titan_ai_status = "Active"
		self.assertRaises(frappe.ValidationError, doc.save, ignore_permissions=True)
		self.assertEqual(frappe.db.get_value("CRM Lead", self.l, "titan_ai_status"), "Stopped")

	def test_unreadable_secret_message_never_reaches_caller(self):
		from unittest.mock import patch
		from titan_desk import webhook
		def failing(*a, **k):
			frappe.msgprint("Failed to decrypt key x. Encryption key is invalid! Please check site_config.json")
			return None
		with patch("titan_desk.webhook.frappe.db.exists", return_value=True), \
				patch("titan_desk.webhook.frappe.utils.password.get_decrypted_password", side_effect=failing):
			before = list(frappe.local.message_log or [])
			self.assertEqual(webhook.secret_state(), "unreadable")
			self.assertEqual(list(frappe.local.message_log or []), before)

	def test_flowforge_emails_are_not_person_replies(self):
		from titan_desk import reports
		ff = make_user("v110.ff@titan.test", ["Titan Desk Admin"])
		frappe.db.set_single_value("Titan Desk Settings", "flowforge_user", ff)
		try:
			c = frappe.get_doc({"doctype": "Communication", "communication_medium": "Email", "sent_or_received": "Sent",
				"subject": "x", "content": "x", "reference_doctype": "CRM Lead", "reference_name": self.l}).insert(ignore_permissions=True)
			frappe.db.set_value("Communication", c.name, "owner", ff, update_modified=False)
			out = reports._person_replies([self.l], "2000-01-01", {ff})
			self.assertEqual(out.get(self.l), None)
		finally:
			frappe.db.set_single_value("Titan Desk Settings", "flowforge_user", None)

	def test_notification_rename_follows(self):
		from titan_desk.events import on_notification_rename
		frappe.db.sql("update `tabTitan Reply Approval` set notification='v110-old-notif' where name in (select * from (select name from `tabTitan Reply Approval` limit 1) t)")
		on_notification_rename(None, old="v110-old-notif", new="v110-new-notif")
		self.assertFalse(frappe.db.exists("Titan Reply Approval", {"notification": "v110-old-notif"}))


	def test_record_save_cannot_unarchive(self):
		leads.archive_lead(self.l)
		doc = frappe.get_doc("CRM Lead", self.l)
		doc.titan_archived = 0
		doc.titan_ai_status = "Active"
		self.assertRaises(frappe.ValidationError, doc.save, ignore_permissions=True)
		self.assertEqual(frappe.db.get_value("CRM Lead", self.l, ["titan_archived", "titan_ai_status"]), (1, "Stopped"))

	def test_restore_crm_converted_or_lost_type_stays_stopped(self):
		leads.archive_lead(self.l)
		frappe.db.set_value("CRM Lead", self.l, {"converted": 1, "status": "Qualified"})
		leads.restore_lead(self.l)
		self.assertEqual(frappe.db.get_value("CRM Lead", self.l, "titan_ai_status"), "Stopped")
		lost = frappe.db.get_value("CRM Lead Status", {"type": "Lost"}, "name")
		if lost:
			frappe.db.set_value("CRM Lead", self.l, {"converted": 0, "status": lost, "titan_ai_status": "Active"})
			leads.archive_lead(self.l)
			leads.restore_lead(self.l)
			self.assertEqual(frappe.db.get_value("CRM Lead", self.l, "titan_ai_status"), "Stopped")
