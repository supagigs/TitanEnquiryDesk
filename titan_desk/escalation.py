import frappe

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
	values = {"titan_escalation_reason": rule.reason_label}
	# BR10: a Stopped AI (archived, Lost, Converted) stays Stopped; "Paused (escalated)" would let Mark handled switch it back on.
	if rule.action_pause_ai and frappe.db.get_value("CRM Lead", lead, "titan_ai_status") != "Stopped":
		values["titan_ai_status"] = "Paused (escalated)"
	set_lead(lead, values, how=f"Rule {rule.name}")
	assignee = rule.assign_to or frappe.db.get_value("CRM Lead", lead, "lead_owner") or frappe.db.get_single_value("Titan Desk Settings", "default_escalation_user")
	if rule.action_assign and not assignee:
		frappe.log_error(title="Titan Desk: escalation not assigned", message=f"Rule {rule.name} on {lead}: no rule assignee, lead owner or default escalation user.")
	if rule.action_assign and assignee:
		if not frappe.db.exists("ToDo", {"reference_type": "CRM Lead", "reference_name": lead, "allocated_to": assignee, "status": "Open"}):
			assign_internal({"doctype": "CRM Lead", "name": lead, "assign_to": [assignee], "description": rule.reason_label})
	log_event("Escalated", lead, {"rule": rule.name, "reason": rule.reason_label, "message": message})
	return rule.name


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
