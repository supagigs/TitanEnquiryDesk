"""Desk reports (1.1.0).

G13: the Escalations card on Today. Each "Escalated" event starts the clock; the first reply sent by a person after it
stops it. A reply by a person is a WhatsApp Message with titan_by_person=1 (sent from the desk or by an approval) or an
email Communication sent by a desk user. Ignored messages never count (BR14), nor held or rejected ones that were
never sent (G10). Archived leads and, for non-admins, test
leads are left out. Managers see the team; sales see their own leads.
"""

import json
from statistics import median

import frappe
from frappe.utils import get_datetime, now_datetime

from titan_desk.permissions import DESK_ROLES, is_manager, lead_sql_conditions


def _desk_users():
	return set(frappe.get_all("Has Role", filters={"role": ["in", list(DESK_ROLES)], "parenttype": "User"}, pluck="parent"))


NOT_SENT = ("Held", "Rejected")  # supervised-mode messages that were never sent (G10): not a reply


def _person_replies(leads, since, desk_users):
	"""Times of replies sent by a person to these leads since `since`: {lead: [datetime, ...]} sorted, one query per
	channel for all leads (WhatsApp sent from the desk or by an approval, and emails sent by desk users)."""
	out = {}
	if not leads:
		return out
	params = {"leads": tuple(leads), "since": since, "not_sent": NOT_SENT}
	rows = []
	if frappe.db.exists("DocType", "WhatsApp Message"):
		rows += frappe.db.sql("""select reference_name lead, creation from `tabWhatsApp Message`
			where reference_doctype='CRM Lead' and reference_name in %(leads)s and type='Outgoing'
			and ifnull(titan_by_person, 0)=1 and ifnull(titan_ignored, 0)=0 and ifnull(status, '') not in %(not_sent)s
			and creation > %(since)s""", params, as_dict=True)
	ff = frappe.db.get_single_value("Titan Desk Settings", "flowforge_user")
	desk_users = set(desk_users or []) - {ff}  # FlowForge's emails are automation, not a person's reply (BR21)
	if desk_users:
		rows += frappe.db.sql("""select reference_name lead, creation from `tabCommunication`
			where reference_doctype='CRM Lead' and reference_name in %(leads)s and communication_medium='Email'
			and sent_or_received='Sent' and creation > %(since)s and owner in %(users)s""",
			{**params, "users": tuple(desk_users)}, as_dict=True)
	for r in rows:
		out.setdefault(r.lead, []).append(get_datetime(r.creation))
	for v in out.values():
		v.sort()
	return out


def _first_after(times, after):
	after = get_datetime(after)
	return next((t for t in times or [] if t > after), None)


def shape_escalations(rows, target_minutes, now=None):
	"""Pure shaping (unit-tested): rows = [{reason, escalated_at, replied_at|None}] → card values.
	within_target_pct counts escalations whose outcome is known: answered, or unanswered and already past the target."""
	now = get_datetime(now or now_datetime())
	by_reason, minutes, decided, within = {}, [], 0, 0
	for r in rows:
		reason = r.get("reason") or "Other"
		by_reason[reason] = by_reason.get(reason, 0) + 1
		start = get_datetime(r["escalated_at"])
		if r.get("replied_at"):
			m = (get_datetime(r["replied_at"]) - start).total_seconds() / 60
			minutes.append(m)
			decided += 1
			within += 1 if m <= target_minutes else 0
		elif (now - start).total_seconds() / 60 > target_minutes:
			decided += 1
	return {
		"target_minutes": target_minutes, "count": len(rows),
		"by_reason": [{"reason": k, "count": v} for k, v in sorted(by_reason.items(), key=lambda kv: (-kv[1], kv[0]))],
		"median_minutes": round(median(minutes), 1) if minutes else None,
		"worst_minutes": round(max(minutes), 1) if minutes else None,
		"within_target_pct": round(100 * within / decided) if decided else None,
		"answered": len(minutes), "waiting": len(rows) - len(minutes),
	}


def escalation_stats(start, end, user=None):
	user = user or frappe.session.user
	target = frappe.db.get_single_value("Titan Desk Settings", "response_target_minutes") or 5
	team = is_manager(user)
	scope_sql = "" if team else "and l.lead_owner = %(user)s"
	events = frappe.db.sql(f"""select ev.lead, ev.creation, ev.data from `tabTitan Desk Event` ev
		join `tabCRM Lead` l on l.name = ev.lead
		where ev.event = 'Escalated' and ev.creation between %(start)s and %(end)s
		and {lead_sql_conditions("l", user=user)} {scope_sql}
		order by ev.creation asc""", {"start": start, "end": end, "user": user}, as_dict=True)
	desk_users = _desk_users() if events else set()
	replies = _person_replies({e.lead for e in events}, events[0].creation, desk_users) if events else {}
	rows = []
	for e in events:
		try:
			reason = (json.loads(e.data or "{}") or {}).get("reason")
		except Exception:
			reason = None
		rows.append({"reason": reason, "escalated_at": e.creation, "replied_at": _first_after(replies.get(e.lead), e.creation)})
	return {**shape_escalations(rows, int(target)), "scope": "team" if team else "mine"}
