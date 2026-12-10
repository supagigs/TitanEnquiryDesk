"""Install / migrate helpers. Everything here is idempotent."""

import re

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

ROLES = {
	"Titan Sales User": "Uses the desk: reads and replies to enquiries, approves replies on own leads, books calls.",
	"Titan Sales Manager": "All leads, reassignment, approvals, escalation rules and cadences, reports.",
	"Titan Desk Admin": "Desk settings, Zoho connection and import, spec templates, retention.",
}

LEAD_FIELDS = [
	dict(fieldname="titan_section", fieldtype="Section Break", label="Titan Enquiry Desk", insert_after="facebook", collapsible=1),
	dict(fieldname="titan_ai_status", fieldtype="Select", label="AI status", options="Active\nPaused\nPaused (human)\nPaused (escalated)\nPaused (call booked)\nStopped", default="Active", insert_after="titan_section", in_standard_filter=1),
	dict(fieldname="titan_product_line", fieldtype="Link", label="Product line", options="Titan Spec Template", insert_after="titan_ai_status"),
	dict(fieldname="titan_spec_json", fieldtype="JSON", label="Captured requirement", insert_after="titan_product_line"),
	dict(fieldname="titan_spec_completeness", fieldtype="Percent", label="Requirement captured", read_only=1, insert_after="titan_spec_json"),
	dict(fieldname="titan_cb1", fieldtype="Column Break", insert_after="titan_spec_completeness"),
	dict(fieldname="titan_escalation_reason", fieldtype="Data", label="Escalation reason", insert_after="titan_cb1"),
	dict(fieldname="titan_ai_summary", fieldtype="Small Text", label="AI summary", insert_after="titan_escalation_reason"),
	dict(fieldname="titan_next_followup", fieldtype="Datetime", label="Next follow-up", insert_after="titan_ai_summary"),
	dict(fieldname="titan_followup_count", fieldtype="Int", label="Follow-ups sent", default="0", read_only=1, insert_after="titan_next_followup"),
	dict(fieldname="titan_last_inbound", fieldtype="Datetime", label="Last customer message", read_only=1, insert_after="titan_followup_count"),
	dict(fieldname="titan_enquiry_message", fieldtype="Small Text", label="Enquiry message", insert_after="titan_last_inbound"),
	dict(fieldname="titan_source_ref", fieldtype="Data", label="Source reference ID", insert_after="titan_enquiry_message", description="e.g. IndiaMART query ID"),
	dict(fieldname="titan_country", fieldtype="Link", label="Country", options="Country", insert_after="titan_source_ref", description="Used for the phone country code. Empty: Organization address country, else Default country in Titan Desk Settings"),
	dict(fieldname="titan_zoho_id", fieldtype="Data", label="Zoho lead ID", read_only=1, unique=1, insert_after="titan_source_ref"),
	# 1.1.0 (D1): English stays in the existing fields; the customer's own words are kept here
	dict(fieldname="titan_originals_section", fieldtype="Section Break", label="Original language", insert_after="titan_country", collapsible=1),
	dict(fieldname="titan_enquiry_original", fieldtype="Text", label="Enquiry (original)", insert_after="titan_originals_section"),
	dict(fieldname="titan_spec_original_json", fieldtype="JSON", label="Captured requirement (original)", insert_after="titan_enquiry_original"),
	dict(fieldname="titan_summary_original", fieldtype="Text", label="AI summary (original)", insert_after="titan_spec_original_json"),
	# 1.1.0 (E2, E4): test leads (admins only) and archive
	dict(fieldname="titan_flags_section", fieldtype="Section Break", label="Desk flags", insert_after="titan_summary_original", collapsible=1),
	dict(fieldname="titan_is_test", fieldtype="Check", label="Test lead", insert_after="titan_flags_section",
		description="Only Titan Desk Admins see and work on test leads. Set from the test phone numbers in Titan Desk Settings, or by an admin."),
	dict(fieldname="titan_archived", fieldtype="Check", label="Archived", read_only=1, insert_after="titan_is_test"),
	dict(fieldname="titan_archived_on", fieldtype="Datetime", label="Archived on", read_only=1, insert_after="titan_archived"),
	# 1.1.1 (4): repeat buyer; titan_repeat_buyer_manual = set or cleared by hand (never overwritten automatically)
	# no_copy (review, 8 Dec 2026): a duplicated lead works the rule out for itself
	dict(fieldname="titan_repeat_buyer", fieldtype="Check", label="Repeat buyer", no_copy=1, insert_after="titan_archived_on"),
	dict(fieldname="titan_repeat_buyer_manual", fieldtype="Check", label="Repeat buyer set by hand", read_only=1, no_copy=1, insert_after="titan_repeat_buyer"),
	# 1.1.1 (2): quote sent tracking
	dict(fieldname="titan_quote_section", fieldtype="Section Break", label="Quote and dispatch", insert_after="titan_repeat_buyer_manual", collapsible=1),
	dict(fieldname="titan_quote_sent_on", fieldtype="Datetime", label="Quote sent on", insert_after="titan_quote_section"),
	dict(fieldname="titan_quote_reference", fieldtype="Data", label="Quote reference", insert_after="titan_quote_sent_on"),
	dict(fieldname="titan_quote_count", fieldtype="Int", label="Quotes sent", insert_after="titan_quote_reference"),
	# 1.1.1 (3): one dispatch per lead; MTC, LR and invoice sent / not sent with dates
	dict(fieldname="titan_dispatch_cb", fieldtype="Column Break", insert_after="titan_quote_count"),
	dict(fieldname="titan_dispatch_date", fieldtype="Date", label="Dispatch date", insert_after="titan_dispatch_cb"),
	# no_copy: a duplicated lead never inherits a document's sent / receipt state (the reminders follow it)
	dict(fieldname="titan_mtc_sent_on", fieldtype="Datetime", label="Test certificate (MTC) sent on", no_copy=1, insert_after="titan_dispatch_date"),
	dict(fieldname="titan_lr_sent_on", fieldtype="Datetime", label="Lorry receipt (LR) sent on", no_copy=1, insert_after="titan_mtc_sent_on"),
	dict(fieldname="titan_invoice_sent_on", fieldtype="Datetime", label="Invoice sent on", no_copy=1, insert_after="titan_lr_sent_on"),
	# 1.1.1 (3, owner answer 8 Dec 2026): documents go by email; the customer is asked on WhatsApp to confirm receipt, with
	# reminders after 1, 2 and 4 business days until a person marks it received (dispatch.py)
	dict(fieldname="titan_doc_receipt_section", fieldtype="Section Break", label="Document receipts", insert_after="titan_invoice_sent_on", collapsible=1),
	dict(fieldname="titan_mtc_received_on", fieldtype="Datetime", label="MTC received (confirmed) on", read_only=1, no_copy=1, insert_after="titan_doc_receipt_section"),
	dict(fieldname="titan_mtc_reminders", fieldtype="Int", label="MTC reminders sent", read_only=1, no_copy=1, insert_after="titan_mtc_received_on"),
	dict(fieldname="titan_mtc_last_reminder", fieldtype="Datetime", label="MTC last reminder", read_only=1, no_copy=1, insert_after="titan_mtc_reminders"),
	dict(fieldname="titan_doc_receipt_cb1", fieldtype="Column Break", insert_after="titan_mtc_last_reminder"),
	dict(fieldname="titan_lr_received_on", fieldtype="Datetime", label="LR received (confirmed) on", read_only=1, no_copy=1, insert_after="titan_doc_receipt_cb1"),
	dict(fieldname="titan_lr_reminders", fieldtype="Int", label="LR reminders sent", read_only=1, no_copy=1, insert_after="titan_lr_received_on"),
	dict(fieldname="titan_lr_last_reminder", fieldtype="Datetime", label="LR last reminder", read_only=1, no_copy=1, insert_after="titan_lr_reminders"),
	dict(fieldname="titan_doc_receipt_cb2", fieldtype="Column Break", insert_after="titan_lr_last_reminder"),
	dict(fieldname="titan_invoice_received_on", fieldtype="Datetime", label="Invoice received (confirmed) on", read_only=1, no_copy=1, insert_after="titan_doc_receipt_cb2"),
	dict(fieldname="titan_invoice_reminders", fieldtype="Int", label="Invoice reminders sent", read_only=1, no_copy=1, insert_after="titan_invoice_received_on"),
	dict(fieldname="titan_invoice_last_reminder", fieldtype="Datetime", label="Invoice last reminder", read_only=1, no_copy=1, insert_after="titan_invoice_reminders"),
	# 1.1.1 (owner, D2 and D5b, 8 Dec 2026): why a due reminder couldn't go (set by the send, cleared when one goes, the
	# document is received or sent again); which email (Communication) carries the document, and when it was opened
	# (Frappe's email-open tracking: opening it marks the document received)
	dict(fieldname="titan_mtc_waiting", fieldtype="Small Text", label="MTC reminder waiting", read_only=1, no_copy=1, insert_after="titan_mtc_last_reminder"),
	dict(fieldname="titan_mtc_email", fieldtype="Data", label="MTC email (Communication)", read_only=1, no_copy=1, hidden=1, insert_after="titan_mtc_waiting"),
	dict(fieldname="titan_mtc_opened_on", fieldtype="Datetime", label="MTC email opened on", read_only=1, no_copy=1, insert_after="titan_mtc_email"),
	dict(fieldname="titan_lr_waiting", fieldtype="Small Text", label="LR reminder waiting", read_only=1, no_copy=1, insert_after="titan_lr_last_reminder"),
	dict(fieldname="titan_lr_email", fieldtype="Data", label="LR email (Communication)", read_only=1, no_copy=1, hidden=1, insert_after="titan_lr_waiting"),
	dict(fieldname="titan_lr_opened_on", fieldtype="Datetime", label="LR email opened on", read_only=1, no_copy=1, insert_after="titan_lr_email"),
	dict(fieldname="titan_invoice_waiting", fieldtype="Small Text", label="Invoice reminder waiting", read_only=1, no_copy=1, insert_after="titan_invoice_last_reminder"),
	dict(fieldname="titan_invoice_email", fieldtype="Data", label="Invoice email (Communication)", read_only=1, no_copy=1, hidden=1, insert_after="titan_invoice_waiting"),
	dict(fieldname="titan_invoice_opened_on", fieldtype="Datetime", label="Invoice email opened on", read_only=1, no_copy=1, insert_after="titan_invoice_email"),
	# 1.1.2 (Direct chats): other WhatsApp numbers whose chats were linked to this lead (one per line); later messages
	# from them link to it too (titan_desk/direct.py)
	dict(fieldname="titan_other_numbers", fieldtype="Small Text", label="Other WhatsApp numbers", read_only=1, insert_after="titan_country",
		description="Numbers whose chats were linked to this lead in Titan Desk. Later messages from them go to this lead."),
]

