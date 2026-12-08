import json

import frappe
from frappe.utils import cint

from titan_desk.events import log_event, set_lead


def assign_internal(args):
	"""Assign after the desk has already authorised the user (frappe 16 `_add`, with a fallback)."""
	try:
		from frappe.desk.form.assign_to import _add
		return _add(args, ignore_permissions=True)
	except ImportError:
		from frappe.desk.form.assign_to import add
		return add(args)


def _rules(trigger):
	return frappe.get_all("Titan Escalation Rule", filters={"enabled": 1, "trigger": trigger},
		fields=["name", "keywords", "temperature", "reason_label", "action_assign", "assign_to", "action_notify", "action_pause_ai"],
		order_by="priority asc")


def match_keywords(text, keywords):
	t = (text or "").lower()
	return any(k.strip().lower() in t for k in (keywords or "").splitlines() if k.strip())


def evaluate_message(lead, text, has_attachment=False, message=None):
	"""Returns the first matching rule name (or None) and applies its actions."""
	if frappe.db.get_value("CRM Lead", lead, "titan_archived"):
		return None  # owner, 8 Dec 2026: archived leads aren't escalated (keyword rules skip them too)
	for r in _rules("Keyword"):
		if match_keywords(text, r.keywords):
			return escalate(lead, r, message=message)
	if has_attachment:
		for r in _rules("Attachment received"):
			return escalate(lead, r, message=message)
	return None


def apply_rules_for_temperature(lead, temperature):
	for r in _rules("Lead temperature"):
		if r.temperature == temperature:
			return escalate(lead, r)


def escalate(lead, rule, message=None):
	"""Apply a rule's escalation. Returns the rule's name, or None when the lead is archived (nothing done)."""
	if apply_escalation(lead, rule.reason_label, pause=rule.action_pause_ai, assign=rule.action_assign, assign_to=rule.assign_to,
			how=f"Rule {rule.name}", data={"rule": rule.name, "reason": rule.reason_label, "message": message},
			label=f"Rule {rule.name}") is SKIPPED_ARCHIVED:
		return None
	return rule.name


SKIPPED_ARCHIVED = object()  # apply_escalation's result when the lead is archived and nothing was done


def apply_escalation(lead, reason, pause=True, assign=True, assign_to=None, how=None, data=None, label=None, description=None):
	"""What every escalation does (a keyword / attachment / temperature rule, or escalate_lead from automation or a person,
	1.1.1): the reason is set; the AI goes to "Paused (escalated)" unless the lead is archived or its AI is Stopped (BR10:
	"Paused (escalated)" would let Mark handled switch it back on); the rule's assignee, else the lead's salesperson, else
	the default escalation user from Settings gets a ToDo (Frappe's in-app "assigned to you" notification); an
	"Escalated" event is logged with `data`.
	An archived lead is never escalated, whatever the path (temperature, keyword or attachment rule, escalate_lead): owner,
	8 Dec 2026 (BR10). Nothing changes and SKIPPED_ARCHIVED is returned; escalate_lead refuses with a clear message first."""
	cur = frappe.db.get_value("CRM Lead", lead, ["titan_ai_status", "titan_archived", "lead_owner"], as_dict=True) or frappe._dict()
	if cint(cur.titan_archived):
		return SKIPPED_ARCHIVED
	values = {"titan_escalation_reason": reason}
	if pause and cur.titan_ai_status != "Stopped" and not cur.titan_archived:
		values["titan_ai_status"] = "Paused (escalated)"
	set_lead(lead, values, how=how)
	assignee = assign_to or cur.lead_owner or frappe.db.get_single_value("Titan Desk Settings", "default_escalation_user")
	if assign and not assignee:
		frappe.log_error(title="Titan Desk: escalation not assigned", message=f"{label or how} on {lead}: no rule assignee, lead owner or default escalation user.")
	if assign and assignee:
		if not frappe.db.exists("ToDo", {"reference_type": "CRM Lead", "reference_name": lead, "allocated_to": assignee, "status": "Open"}):
			assign_internal({"doctype": "CRM Lead", "name": lead, "assign_to": [assignee], "description": description or reason})
	log_event("Escalated", lead, data or {"reason": reason})
	return assignee


def escalation_reasons():
	"""The reasons a lead can be escalated with (1.1.1): the reason labels of enabled Titan Escalation Rules, distinct,
	in rule priority order."""
	out = []
	for r in frappe.get_all("Titan Escalation Rule", filters={"enabled": 1, "reason_label": ["is", "set"]}, pluck="reason_label",
			order_by="priority asc, name asc"):
		r = (r or "").strip()
		if r and r not in out:
			out.append(r)
	return out


# ---------------------------------------------------------------- 1.1.1 (1): managers notified after the response target
NOTIFY_START_KEY = "titan_desk_manager_notify_since"


