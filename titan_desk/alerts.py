"""1.1.3: bell alerts for unattended work (owner request, 11 Dec 2026).

Titan Desk's own scheduler (hooks.py, every minute) calls run(); it only does work when Titan Desk Settings › Unattended
alerts › "Check every (minutes)" has passed since the last run (kept in Redis, site-scoped: a default
would clear the whole site's cache on every run; losing it only causes one early run) and only in business hours on working days (followups.in_business_hours), never on a
holiday in the Holiday List (dispatch.is_business_day, owner D2). Items waiting before go-live never alert (START_KEY, D1).

- Draft alert: a Titan Reply Approval still Pending `alert_draft_minutes` after it was created. Linked to the approval.
- Customer waiting alert: the lead's latest incoming WhatsApp message that needs a reply (not marked "no reply needed",
  titan_ignored) with nothing sent to the customer after it for `alert_unanswered_minutes`. Sent = an outgoing WhatsApp
  message that went out (not Held / Rejected / Failed / Queued) or an email to the lead (owner Q1). Linked to the lead.
  A held reply released later counts from when it was actually sent (its "Message out" event), not from its draft time.
  Only real emails count (communication_type Communication, not Notification "Automated Message" emails). WhatsApp
  reactions never start or reset an alert. A lead with a Pending draft that can itself alert (draft alerts on, draft
  created since go-live / within the look-back) gets only the draft alert.
- Managers: with `alert_manager_minutes` set, the same item still unattended that long alerts "Managers to notify".
  Test leads never alert managers (decision, see docs/releases/1.1.3__unattended-alerts/status.md).

Each alert is recorded as an "Unattended alert" Titan Desk Event (data: kind, item, level, key) and never repeats. An
alert with nobody to send it to is not recorded (it fires once a default escalation user is set); its Error Log is
written at most once a day per kind.
Nothing here changes the lead: no escalation reason, AI status, assignment, ToDo or stage.
"""

import json

import frappe
from frappe.utils import add_to_date, cint, get_datetime, now_datetime

LAST_RUN_KEY = "titan_desk_unattended_alerts_last_run"
START_KEY = "titan_desk_unattended_alerts_since"  # go-live: items unattended before it never alert (owner D1, 11 Dec 2026)
EVENT = "Unattended alert"
LOCK_SUFFIX = "titan_desk_unattended_alerts"


def lock_name():
	"""The MariaDB named lock for a run. get_lock() is server-wide, so it is scoped to the site's database (sites sharing
	a server don't block each other); MariaDB allows up to 64 characters."""
	return f"{frappe.conf.db_name}:{LOCK_SUFFIX}"[:64]


LOOKBACK_DAYS = 7  # only messages / drafts from the last week are looked at (keeps the run cheap; covers weekends)
NOT_SENT = ("Held", "Rejected", "Failed", "Queued")  # outgoing WhatsApp statuses that never reached the customer
EMAIL_NOT_SENT = ("Error", "Bounced", "Soft-Bounced", "Rejected", "Expired")  # Communication.delivery_status
DEFAULT_CHECK_MINUTES = 5
LAST_RUN_EXPIRES = 24 * 3600
NO_RECIPIENT_KEY = "titan_desk_unattended_alerts_no_recipient"  # + ":<kind>:<date>": Error Log once a day per kind


def settings():
	s = frappe.get_single("Titan Desk Settings")
	return frappe._dict(
		draft=max(cint(s.get("alert_draft_minutes")), 0),
		unanswered=max(cint(s.get("alert_unanswered_minutes")), 0),
		managers=max(cint(s.get("alert_manager_minutes")), 0),
		# 0 or empty: the default (5), not "every minute" (most conservative reading; question logged)
		every=cint(s.get("alert_check_minutes")) if cint(s.get("alert_check_minutes")) > 0 else DEFAULT_CHECK_MINUTES,
		default_user=s.default_escalation_user,
		doc=s,
	)