# 1.1.0 (G4): messages FlowForge marked as needing no reply
WHATSAPP_FIELDS = [
	dict(fieldname="titan_ignored", fieldtype="Check", label="Ignored by Titan desk", no_copy=1, insert_after="reference_name"),
	dict(fieldname="titan_ignore_reason", fieldtype="Data", label="Ignore reason", insert_after="titan_ignored"),
	dict(fieldname="titan_by_person", fieldtype="Check", label="Sent by a person in the Titan desk", read_only=1, no_copy=1, insert_after="titan_ignore_reason"),
]

# 1.1.0 (F2): structured catalogue fields on ERPNext Item (only if ERPNext is installed)
ITEM_FIELDS = [
	dict(fieldname="titan_catalogue_section", fieldtype="Section Break", label="Titan catalogue", insert_after="description", collapsible=1),
	dict(fieldname="titan_product_line", fieldtype="Link", label="Product line", options="Titan Spec Template", insert_after="titan_catalogue_section"),
	dict(fieldname="titan_grade_equivalents", fieldtype="Small Text", label="Grade and equivalents", insert_after="titan_product_line"),
	dict(fieldname="titan_size_range", fieldtype="Data", label="Size range", insert_after="titan_grade_equivalents"),
	dict(fieldname="titan_catalogue_cb", fieldtype="Column Break", insert_after="titan_size_range"),
	dict(fieldname="titan_supply_condition", fieldtype="Small Text", label="Supply condition", insert_after="titan_catalogue_cb"),
	dict(fieldname="titan_testing_documents", fieldtype="Small Text", label="Testing and documents", insert_after="titan_supply_condition"),
]

