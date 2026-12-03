"""Whitelisted desk APIs. Every call checks the desk role and lead access on the server."""

import frappe

from titan_desk import zoho
from titan_desk.events import log_event
from titan_desk.permissions import is_manager, require_desk_user, require_lead_access, require_manager


@frappe.whitelist()
def get_boot():
	require_desk_user()
	s = frappe.get_single("Titan Desk Settings")
	return {
		"user": frappe.session.user,
		"full_name": frappe.utils.get_fullname(frappe.session.user),
		"roles": [r for r in frappe.get_roles() if r.startswith("Titan") or r == "System Manager"],
		"is_manager": is_manager(),
		"supervised_mode": supervised_mode_active(s),
		"supervised_end": str(s.supervised_end) if s.supervised_end else None,
		"automation_engine": s.automation_engine or "FlowForge",
		"zoho_mode": s.zoho_mode,
		"crm_installed": bool(frappe.db.exists("DocType", "CRM Lead")),
		"whatsapp_installed": bool(frappe.db.exists("DocType", "WhatsApp Message")),
		# Live updates: connect to the site's realtime server (same rules as Frappe's desk)
		"sitename": frappe.local.site,
		"socketio_port": frappe.conf.socketio_port,
		"dev_server": bool(getattr(frappe, "_dev_server", 0)),
	}


def supervised_mode_active(s=None):
	s = s or frappe.get_single("Titan Desk Settings")
	if not s.supervised_mode:
		return False
	if not s.supervised_start or not s.supervised_weeks:
		return True
	return frappe.utils.date_diff(frappe.utils.today(), s.supervised_start) < int(s.supervised_weeks) * 7


@frappe.whitelist(methods=["POST"])
def take_over(lead):
	require_lead_access(lead)
	frappe.db.set_value("CRM Lead", lead, {"lead_owner": frappe.session.user, "titan_ai_status": "Paused (human)"})
	log_event("Taken over", lead)
	zoho.push_lead(lead)
	return _lead_state(lead)


@frappe.whitelist(methods=["POST"])
def toggle_ai(lead):
	require_lead_access(lead)
	cur = frappe.db.get_value("CRM Lead", lead, "titan_ai_status")
	new = "Paused" if cur == "Active" else "Active"
	frappe.db.set_value("CRM Lead", lead, "titan_ai_status", new)
	log_event("AI paused" if new == "Paused" else "AI resumed", lead)
	zoho.push_lead(lead)
	return _lead_state(lead)


@frappe.whitelist(methods=["POST"])
def assign(lead, user):
	require_lead_access(lead)
	if user and user != frappe.session.user and not is_manager():
		frappe.throw("Only a Titan Sales Manager can assign leads to someone else.", frappe.PermissionError)
	if user and not frappe.db.exists("User", {"name": user, "enabled": 1}):
		frappe.throw("Unknown user.")
	frappe.db.set_value("CRM Lead", lead, "lead_owner", user or None)
	log_event("Assigned", lead, {"to": user})
	zoho.push_lead(lead)
	return _lead_state(lead)


@frappe.whitelist(methods=["POST"])
def start_zoho_import(from_date, to_date):
	require_manager()
	if "Titan Desk Admin" not in frappe.get_roles() and "System Manager" not in frappe.get_roles():
		frappe.throw("Only a Titan Desk Admin can import from Zoho.", frappe.PermissionError)
	if frappe.utils.getdate(from_date) > frappe.utils.getdate(to_date):
		frappe.throw("From date must be before To date.")
	imp = frappe.get_doc({"doctype": "Titan Zoho Import", "from_date": from_date, "to_date": to_date, "status": "Queued"}).insert()
	frappe.enqueue("titan_desk.zoho.run_import", import_name=imp.name, queue="long", enqueue_after_commit=True)
	return imp.name


def _lead_state(lead):
	return frappe.db.get_value("CRM Lead", lead, ["name", "lead_owner", "titan_ai_status", "titan_escalation_reason", "lead_temperature"], as_dict=True)


@frappe.whitelist()
def get_automation_settings():
	"""I3/I4: the rules FlowForge and the desk share. Read-only; no secrets.
	Managers and the FlowForge API user (Titan Desk Admin) only: it includes the Zoho owner map."""
	require_manager()
	s = frappe.get_single("Titan Desk Settings")
	return {
		"automation_engine": s.automation_engine or "FlowForge",
		"business_hours": {"start": str(s.business_hours_start or ""), "end": str(s.business_hours_end or ""),
			"working_days": [d.strip() for d in (s.working_days or "").split(",") if d.strip()]},
		"followup_hours": [int(h) for h in str(s.default_followup_hours or "").split(",") if h.strip().isdigit()],
		"max_followups": s.default_max_followups,
		"followup_message": s.followup_message,
		"followup_template": s.followup_template,
		"supervised": {"enabled": bool(s.supervised_mode), "active": supervised_mode_active(s), "start": str(s.supervised_start or "") or None,
			"weeks": s.supervised_weeks, "end": str(s.supervised_end) if s.supervised_end else None},
		"automation_sources": [r.lead_source for r in s.automation_sources or []],
		"default_escalation_user": s.default_escalation_user,
		"zoho_owner_map": {r.zoho_owner: r.user for r in s.zoho_owner_map or []},
		"zoho_fallback_user": s.zoho_fallback_user,
		"whatsapp_mode": s.whatsapp_mode, "whatsapp_account": s.whatsapp_account,
		"response_target_minutes": s.response_target_minutes,
		"retention_days": s.retention_days,
	}