def alerts_start():
	"""When unattended alerts went live (set by the patch set_unattended_alert_defaults at migrate, or by the first run on
	a new site). Owner (D1, 11 Dec 2026): start fresh, so drafts and messages already waiting before go-live never alert."""
	value = frappe.db.get_default(START_KEY)
	if not value:
		value = str(now_datetime())
		frappe.db.set_default(START_KEY, value)
	return get_datetime(value)


def _since(now):
	"""The oldest drafts / messages looked at: the last LOOKBACK_DAYS, never before go-live."""
	return max(add_to_date(now, days=-LOOKBACK_DAYS), alerts_start())


def _closed():
	from titan_desk.leads import closed_stages

	return tuple(closed_stages())


def _last_run():
	return frappe.cache.get_value(LAST_RUN_KEY, use_local_cache=False)


def _set_last_run(now):
	# Redis (key prefixed with the site's db_name by make_key), not frappe.db.set_default: set_default clears the whole
	# site's cache on every write.
	frappe.cache.set_value(LAST_RUN_KEY, str(now), expires_in_sec=LAST_RUN_EXPIRES)


def _due(now, every):
	last = _last_run()
	if not last:
		return True
	elapsed = (now - get_datetime(last)).total_seconds()
	# A run a few seconds early (cron jitter) still counts; a last run in the future (clock change) never blocks.
	return elapsed < 0 or elapsed >= every * 60 - 30


def run(now=None, leads=None):
	"""Scheduler entry point (every minute). Returns the number of Notification Logs created (0 when skipped).
	`now` and `leads` (only these leads) are for tests and the staging e2e fixture."""
	from titan_desk.followups import in_business_hours

	now = get_datetime(now or now_datetime())
	cfg = settings()
	if not cfg.draft and not cfg.unanswered:
		return 0
	if not _due(now, cfg.every):
		return 0
	if not in_business_hours(now):
		return 0  # nothing outside hours; items waiting overnight alert at the first check inside hours
	from titan_desk.dispatch import is_business_day

	if not is_business_day(now.date()):
		return 0  # public holidays in the Holiday List too (owner D2, 11 Dec 2026), as the 1.1.1 document reminders
	if not _lock():
		return 0  # another run is working right now
	try:
		_set_last_run(now)
		count = _run(now, cfg, leads)
		frappe.db.commit()
		return count
	finally:
		_unlock()


def _lock():
	if frappe.db.db_type != "mariadb":
		return True
	return bool(cint(frappe.db.sql("select get_lock(%s, 0)", lock_name())[0][0]))


def _unlock():
	if frappe.db.db_type == "mariadb":
		frappe.db.sql("select release_lock(%s)", lock_name())


def _lead_conditions(alias="l", only=None):
	return ((f"{alias}.name in %(only)s and " if only else "") + f"ifnull({alias}.titan_archived, 0) = 0 and ifnull({alias}.status, '') not in %(closed)s "
		f"and ifnull({alias}.converted, 0) = 0")


def pending_drafts(now, minutes, only=None):
	"""Pending approvals created at least `minutes` ago (within LOOKBACK_DAYS), on open leads."""
	return frappe.db.sql(f"""select a.name, a.lead, a.purpose, a.creation, l.titan_is_test, l.lead_owner,
			l.organization, l.lead_name
		from `tabTitan Reply Approval` a join `tabCRM Lead` l on l.name = a.lead
		where a.status = 'Pending' and a.creation <= %(due)s and a.creation >= %(since)s and {_lead_conditions(only=only)}
		order by a.creation asc""",
		{"due": add_to_date(now, minutes=-minutes), "since": _since(now), "closed": _closed(),
			"only": tuple(only or ("",))}, as_dict=True)