SPEC_TEMPLATES = {
	"Drilling tool": ["Tool type", "Diameter (mm)", "Rig model / max torque", "Soil condition", "Quantity", "Site location", "Required by"],
	"Forging": ["Component", "Material grade", "Dimensions or drawing", "Weight per piece", "Quantity", "Heat treatment & tests", "Required by"],
	"Flange": ["Type & size", "Material grade", "Pressure class", "Quantity", "Test certificate", "Delivery location", "Required by"],
	"Machining & fabrication": ["Drawing", "Material", "Tolerances", "Quantity", "Finish", "Delivery location", "Required by"],
}

ESCALATION_RULES = [
	("Price asked", "Keyword", "price\nrate\ncost\nquote\nquotation\ndiscount", "Asked for price", 10),
	("Delivery date asked", "Keyword", "delivery date\nhow soon\nby when\nlead time\ndispatch", "Asked for delivery date", 20),
	("Complaint", "Keyword", "complaint\ndefect\nproblem with\nnot working\nrejected", "Complaint", 5),
	("Drawing received", "Attachment received", None, "Drawing to review", 15),
	("Hot lead", "Lead temperature", None, "Hot lead", 30),
]


def after_install():
	after_migrate()


def after_migrate():
	ensure_roles()
	ensure_lead_fields()
	ensure_permissions()
	ensure_defaults()


