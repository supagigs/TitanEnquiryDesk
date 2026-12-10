import json

import frappe
from frappe.utils import cint


AUDITED_FIELDS = {
	"titan_ai_status": "AI status", "lead_temperature": "Temperature", "titan_escalation_reason": "Escalation reason",
	"titan_product_line": "Product line", "status": "Stage",
}


AUTOMATION_USERS = {"Guest"}  # the WhatsApp webhook runs as Guest


SCHEDULED_JOB_RUNNER = "frappe.core.doctype.scheduled_job_type.scheduled_job_type.run_scheduled_job"


def in_scheduled_job():
	"""True inside a scheduled job (hooks scheduler_events), whoever enqueued it. Frappe 16 never sets
	frappe.flags.in_scheduler: a background job has frappe.local.job (utils.background_jobs.execute_job), and a
	scheduled one runs through run_scheduled_job, whose ScheduledJobType.execute also sets job.frequency."""
	job = getattr(frappe.local, "job", None)
	if not job:
		return False
	return bool(job.get("frequency") or job.get("method") == SCHEDULED_JOB_RUNNER)


def actor_for(user=None):
	"""1.1.0 (G1): who made a change. Automation: the WhatsApp webhook (Guest), scheduled jobs, migrations and patches,
	Administrator outside an interactive web request (background jobs, console, tests), and the FlowForge API user
	(Titan Desk Settings). Person: any other logged-in user, and Administrator working in the desk or CRM."""
	user = user or frappe.session.user
	flags = frappe.flags
	if in_scheduled_job() or flags.in_migrate or flags.in_patch or user in AUTOMATION_USERS:
		return "Automation"
	if user == "Administrator":
		return "Person" if getattr(frappe.local, "request", None) and not getattr(frappe.local, "job", None) else "Automation"
	ff = frappe.db.get_single_value("Titan Desk Settings", "flowforge_user")
	return "Automation" if ff and user == ff else "Person"


def _lead_info(lead):
	if not lead:
		return None
	return frappe.db.get_value("CRM Lead", lead, ["organization", "lead_name", "titan_is_test"], as_dict=True)


def lead_label(lead, info=None):
	if not lead:
		return None
	v = info if info is not None else _lead_info(lead)
	return ((v.organization or v.lead_name) if v else None) or lead


def admin_users():
	"""Enabled users who see test leads (Titan Desk Admin, System Manager) plus Administrator."""
	from titan_desk.permissions import ADMIN_ROLES
	users = frappe.get_all("Has Role", filters={"role": ["in", list(ADMIN_ROLES)], "parenttype": "User"}, pluck="parent", distinct=True)
	enabled = set(frappe.get_all("User", filters={"name": ["in", users or [""]], "enabled": 1, "user_type": "System User"}, pluck="name"))
	return sorted(enabled | {"Administrator"})


def publish_lead_update(lead, payload, is_test=None):
	"""Tell open desks that a lead changed. A test lead's id is sent only to admins (E2, BR9), never site-wide."""
	if is_test is None:
		is_test = frappe.db.get_value("CRM Lead", lead, "titan_is_test")
	if not cint(is_test):
		frappe.publish_realtime("titan_desk_update", payload, after_commit=True)
		return
	for u in admin_users():
		frappe.publish_realtime("titan_desk_update", payload, user=u, after_commit=True)


def log_event(event, lead=None, data=None, user=None, field=None, old=None, new=None, actor=None):
	user = user or frappe.session.user
	info = _lead_info(lead)
	frappe.get_doc({
		"doctype": "Titan Desk Event", "event": event, "lead": lead, "lead_label": lead_label(lead, info),
		"user": user, "data": json.dumps(data or {}, default=str), "actor": actor or actor_for(user),
		"field": field, "old_value": None if old is None else str(old)[:140], "new_value": None if new is None else str(new)[:140],
	}).insert(ignore_permissions=True)
	if lead:
		publish_lead_update(lead, {"lead": lead, "event": event}, is_test=(info or {}).get("titan_is_test"))


def set_lead(lead, values, how=None, update_modified=True):
	"""Write lead values with frappe.db.set_value and log every audited field that changes (1.1.0, G1, BR17).
	Use this instead of frappe.db.set_value for AI status, temperature, escalation reason, product line and stage.
	Saves through doc.save() are logged by on_lead_update instead."""
	audited = [f for f in values if f in AUDITED_FIELDS]
	before = frappe.db.get_value("CRM Lead", lead, audited, as_dict=True) if audited else {}
	frappe.db.set_value("CRM Lead", lead, values, update_modified=update_modified)
	for f in audited:
		old, new = (before or {}).get(f), values.get(f)
		if (old or "") != (new or ""):
			log_event("Field changed", lead, {"label": AUDITED_FIELDS[f], "how": how}, field=f, old=old or "", new=new or "")


