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
		prev_in = frappe.db.get_value("CRM Lead", doc.reference_name, "titan_last_inbound")
		out_filters = {"reference_doctype": "CRM Lead", "reference_name": doc.reference_name, "type": "Outgoing", "name": ["!=", doc.name]}
		if prev_in:
			out_filters["creation"] = [">", prev_in]
		frappe.db.set_value("CRM Lead", doc.reference_name, "titan_last_inbound", doc.creation, update_modified=False)
		log_event("Message in", doc.reference_name, {"message": doc.name})
		if frappe.db.exists("WhatsApp Message", out_filters):
			# The customer replied to something we sent since their last message: a follow-up answered (I10).
			log_event("Follow-up answered", doc.reference_name, {"message": doc.name})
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


def on_lead_before_insert(doc, method=None):
	"""B1: no follow-up at insert. The first follow-up is scheduled after the first outbound message.
	AI status is Active only for sources selected in Titan Desk Settings."""
	if doc.get("titan_ai_status") in (None, "", "Active"):
		doc.titan_ai_status = "Active" if doc.source and doc.source in automation_sources() else "Paused"
	doc.titan_next_followup = None


def on_lead_insert(doc, method=None):
	log_event("Lead created", doc.name, {"source": doc.source})


def normalise_phone(value):
	"""I5: store numbers as +<country code><number>. 09588625216 / 9588625216 / 91 95886 25216 -> +919588625216;
	numbers that start with + or 00 keep their country code. Anything that is not clearly one phone number
	(several numbers, an extension, too short or too long) is returned unchanged."""
	if not value:
		return value
	raw = str(value).strip()
	if re.search(r"[,;/]|ext|\bx\s*\d", raw, re.IGNORECASE):
		return raw
	digits = re.sub(r"\D", "", raw)
	if not digits:
		return raw
	if raw.startswith("+"):
		intl = digits
	elif digits.startswith("00"):
		intl = digits[2:]
	elif len(digits) == 11 and digits.startswith("0"):
		intl = "91" + digits[1:]
	elif len(digits) == 10 and digits[0] != "0":
		intl = "91" + digits
	elif len(digits) == 12 and digits.startswith("91"):
		intl = digits
	elif len(digits) == 13 and digits.startswith("091"):
		intl = digits[1:]
	else:
		return raw
	if intl.startswith("910") and len(intl) == 13:  # "+91 (0) 98765 43210"
		intl = "91" + intl[3:]
	if intl.startswith("0") or not 8 <= len(intl) <= 15:
		return raw
	if intl.startswith("91") and len(intl) != 12:
		return raw
	return "+" + intl


def on_lead_validate(doc, method=None):
	for field in ("mobile_no", "phone"):
		if doc.get(field):
			doc.set(field, normalise_phone(doc.get(field)))


def on_contact_validate(doc, method=None):
	"""WhatsApp needs the country code: add it to Contact numbers (main fields and every phone row)."""
	for field in ("mobile_no", "phone"):
		if doc.get(field):
			doc.set(field, normalise_phone(doc.get(field)))
	for row in doc.get("phone_nos") or []:
		if row.phone:
			row.phone = normalise_phone(row.phone)


def mark_spec_complete(lead, old, new):
	"""I10: log the day a lead's requirement first becomes fully captured."""
	if (new or 0) >= 100 and (old or 0) < 100:
		log_event("Spec complete", lead)


def on_lead_update(doc, method=None):
	before = doc.get_doc_before_save()
	if before:
		mark_spec_complete(doc.name, before.get("titan_spec_completeness"), doc.get("titan_spec_completeness"))
	if before and before.lead_temperature != doc.lead_temperature and doc.lead_temperature == "Hot":
		from titan_desk.escalation import apply_rules_for_temperature
		apply_rules_for_temperature(doc.name, "Hot")
