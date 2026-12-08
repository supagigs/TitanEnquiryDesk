"""Read and write APIs for the Titan Enquiry Desk SPA.

All functions are whitelisted, check the desk role on the server and, for
lead-level actions, whether the user may act on that lead.
"""

import json

import frappe
from frappe.utils import (
	add_days,
	add_to_date,
	cint,
	get_datetime,
	getdate,
	now_datetime,
	nowdate,
	time_diff_in_hours,
)

from titan_desk import zoho
from titan_desk.api import supervised_mode_active
from titan_desk.events import log_event
from titan_desk.permissions import (
	can_act_on_lead,
	is_manager,
	require_desk_user,
	require_lead_access,
	require_manager,
)

OPEN = ["New", "Contacted", "Nurture", "Qualified"]
WA = "WhatsApp Message"


# ---------------------------------------------------------------- helpers
def _has(doctype):
	return bool(frappe.db.exists("DocType", doctype))




def _leads(filters=None, fields=None, limit=200, order_by="modified desc", include_archived=False):
	"""Leads the user may see on the desk. Archived leads and (for non-admins) test leads are left out (E2, E4)."""
	from titan_desk.permissions import lead_filters
	f = fields or ["name", "lead_name", "first_name", "organization", "mobile_no", "email", "source", "status", "lead_owner",
		"lead_temperature", "titan_ai_status", "titan_product_line", "titan_spec_json", "titan_spec_completeness",
		"titan_escalation_reason", "titan_ai_summary", "titan_next_followup", "titan_last_inbound", "modified", "creation",
		"titan_is_test", "titan_archived"]
	rows = frappe.get_all("CRM Lead", filters={**lead_filters(include_archived), **(filters or {})}, fields=f, limit=limit, order_by=order_by)
	if is_manager():
		return rows
	u = frappe.session.user
	return [r for r in rows if not r.lead_owner or r.lead_owner == u]


def _spec(lead_row):
	try:
		return json.loads(lead_row.get("titan_spec_json") or "{}") or {}
	except Exception:
		return {}


def _template_fields(product_line):
	if not product_line or not frappe.db.exists("Titan Spec Template", product_line):
		return []
	return frappe.get_all("Titan Spec Field", filters={"parent": product_line, "parenttype": "Titan Spec Template"},
		fields=["fieldname", "label", "required"], order_by="ask_order asc, idx asc")


def completeness(product_line, spec):
	fields = [f for f in _template_fields(product_line) if f.required]
	if not fields:
		return 0
	have = sum(1 for f in fields if str(spec.get(f.fieldname) or "").strip())
	return round(100 * have / len(fields))


def missing_fields(product_line, spec):
	return [f.label for f in _template_fields(product_line) if f.required and not str(spec.get(f.fieldname) or "").strip()]


def _last_messages(lead_names):
	out = {}
	if not lead_names or not _has(WA):
		return out
	# G4/BR14: ignored messages are never the "last" message, so they don't make a lead look unread.
	# G10: nor are held or rejected supervised-mode messages (never sent): the customer may still be waiting.
	for m in frappe.db.sql("""select reference_name, type, message, status, creation, owner from `tabWhatsApp Message`
			where reference_doctype = 'CRM Lead' and reference_name in %(leads)s and ifnull(titan_ignored, 0) = 0
			and not (type = 'Outgoing' and ifnull(status, '') in %(not_sent)s)
			order by creation desc limit %(n)s""", {"leads": tuple(lead_names), "not_sent": (HELD, HELD_REJECTED),
			"n": len(lead_names) * 20}, as_dict=True):
		out.setdefault(m.reference_name, m)
	return out


def _settings():
	return frappe.get_single("Titan Desk Settings")


def is_flowforge_user(user=None):
	"""The FlowForge API user (Titan Desk Settings.flowforge_user): automation, never a person's send (BR13)."""
	ff = frappe.db.get_single_value("Titan Desk Settings", "flowforge_user")
	return bool(ff) and (user or frappe.session.user) == ff


def in_session_window(lead):
	last = frappe.db.get_value("CRM Lead", lead, "titan_last_inbound")
	return bool(last) and time_diff_in_hours(now_datetime(), last) < 24


# ---------------------------------------------------------------- Today
def _hot_calls(start, end):
	"""I10: calls with Hot leads whose time fell in the range and has passed (not cancelled)."""
	from titan_desk.permissions import lead_sql_conditions
	upto = min(str(end), str(now_datetime()))
	return frappe.db.sql(f"""select count(distinct e.name) from `tabEvent` e
		join `tabEvent Participants` p on p.parent = e.name and p.parenttype = 'Event' and p.reference_doctype = 'CRM Lead'
		join `tabCRM Lead` l on l.name = p.reference_docname
		where e.status != 'Cancelled' and e.subject like 'Call%%' and l.lead_temperature = 'Hot'
		and {lead_sql_conditions("l")}
		and e.starts_on between %s and %s""", (start, upto))[0][0]


def _leads_with_event(event, start, end):
	"""I10: number of distinct leads with this desk event in the range."""
	from titan_desk.permissions import lead_sql_conditions
	return frappe.db.sql(f"""select count(distinct ev.lead) from `tabTitan Desk Event` ev
		join `tabCRM Lead` l on l.name = ev.lead
		where ev.event = %s and ev.creation between %s and %s and {lead_sql_conditions("l")}""", (event, start, end))[0][0]


# Day bounds as the per-day counts always used them: "between d 00:00:00 and d 23:59:59" (the last part-second is out).
_IN_DAY = "time({col}) <= '23:59:59'"


def _week_days(week_start):
	today = getdate()
	return [getdate(add_days(week_start, i)) for i in range(7)], today


def _week_lead_counts(week_start):
	"""Leads created on each day of the week (None for days still to come), one grouped query (Today, "week")."""
	from titan_desk.permissions import lead_sql_conditions
	days, today = _week_days(week_start)
	rows = frappe.db.sql(f"""select date(creation) d, count(*) n from `tabCRM Lead`
		where creation between %s and %s and {_IN_DAY.format(col="creation")} and {lead_sql_conditions("`tabCRM Lead`")}
		group by date(creation)""", (f"{days[0]} 00:00:00", f"{days[-1]} 23:59:59"))
	by_day = {getdate(d): n for d, n in rows}
	return [{"date": str(d), "count": by_day.get(d, 0) if d <= today else None} for d in days]


def _week_hot_calls(week_start):
	"""(week total, {day: count}) of calls with Hot leads that have passed: _hot_calls for the week and for each day,
	in one grouped query."""
	from titan_desk.permissions import lead_sql_conditions
	days, _ = _week_days(week_start)
	upto = min(f"{days[-1]} 23:59:59", str(now_datetime()))
	rows = frappe.db.sql(f"""select date(e.starts_on) d, count(distinct e.name) n,
			count(distinct case when {_IN_DAY.format(col="e.starts_on")} then e.name end) n_day
		from `tabEvent` e
		join `tabEvent Participants` p on p.parent = e.name and p.parenttype = 'Event' and p.reference_doctype = 'CRM Lead'
		join `tabCRM Lead` l on l.name = p.reference_docname
		where e.status != 'Cancelled' and e.subject like 'Call%%' and l.lead_temperature = 'Hot'
		and {lead_sql_conditions("l")}
		and e.starts_on between %s and %s group by date(e.starts_on)""", (f"{days[0]} 00:00:00", upto))
	return sum(r[1] for r in rows), {getdate(r[0]): r[2] for r in rows}


def _week_leads_with_events(events, week_start):
	"""{event: (distinct leads in the week, {day: leads counted that day})} in one query (I10: one definition; the days
	add up to the week). A lead with the event on several days of the week is counted once, on the first of them, so
	the day-by-day chart always adds up to the weekly goal (found 8 Dec 2026 when a lead's events crossed midnight)."""
	from titan_desk.permissions import lead_sql_conditions
	days, _ = _week_days(week_start)
	rows = frappe.db.sql(f"""select f.event, date(f.first_at) d, count(*) n from (
			select ev.event, ev.lead, min(ev.creation) first_at
			from `tabTitan Desk Event` ev join `tabCRM Lead` l on l.name = ev.lead
			where ev.event in %(events)s and ev.creation between %(start)s and %(end)s and {lead_sql_conditions("l")}
			group by ev.event, ev.lead) f
		group by f.event, date(f.first_at)""",
		{"events": tuple(events), "start": f"{days[0]} 00:00:00", "end": f"{days[-1]} 23:59:59"})
	out = {e: [0, {}] for e in events}
	for event, d, n in rows:
		out[event][0] += n
		out[event][1][getdate(d)] = n
	return {e: tuple(v) for e, v in out.items()}


@frappe.whitelist()
def get_today():
	from titan_desk.reports import escalation_stats
	require_desk_user()
	s = _settings()
	leads = _leads({"status": ["not in", ["Converted", "Lost", "Junk"]]} if _has("CRM Lead Status") else None)
	needs = [l for l in leads if (l.titan_ai_status or "").startswith("Paused (escalated)") or l.titan_escalation_reason]
	needs.sort(key=lambda l: ({"Hot": 0, "Warm": 1}.get(l.lead_temperature, 2), l.modified))
	ai_active = [l for l in leads if l.titan_ai_status == "Active"]
	week_start = getdate(add_days(nowdate(), -getdate(nowdate()).weekday()))
	week = _week_lead_counts(week_start)
	sources = {}
	for l in leads:
		sources[l.source or "Other"] = sources.get(l.source or "Other", 0) + 1
	lines = {}
	for l in leads:
		if l.titan_product_line:
			lines[l.titan_product_line] = lines.get(l.titan_product_line, 0) + 1
	week_from = f"{week_start} 00:00:00"
	week_to = f"{add_days(week_start, 6)} 23:59:59"
	hot_total, hot_by_day = _week_hot_calls(week_start)
	ev = _week_leads_with_events(("Spec complete", "Follow-up answered"), week_start)
	goals = [
		{"label": "Hot leads called", "done": hot_total, "target": s.goal_hot_calls},
		{"label": "Specs fully captured", "done": ev["Spec complete"][0], "target": s.goal_specs_complete},
		{"label": "Follow-ups answered", "done": ev["Follow-up answered"][0], "target": s.goal_followups_answered},
	]
	# C5/BR8: the badge counts what the Approvals page shows (archived out; test leads only for admins; owner rule)
	pending = count_visible_pending_approvals()
	shown = needs[:20] + ai_active[:20]
	last = _last_messages([l.name for l in needs + ai_active])
	tpl = {line: _template_fields(line) for line in {l.titan_product_line for l in shown}}  # once per product line
	def card(l):
		spec = _spec(l)
		missing = [f.label for f in tpl[l.titan_product_line] if f.required and not str(spec.get(f.fieldname) or "").strip()]
		return {**l, "spec": spec, "missing": missing, "last": last.get(l.name)}
	daily = []
	days, today = _week_days(week_start)
	for d in days:
		if d > today:
			daily.append({"date": str(d), "hot_calls": None, "specs_complete": None, "followups_answered": None})
			continue
		daily.append({"date": str(d),
			"hot_calls": hot_by_day.get(d, 0),
			"specs_complete": ev["Spec complete"][1].get(d, 0),
			"followups_answered": ev["Follow-up answered"][1].get(d, 0)})
	return {
		"daily": daily, "automation_engine": s.automation_engine or "FlowForge",
		"date": nowdate(), "user": frappe.utils.get_fullname(), "needs": [card(l) for l in needs[:20]],
		"ai_active": [card(l) for l in ai_active[:20]], "open_count": len(leads), "hot_count": len([l for l in leads if l.lead_temperature == "Hot"]),
		"pending_approvals": pending, "week": week, "sources": sources, "lines": lines, "goals": goals,
		"response": _response_stats(), "supervised": supervised_mode_active(s), "setup": get_setup_progress(),
		"escalations": escalation_stats(week_from, week_to),
	}