def unanswered_messages(now, minutes, only=None):
	"""Each open lead's latest incoming WhatsApp message that needs a reply (not titan_ignored), received at least
	`minutes` ago (within LOOKBACK_DAYS), with no WhatsApp message or email sent to the customer after it.
	A held message released later is the same row (desk._send_held), so it counts from its "Message out" event, logged
	only when it actually goes out (events.on_whatsapp_message skips Held; a failed send's event has no "message")."""
	if not frappe.db.exists("DocType", "WhatsApp Message"):
		return []
	return frappe.db.sql(f"""select m.name, m.reference_name lead, m.creation, l.titan_is_test, l.lead_owner,
			l.organization, l.lead_name
		from `tabWhatsApp Message` m join `tabCRM Lead` l on l.name = m.reference_name
		where m.reference_doctype = 'CRM Lead' and m.type = 'Incoming' and ifnull(m.titan_ignored, 0) = 0
			and ifnull(m.content_type, '') != 'reaction'
			and m.creation <= %(due)s and m.creation >= %(since)s and {_lead_conditions(only=only)}
			and not exists (select 1 from `tabWhatsApp Message` n where n.reference_doctype = 'CRM Lead'
				and n.reference_name = m.reference_name and n.type = 'Incoming' and ifnull(n.titan_ignored, 0) = 0
				and ifnull(n.content_type, '') != 'reaction'
				and n.creation <= %(now)s and (n.creation > m.creation or (n.creation = m.creation and n.name > m.name)))
			and not exists (select 1 from `tabWhatsApp Message` o where o.reference_doctype = 'CRM Lead'
				and o.reference_name = m.reference_name and o.type = 'Outgoing' and ifnull(o.status, '') not in %(not_sent)s
				and ifnull(o.content_type, '') != 'reaction'
				and o.creation > m.creation and o.creation <= %(now)s)
			and not exists (select 1 from `tabTitan Desk Event` e
				join `tabWhatsApp Message` o on o.name = json_value(e.data, '$.message')
				where e.lead = m.reference_name and e.event = 'Message out' and e.creation > m.creation and e.creation <= %(now)s
					and o.reference_doctype = 'CRM Lead' and o.reference_name = m.reference_name and o.type = 'Outgoing'
					and ifnull(o.status, '') not in %(not_sent)s and ifnull(o.content_type, '') != 'reaction'
					and o.creation <= %(now)s)
			and not exists (select 1 from `tabCommunication` c where c.reference_doctype = 'CRM Lead'
				and c.reference_name = m.reference_name and c.communication_medium = 'Email' and c.sent_or_received = 'Sent'
				and c.communication_type = 'Communication'
				and ifnull(c.delivery_status, '') not in %(email_not_sent)s and c.creation > m.creation and c.creation <= %(now)s)
		order by m.creation asc""",
		{"due": add_to_date(now, minutes=-minutes), "since": _since(now), "now": now,
			"closed": _closed(), "not_sent": NOT_SENT, "email_not_sent": EMAIL_NOT_SENT, "only": tuple(only or ("",))}, as_dict=True)


def _sent_keys(leads):
	"""Keys of the alerts already recorded on these leads (index titan_lead_event on (lead, event))."""
	keys = set()
	if not leads:
		return keys
	for row in frappe.db.sql("""select data from `tabTitan Desk Event` where lead in %(leads)s and event = %(event)s""",
			{"event": EVENT, "leads": tuple(leads)}, as_dict=True):
		try:
			keys.add((json.loads(row.data or "{}") or {}).get("key"))
		except (TypeError, ValueError):
			continue
	return keys


def _enabled(users):
	users = [u for u in users if u]
	if not users:
		return []
	ok = set(frappe.get_all("User", filters={"name": ["in", users], "enabled": 1}, pluck="name"))
	return [u for u in users if u in ok]


def owner_recipients(row, default_user):
	"""The lead owner, else the default escalation user. Test leads: the default escalation user only."""
	if cint(row.titan_is_test):
		return _enabled([default_user])
	return _enabled([row.lead_owner]) or _enabled([default_user])