# CRM access the desk roles need, added as Custom DocPerm (visible in Role Permission Manager).
CRM_PERMS = {
	"CRM Lead": {"Titan Sales User": dict(read=1, write=1, create=1, report=1, email=1, share=1),
		"Titan Sales Manager": dict(read=1, write=1, create=1, delete=1, report=1, export=1, email=1, share=1),
		"Titan Desk Admin": dict(read=1, write=1, create=1, report=1, export=1)},
	"CRM Lead Status": {r: dict(read=1) for r in ROLES},
	"CRM Lead Source": {r: dict(read=1) for r in ROLES},
	# Read only (1.1.0 security review): nothing a Titan user does needs to create WhatsApp messages through REST. The
	# desk, approvals and Frappe CRM's WhatsApp panel insert them server-side with ignore_permissions; a REST create let
	# a user store forged "sent" records or send outside the desk. create=0 also removes it from sites set up before.
	"WhatsApp Message": {r: dict(read=1, create=0, write=0, delete=0) for r in ROLES},
	"WhatsApp Templates": {r: dict(read=1) for r in ROLES},
}


# 1.1.0 security (owner, 7 Dec 2026): Frappe CRM's own sales roles get WhatsApp Message read only, like Titan's roles,
# so nobody can create or edit messages (forged customer messages, fake "sent" records) through the API. Frappe CRM's
# WhatsApp panel is unaffected: it sends, replies and reacts server-side. Only rows CRM created are changed.
LOCKED_ROLE_PERMS = {"WhatsApp Message": {r: dict(create=0, write=0, delete=0) for r in ("Sales User", "Sales Manager")}}


def ensure_permissions():
	from frappe.permissions import add_permission, update_permission_property
	for doctype, roles in LOCKED_ROLE_PERMS.items():
		for role, props in roles.items():
			if frappe.db.exists("Custom DocPerm", {"parent": doctype, "role": role, "permlevel": 0}):
				for k, v in props.items():
					update_permission_property(doctype, role, 0, k, v, validate=False)
	for doctype, roles in CRM_PERMS.items():
		if not frappe.db.exists("DocType", doctype):
			continue
		for role, props in roles.items():
			if not frappe.db.exists("Custom DocPerm", {"parent": doctype, "role": role, "permlevel": 0}):
				add_permission(doctype, role, 0)
			for k, v in props.items():
				update_permission_property(doctype, role, 0, k, v, validate=False)