def on_whatsapp_message(doc, method=None):
	if doc.reference_doctype != "CRM Lead" or not doc.reference_name:
		return
	if doc.type == "Incoming":
		mobile = frappe.db.get_value("CRM Lead", doc.reference_name, "mobile_no")
		# The lead's previous incoming message from any of its numbers (not titan_last_inbound, which is mobile-only):
		# otherwise every message from a linked other number repeats "Follow-up answered" (C, 10 Dec 2026 review).
		prev = frappe.db.sql("""select creation from `tabWhatsApp Message` where reference_doctype = 'CRM Lead'
			and reference_name = %(lead)s and type = 'Incoming' and name != %(name)s and creation <= %(at)s
			order by creation desc limit 1""", {"lead": doc.reference_name, "name": doc.name, "at": doc.creation})
		prev_in = prev[0][0] if prev else None
		from titan_desk.direct import same_number
		if mobile and same_number(doc.get("from"), mobile):
			# Replies go to the lead's mobile_no (desk._insert_whatsapp): only its messages open the 24-hour window,
			# not a linked other number's (1.1.2 Direct chats).
			frappe.db.set_value("CRM Lead", doc.reference_name, "titan_last_inbound", doc.creation, update_modified=False)
		log_event("Message in", doc.reference_name, {"message": doc.name})
		if sent_since(doc.reference_name, prev_in, exclude=doc.name):
			# The customer replied to something we sent since their last message: a follow-up answered (I10).
			log_event("Follow-up answered", doc.reference_name, {"message": doc.name})
		from titan_desk.escalation import evaluate_message
		frappe.db.set_value("CRM Lead", doc.reference_name, {"titan_followup_count": 0, "titan_next_followup": None}, update_modified=False)
		if not doc.get("titan_ignored"):
			evaluate_message(doc.reference_name, doc.message or "", has_attachment=bool(doc.attach), message=doc.name)
	else:
		if doc.get("status") == "Held":
			# Supervised mode (G10): not sent. The approval logs "Reply held"; releasing it calls this again.
			return
		log_event("Message out", doc.reference_name, {"message": doc.name})
		from titan_desk.followups import automation_by_desk, schedule_next
		if automation_by_desk() and frappe.db.get_value("CRM Lead", doc.reference_name, "titan_ai_status") == "Active" and not frappe.db.get_value("CRM Lead", doc.reference_name, "titan_next_followup"):
			schedule_next(doc.reference_name)


NOT_SENT = ("Held", "Rejected")  # supervised-mode messages that never went out (G10)


def sent_since(lead, since=None, exclude=None):
	"""Whether an outgoing WhatsApp message was actually sent to the lead after `since` (Held and Rejected never were)."""
	return bool(frappe.db.sql(f"""select 1 from `tabWhatsApp Message` where reference_doctype = 'CRM Lead' and reference_name = %(lead)s
		and type = 'Outgoing' and ifnull(status, '') not in %(not_sent)s and name != %(exclude)s
		{"and creation > %(since)s" if since else ""} limit 1""",
		{"lead": lead, "since": since, "exclude": exclude or "", "not_sent": NOT_SENT}))


def automation_sources():
	return [r.lead_source for r in frappe.get_single("Titan Desk Settings").get("automation_sources") or []]


def on_lead_before_insert(doc, method=None):
	"""B1: no follow-up at insert. The first follow-up is scheduled after the first outbound message.
	AI status is Active only for sources selected in Titan Desk Settings."""
	if doc.get("titan_ai_status") in (None, "", "Active"):
		doc.titan_ai_status = "Active" if doc.source and doc.source in automation_sources() else "Paused"
	doc.titan_next_followup = None
	# 1.1.1 (4): Repeat buyer ticked by hand on a new lead sticks (manual)
	from titan_desk.leads import repeat_buyer_before_insert
	repeat_buyer_before_insert(doc)


def on_lead_insert(doc, method=None):
	log_event("Lead created", doc.name, {"source": doc.source})
	# 1.1.1 (4): Repeat buyer, set by the rule unless set or cleared by hand
	from titan_desk.leads import mark_repeat_buyer_on_insert
	mark_repeat_buyer_on_insert(doc)


def normalise_phone(value, country=None):
	"""Number with its country code (see titan_desk.phone). Without a country, Titan Desk Settings' default is used."""
	from titan_desk.phone import normalise
	return normalise(value, country)