def _response_stats():
	"""Median minutes from a lead's first inbound message to Titan's first outbound one, this week."""
	if not _has(WA):
		return {"median_minutes": None, "count": 0}
	from titan_desk.permissions import lead_sql_conditions
	since = add_days(nowdate(), -7)
	# G4/BR14: ignored messages are not a customer message to answer, nor a reply. G10: held or rejected (supervised
	# mode) outgoing messages were never sent, so they are not a reply either. Archived and test leads are left out.
	rows = frappe.db.sql(
		f"""select i.reference_name, min(i.creation) first_in,
			(select min(o.creation) from `tabWhatsApp Message` o where o.reference_doctype='CRM Lead' and o.reference_name=i.reference_name
				and o.type='Outgoing' and ifnull(o.titan_ignored, 0)=0 and ifnull(o.status, '') not in ('Held', 'Rejected')
				and o.creation>=min(i.creation)) first_out
		from `tabWhatsApp Message` i join `tabCRM Lead` l on l.name = i.reference_name
		where i.reference_doctype='CRM Lead' and i.type='Incoming' and ifnull(i.titan_ignored, 0)=0 and i.creation>=%s
		and {lead_sql_conditions("l")} group by i.reference_name""",
		since, as_dict=True)
	mins = sorted((get_datetime(r.first_out) - get_datetime(r.first_in)).total_seconds() / 60 for r in rows if r.first_out)
	return {"median_minutes": round(mins[len(mins) // 2], 1) if mins else None, "count": len(rows), "answered": len(mins)}


# ---------------------------------------------------------------- Inbox
@frappe.whitelist()
def get_inbox(view="Needs human", search=None, temperature=None):
	require_desk_user()
	filters = {}
	if temperature in ("Hot", "Warm", "Cold"):
		filters["lead_temperature"] = temperature
	if view == "Needs human":
		filters["titan_escalation_reason"] = ["is", "set"]
	elif view == "AI active":
		filters["titan_ai_status"] = "Active"
	leads = _leads(filters, limit=300)
	if search:
		q = search.lower()
		leads = [l for l in leads if q in (l.lead_name or "").lower() or q in (l.organization or "").lower() or q in (l.mobile_no or "")]
	last = _last_messages([l.name for l in leads])
	for l in leads:
		l.last = last.get(l.name)
	leads.sort(key=lambda l: get_datetime((l.last or {}).get("creation") or l.modified), reverse=True)
	return leads


@frappe.whitelist()
def get_conversation(lead):
	"""The open lead in the Inbox (1.1.0: D1 English + original, G1 activity, G3 files, G4 ignored, G5 context,
	C3 pending approval, B2 state-based main button)."""
	from titan_desk.permissions import is_admin
	require_lead_access(lead)
	l = frappe.get_doc("CRM Lead", lead)
	msgs = []
	if _has(WA):
		for m in frappe.get_all(WA, filters={"reference_doctype": "CRM Lead", "reference_name": lead},
				fields=["name", "type", "message", "status", "creation", "owner", "content_type", "attach", "use_template", "template",
					"titan_ignored", "titan_ignore_reason", "titan_by_person"], order_by="creation asc"):
			msgs.append({"name": m.name, "channel": "WhatsApp", "out": m.type == "Outgoing",
				"text": m.message or (m.template and f"[Template: {m.template}]") or "",
				"status": m.status, "at": m.creation, "by": frappe.utils.get_fullname(m.owner) if m.type == "Outgoing" else None,
				"by_person": bool(m.titan_by_person), "attach": m.attach, "content_type": m.content_type or "text",
				"caption": (m.message or None) if m.attach else None, "ignored": bool(m.titan_ignored),
				"ignore_reason": m.titan_ignore_reason, "held": m.status == HELD})
	for c in frappe.get_all("Communication", filters={"reference_doctype": "CRM Lead", "reference_name": lead, "communication_medium": "Email"},
			fields=["name", "subject", "content", "sent_or_received", "creation", "sender_full_name", "owner"], order_by="creation asc"):
		msgs.append({"name": c.name, "channel": "Email", "out": c.sent_or_received == "Sent", "text": frappe.utils.strip_html(c.content or "")[:2000],
			"subject": c.subject, "at": c.creation,
			# a sent email shows who sent it from the desk, not the email account's name
			"by": frappe.utils.get_fullname(c.owner) if c.sent_or_received == "Sent" and c.owner not in ("Guest", "Administrator") else c.sender_full_name,
			"by_person": None, "attach": None, "content_type": "text",
			"caption": None, "ignored": False, "ignore_reason": None, "held": False})
	msgs.sort(key=lambda m: get_datetime(m["at"]))
	spec = _spec(l.as_dict())
	try:
		original = json.loads(l.get("titan_spec_original_json") or "{}") or {}
	except (TypeError, ValueError):
		original = {}
	if not isinstance(original, dict):
		original = {}
	tmpl = _template_fields(l.titan_product_line)
	escalated = bool(l.titan_escalation_reason) or (l.titan_ai_status or "").startswith("Paused (escalated)")
	archived = bool(cint(l.get("titan_archived")))
	primary = "Mark handled" if escalated else ("Pause AI" if l.titan_ai_status == "Active" else "Resume AI")
	# BR10: archived leads get no AI action until restored; a Stopped AI (Lost, Converted) isn't switched on by default.
	stopped = l.titan_ai_status == "Stopped" or l.status in CLOSED_STAGES
	if archived:
		primary = None
	pending = frappe.get_all("Titan Reply Approval", filters={"lead": lead, "status": "Pending"}, pluck="name", order_by="creation desc", limit=1)
	return {
		"lead": {k: l.get(k) for k in ["name", "lead_name", "organization", "mobile_no", "email", "source", "status", "lead_owner", "lead_temperature",
			"titan_ai_status", "titan_product_line", "titan_escalation_reason", "titan_ai_summary", "titan_next_followup", "titan_zoho_id",
			"titan_enquiry_message", "titan_source_ref", "titan_summary_original", "titan_enquiry_original", "titan_spec_completeness",
			"titan_is_test", "titan_archived"]},
		"spec": [{"fieldname": f.fieldname, "label": f.label, "required": f.required, "value": spec.get(f.fieldname),
			"original": original.get(f.fieldname)} for f in tmpl],
		"completeness": cint(l.titan_spec_completeness),
		"messages": msgs, "in_window": in_session_window(lead),
		"templates": frappe.get_all("WhatsApp Templates", filters={"status": "APPROVED"}, pluck="name") if _has("WhatsApp Templates") else [],
		"product_lines": frappe.get_all("Titan Spec Template", filters={"enabled": 1}, pluck="name"),
		"can_act": can_act_on_lead(l.lead_owner),
		"pending_approval": _approval_row(frappe.get_doc("Titan Reply Approval", pending[0])) if pending else None,
		"events": _lead_events(lead),
		"state": {"escalated": escalated, "primary": primary, "keep_ai_default": not (escalated or archived or stopped),
			"archived": archived,
			"reason": l.titan_escalation_reason, "summary": l.titan_ai_summary, "summary_original": l.get("titan_summary_original")},
		"can_archive": is_manager(), "is_admin": is_admin(),
	}


# G1: when one action logs several events (e.g. Field changed + AI paused), the activity list shows one row named
# after the most meaningful of them; lower index = more meaningful. Unlisted events rank after these, Field changed last.
EVENT_RANK = ["Archived", "Restored", "Test lead reset", "Escalated", "Escalation ended", "Reply held", "Reply rejected",
	"Approval decided", "Taken over", "Call booked", "AI paused", "AI resumed", "Message ignored", "Message un-ignored",
	"Assigned", "Spec complete", "Follow-up answered", "Message out", "Message in"]
SAME_ACTION_SECONDS = 2


def _event_rank(event):
	if event == "Field changed":
		return len(EVENT_RANK) + 1
	return EVENT_RANK.index(event) if event in EVENT_RANK else len(EVENT_RANK)


def _lead_events(lead, limit=50):
	"""G1: the lead's activity list, newest first. Events from one action (same user, within SAME_ACTION_SECONDS)
	are one row: the most meaningful event's label, with every field change of the action in "changes"
	([{label, old_value, new_value}]); a lone event has no "changes"."""
	from titan_desk.events import AUDITED_FIELDS
	rows = []
	for e in frappe.get_all("Titan Desk Event", filters={"lead": lead}, fields=["event", "creation", "user", "actor", "field", "old_value",
			"new_value", "data"], order_by="creation desc, name desc", limit=limit * 4):
		try:
			data = json.loads(e.data or "{}") or {}
		except (TypeError, ValueError):
			data = {}
		rows.append({"event": e.event, "at": e.creation, "user": e.user, "actor": e.actor, "field": e.field,
			"label": data.get("label") or AUDITED_FIELDS.get(e.field), "old_value": e.old_value, "new_value": e.new_value,
			"how": data.get("how")})
	groups = []
	for r in rows:
		g = groups[-1] if groups else None
		if g and g[0]["user"] == r["user"] and (get_datetime(g[0]["at"]) - get_datetime(r["at"])).total_seconds() <= SAME_ACTION_SECONDS:
			g.append(r)
		else:
			groups.append([r])
	names = {}
	out = []
	for g in groups[:limit]:
		main = min(g, key=lambda r: _event_rank(r["event"]))  # first (newest) of the best rank
		if main["user"] and main["user"] not in names:
			names[main["user"]] = frappe.utils.get_fullname(main["user"])
		row = {"event": main["event"], "at": g[0]["at"], "by": names.get(main["user"]) if main["user"] else None, "actor": main["actor"],
			"field": main["field"], "label": main["label"], "old_value": main["old_value"], "new_value": main["new_value"],
			"how": main["how"] or next((r["how"] for r in g if r["how"]), None)}
		changes = [{"label": r["label"] or r["field"], "old_value": r["old_value"], "new_value": r["new_value"]}
			for r in reversed(g) if r["event"] == "Field changed"]  # oldest first, as they happened
		if len(g) > 1 and changes:
			row["changes"] = changes
		out.append(row)
	return out


@frappe.whitelist(methods=["POST"])
def update_spec(lead, product_line=None, values=None):
	"""Save the requirement sheet. product_line: None (not given) keeps it; "" clears it; a name sets it.
	The product line is written through set_lead, so its change is logged with old and new value (G1, BR17)."""
	from titan_desk.events import set_lead
	require_lead_access(lead)
	cur = frappe.db.get_value("CRM Lead", lead, ["titan_spec_json", "titan_product_line", "titan_spec_completeness"], as_dict=True)
	spec = _spec(cur)
	if isinstance(values, str):
		values = json.loads(values or "{}")
	spec.update({k: v for k, v in (values or {}).items() if k})
	if product_line is None:
		product_line = cur.titan_product_line
	product_line = (product_line or "").strip() or None
	if product_line and not frappe.db.exists("Titan Spec Template", product_line):
		frappe.throw("Unknown product line.")
	old_pct = cur.titan_spec_completeness
	new_pct = completeness(product_line, spec)
	set_lead(lead, {"titan_product_line": product_line, "titan_spec_json": json.dumps(spec),
		"titan_spec_completeness": new_pct}, how="Requirement sheet")
	from titan_desk.events import mark_spec_complete
	mark_spec_complete(lead, old_pct, new_pct)
	zoho.push_lead(lead)
	return get_conversation(lead)


def _wa_mode():
	return _settings().whatsapp_mode or "Simulated"


SIMULATED = "Simulated"
HELD = "Held"  # supervised mode: an automated message waiting for approval (overrides.TitanWhatsAppMessage)


def _meta_error():
	"""Meta's error JSON from the last integration request frappe_whatsapp made, if any."""
	req = getattr(frappe.flags, "integration_request", None)
	try:
		return (req.json() or {}).get("error") or {}
	except Exception:
		return {}


def _raise_send_error(doc, exc):
	"""Log a failed Live send with Meta's details (never the token) and show a clear message."""
	err = _meta_error()
	account = doc.get("whatsapp_account")
	phone_id = frappe.db.get_value("WhatsApp Account", account, "phone_id") if account else None
	details = {
		"lead": doc.reference_name, "to": doc.to, "whatsapp_account": account, "phone_id": phone_id,
		"content_type": doc.content_type, "template": doc.template, "user": frappe.session.user,
		"meta_code": err.get("code"), "meta_subcode": err.get("error_subcode"), "meta_type": err.get("type"),
		"meta_message": err.get("message"), "meta_user_message": err.get("error_user_msg"), "fbtrace_id": err.get("fbtrace_id"),
		"exception": str(exc)[:500],
	}
	log = frappe.log_error(title="Titan Desk: WhatsApp send failed", message=json.dumps(details, indent=1, default=str),
		reference_doctype="CRM Lead", reference_name=doc.reference_name)
	event = {"failed": True, "error_log": log.name, "meta_code": err.get("code")}
	log_event("Message out", doc.reference_name, event)
	# decide_approval catches the throw below and rolls back to its savepoint, which takes these writes too: keep what
	# is needed to write them again there, so "Details saved in Error Log …" stays true (_restore_send_error).
	frappe.flags.titan_send_error = {"log": log.as_dict(convert_dates_to_str=True), "lead": doc.reference_name, "event": event}
	code = f" (Meta error {err['code']})" if err.get("code") else ""
	reason = err.get("message") or str(exc)
	frappe.throw(f"WhatsApp did not send{code}: {reason}. Account: {account or 'default'}. Details saved in Error Log {log.name}.",
		title="WhatsApp send failed")


def _restore_send_error():
	"""Write back the Error Log and the failed "Message out" event of the last _raise_send_error after a rollback.
	Returns the Error Log name, or None when there is nothing to restore."""
	info = frappe.flags.pop("titan_send_error", None)
	if not info:
		return None
	log = info["log"]
	try:
		if not frappe.db.exists("Error Log", log.get("name")):
			frappe.get_doc({**log, "doctype": "Error Log"}).db_insert()
	except Exception:
		log = frappe.log_error(title=log.get("method"), message=log.get("error"), reference_doctype="CRM Lead",
			reference_name=info.get("lead")).as_dict()
		info["event"]["error_log"] = log.get("name")
	lead = info.get("lead")
	if lead and frappe.db.exists("CRM Lead", lead):
		log_event("Message out", lead, info["event"])
	return log.get("name")


def _insert_whatsapp(lead, text=None, template=None, incoming=False, body_param=None, by_person=False, purpose=None, source=None):
	"""Create a WhatsApp Message for a lead through the normal insert path (1.1.0, E1, BR12): every event fires,
	and in Simulated mode only the call to Meta is skipped (overrides.TitanWhatsAppMessage).
	by_person: sent by a person in the desk or by an approval; supervised mode never holds it (G10, BR13).
	body_param: the filled template placeholders (JSON, see wa_templates.resolve)."""
	if not _has(WA):
		frappe.throw("The WhatsApp app is not installed on this site.")
	l = frappe.db.get_value("CRM Lead", lead, ["mobile_no", "lead_name", "organization", "titan_country"], as_dict=True)
	if not l.mobile_no:
		frappe.throw("This lead has no mobile number.")
	if not incoming:
		from titan_desk.phone import checked_whatsapp_number, lead_country
		number = checked_whatsapp_number(l.mobile_no, lead_country(l))
		if number != l.mobile_no:
			frappe.db.set_value("CRM Lead", lead, "mobile_no", number, update_modified=False)
			l.mobile_no = number
	doc = frappe.get_doc({"doctype": WA, "type": "Incoming" if incoming else "Outgoing", "to": None if incoming else l.mobile_no,
		"from": l.mobile_no if incoming else None, "message": text, "content_type": "text",
		"reference_doctype": "CRM Lead", "reference_name": lead, "message_type": "Template" if template else "Manual",
		"use_template": 1 if template else 0, "template": template, "body_param": body_param})
	# Keep the message on this lead (the CRM app would re-link it to the newest lead with the same number).
	doc.flags.titan_reference = ("CRM Lead", lead)
	# BR13: only this in-process flag makes a send "a person's" (overrides.TitanWhatsAppMessage ignores the field's
	# value from clients). The FlowForge API user is automation, not a person, even through send_reply.
	doc.flags.titan_by_person = bool(by_person and not incoming and not is_flowforge_user())
	if purpose:
		doc.flags.titan_purpose = purpose
	if source:
		doc.flags.titan_source = source
	s = _settings()
	simulated = _wa_mode() == SIMULATED
	if incoming:
		# Only simulate_incoming creates incoming messages here: Simulated mode, placeholder account (E1).
		doc.status = "received"
		doc.message_id = f"sim-{frappe.generate_hash(length=10)}"
		if s.simulated_whatsapp_account:
			doc.whatsapp_account = s.simulated_whatsapp_account
	else:
		account = s.whatsapp_account or (s.simulated_whatsapp_account if simulated else None)
		if account:
			doc.whatsapp_account = account
	if simulated or incoming:
		doc.insert(ignore_permissions=True)
	else:
		try:
			doc.insert(ignore_permissions=True)
		except Exception as e:
			if frappe.flags.get("titan_wa_accepted") is doc:
				raise  # Meta took the message; a later step failed (not a failed send)
			_raise_send_error(doc, e)
	return doc.name


def _email_lead(lead, email, subject, text):
	"""Email the lead as a sent Communication linked to it (review, 8 Dec 2026), so the Inbox (get_conversation) and
	FlowForge (get_history) show Titan's own email replies; the email is queued as before (Email Queue, not sent now).
	From is what frappe.sendmail used: the outgoing account for CRM Lead (else the default one), "Account name <address>";
	no account raises the same OutgoingEmailError. The internal _make is used, not make(): make() adds a System User and
	CRM Lead "email" permission check that would newly refuse callers already checked here (require_lead_access /
	approval access), e.g. Titan Desk Admin (email off in its Custom DocPerm), the role the FlowForge API user holds."""
	from frappe.core.doctype.communication.email import _make
	from frappe.email.doctype.email_account.email_account import EmailAccount
	account = EmailAccount.find_outgoing(match_by_doctype="CRM Lead", _raise_error=True)
	return _make(doctype="CRM Lead", name=lead, recipients=[email], subject=subject, content=text,
		sender=account.default_sender, communication_medium="Email", sent_or_received="Sent", send_email=1, now=False,
		add_signature=False)


@frappe.whitelist(methods=["POST"])
def send_reply(lead, text=None, channel="WhatsApp", template=None, subject=None, keep_ai=None):
	"""A person's reply from the Inbox. keep_ai (B4, BR4): truthy keeps (or makes) the AI Active and ends an
	escalation; falsy (or not given, as before 1.1.0) puts the AI on hold ("Paused (human)")."""
	from titan_desk.escalation import end_escalation
	from titan_desk.events import set_lead
	require_lead_access(lead)
	keep = _truthy(keep_ai)
	cur = _ai_state(lead)
	if keep:
		_refuse_if_archived(cur)
	text = (text or "").strip()
	if channel == "Email":
		if not text:
			frappe.throw("Write a message first.")
		email = frappe.db.get_value("CRM Lead", lead, "email")
		if not email:
			frappe.throw("This lead has no email address.")
		_email_lead(lead, email, subject or "Your enquiry with Titan Steel & Engineers", text)
	else:
		if not template and not in_session_window(lead):
			frappe.throw("More than 24 hours since the customer's last message: WhatsApp only allows an approved template now.")
		if template:
			from titan_desk.wa_templates import resolve
			t = resolve(lead, template=template)
			if t["blocked"]:
				frappe.throw(t["blocked"], title="Template can't be sent")
			_insert_whatsapp(lead, text=t["preview"], template=template, body_param=t["body_param"], by_person=True)
		else:
			if not text:
				frappe.throw("Write a message first.")
			_insert_whatsapp(lead, text=text, by_person=True)
	owner = frappe.db.get_value("CRM Lead", lead, "lead_owner")
	if not owner:
		frappe.db.set_value("CRM Lead", lead, "lead_owner", frappe.session.user)
	if keep:
		end_escalation(lead, "Reply with AI kept")
	elif not cint(cur.titan_archived) and cur.titan_ai_status != "Stopped":
		# A Stopped AI (archived, Lost, Converted) stays Stopped: "on hold" would be a step towards switching it on (BR10).
		set_lead(lead, {"titan_ai_status": "Paused (human)"}, how="Manual reply")
	zoho.push_lead(lead)
	return get_conversation(lead)


ARCHIVED_REFUSAL = "Restore the lead first."
CLOSED_STAGES = ("Lost", "Junk", "Converted")


def _ai_state(lead):
	return frappe.db.get_value("CRM Lead", lead, ["titan_archived", "titan_ai_status", "titan_escalation_reason", "status"],
		as_dict=True) or frappe._dict()


def _refuse_if_archived(cur):
	"""BR10: an archived lead's AI is never switched back on (nor its hold changed) until it is restored."""
	if cint(cur.get("titan_archived")):
		frappe.throw(ARCHIVED_REFUSAL, title="This lead is archived")


def _truthy(v):
	if isinstance(v, str):
		return v.strip().lower() in ("1", "true", "yes", "on")
	return bool(v)


@frappe.whitelist(methods=["POST"])
def resolve_escalation(lead):
	"""Mark handled (B2, BR3): clears the reason and sets the AI to Active."""
	from titan_desk.escalation import end_escalation
	require_lead_access(lead)
	cur = _ai_state(lead)
	_refuse_if_archived(cur)
	# A Stopped AI (Lost, Converted) stays Stopped; switching it on is Resume AI's explicit choice (BR10).
	end_escalation(lead, "Mark handled", ai_status=None if cur.titan_ai_status == "Stopped" else "Active")
	zoho.push_lead(lead)
	return get_conversation(lead)


@frappe.whitelist(methods=["POST"])
def resume_ai(lead):
	"""Resume AI (B2, BR3): ends any escalation and sets the AI to Active."""
	from titan_desk.escalation import end_escalation
	require_lead_access(lead)
	_refuse_if_archived(_ai_state(lead))
	end_escalation(lead, "Resume AI")
	zoho.push_lead(lead)
	return get_conversation(lead)


@frappe.whitelist(methods=["POST"])
def pause_ai(lead):
	"""Pause AI (B2): a person's hold ("Paused"); the escalation, if any, stays."""
	from titan_desk.events import set_lead
	require_lead_access(lead)
	# Allowed on an archived lead (owner, 7 Dec 2026): a hold never switches the AI on.
	if frappe.db.get_value("CRM Lead", lead, "titan_ai_status") != "Paused":
		set_lead(lead, {"titan_ai_status": "Paused"}, how="Pause AI")
		log_event("AI paused", lead, {"how": "Pause AI"})
	zoho.push_lead(lead)
	return get_conversation(lead)


@frappe.whitelist(methods=["POST"])
def simulate_incoming(lead, text):
	"""Testing aid while Meta is not verified: record a customer message (Simulated mode, managers only).
	Saved through the normal insert (E1), so escalation rules and FlowForge triggers run as for a real message."""
	require_manager()
	if _wa_mode() != "Simulated":
		frappe.throw("Only available in Simulated WhatsApp mode.")
	require_lead_access(lead)
	_insert_whatsapp(lead, text=text, incoming=True)
	return get_conversation(lead)


# ---------------------------------------------------------------- Pipeline
def _last_incoming(lead_names):
	"""Each lead's last customer message that wasn't ignored (G2, G4): {lead: {at, text}}."""
	if not lead_names or not _has(WA):
		return {}
	rows = frappe.db.sql("""select m.reference_name, m.message, m.creation from `tabWhatsApp Message` m
		join (select reference_name, max(creation) c from `tabWhatsApp Message`
			where reference_doctype='CRM Lead' and type='Incoming' and ifnull(titan_ignored, 0)=0 and reference_name in %(names)s
			group by reference_name) x on x.reference_name = m.reference_name and x.c = m.creation
		where m.reference_doctype='CRM Lead' and m.type='Incoming' and ifnull(m.titan_ignored, 0)=0""", {"names": tuple(lead_names)}, as_dict=True)
	return {r.reference_name: {"at": r.creation, "text": (r.message or "")[:200]} for r in rows}


@frappe.whitelist()
def get_pipeline(temperature=None, ai_status=None, escalated=None, owner=None, product_line=None, archived=0):
	"""G2/E4: board of leads by stage with filters. archived=1 lists archived leads only."""
	require_desk_user()
	statuses = frappe.get_all("CRM Lead Status", fields=["name", "position"], order_by="position asc") if _has("CRM Lead Status") else []
	filters = {}
	if temperature:
		filters["lead_temperature"] = temperature
	if ai_status:
		filters["titan_ai_status"] = ai_status
	if escalated not in (None, ""):
		filters["titan_escalation_reason"] = ["is", "set"] if cint(escalated) else ["is", "not set"]
	if owner:
		filters["lead_owner"] = ["is", "not set"] if owner == "unassigned" else owner
	if product_line:
		filters["titan_product_line"] = product_line
	if cint(archived):
		filters["titan_archived"] = 1
	leads = _leads(filters, limit=500, include_archived=bool(cint(archived)))
	last_in = _last_incoming([l.name for l in leads])
	names = {}
	for l in leads:
		l.spec_pct = l.titan_spec_completeness or 0
		l.last_in = last_in.get(l.name)
		if l.lead_owner and l.lead_owner not in names:
			names[l.lead_owner] = frappe.utils.get_fullname(l.lead_owner)
		l.owner_name = names.get(l.lead_owner) if l.lead_owner else None
	return {"stages": [s.name for s in statuses], "leads": leads, "owners": get_desk_users(),
		"product_lines": frappe.get_all("Titan Spec Template", filters={"enabled": 1}, pluck="name", order_by="name asc")}


@frappe.whitelist(methods=["POST"])
def move_stage(lead, status):
	require_lead_access(lead)
	if not frappe.db.exists("CRM Lead Status", status):
		frappe.throw("Unknown stage.")
	doc = frappe.get_doc("CRM Lead", lead)
	doc.status = status
	if status in ("Lost", "Junk", "Converted"):
		doc.titan_ai_status = "Stopped"
	doc.flags.titan_how = "Moved on the Pipeline"
	doc.save(ignore_permissions=True)  # on_lead_update logs the stage (and AI status) change with old and new (G1)
	zoho.push_lead(lead)
	return {"name": lead, "status": status}


# ---------------------------------------------------------------- Calendar
@frappe.whitelist()
def get_calendar(start, end):
	from titan_desk.permissions import lead_sql_conditions
	require_desk_user()
	start, end = f"{getdate(start)} 00:00:00", f"{getdate(end)} 23:59:59"
	ev = frappe.db.sql(
		f"""select e.name, e.subject, e.starts_on, e.ends_on, e.all_day, e.owner, ep.reference_docname lead
		from `tabEvent` e join `tabEvent Participants` ep on ep.parent=e.name and ep.reference_doctype='CRM Lead'
		join `tabCRM Lead` l on l.name = ep.reference_docname
		where e.starts_on between %s and %s and e.status!='Cancelled' and {lead_sql_conditions("l")}""", (start, end), as_dict=True)
	events = [{"id": e.name, "title": e.subject, "start": e.starts_on, "end": e.ends_on, "all_day": e.all_day, "kind": "call", "lead": e.lead} for e in ev]
	for l in _leads({"titan_next_followup": ["between", [start, end]], "titan_ai_status": "Active"}):
		events.append({"id": f"fu-{l.name}", "title": f"Follow-up: {l.organization or l.lead_name}", "start": l.titan_next_followup, "kind": "followup", "lead": l.name})
	booked = {e.lead for e in ev}
	to_schedule = [{"lead": l.name, "title": f"Call {l.organization or l.lead_name}", "reason": l.titan_escalation_reason}
		for l in _leads({"titan_escalation_reason": ["is", "set"]}) if l.name not in booked]
	return {"events": events, "to_schedule": to_schedule}


@frappe.whitelist(methods=["POST"])
def book_call(lead, start, minutes=30):
	require_lead_access(lead)
	# Allowed on an archived lead (owner, 7 Dec 2026): the lead stays archived; "Paused (call booked)" never switches the AI on.
	start = get_datetime(start)
	end = add_to_date(start, minutes=cint(minutes) or 30)
	clash = frappe.db.sql("""select e.name from `tabEvent` e where e.owner=%s and e.status!='Cancelled' and e.starts_on < %s and e.ends_on > %s""",
		(frappe.session.user, end, start))
	org = frappe.db.get_value("CRM Lead", lead, "organization") or frappe.db.get_value("CRM Lead", lead, "lead_name")
	ev = frappe.get_doc({"doctype": "Event", "subject": f"Call {org}", "starts_on": start, "ends_on": end, "event_type": "Private",
		"event_participants": [{"reference_doctype": "CRM Lead", "reference_docname": lead}]}).insert(ignore_permissions=True)
	from titan_desk.escalation import assign_internal as assign
	if not frappe.db.exists("ToDo", {"reference_type": "CRM Lead", "reference_name": lead, "allocated_to": frappe.session.user, "status": "Open"}):
		assign({"doctype": "CRM Lead", "name": lead, "assign_to": [frappe.session.user], "description": f"Call {org} at {start}", "date": getdate(start)})
	from titan_desk.events import set_lead
	set_lead(lead, {"titan_ai_status": "Paused (call booked)", "lead_owner": frappe.db.get_value("CRM Lead", lead, "lead_owner") or frappe.session.user},
		how="Call booked")
	log_event("Call booked", lead, {"event": ev.name, "start": start})
	zoho.push_lead(lead)
	return {"event": ev.name, "clash": bool(clash)}


@frappe.whitelist(methods=["POST"])
def cancel_call(event):
	require_desk_user()
	ev = frappe.get_doc("Event", event)
	if ev.owner != frappe.session.user and not is_manager():
		frappe.throw("You can only cancel your own calls.", frappe.PermissionError)
	ev.status = "Cancelled"
	ev.save(ignore_permissions=True)
	return True


# ---------------------------------------------------------------- Approvals (1.1.0: B1, C1-C5, G10)
APPROVAL = "Titan Reply Approval"
HELD_REJECTED = "Rejected"  # status of a held supervised-mode message whose approval was rejected (never sent)


def _approval_options(doc):
	"""Up to three options (C2); a single-draft approval is one "Standard" option."""
	opts = [{"label": o.label, "text": o.text} for o in doc.get("options") or [] if (o.text or "").strip()]
	if not opts and (doc.draft or "").strip():
		opts = [{"label": "Standard", "text": doc.draft}]
	return opts


def _snippet_row(r):
	return {"out": r.type == "Outgoing", "text": r.message or (r.template and f"[Template: {r.template}]") or "", "at": r.creation}


def _snippets(leads, n=3):
	"""_snippet for many leads in one query: {lead: [last n messages, oldest first]}."""
	if not leads or not _has(WA):
		return {}
	rows = frappe.db.sql("""select reference_name, type, message, template, creation from (
			select reference_name, type, message, template, creation,
				row_number() over (partition by reference_name order by creation desc) rn
			from `tabWhatsApp Message`
			where reference_doctype = 'CRM Lead' and reference_name in %(leads)s and ifnull(status, '') not in %(skip)s) x
		where rn <= %(n)s order by creation desc""", {"leads": tuple(leads), "skip": (HELD, HELD_REJECTED), "n": n}, as_dict=True)
	out = {}
	for r in rows:
		out.setdefault(r.reference_name, []).append(_snippet_row(r))
	return {k: list(reversed(v)) for k, v in out.items()}


def _snippet(lead, n=3):
	if not _has(WA):
		return []
	rows = frappe.get_all(WA, filters={"reference_doctype": "CRM Lead", "reference_name": lead, "status": ["not in", [HELD, HELD_REJECTED]]},
		fields=["type", "message", "template", "creation"], order_by="creation desc", limit=n)
	return [_snippet_row(r) for r in reversed(rows)]


def _approval_context(lead_rows, held_messages=None):
	"""What every row of a list of approvals needs, read once per request (get_approvals): Titan Desk Settings, the
	template purposes, each lead's 24-hour window (from titan_last_inbound in lead_rows) and its last messages.
	held_messages: held messages of approvals with no lead, whose number ("to") is read once."""
	from titan_desk.wa_templates import purpose_rows
	settings = _settings()
	now = now_datetime()
	held_to = {}
	if held_messages and _has(WA):
		held_to = dict(frappe.get_all(WA, filters={"name": ["in", list(held_messages)]}, fields=["name", "to"], as_list=True))
	return frappe._dict(settings=settings, rows=purpose_rows(settings), templates={},
		in_window={name: bool(r.get("titan_last_inbound")) and time_diff_in_hours(now, r.titan_last_inbound) < 24
			for name, r in lead_rows.items()},
		snippets=_snippets(list(lead_rows)), held_to=held_to)


# ---------------------------------------------------------------- approvals of held messages with no lead (BR13)
def _number_variants(number):
	"""The ways frappe_whatsapp stores one number: as given, digits only (webhook "from") and +digits."""
	import re
	digits = re.sub(r"\D", "", str(number or ""))
	if not digits:
		return []
	return list(dict.fromkeys([str(number).strip(), digits, "+" + digits]))


def _number_in_window(number):
	"""WhatsApp's 24-hour window for a number with no lead: frappe_whatsapp's last incoming message from that number."""
	v = _number_variants(number)
	if not v or not _has(WA):
		return False
	last = frappe.db.get_value(WA, {"type": "Incoming", "from": ["in", v]}, "creation", order_by="creation desc")
	return bool(last) and time_diff_in_hours(now_datetime(), last) < 24


def _number_snippet(number, n=3):
	"""Last n messages to or from a number (no lead), oldest first; held and rejected ones were never sent."""
	v = _number_variants(number)
	if not v or not _has(WA):
		return []
	rows = frappe.db.sql("""select type, message, template, creation from `tabWhatsApp Message`
		where (`from` in %(v)s or `to` in %(v)s) and ifnull(status, '') not in %(skip)s
		order by creation desc limit %(n)s""", {"v": tuple(v), "skip": (HELD, HELD_REJECTED), "n": n}, as_dict=True)
	return [_snippet_row(r) for r in reversed(rows)]


def _no_lead_held(doc):
	"""An approval of a supervised-mode held message that has no lead (sent from a CRM Deal or Contact, or its lead
	was deleted)."""
	return not doc.get("lead") and bool(doc.get("held_message"))


def _no_lead_visible(row, test_only=False, user=None):
	"""No-lead held approvals: managers and admins only; ones flagged test (lead deleted) only for admins (BR9)."""
	from titan_desk.permissions import is_admin
	if not _no_lead_held(row) or not is_manager(user):
		return False
	if test_only:
		return bool(cint(row.get("is_test"))) and is_admin(user)
	return not cint(row.get("is_test")) or is_admin(user)


def _approval_row(doc, lead_row=None, ctx=None):
	"""One approval (= one customer message, BR5) as the Approvals page and the Inbox card show it.
	ctx: _approval_context() when building many rows (same output, fewer queries)."""
	from titan_desk.wa_templates import resolve
	lead_row = lead_row or (frappe.db.get_value("CRM Lead", doc.lead, ["organization", "lead_name"], as_dict=True) if doc.lead else None) or {}
	no_lead = _no_lead_held(doc)
	to = None
	if no_lead:
		to = ctx.held_to.get(doc.held_message) if ctx and doc.held_message in ctx.held_to else frappe.db.get_value(WA, doc.held_message, "to")
	if no_lead:
		in_window = _number_in_window(to)
	elif not doc.lead:
		in_window = False
	elif ctx and doc.lead in ctx.in_window:
		in_window = ctx.in_window[doc.lead]
	else:
		in_window = in_session_window(doc.lead)
	options = _approval_options(doc)
	tpl, blocked = None, None
	notification = doc.get("notification") if doc.get("held_message") else None
	if notification:
		# A held WhatsApp Notification send (owner, 7 Dec 2026): it is sent as its own template, as the notification
		# built it, inside or outside the 24-hour window. No options to pick, no template to choose.
		options = []
		info = _template_info_cached(doc.template, ctx)
		tpl = {"name": doc.template, "purpose": doc.purpose, "approved": bool(info.get("approved")), "status": info.get("status"),
			"preview": doc.sent_text if doc.status == "Sent" and doc.sent_text else doc.draft}
	elif doc.status == "Pending" and doc.channel == "WhatsApp" and (doc.lead or no_lead) and (not in_window or not options):
		r = resolve(doc.lead, purpose=doc.purpose, template=doc.template, rows=ctx.rows if ctx else None,
			settings=ctx.settings if ctx else None, no_lead=no_lead)
		blocked = r["blocked"]
		if r["name"]:
			tpl = {"name": r["name"], "purpose": r["purpose"], "approved": r["approved"], "status": r["status"], "preview": r["preview"]}
	elif doc.template:
		info = _template_info_cached(doc.template, ctx)
		tpl = {"name": doc.template, "purpose": doc.purpose, "approved": bool(info.get("approved")), "status": info.get("status"),
			"preview": doc.sent_text}
	return {
		"name": doc.name, "lead": doc.lead, "lead_name": doc.lead_name, "organization": lead_row.get("organization"),
		"channel": doc.channel, "status": doc.status, "purpose": doc.purpose or "Reply", "contains_price": cint(doc.contains_price),
		"is_test": cint(doc.is_test), "source": doc.source, "creation": doc.creation, "draft": doc.draft, "options": options,
		"snippet": ((ctx.snippets.get(doc.lead, []) if ctx else _snippet(doc.lead)) if doc.lead else _number_snippet(to) if no_lead else []),
		"in_window": in_window, "template": tpl, "blocked": blocked, "to": to,
		"decided_by": doc.decided_by, "decided_on": doc.decided_on, "reject_reason": doc.reject_reason,
		"chosen_option": doc.chosen_option, "edited": cint(doc.edited), "sent_text": doc.sent_text, "sent_message": doc.sent_message,
		"held": bool(doc.held_message), "held_message": doc.held_message, "flowforge_run_id": doc.flowforge_run_id,
		"notification": notification,
	}


def _template_info_cached(template, ctx=None):
	"""wa_templates.template_info, read once per template per request when building many rows (ctx)."""
	from titan_desk.wa_templates import template_info
	if not template:
		return {}
	if ctx is None:
		return template_info(template) or {}
	if template not in ctx.templates:
		ctx.templates[template] = template_info(template) or {}
	return ctx.templates[template]


def _visible_approval_leads(lead_names, test_only=False):
	"""Leads whose approvals this user may see: lead_filters (archived out, test leads only for admins, C5/E2/E4)
	and the usual owner rule."""
	from titan_desk.permissions import lead_filters
	if not lead_names:
		return {}
	f = {**lead_filters(), "name": ["in", list(lead_names)]}
	if test_only:
		f["titan_is_test"] = 1
	rows = frappe.get_all("CRM Lead", filters=f, fields=["name", "lead_owner", "organization", "lead_name", "titan_last_inbound"],
		limit=len(lead_names))
	return {r.name: r for r in rows if can_act_on_lead(r.lead_owner)}


def count_visible_pending_approvals():
	"""Pending approvals this user would see on the Approvals page: exactly get_approvals' visibility (lead_filters:
	archived out, test leads only for admins; sales users: their own and unassigned leads). For the badge (BR8, C5)."""
	from titan_desk.permissions import lead_sql_conditions
	cond, params = lead_sql_conditions("l"), {}
	if not is_manager():
		cond += " and (ifnull(l.lead_owner, '') = '' or l.lead_owner = %(user)s)"
		params["user"] = frappe.session.user
	n = frappe.db.sql(f"""select count(*) from `tabTitan Reply Approval` a join `tabCRM Lead` l on l.name = a.lead
		where a.status = 'Pending' and {cond}""", params)[0][0]
	if is_manager():
		# BR13: held messages with no lead (managers and admins; test ones admins only), as get_approvals lists them
		from titan_desk.permissions import is_admin
		n += frappe.db.sql(f"""select count(*) from `tabTitan Reply Approval` a where a.status = 'Pending'
			and ifnull(a.lead, '') = '' and ifnull(a.held_message, '') != ''
			{"" if is_admin() else "and ifnull(a.is_test, 0) = 0"}""")[0][0]
	return n


@frappe.whitelist()
def get_approvals(status="Pending", filter=None):
	"""filter: None/"all", "outside" (outside the 24-hour window) or "test" (test leads, admins only)."""
	from titan_desk.permissions import is_admin
	require_desk_user()
	if filter == "test" and not is_admin():
		frappe.throw("Only a Titan Desk Admin can see test leads.", frappe.PermissionError)
	f = {}
	if status and status != "All":
		f["status"] = status
	# Approvals of a lead, and (BR13) of a held message with no lead. One query for the rows, one for their options.
	rows = frappe.get_all(APPROVAL, filters=f, or_filters=[["lead", "is", "set"], ["held_message", "is", "set"]],
		fields=APPROVAL_ROW_FIELDS, order_by="creation desc", limit=300)
	test_only = filter == "test"
	leads = _visible_approval_leads({r.lead for r in rows if r.lead}, test_only=test_only)
	rows = [r for r in rows if ((r.lead in leads) if r.lead else _no_lead_visible(r, test_only))]
	opts = _approval_option_rows([r.name for r in rows])
	ctx = _approval_context(leads, {r.held_message for r in rows if not r.lead})
	out = []
	for r in rows:
		r.options = opts.get(r.name, [])
		row = _approval_row(r, leads.get(r.lead), ctx)
		if filter == "outside" and row["in_window"]:
			continue
		out.append(row)
		if len(out) >= 100:
			break
	return out


# Every field _approval_row reads (get_approvals loads them in one query instead of one get_doc per row).
APPROVAL_ROW_FIELDS = ["name", "lead", "lead_name", "channel", "status", "purpose", "contains_price", "is_test", "source", "creation",
	"draft", "template", "decided_by", "decided_on", "reject_reason", "chosen_option", "edited", "sent_text", "sent_message",
	"held_message", "flowforge_run_id", "notification"]


def _approval_option_rows(names):
	"""{approval: [{label, text}, …] in table order} for many approvals in one query."""
	out = {}
	if not names:
		return out
	for o in frappe.db.sql("""select parent, label, text from `tabTitan Reply Option`
			where parenttype = %(dt)s and parentfield = 'options' and parent in %(names)s order by parent, idx asc""",
			{"dt": APPROVAL, "names": tuple(names)}, as_dict=True):
		out.setdefault(o.parent, []).append(frappe._dict(label=o.label, text=o.text))
	return out


def _get_approval_for_action(name):
	doc = frappe.get_doc(APPROVAL, name)
	if doc.lead:
		require_lead_access(doc.lead)
		return doc
	if not doc.held_message:
		frappe.throw("The lead of this approval was deleted.")
	# BR13: a held message with no lead is for managers and admins (test ones: admins).
	require_manager()
	if not _no_lead_visible(doc):
		frappe.throw("Only a Titan Desk Admin can work on test leads.", frappe.PermissionError)
	return doc


@frappe.whitelist()
def preview_approval(name, template=None):
	"""The template that will be sent for this approval, filled from the lead (C1/C4). {text, missing, approved}."""
	from titan_desk.wa_templates import resolve
	doc = _get_approval_for_action(name)
	if _notification_send(doc) is not None:
		# Sent as the WhatsApp Notification built it: its own template and values, whatever template is asked about.
		info = _template_info_cached(doc.template)
		return {"text": doc.draft or "", "missing": [], "approved": bool(info.get("approved")), "template": doc.template,
			"purpose": doc.purpose, "blocked": None, "notification": doc.notification}
	r = resolve(doc.lead, purpose=doc.purpose, template=template or doc.template, no_lead=_no_lead_held(doc))
	return {"text": r["preview"], "missing": r["missing"], "approved": bool(r["approved"]), "template": r["name"],
		"purpose": r["purpose"], "blocked": r["blocked"]}


def _release_held(name, text, template=None, body_param=None):
	"""G10: send the held supervised-mode message itself (not a copy), now flagged as approved by a person."""
	# "message" is set-only-once on WhatsApp Message: write the approved (possibly edited) text before loading it.
	frappe.db.set_value(WA, name, "message", text, update_modified=False)
	m = frappe.get_doc(WA, name)
	m.template = template or None
	m.use_template = 1 if template else 0
	m.message_type = "Template" if template else "Manual"
	m.body_param = body_param if template else None
	return _send_held(m)


def _send_held(m):
	"""Send a held message (now approved by a person) through frappe_whatsapp's normal send, and record it as sent."""
	m.titan_by_person = 1
	m.flags.titan_by_person = True
	m.flags.titan_release = True
	m.flags.titan_reference = (m.reference_doctype, m.reference_name)
	if _wa_mode() == "Live":
		try:
			m.send_outgoing()
		except Exception as e:
			_raise_send_error(m, e)
	else:
		m.send_outgoing()
	if m.status == HELD:
		m.status = "Success"  # template sends: frappe_whatsapp leaves the status for Meta's webhook
	m.save(ignore_permissions=True)
	from titan_desk.events import on_whatsapp_message
	on_whatsapp_message(m)
	return m.name


NOTIFICATION_ONLY = "This message comes from a WhatsApp Notification and is sent as its template."


def _notification_send(doc):
	"""For an approval of a held WhatsApp Notification send (owner, 7 Dec 2026): what the notification would have sent,
	{"data": <its WhatsApp request>, "reference": {"doctype", "name"} | None}, recorded at the hold. None otherwise."""
	if not (doc.get("notification") and doc.get("held_message")):
		return None
	raw = doc.get("notification_send")
	if isinstance(raw, str):
		try:
			raw = json.loads(raw or "{}")
		except ValueError:
			raw = {}
	return raw if isinstance(raw, dict) else {}


def _release_notification(doc, send):
	"""Send the held message of a WhatsApp Notification exactly as the notification built it (its template, its filled
	body values, header / attachment and buttons: overrides.TitanWhatsAppMessage._send_notification_request), whatever
	the 24-hour window (a template). The held message's own text (the filled template, the approval's draft) is kept."""
	m = frappe.get_doc(WA, doc.held_message)
	if send.get("data"):
		m.flags.titan_notification_send = send
	return _send_held(m)


def _apply_notification_property(doc, send, message=None):
	"""After the send: the notification's "Set property after alert" on its reference document, as frappe_whatsapp's
	notify applies it (overrides.TitanWhatsAppNotification._set_property_after_alert, also used in Simulated mode).
	The message went out, so a failure here is logged (like other steps after a send) and never fails the approval."""
	ref = send.get("reference") or {}
	if not (ref.get("doctype") and ref.get("name")):
		return
	frappe.db.savepoint("titan_notification_property")
	try:
		n = frappe.get_doc("WhatsApp Notification", doc.notification)
		n._set_property_after_alert(frappe._dict(doctype=ref["doctype"], name=ref["name"]))
	except Exception as e:
		frappe.db.rollback(save_point="titan_notification_property")
		frappe.local.message_log = []
		_log_after_send(doc, frappe._dict(name=message, message_id=frappe.db.get_value(WA, message, "message_id") if message else None), e)


def _deliver(doc, text, template=None, body_param=None):
	if doc.held_message and frappe.db.get_value(WA, doc.held_message, "status") == HELD:
		if template and not body_param and not doc.lead:
			body_param = "{}"  # no placeholders to fill (no lead): never let frappe_whatsapp fill them from another record
		return _release_held(doc.held_message, text, template, body_param)
	return _insert_whatsapp(doc.lead, text=text, template=template, body_param=body_param, by_person=True)


def _keep_sent_message(m):
	"""The WhatsApp message `m` was taken by Meta (or the simulation), then a later step failed and the approval's
	savepoint was rolled back: write the message back as it was sent, so the chat and the approval tell the truth."""
	from frappe.model.naming import set_new_name
	try:
		if not m.name:
			set_new_name(m)
		if m.flags.get("titan_by_person"):
			m.titan_by_person = 1
		if m.status == HELD:
			m.status = "Success"
		if frappe.db.exists(WA, m.name):
			m.db_update()
		else:
			m.db_insert()
		return m.name
	except Exception:
		frappe.log_error(title="Titan Desk: could not record a sent WhatsApp message",
			message=json.dumps({"message": m.name, "message_id": m.message_id, "to": m.to}, default=str) + "\n" + frappe.get_traceback())
		return m.name if m.name and frappe.db.exists(WA, m.name) else None


def _log_after_send(doc, m, exc):
	"""A step after the send failed (the message did go out): log it; the approval stays Sent."""
	frappe.log_error(title="Titan Desk: approval sent, a later step failed",
		message=json.dumps({"approval": doc.name, "lead": doc.lead, "message": m.name if m else None,
			"message_id": m.message_id if m else None, "error": str(exc)[:500]}, default=str) + "\n" + frappe.get_traceback(),
		reference_doctype=APPROVAL, reference_name=doc.name)


def _save_approval(doc):
	from titan_desk.titan_desk.doctype.titan_reply_approval.titan_reply_approval import desk_write
	desk_write(doc).save(ignore_permissions=True)


def _reject(doc, reason):
	"""B1, BR2: the reason stays on the approval and in a "Reply rejected" event. The lead is never touched."""
	if doc.status == "Failed" and doc.reject_reason:
		# Dismissing a failed send keeps why it failed (the Error Log is kept too).
		tail = f" (dismissed after a failed send: {doc.reject_reason[:400]})"
		reason = reason[: max(1000 - len(tail), 100)] + tail
	doc.update({"status": "Rejected", "decided_by": frappe.session.user, "decided_on": now_datetime(), "reject_reason": reason})
	_save_approval(doc)
	if doc.held_message and frappe.db.get_value(WA, doc.held_message, "status") == HELD:
		frappe.db.set_value(WA, doc.held_message, "status", HELD_REJECTED, update_modified=False)
	log_event("Reply rejected", doc.lead, {"approval": doc.name, "reason": reason, "held_message": doc.held_message})


@frappe.whitelist(methods=["POST"])
def decide_approval(name, decision, reason=None, text=None, option=None, template=None):
	"""Approve: in the window the chosen option is sent (edited text if given); outside it (or for a template proposal)
	only an APPROVED, fully filled template is sent, else this throws and nothing is sent (C1, BR6).
	A held supervised-mode message is sent itself (G10). Reject: reason required; the lead is never touched (B1).
	A held WhatsApp Notification send (owner, 7 Dec 2026) is sent as the notification built it, inside or outside the
	window; text / option / template are refused; after the send its "Set property after alert" is applied."""
	from titan_desk.api import supervised_mode_active
	from titan_desk.wa_templates import resolve
	if decision not in ("Approved", "Rejected"):
		frappe.throw("Decision must be Approved or Rejected.")
	_get_approval_for_action(name)
	# Two people deciding at once: lock the row and load it fresh under the lock, then re-check its status.
	# A Failed approval can be approved again (retry) or dismissed with a reason (owner, 7 Dec 2026).
	doc = frappe.get_doc(APPROVAL, name, for_update=True)
	status = doc.status
	if status not in ("Pending", "Failed"):
		frappe.throw("This reply was already decided.")
	retry = status == "Failed"
	no_lead = _no_lead_held(doc)
	if decision == "Approved" and is_flowforge_user() and supervised_mode_active():
		# BR13: while supervised mode is on, the automation can't approve its own replies.
		frappe.throw("Supervised mode is on: a person must approve this reply.", frappe.PermissionError)
	if decision == "Rejected":
		if not (reason or "").strip():
			frappe.throw("Add a reason for rejecting.")
		_reject(doc, reason.strip())
		return _approval_row(doc)

	notif = _notification_send(doc)
	options = _approval_options(doc) if notif is None else []
	text = (text or "").strip()
	chosen, send_text, edited = None, None, 0
	t = None
	if notif is not None:
		# Owner decision (7 Dec 2026): a held WhatsApp Notification send goes out as the notification built it (its
		# template and values), not by the desk's rules: no text inside the window, no purpose template outside it.
		if text or option or template:
			frappe.throw(NOTIFICATION_ONLY, title="Can't send this reply")
		if doc.notification and (not frappe.db.exists("WhatsApp Notification", doc.notification)
				or frappe.db.get_value("WhatsApp Notification", doc.notification, "disabled")):
			# Owner decision (8 Dec 2026): a notification switched off (or removed) since the hold isn't sent.
			# Dismiss the approval instead; if Meta refuses the template, the approval shows Failed.
			frappe.throw(f"The WhatsApp Notification {doc.notification} has been switched off, renamed or removed since this "
				"message was held, so it isn't sent. Dismiss it with a reason.", title="Can't send this reply")
		held = frappe.db.get_value(WA, doc.held_message, ["status", "message"], as_dict=True) or frappe._dict()
		if held.status != HELD:
			frappe.throw("The held message of this approval is no longer waiting, so there is nothing to send.")
		send_text = held.message or doc.draft
	elif options:
		pick = next((o for o in options if option and o["label"] == option), None)
		if option and not pick:
			frappe.throw(f"Option {option} is not one of this approval's options.")
		pick = pick or next((o for o in options if o["label"] == "Standard"), None) or options[0]
		chosen = pick["label"]
		send_text = text or pick["text"].strip()
		edited = 1 if text and text != pick["text"].strip() else 0
	elif text:
		send_text, edited = text, 1
	if notif is not None:
		pass  # sent as the notification built it: no window check, no template choice
	elif doc.channel == "WhatsApp":
		if no_lead:
			# BR13: no lead, so the window comes from frappe_whatsapp's last incoming message from the held message's number.
			held = frappe.db.get_value(WA, doc.held_message, ["to", "status"], as_dict=True) or frappe._dict()
			if held.status != HELD:
				frappe.throw("The held message of this approval is no longer waiting, so there is nothing to send.")
			in_window = _number_in_window(held.to)
		else:
			in_window = in_session_window(doc.lead)
		if (text or option) and not template and not in_window:
			# C1/BR6: the approver picked a text while the window was open; it has closed since. Never send a template
			# they didn't see: the card reloads and shows the template picker.
			frappe.throw("The 24-hour window has closed. Reload to choose a template.", title="Can't send this reply")
		if template or not send_text or not in_window:
			# The approver chose a template (valid inside the window too): that template is sent, never the draft.
			t = resolve(doc.lead, purpose=doc.purpose, template=template or doc.template, no_lead=no_lead)
			if t["blocked"]:
				frappe.throw(t["blocked"], title="Can't send this reply")
			chosen, edited = None, 0
	elif not send_text:
		frappe.throw("There is no text to send.")

	doc.update({"decided_by": frappe.session.user, "decided_on": now_datetime(), "chosen_option": chosen, "edited": edited})
	frappe.flags.titan_send_error = None
	frappe.flags.titan_wa_accepted = None  # set by overrides.TitanWhatsAppMessage.notify once the message is taken
	frappe.db.savepoint("titan_approval_send")
	sent = False
	try:
		if notif is not None:
			doc.sent_message = _release_notification(doc, notif)
			doc.sent_text = send_text
		elif doc.channel == "WhatsApp":
			if t:
				doc.sent_message = _deliver(doc, t["preview"], template=t["name"], body_param=t["body_param"])
				doc.template, doc.sent_text = t["name"], t["preview"]
			else:
				doc.sent_message = _deliver(doc, send_text)
				doc.sent_text = send_text
		else:
			email = frappe.db.get_value("CRM Lead", doc.lead, "email")
			if not email:
				frappe.throw("This lead has no email address.")
			_email_lead(doc.lead, email, "Your enquiry with Titan Steel & Engineers", send_text)
			doc.sent_text = send_text
		sent = True
	except Exception as e:
		accepted = frappe.flags.pop("titan_wa_accepted", None) if doc.channel == "WhatsApp" else None
		# Undo the partial writes of the failed step, so the records tell the truth.
		frappe.db.rollback(save_point="titan_approval_send")
		frappe.local.message_log = []
		if accepted is not None:
			# The message went out (Meta, or the simulation, took it) and a later step failed: it stays sent.
			frappe.flags.pop("titan_send_error", None)
			doc.sent_message = _keep_sent_message(accepted)
			doc.template, doc.sent_text = (t["name"], t["preview"]) if t else (doc.template, send_text)
			_log_after_send(doc, accepted, e)
			sent = True
		else:
			# The send itself failed: write the Error Log and the failed "Message out" event again (the rollback took
			# them too); reject_reason names the log.
			_restore_send_error()
			doc.status = "Failed"
			doc.reject_reason = (frappe.utils.strip_html(str(e)) or "Send failed")[:300]
	frappe.flags.titan_wa_accepted = None
	if sent and notif is not None:
		_apply_notification_property(doc, notif, doc.sent_message)
	if sent:
		doc.status = "Sent"
		if retry:
			doc.reject_reason = None  # the earlier failure no longer applies
	try:
		_save_approval(doc)
	except Exception as e:
		if not sent:
			raise
		# Never lose a send because the approval could not be saved: write its outcome directly.
		frappe.local.message_log = []
		frappe.db.set_value(APPROVAL, name, {k: doc.get(k) for k in ("status", "decided_by", "decided_on", "chosen_option",
			"edited", "template", "sent_text", "sent_message", "reject_reason")}, update_modified=True)
		_log_after_send(doc, None, e)
	try:
		log_event("Approval decided", doc.lead, {"approval": name, "decision": decision, "status": doc.status, "option": chosen,
			"edited": edited, "template": doc.template if (t or notif is not None) else None, "notification": doc.get("notification")})
	except Exception as e:
		if not sent:
			raise
		_log_after_send(doc, None, e)
	return _approval_row(doc)


@frappe.whitelist(methods=["POST"])
def bulk_reject(names, reason):
	"""C5: managers reject several pending approvals with one reason. Approvals the user can't see are skipped."""
	require_manager()
	if isinstance(names, str):
		names = json.loads(names or "[]")
	if not (reason or "").strip():
		frappe.throw("Add a reason for rejecting.")
	rows = frappe.get_all(APPROVAL, filters={"name": ["in", list(names or [])], "status": "Pending"},
		or_filters=[["lead", "is", "set"], ["held_message", "is", "set"]], fields=["name", "lead", "held_message", "is_test"])
	leads = _visible_approval_leads({r.lead for r in rows if r.lead})
	n = 0
	for r in rows:
		if not ((r.lead in leads) if r.lead else _no_lead_visible(r)):
			continue
		# Lock and re-check: someone may have sent or rejected it since the list was read.
		if frappe.db.get_value(APPROVAL, r.name, "status", for_update=True) != "Pending":
			continue
		_reject(frappe.get_doc(APPROVAL, r.name), reason.strip())
		n += 1
	return {"rejected": n}


# ---------------------------------------------------------------- Ignored messages (G4) and history (G11)
def _message_lead_access(message):
	"""FlowForge's API user (Settings) or a desk user who may act on the message's lead."""
	if not frappe.db.exists(WA, message):
		frappe.throw("Message not found.", frappe.DoesNotExistError)
	m = frappe.db.get_value(WA, message, ["name", "reference_doctype", "reference_name"], as_dict=True)
	lead = m.reference_name if m.reference_doctype == "CRM Lead" else None
	ff = _settings().flowforge_user
	if ff and frappe.session.user == ff:
		return lead
	if lead:
		require_lead_access(lead)
	else:
		require_manager()
	return lead


def _escalated_by(lead, message):
	"""Did this message trigger the lead's current escalation?"""
	if not frappe.db.get_value("CRM Lead", lead, "titan_escalation_reason"):
		return False
	last = frappe.get_all("Titan Desk Event", filters={"lead": lead, "event": ["in", ["Escalated", "Escalation ended"]]},
		fields=["event", "data"], order_by="creation desc", limit=1)
	if not last or last[0].event != "Escalated":
		return False
	try:
		return (json.loads(last[0].data or "{}") or {}).get("message") == message
	except (TypeError, ValueError):
		return False


WITHDRAWN_ON_IGNORE = ("Follow-up answered", "Escalated")


def _withdraw_message_events(lead, message):
	"""BR14: an ignored message doesn't count as a reply or raise "needs a person" in metrics, so the
	"Follow-up answered" and "Escalated" events it produced are deleted. What was withdrawn is returned for the
	"Message ignored" event (un-ignoring doesn't restore them)."""
	out = []
	for e in frappe.get_all("Titan Desk Event", filters={"lead": lead, "event": ["in", list(WITHDRAWN_ON_IGNORE)],
			"data": ["like", f"%{message}%"]}, fields=["name", "event", "creation", "data"]):
		try:
			data = json.loads(e.data or "{}") or {}
		except (TypeError, ValueError):
			continue
		if data.get("message") != message:
			continue
		out.append({"event": e.event, "at": str(e.creation), **({"reason": data["reason"]} if data.get("reason") else {})})
		frappe.db.delete("Titan Desk Event", {"name": e.name})
	return out


@frappe.whitelist(methods=["POST"])
def mark_ignored(message, reason=None):
	"""G4, BR14: FlowForge marks a message as one to ignore (greyed, not unread, no "needs a person").
	If it caused the lead's current escalation, that escalation ends ("Message ignored")."""
	from titan_desk.escalation import end_escalation
	lead = _message_lead_access(message)
	reason = (reason or "").strip()[:140] or None
	frappe.db.set_value(WA, message, {"titan_ignored": 1, "titan_ignore_reason": reason}, update_modified=False)
	if lead:
		caused_escalation = _escalated_by(lead, message)  # read before its "Escalated" event is withdrawn below
		withdrawn = _withdraw_message_events(lead, message)
		log_event("Message ignored", lead, {"message": message, "reason": reason, "withdrawn": withdrawn})
		if caused_escalation:
			ai = frappe.db.get_value("CRM Lead", lead, "titan_ai_status")
			end_escalation(lead, "Message ignored", ai_status="Active" if (ai or "").startswith("Paused (escalated)") else None)
	return {"name": message, "ignored": True}


@frappe.whitelist(methods=["POST"])
def unignore(message):
	"""G4: sales put an ignored message back (the escalation it may have caused is not re-raised)."""
	lead = _message_lead_access(message)
	frappe.db.set_value(WA, message, {"titan_ignored": 0, "titan_ignore_reason": None}, update_modified=False)
	if lead:
		log_event("Message un-ignored", lead, {"message": message})
	return {"name": message, "ignored": False}


@frappe.whitelist()
def get_history(lead, limit=20):
	"""G11, for FlowForge: the last `limit` messages in both directions, WhatsApp and email (owner, 7 Dec 2026), oldest
	first; each row says its channel. Held or rejected supervised-mode messages were never sent and are left out."""
	require_lead_access(lead)
	limit = min(max(cint(limit) or 20, 1), 200)
	rows = []
	if _has(WA):
		for r in frappe.get_all(WA, filters={"reference_doctype": "CRM Lead", "reference_name": lead, "status": ["not in", [HELD, HELD_REJECTED]]},
				fields=["name", "type", "message", "template", "creation", "attach", "content_type", "titan_ignored"], order_by="creation desc", limit=limit):
			rows.append({"name": r.name, "channel": "WhatsApp", "at": r.creation, "direction": "out" if r.type == "Outgoing" else "in",
				"text": r.message or (r.template and f"[Template: {r.template}]") or "", "original": None, "subject": None,
				"attach_type": (r.content_type or "document") if r.attach else None, "caption": (r.message or None) if r.attach else None,
				"ignored": bool(r.titan_ignored)})
	for c in frappe.get_all("Communication", filters={"reference_doctype": "CRM Lead", "reference_name": lead, "communication_medium": "Email"},
			fields=["name", "subject", "content", "sent_or_received", "creation", "has_attachment"], order_by="creation desc", limit=limit):
		rows.append({"name": c.name, "channel": "Email", "at": c.creation, "direction": "out" if c.sent_or_received == "Sent" else "in",
			"text": frappe.utils.strip_html(c.content or "")[:4000], "original": None, "subject": c.subject,
			"attach_type": "document" if c.has_attachment else None, "caption": None, "ignored": False})
	rows.sort(key=lambda x: get_datetime(x["at"]))
	return rows[-limit:]


# ---------------------------------------------------------------- Follow-ups
@frappe.whitelist()
def get_my_followup_preference():
	require_desk_user()
	s = _settings()
	p = frappe.db.get_value("Titan Follow-up Preference", frappe.session.user, ["followup_hours", "max_followups", "quiet_start", "quiet_end", "enabled"], as_dict=True) or {}
	return {"default_hours": s.default_followup_hours, "default_max": s.default_max_followups, **p}


@frappe.whitelist(methods=["POST"])
def set_my_followup_preference(followup_hours=None, max_followups=None, quiet_start=None, quiet_end=None, enabled=1):
	require_desk_user()
	if followup_hours:
		try:
			hrs = [int(x) for x in str(followup_hours).split(",") if x.strip()]
		except ValueError:
			frappe.throw("Intervals must be whole hours separated by commas, e.g. 4,24,72.")
		if not hrs or any(h <= 0 for h in hrs):
			frappe.throw("Intervals must be positive.")
	name = frappe.session.user
	doc = frappe.get_doc("Titan Follow-up Preference", name) if frappe.db.exists("Titan Follow-up Preference", name) else frappe.new_doc("Titan Follow-up Preference")
	doc.update({"user": name, "followup_hours": followup_hours, "max_followups": cint(max_followups) or None, "quiet_start": quiet_start or None, "quiet_end": quiet_end or None, "enabled": cint(enabled)})
	doc.save(ignore_permissions=True)
	return get_my_followup_preference()


# ---------------------------------------------------------------- WhatsApp page
@frappe.whitelist()
def get_whatsapp_status():
	require_desk_user()
	if not _has(WA):
		return {"installed": False}
	today = f"{nowdate()} 00:00:00"
	return {
		"installed": True, "mode": _wa_mode(),
		"accounts": frappe.get_all("WhatsApp Account", fields=["name", "account_name", "status", "phone_id", "is_default_outgoing"]) if _has("WhatsApp Account") else [],
		"templates": _status_templates(),
		"today": _whatsapp_today(today),
		"other_autoreply": _settings().other_autoreply_warning,
		# 1.1.0 security: until the Meta app secret is set, the webhook can't check Meta's signature (owner, 7 Dec 2026)
		"webhook_signed": bool(_meta_secret_set()),
		"webhook_secret": __import__("titan_desk.webhook", fromlist=["secret_state"]).secret_state(),
	}


def _whatsapp_today(since):
	"""Messages in, out and failed since `since` ("out": sent only, never Held or Rejected supervised-mode messages,
	G10). Messages of test leads are left out for non-admins (E2, BR9);
	messages not linked to a lead count as before."""
	from titan_desk.permissions import lead_sql_conditions
	r = frappe.db.sql(f"""select ifnull(sum(m.type = 'Incoming'), 0),
			ifnull(sum(m.type = 'Outgoing' and ifnull(m.status, '') not in ('Held', 'Rejected')), 0),
			ifnull(sum(m.status in ('failed', 'Failed')), 0)
		from `tabWhatsApp Message` m
		left join `tabCRM Lead` l on m.reference_doctype = 'CRM Lead' and l.name = m.reference_name
		where m.creation >= %s and {lead_sql_conditions("l", include_archived=True)}""", (since,))[0]
	return {"in": int(r[0]), "out": int(r[1]), "failed": int(r[2])}


def _status_templates():
	"""Template rows for the WhatsApp page, each with the purpose it is used for, if any (C4)."""
	if not _has("WhatsApp Templates"):
		return []
	from titan_desk.wa_templates import purpose_of, purpose_rows
	rows = purpose_rows()
	out = frappe.get_all("WhatsApp Templates", fields=["name", "template_name", "category", "status", "language_code"], limit=50)
	for t in out:
		t["purpose"] = purpose_of(t.name, rows)
	return out


# ---------------------------------------------------------------- Getting started
def _meta_secret_set():
	from titan_desk.webhook import secret_state

	return secret_state() == "set"


@frappe.whitelist()
def get_setup_progress():
	require_desk_user()
	s = _settings()
	steps = [
		("whatsapp", "Connect WhatsApp Business", "Add the Titan number as a WhatsApp Account", bool(_has("WhatsApp Account") and frappe.db.count("WhatsApp Account")), "/app/whatsapp-account"),
		("zoho", "Import enquiries from Zoho", "Run a Zoho import for a date range", bool(frappe.db.count("Titan Zoho Import", {"status": "Completed"})), "/app/titan-zoho-import/new"),
		("email", "Connect the sales inbox", "Set up info@titansteel.in as an Email Account", bool(frappe.db.count("Email Account", {"enable_incoming": 1})), "/app/email-account"),
		("spec", "Review spec templates", "Check what must be asked for each product line", bool(frappe.db.count("Titan Spec Template", {"modified_by": ["!=", "Administrator"]})), "/app/titan-spec-template"),
		("rules", "Review escalation rules", "Decide when the desk hands a lead to a person", bool(frappe.db.count("Titan Escalation Rule", {"modified_by": ["!=", "Administrator"]})), "/app/titan-escalation-rule"),
		("team", "Invite the sales team", "Give salespeople the Titan Sales User role", frappe.db.count("Has Role", {"role": "Titan Sales User", "parenttype": "User"}) > 0, "/app/user"),
		("webhook", "Secure the WhatsApp webhook", "Enter the Meta app secret so only Meta can post messages", _meta_secret_set(), "/app/titan-desk-settings"),
		("templates", "Get WhatsApp templates approved", "At least one approved template for follow-ups", bool(_has("WhatsApp Templates") and frappe.db.count("WhatsApp Templates", {"status": "APPROVED"})), "/app/whatsapp-templates"),
		("followup", "Set your follow-up timing", "Choose how often leads are followed up", bool(frappe.db.exists("Titan Follow-up Preference", frappe.session.user)), "/titan-desk/settings"),
	]
	return {"steps": [{"key": k, "title": t, "description": d, "done": bool(done), "link": link} for k, t, d, done, link in steps],
		"done": sum(1 for s_ in steps if s_[3]), "total": len(steps), "supervised": supervised_mode_active(s)}


@frappe.whitelist()
def get_desk_users():
	require_desk_user()
	users = frappe.get_all("Has Role", filters={"role": ["in", ["Titan Sales User", "Titan Sales Manager"]], "parenttype": "User"}, pluck="parent", distinct=True)
	return frappe.get_all("User", filters={"name": ["in", users], "enabled": 1}, fields=["name", "full_name"]) if users else []



# ---------------------------------------------------------------- FlowForge approval queue (I2)
@frappe.whitelist(methods=["POST"])
def create_approval(lead, draft=None, channel="WhatsApp", flowforge_run_id=None, source="FlowForge", options=None,
		purpose="Reply", contains_price=0):
	"""FlowForge proposes a reply; the desk sends it when a person approves. Idempotent on flowforge_run_id.
	Only managers (and the FlowForge API user, which should hold Titan Desk Admin) may add drafts.
	1.1.0 (C2, C4): options = up to three {label: Short/Standard/Detailed, text}; a single draft still works.
	A purpose other than Reply with no options or draft proposes that purpose's template."""
	from titan_desk.wa_templates import PURPOSES
	require_manager()
	if channel not in ("WhatsApp", "Email"):
		frappe.throw("Channel must be WhatsApp or Email.")
	if not frappe.db.exists("CRM Lead", lead):
		frappe.throw("Lead not found.", frappe.DoesNotExistError)
	purpose = purpose or "Reply"
	if purpose != "Reply" and purpose not in PURPOSES:
		frappe.throw(f"Purpose must be Reply or one of: {', '.join(PURPOSES)}.")
	opts = _parse_options(options)
	draft = (draft or "").strip() or None
	if not draft and opts:
		draft = next((o["text"] for o in opts if o["label"] == "Standard"), opts[0]["text"])
	if not draft and not opts and (purpose == "Reply" or channel != "WhatsApp"):
		frappe.throw("Draft is empty.")
	if flowforge_run_id:
		existing = frappe.db.get_value(APPROVAL, {"flowforge_run_id": flowforge_run_id}, "name")
		if existing:
			return frappe.get_doc(APPROVAL, existing).as_dict()
	try:
		doc = frappe.get_doc({"doctype": APPROVAL, "lead": lead, "draft": draft, "channel": channel,
			"source": source, "flowforge_run_id": flowforge_run_id, "purpose": purpose, "contains_price": cint(contains_price),
			"options": opts})
		doc.insert(ignore_permissions=True)
	except (frappe.UniqueValidationError, frappe.DuplicateEntryError):
		# Two calls with the same run ID at the same moment: return the one that won.
		frappe.local.message_log = []
		existing = frappe.db.get_value(APPROVAL, {"flowforge_run_id": flowforge_run_id}, "name")
		if not existing:
			raise
		return frappe.get_doc(APPROVAL, existing).as_dict()
	return doc.as_dict()


def _parse_options(options):
	if not options:
		return []
	if isinstance(options, str):
		try:
			options = json.loads(options)
		except ValueError:
			frappe.throw("Options must be a JSON list of {label, text}.")
	if not isinstance(options, list):
		frappe.throw("Options must be a list of {label, text}.")
	labels = ["Short", "Standard", "Detailed"]
	out = []
	for i, o in enumerate(options):
		if isinstance(o, str):
			o = {"text": o}
		text = str((o or {}).get("text") or "").strip()
		if not text:
			continue
		label = (o.get("label") or "").strip().capitalize() or None
		if label and label not in labels:
			frappe.throw(f"Option label must be Short, Standard or Detailed, not {label}.")
		out.append({"label": label, "text": text})
	if len(out) > 3:
		frappe.throw("At most three options (Short, Standard, Detailed).")
	free = [l for l in labels if l not in {o["label"] for o in out}]
	if len(out) == 1 and "Standard" in free:
		free = ["Standard"]
	for o in out:
		if not o["label"]:
			o["label"] = free.pop(0)
	if len({o["label"] for o in out}) != len(out):
		frappe.throw("Each option needs its own label (Short, Standard, Detailed).")
	return out


# ---------------------------------------------------------------- Product lines (knowledge base: titan_desk.knowledge)
@frappe.whitelist()
def get_product_lines():
	require_desk_user()
	return frappe.get_all("Titan Spec Template", filters={"enabled": 1}, pluck="name", order_by="name asc")
