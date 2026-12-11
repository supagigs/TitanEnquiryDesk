"""Whitelisted desk APIs. Every call checks the desk role and lead access on the server."""

import frappe

from titan_desk import zoho
from titan_desk.events import log_event
from titan_desk.permissions import is_admin, is_manager, require_desk_user, require_lead_access, require_manager


@frappe.whitelist()
def get_boot():
	require_desk_user()
	s = frappe.get_single("Titan Desk Settings")
	return {
		"user": frappe.session.user,
		"full_name": frappe.utils.get_fullname(frappe.session.user),
		"roles": [r for r in frappe.get_roles() if r.startswith("Titan") or r == "System Manager"],
		"is_manager": is_manager(),
		"is_admin": is_admin(),
		"flowforge_page": is_manager(),  # G14/BR22: Titan Sales Managers and Admins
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
	"""A person takes the lead: owner = me, AI on hold. An escalation stays until Mark handled / Resume AI."""
	from titan_desk.events import set_lead
	require_lead_access(lead)
	# Allowed on an archived lead too (owner, 7 Dec 2026): it stays archived and hidden; the AI stays off (not Active).
	set_lead(lead, {"lead_owner": frappe.session.user, "titan_ai_status": "Paused (human)"}, how="Take over")
	log_event("Taken over", lead)
	zoho.push_lead(lead)
	return _lead_state(lead)


@frappe.whitelist(methods=["POST"])
def toggle_ai(lead):
	"""Active → "Paused" (a person's hold). Anything else → Active with Resume AI semantics (B2/B3, BR3):
	the escalation, if any, ends. Archived leads: refused until restored (BR10)."""
	from titan_desk.desk import _ai_state, _refuse_if_archived
	from titan_desk.escalation import end_escalation
	from titan_desk.events import set_lead
	require_lead_access(lead)
	_refuse_if_archived(_ai_state(lead))
	cur = frappe.db.get_value("CRM Lead", lead, "titan_ai_status")
	if cur == "Active":
		set_lead(lead, {"titan_ai_status": "Paused"}, how="Pause AI")
		log_event("AI paused", lead, {"how": "Pause AI"})
	else:
		end_escalation(lead, "Resume AI")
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
		# 1.1.0 (G9, BR20): each salesperson's own follow-up timing
		"user_timing": _user_timing(),
		# 1.1.0 (C4, G12): templates by purpose and company details for placeholders
		"template_purposes": [{"purpose": r.purpose, "template": r.template, "placeholder_map": _json(r.placeholder_map),
			"approved": _template_approved(r.template)} for r in s.get("template_purposes") or []],
		"company_website": s.company_website, "company_email": s.company_email,
		# 1.1.0 (E2): FlowForge treats these numbers as test leads
		"test_phone_numbers": _test_numbers(s.test_phone_numbers),
		# 1.1.0 (G16, BR21): who to notify when an escalation passes the response target
		"escalation_managers": escalation_manager_users(s),
		"knowledge_review_days": s.knowledge_review_days or 90,
	}


def _json(value):
	if not value or isinstance(value, dict):
		return value or {}
	try:
		return frappe.parse_json(value) or {}
	except Exception:
		return {}


def _template_approved(template):
	if not template or not frappe.db.exists("DocType", "WhatsApp Templates"):
		return False
	return (frappe.db.get_value("WhatsApp Templates", template, "status") or "").upper() == "APPROVED"


def _test_numbers(raw):
	from titan_desk.phone import normalise
	return [normalise(n.strip()) for n in (raw or "").replace(",", "\n").splitlines() if n.strip()]


def _user_timing():
	return frappe.get_all("Titan Follow-up Preference", fields=["user", "followup_hours", "max_followups", "quiet_start", "quiet_end", "enabled"],
		order_by="user asc")


def manager_candidates():
	"""Enabled users with the Titan Sales Manager role (the only people who can be chosen as managers to notify)."""
	users = frappe.get_all("Has Role", filters={"role": "Titan Sales Manager", "parenttype": "User",
		"parent": ["not in", ["Administrator", "Guest"]]}, pluck="parent", distinct=True)
	return frappe.get_all("User", filters={"name": ["in", users], "enabled": 1}, fields=["name", "full_name"],
		order_by="full_name asc") if users else []