def on_lead_validate(doc, method=None):
	from titan_desk.phone import lead_country
	country = lead_country(doc)
	for field in ("mobile_no", "phone"):
		if doc.get(field):
			doc.set(field, normalise_phone(doc.get(field), country))
	set_spec_completeness(doc)
	flag_test_lead(doc)
	if not doc.is_new() and doc.has_value_changed("titan_archived"):
		# E4, BR10: only Archive and Restore (managers, in the desk) change this; a record save can't un-archive a lead.
		frappe.throw("Use Archive or Restore in Titan Desk to change this.", title="Archive is managed in Titan Desk")
	if (not doc.is_new() and doc.get("titan_archived") and doc.get("titan_ai_status") == "Active"
			and doc.has_value_changed("titan_ai_status")):
		# BR10: an archived lead's AI is never switched on, whatever saves the record (form, REST, FlowForge).
		frappe.throw("This lead is archived: restore it before switching the AI on.", title="Restore the lead first")


def spec_dict(value):
	"""titan_spec_json as a dict, whatever form it arrives in (str, dict or empty)."""
	if isinstance(value, dict):
		return value
	try:
		spec = json.loads(value or "{}") or {}
	except Exception:
		return {}
	return spec if isinstance(spec, dict) else {}


def set_spec_completeness(doc):
	"""1.1.0 (A1, BR1): every save of a lead stores the requirement % from its spec and its product line's template."""
	from titan_desk.desk import completeness
	doc.titan_spec_completeness = completeness(doc.get("titan_product_line"), spec_dict(doc.get("titan_spec_json")))


def _phone_key(value):
	import re
	return re.sub(r"\D", "", str(normalise_phone(value) or ""))


def test_phone_keys():
	"""Digits of each test phone number in Titan Desk Settings (one per line), with the default country code added."""
	raw = frappe.db.get_single_value("Titan Desk Settings", "test_phone_numbers") or ""
	keys = set()
	for line in raw.replace(",", "\n").splitlines():
		k = _phone_key(line.strip()) if line.strip() else ""
		if len(k) >= 6:
			keys.add(k)
	return keys


def is_test_number(*numbers):
	keys = test_phone_keys()
	return bool(keys) and any(n and _phone_key(n) in keys for n in numbers)


def flag_test_lead(doc):
	"""1.1.0 (E2, BR9): a lead from a test phone number is a test lead. Only an admin may set or clear the flag
	by hand; anyone else's change to it is undone. The number match never clears a flag an admin set."""
	from titan_desk.permissions import is_admin
	before = doc.get_doc_before_save() if not doc.is_new() else None
	old = cint(before.get("titan_is_test")) if before else 0
	if cint(doc.get("titan_is_test")) != old and not is_admin():
		doc.titan_is_test = old
	if not cint(doc.get("titan_is_test")) and is_test_number(doc.get("mobile_no"), doc.get("phone")):
		doc.titan_is_test = 1


def on_contact_validate(doc, method=None):
	"""WhatsApp needs the country code: add it to Contact numbers (main fields and every phone row),
	using the contact's address country, else the Default country."""
	from titan_desk.phone import contact_country
	country = contact_country(doc)
	for field in ("mobile_no", "phone"):
		if doc.get(field):
			doc.set(field, normalise_phone(doc.get(field), country))
	for row in doc.get("phone_nos") or []:
		if row.phone:
			row.phone = normalise_phone(row.phone, country)


def mark_spec_complete(lead, old, new):
	"""I10: log the day a lead's requirement first becomes fully captured."""
	if (new or 0) >= 100 and (old or 0) < 100:
		log_event("Spec complete", lead)


def on_lead_update(doc, method=None):
	before = doc.get_doc_before_save()
	if before:
		mark_spec_complete(doc.name, before.get("titan_spec_completeness"), doc.get("titan_spec_completeness"))
		log_saved_changes(doc, before)
		if cint(before.get("titan_is_test")) != cint(doc.get("titan_is_test")):
			sync_approval_test_flag(doc.name, doc.get("titan_is_test"))
	if cint(doc.get("titan_is_test")):
		revoke_test_lead_shares(doc.name)
	if before and before.lead_temperature != doc.lead_temperature and doc.lead_temperature == "Hot":
		from titan_desk.escalation import apply_rules_for_temperature
		apply_rules_for_temperature(doc.name, "Hot")


def log_saved_changes(doc, before):
	"""1.1.0 (G1, BR17): audited fields changed by doc.save() (CRM form, REST, FlowForge, desk) are logged with old and
	new value. Writes through set_lead() use frappe.db.set_value and are logged there, so nothing is logged twice."""
	how = doc.flags.get("titan_how")
	for f, label in AUDITED_FIELDS.items():
		old, new = before.get(f), doc.get(f)
		if (old or "") != (new or ""):
			log_event("Field changed", doc.name, {"label": label, "how": how}, field=f, old=old or "", new=new or "")


def sync_approval_test_flag(lead, is_test):
	"""Titan Reply Approval.is_test is fetched from the lead only when the approval is saved; keep it in step (E2, C5)."""
	frappe.db.set_value("Titan Reply Approval", {"lead": lead}, "is_test", cint(is_test), update_modified=False)