def _run(now, cfg, only=None):
	from titan_desk.api import escalation_manager_users
	from titan_desk.events import lead_label

	items = []  # (kind, item, lead row, started_at, owner threshold)
	if cfg.draft:
		for a in pending_drafts(now, min(cfg.draft, cfg.managers) if cfg.managers else cfg.draft, only):
			items.append(("draft", a))
	# Only a Pending draft that can itself alert (draft alerts on, created since go-live / within the look-back)
	# silences the customer-waiting alert.
	draft_leads = set(frappe.get_all("Titan Reply Approval", filters={"status": "Pending", "creation": [">=", _since(now)]},
		pluck="lead", distinct=True)) if cfg.unanswered and cfg.draft else set()
	if cfg.unanswered:
		for m in unanswered_messages(now, min(cfg.unanswered, cfg.managers) if cfg.managers else cfg.unanswered, only):
			if m.lead in draft_leads:
				continue  # the lead has a Pending draft: only the draft alert
			items.append(("message", m))
	if not items:
		return 0
	sent = _sent_keys({row.lead for _, row in items})
	managers = None
	created = 0
	for kind, row in items:
		minutes = int((now - get_datetime(row.creation)).total_seconds() // 60)
		label = lead_label(row.lead, row)
		owner_after = cfg.draft if kind == "draft" else cfg.unanswered
		levels = []
		if minutes >= owner_after:
			levels.append("owner")
		if cfg.managers and minutes >= cfg.managers and not cint(row.titan_is_test):
			levels.append("managers")
		for level in levels:
			key = f"{kind}:{row.name}:{level}"
			if key in sent:
				continue
			if level == "owner":
				users = owner_recipients(row, cfg.default_user)
			else:
				if managers is None:
					managers = escalation_manager_users(cfg.doc)
				users = managers
				if not users:
					continue  # nobody chosen yet: checked again next run (as escalation.notify_managers)
			if not users:
				# Not recorded: it fires once a default escalation user is set. Error Log once a day per kind.
				_log_no_recipient(kind, key, row.lead, now)
				continue
			created += _send(kind, row, level, key, users, label, minutes)
			sent.add(key)
	return created


def _log_no_recipient(kind, key, lead, now):
	flag = f"{NO_RECIPIENT_KEY}:{kind}:{get_datetime(now).date()}"
	if frappe.cache.get_value(flag, use_local_cache=False):
		return
	frappe.cache.set_value(flag, 1, expires_in_sec=2 * 24 * 3600)
	frappe.log_error(title="Titan Desk: unattended alert not sent",
		message=f"{key} on {lead}: no lead owner or default escalation user to alert. Alerts of this kind with nobody "
			"to send to are logged once a day and fire once a default escalation user is set.")


def _send(kind, row, level, key, users, label, minutes):
	from titan_desk.events import log_event

	# Re-check right before writing (the run holds a named lock, so this is the last word): this lead's alert events
	# through the (lead, event) index, keys compared in Python (no LIKE on data).
	if key in _sent_keys([row.lead]):
		return 0
	if kind == "draft":
		purpose = row.purpose or "Reply"
		subject = f"Reply waiting for approval: {label} ({purpose})"
		body = f"A reply draft for {label} ({purpose}) has been waiting in Approvals for {minutes} minutes."
		doctype, name = "Titan Reply Approval", row.name
	else:
		subject = f"Customer waiting for a reply: {label}, {minutes} min"
		body = f"{label} sent a WhatsApp message {minutes} minutes ago and nothing has been sent to them since."
		doctype, name = "CRM Lead", row.lead
	if level == "managers":
		body += " (Alert to managers: still unattended.)"
	for user in users:
		frappe.get_doc({"doctype": "Notification Log", "for_user": user, "type": "Alert", "document_type": doctype,
			"document_name": name, "subject": subject, "email_content": body}).insert(ignore_permissions=True)
	log_event(EVENT, row.lead, {"kind": kind, "item": row.name, "level": level, "key": key, "users": users,
		"minutes": minutes, "since": str(row.creation)}, user="Administrator", actor="Automation")
	return len(users)