def escalation_manager_users(s=None):
	"""G16/BR21: the managers chosen in Settings (enabled ones); if none are chosen, every Titan Sales Manager."""
	s = s or frappe.get_single("Titan Desk Settings")
	chosen = [r.user for r in s.get("escalation_managers") or [] if r.user]
	if chosen:
		enabled = set(frappe.get_all("User", filters={"name": ["in", chosen], "enabled": 1}, pluck="name"))
		return [u for u in chosen if u in enabled]
	return [u.name for u in manager_candidates()]


# ---------------------------------------------------------------- desk Settings page (G9, G12, G16, E2)
ALERT_SETTINGS = ("alert_draft_minutes", "alert_unanswered_minutes", "alert_manager_minutes", "alert_check_minutes")  # 1.1.3
MANAGER_SETTINGS = ("response_target_minutes", "escalation_managers", "company_website", "company_email", "knowledge_review_days",
	*ALERT_SETTINGS)
ADMIN_SETTINGS = ("test_phone_numbers", "flowforge_user", "automation_engine", "simulated_whatsapp_account",
	"auto_send_replies", "auto_send_test_only")


@frappe.whitelist()
def get_desk_settings():
	require_desk_user()
	s = frappe.get_single("Titan Desk Settings")
	admin = is_admin()
	return {
		"can_edit": is_manager(), "is_admin": admin,
		"response_target_minutes": s.response_target_minutes,
		"escalation_managers": [r.user for r in s.get("escalation_managers") or [] if r.user],
		"manager_candidates": manager_candidates(),
		"company_website": s.company_website, "company_email": s.company_email,
		"test_phone_numbers": s.test_phone_numbers if admin else None,
		"knowledge_review_days": s.knowledge_review_days or 90,
		"automation_engine": s.automation_engine or "FlowForge",
		"flowforge_user": s.flowforge_user, "simulated_whatsapp_account": s.simulated_whatsapp_account,
		# 1.1.2: auto-send AI replies (admins change them; everyone sees them and whether supervised mode overrides them)
		"auto_send_replies": frappe.utils.cint(s.get("auto_send_replies")),
		"auto_send_test_only": frappe.utils.cint(s.get("auto_send_test_only")),
		"supervised_active": supervised_mode_active(s), "supervised_end": str(s.supervised_end) if s.supervised_end else None,
		# 1.1.3: unattended alerts (managers and admins change them, like the response target)
		**{k: frappe.utils.cint(s.get(k)) for k in ALERT_SETTINGS},
	}


@frappe.whitelist(methods=["POST"])
def save_desk_settings(values):
	"""Managers save the desk's settings; test numbers, the FlowForge user, the automation engine and the simulated
	WhatsApp account are admin-only. Titan Desk Settings.validate checks that managers to notify are Titan Sales Managers."""
	require_manager()
	values = frappe.parse_json(values) if isinstance(values, str) else (values or {})
	unknown = [k for k in values if k not in MANAGER_SETTINGS + ADMIN_SETTINGS]
	if unknown:
		frappe.throw(f"These settings can't be changed here: {', '.join(unknown)}.")
	if any(k in ADMIN_SETTINGS for k in values) and not is_admin():
		frappe.throw("Only a Titan Desk Admin can change test numbers, the FlowForge user, the automation engine, the "
			"simulated WhatsApp account or auto-send.", frappe.PermissionError)
	s = frappe.get_single("Titan Desk Settings")
	for k, v in values.items():
		if k == "escalation_managers":
			users = [u.get("user") if isinstance(u, dict) else u for u in (v or [])]
			s.set("escalation_managers", [{"user": u} for u in users if u])
		elif k in ("auto_send_replies", "auto_send_test_only"):
			s.set(k, 1 if frappe.utils.cint(v) else 0)
		elif k in ("response_target_minutes", "knowledge_review_days"):
			s.set(k, frappe.utils.cint(v) if v not in (None, "") else None)
		elif k in ALERT_SETTINGS:
			n = frappe.utils.cint(v) if v not in (None, "") else 0
			if n < 0:
				frappe.throw("Alert minutes can't be negative (0 turns an alert off).")
			if k == "alert_check_minutes" and n < 1:
				frappe.throw("Check every (minutes) must be at least 1.")
			s.set(k, n)
		else:
			s.set(k, v or None)
	s.save(ignore_permissions=True)
	return get_desk_settings()