def linked_titan_fields():
	"""Every (doctype, fieldname) in this app with a Link to CRM Lead."""
	doctypes = frappe.get_all("DocType", filters={"module": "Titan Desk", "issingle": 0}, pluck="name")
	return [(r.parent, r.fieldname) for r in frappe.get_all("DocField", filters={"parent": ["in", doctypes or [""]],
		"fieldtype": "Link", "options": "CRM Lead"}, fields=["parent", "fieldname"])]


def on_lead_trash(doc, method=None):
	"""1.1.0 (E3, BR11): deleting a lead in Frappe CRM is never blocked by Titan's records. They are unlinked
	(link cleared) and keep the lead's name in lead_label (or lead_name on approvals)."""
	label = (doc.get("organization") or doc.get("lead_name") or doc.name)
	for doctype, field in linked_titan_fields():
		names = frappe.get_all(doctype, filters={field: doc.name}, pluck="name")
		if not names:
			continue
		meta = frappe.get_meta(doctype)
		for label_field in ("lead_label", "lead_name"):
			if meta.has_field(label_field):
				frappe.db.sql(f"""update `tab{doctype}` set `{label_field}` = %s
					where `{field}` = %s and ifnull(`{label_field}`, '') = ''""", (label, doc.name))
		frappe.db.sql(f"update `tab{doctype}` set `{field}` = null where `{field}` = %s", (doc.name,))
	# WhatsApp messages (frappe_whatsapp) link to the lead too and would block the delete; they're unlinked the same
	# way and keep their phone numbers (owner, 7 Dec 2026).
	if frappe.db.exists("DocType", "WhatsApp Message"):
		frappe.db.sql("""update `tabWhatsApp Message` set reference_doctype = null, reference_name = null
			where reference_doctype = 'CRM Lead' and reference_name = %s""", (doc.name,))
	# Calls booked from the desk (Event with the lead as participant) would block the delete too (BR11).
	remove_lead_from_events(doc.name)
	# Frappe CRM's own notifications (e.g. after a desk-booked call) link to the lead and block deletes made outside
	# CRM's delete dialog; they're unlinked, as that dialog does (owner, 7 Dec 2026).
	if frappe.db.exists("DocType", "CRM Notification"):
		frappe.db.sql("""update `tabCRM Notification` set reference_doctype = null, reference_name = null
			where reference_doctype = 'CRM Lead' and reference_name = %s""", (doc.name,))
		frappe.db.sql("""update `tabCRM Notification` set notification_type_doctype = null, notification_type_doc = null
			where notification_type_doctype = 'CRM Lead' and notification_type_doc = %s""", (doc.name,))


def remove_lead_from_events(lead):
	"""Take the lead out of calendar Events: its Event Participants rows are removed; an Event whose only participant was
	this lead is deleted. Used by CRM Lead on_trash (E3) and the test-lead delete (E5)."""
	if not frappe.db.exists("DocType", "Event Participants"):
		return
	for ev in frappe.get_all("Event Participants", filters={"reference_doctype": "CRM Lead", "reference_docname": lead},
			pluck="parent", distinct=True):
		others = frappe.db.sql("""select count(*) from `tabEvent Participants` where parent = %s and parenttype = 'Event'
			and not (reference_doctype = 'CRM Lead' and reference_docname = %s)""", (ev, lead))[0][0]
		if others:
			frappe.db.delete("Event Participants", {"parent": ev, "reference_doctype": "CRM Lead", "reference_docname": lead})
		elif frappe.db.exists("Event", ev):
			frappe.delete_doc("Event", ev, ignore_permissions=True, force=True, delete_permanently=True)


def revoke_test_lead_shares(lead):
	"""E2: in Frappe, a document shared with a user is visible whatever the permission hooks say, and Frappe CRM shares a
	lead with the person it's assigned to. So a test lead is never shared with anyone but admins."""
	from titan_desk.permissions import is_admin
	for s in frappe.get_all("DocShare", filters={"share_doctype": "CRM Lead", "share_name": lead}, fields=["name", "user", "everyone"]):
		if s.everyone or not s.user or not is_admin(s.user):
			frappe.db.delete("DocShare", {"name": s.name})


def on_docshare_insert(doc, method=None):
	if doc.share_doctype == "CRM Lead" and doc.share_name and frappe.db.get_value("CRM Lead", doc.share_name, "titan_is_test"):
		revoke_test_lead_shares(doc.share_name)


def on_notification_rename(doc, method=None, old=None, new=None, merge=False):
	"""Titan Reply Approval.notification is plain text (so the notification can be deleted); follow a rename."""
	if old and new and old != new:
		frappe.db.sql("update `tabTitan Reply Approval` set notification=%s where notification=%s", (new, old))