def ensure_roles():
	for role, desc in ROLES.items():
		if not frappe.db.exists("Role", role):
			frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1, "description": desc}).insert(ignore_permissions=True)


def ensure_lead_fields():
	if frappe.db.exists("DocType", "CRM Lead"):
		create_custom_fields({"CRM Lead": LEAD_FIELDS}, update=True)
	if frappe.db.exists("DocType", "WhatsApp Message"):
		create_custom_fields({"WhatsApp Message": WHATSAPP_FIELDS}, update=True)
	if frappe.db.exists("DocType", "Item"):
		create_custom_fields({"Item": ITEM_FIELDS}, update=True)


def ensure_defaults():
	for line, labels in SPEC_TEMPLATES.items():
		if not frappe.db.exists("Titan Spec Template", line):
			frappe.get_doc({
				"doctype": "Titan Spec Template", "product_line": line, "enabled": 1,
				"fields": [{"fieldname": clean(l), "label": l, "required": 1, "ask_order": i + 1} for i, l in enumerate(labels)],
			}).insert(ignore_permissions=True)
	for name, trigger, kw, reason, prio in ESCALATION_RULES:
		if not frappe.db.exists("Titan Escalation Rule", name):
			frappe.get_doc({
				"doctype": "Titan Escalation Rule", "rule_name": name, "trigger": trigger, "keywords": kw,
				"temperature": "Hot" if trigger == "Lead temperature" else None, "reason_label": reason, "priority": prio,
				"action_assign": 1, "action_notify": 1, "action_pause_ai": 1,
			}).insert(ignore_permissions=True)
	for row in frappe.get_all("Titan Spec Field", fields=["name", "label", "fieldname"]):
		if row.fieldname != clean(row.label) and row.fieldname == frappe.scrub(row.label):
			frappe.db.set_value("Titan Spec Field", row.name, "fieldname", clean(row.label))
	if frappe.db.exists("DocType", "CRM Lead Source") and not frappe.db.exists("CRM Lead Source", "IndiaMART"):
		frappe.get_doc({"doctype": "CRM Lead Source", "source_name": "IndiaMART"}).insert(ignore_permissions=True)
	# 1.1.2 (Direct chats): a lead created from a WhatsApp chat in the desk has source "WhatsApp"
	if frappe.db.exists("DocType", "CRM Lead Source") and not frappe.db.exists("CRM Lead Source", "WhatsApp"):
		frappe.get_doc({"doctype": "CRM Lead Source", "source_name": "WhatsApp"}).insert(ignore_permissions=True)
	s = frappe.get_single("Titan Desk Settings")
	changed = False
	# Seed IndiaMART once. If an admin later empties the list (to pause automation), migrate must not refill it.
	if not frappe.db.get_default("titan_desk_sources_seeded"):
		if not s.get("automation_sources") and frappe.db.exists("CRM Lead Source", "IndiaMART"):
			s.append("automation_sources", {"lead_source": "IndiaMART"})
			changed = True
		frappe.db.set_default("titan_desk_sources_seeded", "1")
	for field, value in {"supervised_start": frappe.utils.today(), "zoho_mode": "Simulated", "whatsapp_mode": "Simulated", "automation_engine": "FlowForge", "default_country": "India", "knowledge_review_days": 90}.items():
		if not s.get(field):
			s.set(field, value)
			changed = True
	if changed:
		s.save(ignore_permissions=True)


def before_uninstall():
	"""Remove only Titan's own custom fields. CRM data stays."""
	for doctype, fields in (("CRM Lead", LEAD_FIELDS), ("WhatsApp Message", WHATSAPP_FIELDS), ("Item", ITEM_FIELDS)):
		for f in fields:
			name = f"{doctype}-{f['fieldname']}"
			if frappe.db.exists("Custom Field", name):
				frappe.delete_doc("Custom Field", name, ignore_permissions=True)


def clean(label):
	return re.sub(r"[^a-z0-9]+", "_", (label or "").lower()).strip("_")
