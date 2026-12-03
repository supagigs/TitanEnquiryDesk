import json
import re

import frappe


def log_event(event, lead=None, data=None, user=None):
	frappe.get_doc({
		"doctype": "Titan Desk Event", "event": event, "lead": lead,
		"user": user or frappe.session.user, "data": json.dumps(data or {}, default=str),
	}).insert(ignore_permissions=True)
	if lead:
		frappe.publish_realtime("titan_desk_update", {"lead": lead, "event": event}, after_commit=True)


def on_whatsapp_message(doc, method=None):
	if doc.reference_doctype != "CRM Lead" or not doc.reference_name:
		return
	if doc.type == "Incoming":
		frappe.db.set_value("CRM Lead", doc.reference_name, "titan_last_inbound", doc.creation, update_modified=False)
		log_event("Message in", doc.reference_name, {"message": doc.name})
		from titan_desk.escalation import evaluate_message
		frappe.db.set_value("CRM Lead", doc.reference_name, {"titan_followup_count": 0, "titan_next_followup": None}, update_modified=False)
		evaluate_message(doc.reference_name, doc.message or "", has_attachment=bool(doc.attach))
	else:
		log_event("Message out", doc.reference_name, {"message": doc.name})
		from titan_desk.followups import automation_by_desk, schedule_next
		if automation_by_desk() and frappe.db.get_value("CRM Lead", doc.reference_name, "titan_ai_status") == "Active" and not frappe.db.get_value("CRM Lead", doc.reference_name, "titan_next_followup"):
			schedule_next(doc.reference_name)


def automation_sources():
	return [r.lead_source for r in frappe.get_single("Titan Desk Settings").get("automation_sources") or []]


def on_lead_insert(doc, method=None):
	"""B1: no follow-up at insert. The first follow-up is scheduled after the first outbound message.
	AI status is Active only for sources selected in Titan Desk Settings."""
	log_event("Lead created", doc.name, {"source": doc.source})
	if doc.get("titan_ai_status") in (None, "", "Active"):
		status = "Active" if doc.source and doc.source in automation_sources() else "Paused"
		frappe.db.set_value("CRM Lead", doc.name, {"titan_ai_status": status, "titan_next_followup": None}, update_modified=False)


def normalise_phone(value):
	"""I5: E.164 for Indian numbers. 09588625216 / 9588625216 / 91 95886 25216 -> +919588625216; other country codes kept."""
	if not value:
		return value
	raw = str(value).strip()
	digits = re.sub(r"\D", "", raw)
	if not digits:
		return raw
	if raw.startswith("+") or raw.startswith("00"):
		digits = digits[2:] if raw.startswith("00") else digits
		return "+" + digits
	if len(digits) == 11 and digits.startswith("0"):
		return "+91" + digits[1:]
	if len(digits) == 10:
		return "+91" + digits
	if len(digits) == 12 and digits.startswith("91"):
		return "+" + digits
	return "+" + digits


def on_lead_validate(doc, method=None):
	for field in ("mobile_no", "phone"):
		if doc.get(field):
			doc.set(field, normalise_phone(doc.get(field)))


def on_lead_update(doc, method=None):
	before = doc.get_doc_before_save()
	if before and before.lead_temperature != doc.lead_temperature and doc.lead_temperature == "Hot":
		from titan_desk.escalation import apply_rules_for_temperature
		apply_rules_for_temperature(doc.name, "Hot")
