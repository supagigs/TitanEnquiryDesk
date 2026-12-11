"""Follow-up scheduler (runs every 15 minutes).

Without FlowForge there is no AI writer, so follow-ups use the message in
Titan Desk Settings, filled with the lead's missing requirement fields.
In supervised mode each follow-up waits in Titan Reply Approval.
"""

import json

import frappe
from frappe.utils import add_to_date, cint, get_datetime, get_time, now_datetime

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def automation_by_desk():
	"""I1: the desk's own follow-ups run only when Automation engine = Desk."""
	return (frappe.get_single("Titan Desk Settings").automation_engine or "FlowForge") == "Desk"


def cadence(user):
	s = frappe.get_single("Titan Desk Settings")
	hours, max_n = s.default_followup_hours, s.default_max_followups
	p = frappe.db.get_value("Titan Follow-up Preference", user, ["followup_hours", "max_followups", "enabled", "quiet_start", "quiet_end"], as_dict=True) if user else None
	if p and p.enabled:
		hours = p.followup_hours or hours
		max_n = p.max_followups or max_n
	return [int(h) for h in str(hours or "24").split(",") if h.strip()], cint(max_n) or 4, p


def in_business_hours(dt=None, pref=None, hol=None):
	"""Inside business hours on a business day. 1.1.3: the day is decided by date (dispatch.is_business_day): inside the
	span of the Holiday List for the date's year ("<Company> <year>", Settings › Holidays; else the company default) a
	date with a row (weekly off or public holiday) is off; outside it, Titan Desk Settings › working days. Pass
	hol=dispatch.holidays() when checking many times in one run."""
	from titan_desk import dispatch

	s = frappe.get_single("Titan Desk Settings")
	dt = get_datetime(dt or now_datetime())
	if not dispatch.is_business_day(dt.date(), hol):
		return False
	t = dt.time()
	if s.business_hours_start and s.business_hours_end and not (get_time(s.business_hours_start) <= t <= get_time(s.business_hours_end)):
		return False
	if pref and pref.quiet_start and pref.quiet_end and get_time(pref.quiet_start) <= t <= get_time(pref.quiet_end):
		return False
	return True


def schedule_next(lead, from_time=None):
	owner, count = frappe.db.get_value("CRM Lead", lead, ["lead_owner", "titan_followup_count"])
	hours, max_n, _ = cadence(owner)
	count = cint(count)
	nxt = None if count >= max_n else add_to_date(from_time or now_datetime(), hours=hours[min(count, len(hours) - 1)])
	frappe.db.set_value("CRM Lead", lead, "titan_next_followup", nxt, update_modified=False)
	return nxt


def draft_for(lead):
	from titan_desk.desk import missing_fields
	l = frappe.db.get_value("CRM Lead", lead, ["first_name", "titan_product_line", "titan_spec_json"], as_dict=True)
	spec = json.loads(l.titan_spec_json or "{}") if l.titan_spec_json else {}
	missing = missing_fields(l.titan_product_line, spec)[:2]
	msg = frappe.db.get_single_value("Titan Desk Settings", "followup_message") or "Hello {first_name}, following up on your enquiry. Could you share {missing}?"
	return msg.format(first_name=l.first_name or "there", missing=" and ".join(m.lower() for m in missing) or "a few more details")


def run():
	if not automation_by_desk():
		return
	from titan_desk.api import supervised_mode_active
	from titan_desk.desk import _insert_whatsapp, in_session_window
	now = now_datetime()
	due = frappe.get_all("CRM Lead", filters={"titan_ai_status": "Active", "titan_next_followup": ["<=", now]}, fields=["name", "lead_owner", "titan_followup_count"], limit=200)
	supervised = supervised_mode_active()
	from titan_desk import dispatch

	hol = dispatch.holidays()  # the Holiday List looked up once per run, not per lead
	for l in due:
		_, max_n, pref = cadence(l.lead_owner)
		if cint(l.titan_followup_count) >= max_n:
			frappe.db.set_value("CRM Lead", l.name, "titan_next_followup", None, update_modified=False)
			continue
		if not in_business_hours(now, pref, hol=hol):
			continue
		if frappe.db.exists("Titan Reply Approval", {"lead": l.name, "status": "Pending"}):
			continue
		# One lead failing (e.g. a number without a country code) must not stop or roll back the others.
		frappe.db.savepoint("titan_followup")
		try:
			text = draft_for(l.name)
			if supervised:
				frappe.get_doc({"doctype": "Titan Reply Approval", "lead": l.name, "channel": "WhatsApp", "draft": text, "purpose": "Follow-up",
					"source": "Follow-up scheduler"}).insert(ignore_permissions=True)
			elif in_session_window(l.name):
				_insert_whatsapp(l.name, text=text, purpose="Follow-up", source="Follow-up scheduler")
			else:
				# Outside the window only an approved, fully filled template goes (C1, BR6): the Follow-up purpose's
				# template, else the older single follow-up template setting. Nothing usable: skip this lead.
				t = template_for_followup(l.name)
				if not t:
					continue
				_insert_whatsapp(l.name, text=t["preview"], template=t["name"], body_param=t["body_param"], purpose="Follow-up",
					source="Follow-up scheduler")
			frappe.db.set_value("CRM Lead", l.name, {"titan_followup_count": cint(l.titan_followup_count) + 1}, update_modified=False)
			schedule_next(l.name, now)
		except Exception as e:  # noqa: BLE001
			frappe.db.rollback(save_point="titan_followup")
			frappe.local.message_log = []
			reason = (frappe.utils.strip_html(str(e)) or "Follow-up failed")[:120]
			frappe.db.set_value("CRM Lead", l.name, {"titan_next_followup": None, "titan_ai_status": "Paused (escalated)",
				"titan_escalation_reason": f"Follow-up failed: {reason}"}, update_modified=False)
			frappe.log_error(title="Titan Desk: follow-up failed", message=f"{l.name}: {reason}")


def template_for_followup(lead):
	"""The template a follow-up outside the 24-hour window would use, or None if none can be sent."""
	from titan_desk.wa_templates import resolve
	t = resolve(lead, purpose="Follow-up")
	if t["name"] is None:
		legacy = frappe.db.get_single_value("Titan Desk Settings", "followup_template")
		if legacy:
			t = resolve(lead, purpose="Follow-up", template=legacy)
	return None if t["blocked"] else t