def notify_start():
	"""When Titan Desk started notifying managers (1.1.1 go-live, set by the patch set_manager_notify_start, or the first
	run on a new site). Escalations raised before it are never notified (owner, 8 Dec 2026)."""
	from frappe.utils import get_datetime, now_datetime

	value = frappe.db.get_default(NOTIFY_START_KEY)
	if not value:
		value = str(now_datetime())
		frappe.db.set_default(NOTIFY_START_KEY, value)
	return get_datetime(value)


def notify_managers(now=None):
	"""Scheduler, every minute (owner answer 8 Dec 2026; was FlowForge's job in 1.1.0, FR4 / BR21): for every escalated
	lead (not archived, not a test lead) whose latest "Escalated" event is older than the response target and that no
	person has replied to since (the same definition as the Escalations card, reports.py), each escalation manager
	(Settings › Managers to notify; all Titan Sales Managers if none chosen) gets one in-app notification. A "Managers
	notified" event records the escalation, so each escalation notifies once. Returns the number of escalations notified."""
	from frappe.utils import cint, get_datetime, now_datetime

	from titan_desk.api import escalation_manager_users
	from titan_desk.events import lead_label
	from titan_desk.reports import _desk_users, _first_after, _person_replies

	now = get_datetime(now or now_datetime())
	since_go_live = notify_start()
	s = frappe.get_single("Titan Desk Settings")
	target = cint(s.response_target_minutes) or 5
	leads = frappe.get_all("CRM Lead", filters={"titan_escalation_reason": ["is", "set"], "titan_archived": 0, "titan_is_test": 0},
		fields=["name", "titan_escalation_reason", "organization", "lead_name", "lead_owner"], limit=0)
	if not leads:
		return 0
	latest = {}
	for e in frappe.db.sql("""select ev.name, ev.lead, ev.creation from `tabTitan Desk Event` ev
			where ev.event = 'Escalated' and ev.lead in %(leads)s order by ev.creation asc, ev.name asc""",
			{"leads": tuple(l.name for l in leads)}, as_dict=True):
		latest[e.lead] = e
	due = {}
	for l in leads:
		e = latest.get(l.name)
		if e and get_datetime(e.creation) < since_go_live:
			continue  # owner, 8 Dec 2026: only escalations raised after go-live are notified
		if e and (now - get_datetime(e.creation)).total_seconds() / 60 >= target:
			due[l.name] = (l, e)
	if not due:
		return 0
	since = min(get_datetime(e.creation) for _, e in due.values())
	replies = _person_replies(set(due), since, _desk_users())
	done = set()
	for row in frappe.db.sql("""select lead, data from `tabTitan Desk Event` where event = 'Managers notified'
			and lead in %(leads)s""", {"leads": tuple(due)}, as_dict=True):
		try:
			d = json.loads(row.data or "{}") or {}
		except (TypeError, ValueError):
			continue
		done.add((row.lead, d.get("escalation_event")))
	managers = escalation_manager_users(s)
	if not managers:
		return 0  # nobody to notify yet: checked again next minute, so managers chosen later still hear of it
	notified = 0
	for name, (l, e) in due.items():
		if (name, e.name) in done or _first_after(replies.get(name), e.creation):
			continue
		label = lead_label(name, l)
		minutes = int((now - get_datetime(e.creation)).total_seconds() // 60)
		for user in managers:
			frappe.get_doc({"doctype": "Notification Log", "for_user": user, "type": "Alert", "document_type": "CRM Lead",
				"document_name": name, "subject": f"Escalation not answered: {label} ({l.titan_escalation_reason})",
				"email_content": f"{label} was escalated ({l.titan_escalation_reason}) {minutes} minutes ago and no one has "
					f"replied yet. The response target is {target} minutes."}).insert(ignore_permissions=True)
		log_event("Managers notified", name, {"escalated_at": str(e.creation), "escalation_event": e.name,
			"reason": l.titan_escalation_reason, "managers": managers, "target_minutes": target}, user="Administrator",
			actor="Automation")
		notified += 1
	return notified


def end_escalation(lead, how, ai_status="Active"):
	"""1.1.0 (B3, BR3): the one way an escalation ends: Mark handled, Resume AI, a manual reply with
	"AI keeps handling this lead", Archive (ai_status="Stopped") or an ignored message.
	Clears the reason, sets the AI status and logs "Escalation ended (how)" with who did it."""
	cur = frappe.db.get_value("CRM Lead", lead, ["titan_escalation_reason", "titan_ai_status", "titan_archived"], as_dict=True) or {}
	if ai_status == "Active" and cur.get("titan_archived"):
		# BR10 / owner (7 Dec 2026): an archived lead's AI is never made Active; it stays on hold until restored.
		ai_status = "Paused"
	values = {"titan_escalation_reason": None}
	if ai_status:
		values["titan_ai_status"] = ai_status
	set_lead(lead, values, how=how)
	if cur.get("titan_escalation_reason"):
		log_event("Escalation ended", lead, {"how": how, "reason": cur.get("titan_escalation_reason")})
	if ai_status == "Active" and cur.get("titan_ai_status") != "Active":
		log_event("AI resumed", lead, {"how": how})
	return bool(cur.get("titan_escalation_reason"))
