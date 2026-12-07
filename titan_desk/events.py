import json

import frappe


AUDITED_FIELDS = {
	"titan_ai_status": "AI status", "lead_temperature": "Temperature", "titan_escalation_reason": "Escalation reason",
	"titan_product_line": "Product line", "status": "Stage",
}


def actor_for(user=None):
	"""1.1.0 (G1): changes made by the FlowForge API user (Titan Desk Settings) or by scheduled jobs are
	Automation; the rest are Person."""
	user = user or frappe.session.user
	ff = frappe.db.get_single_value("Titan Desk Settings", "flowforge_user")
	if (ff and user == ff) or frappe.flags.in_scheduler:
		return "Automation"
	return "Person"


def lead_label(lead):
	if not lead:
		return None
	v = frappe.db.get_value("CRM Lead", lead, ["organization", "lead_name"], as_dict=True)
	return ((v.organization or v.lead_name) if v else None) or lead


def log_event(event, lead=None, data=None, user=None, field=None, old=None, new=None, actor=None):
	user = user or frappe.session.user
	frappe.get_doc({
		"doctype": "Titan Desk Event", "event": event, "lead": lead, "lead_label": lead_label(lead),
		"user": user, "data": json.dumps(data or {}, default=str), "actor": actor or actor_for(user),
		"field": field, "old_value": None if old is None else str(old)[:140], "new_value": None if new is None else str(new)[:140],
	}).insert(ignore_permissions=True)
	if lead:
		frappe.publish_realtime("titan_desk_update", {"lead": lead, "event": event}, after_commit=True)


def set_lead(lead, values, how=None, update_modified=True):
	"""Write lead values with frappe.db.set_value and log every audited field that changes (1.1.0, G1, BR17).
	Use this instead of frappe.db.set_value for AI status, temperature, escalation reason, product line and stage.
	Saves through doc.save() are logged by on_lead_update instead."""
	audited = [f for f in values if f in AUDITED_FIELDS]
	before = frappe.db.get_value("CRM Lead", lead, audited, as_dict=True) if audited else {}
	frappe.db.set_value("CRM Lead", lead, values, update_modified=update_modified)
	for f in audited:
		old, new = (before or {}).get(f), values.get(f)
		if (old or "") != (new or ""):
			log_event("Field changed", lead, {"label": AUDITED_FIELDS[f], "how": how}, field=f, old=old or "", new=new or "")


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
		if not doc.get("titan_ignored"):
			evaluate_message(doc.reference_name, doc.message or "", has_attachment=bool(doc.attach), message=doc.name)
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


def normalise_phone(value, country=None):
	"""Number with its country code (see titan_desk.phone). Without a country, Titan Desk Settings' default is used."""
	from titan_desk.phone import normalise
	return normalise(value, country)


def on_lead_validate(doc, method=None):
	from titan_desk.phone import lead_country
	country = lead_country(doc)
	for field in ("mobile_no", "phone"):
		if doc.get(field):
			doc.set(field, normalise_phone(doc.get(field), country))


def on_contact_validate(doc, method=None):
	"""WhatsApp needs the country code: add it to Contact numbers (main fields and every phone row),
	using the contact's address country, else the Default country."""
	from titan_desk.phone import contact_country
	country = contact_country(doc)
	for field in ("mobile_no", "phone"):
		if doc.get(field):
			doc.set(field, normalise_phone(doc.get(field), country))
	for row in doc.get("phone_nos") or []:
		if row.phone:
			row.phone = normalise_phone(row.phone, country)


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
