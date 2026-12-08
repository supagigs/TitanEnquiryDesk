"""WhatsApp templates by purpose (1.1.0: C1, C4, BR6, BR7).

Titan Desk Settings → template_purposes holds one template per purpose (Welcome, Follow-up, Quote reminder,
Late reply; 1.1.1: Document sent, Ask for email) with a placeholder map like {"1": "first_name", "2": "company_website"}. Outside the 24-hour
window only an APPROVED template can be sent, filled from the lead (body_param); a template with a placeholder
that has no value is never sent half-filled.

The whitelisted calls are titan_desk.wa_templates.* (titan_desk/templates is Frappe's Jinja templates folder).
"""

import json
import re

import frappe

from titan_desk.permissions import require_desk_user, require_lead_access, require_manager

WT = "WhatsApp Templates"
# 1.1.1 (3, owner answer 8 Dec 2026): "Document sent" (asks the customer to confirm a document emailed to them, and the
# reminders) and "Ask for email" (a document can't be emailed: the lead has no email). Desk-generated, never approvals.
DOCUMENT_PURPOSES = ["Document sent", "Ask for email"]
APPROVAL_PURPOSES = ["Welcome", "Follow-up", "Quote reminder", "Late reply"]  # purposes an approval can have
PURPOSES = APPROVAL_PURPOSES + DOCUMENT_PURPOSES
DEFAULT_PURPOSE = "Follow-up"
PLACEHOLDER = re.compile(r"\{\{\s*(\d+)\s*\}\}")

# Values a placeholder can be mapped to: lead fields, the company details in Settings (G12) and the salesperson.
LEAD_FIELDS = [
	("first_name", "First name"),
	("last_name", "Last name"),
	("lead_name", "Full name"),
	("organization", "Customer's company"),
	("email", "Customer's email"),
	("mobile_no", "Customer's mobile"),
	("titan_product_line", "Product line"),
	("missing_fields", "Missing requirement details"),
]
EXTRA_FIELDS = [
	("company_website", "Our website"),
	("company_email", "Our email"),
	("user_full_name", "Salesperson's name"),
]
# Values that exist only for the document messages (dispatch.py): mapped only on the DOCUMENT_PURPOSES templates.
DOCUMENT_FIELDS = [
	("document_title", "Document (MTC, LR or invoice)"),
]
FIELD_LABELS = dict(LEAD_FIELDS + EXTRA_FIELDS + DOCUMENT_FIELDS)


def _has(doctype):
	return bool(frappe.db.exists("DocType", doctype))


def placeholders(body):
	"""Placeholder numbers in a template body, as strings, in numeric order: "Hi {{1}}, {{2}}" → ["1", "2"]."""
	return sorted({m for m in PLACEHOLDER.findall(body or "")}, key=int)


def parse_map(value):
	if not value:
		return {}
	if isinstance(value, str):
		try:
			value = json.loads(value)
		except ValueError:
			frappe.throw("The placeholder mapping is not valid JSON.")
	if not isinstance(value, dict):
		frappe.throw("The placeholder mapping must be an object like {\"1\": \"first_name\"}.")
	return {str(k).strip().strip("{}").strip(): (v or "") for k, v in value.items()}


def purpose_rows(settings=None):
	"""{purpose: {template, placeholder_map}} from Titan Desk Settings (pass settings already loaded to skip a read)."""
	out = {}
	for r in (settings or frappe.get_single("Titan Desk Settings")).get("template_purposes") or []:
		if r.purpose and r.purpose not in out:
			out[r.purpose] = {"template": r.template, "placeholder_map": parse_map(r.placeholder_map)}
	return out


def purpose_of(template, rows=None):
	"""The purpose a template is assigned to, or None."""
	for p, r in (rows if rows is not None else purpose_rows()).items():
		if template and r["template"] == template:
			return p
	return None


def map_for(template, purpose=None, rows=None):
	"""The placeholder map for a template: from the purpose's row if it uses this template, else any row that does."""
	rows = rows if rows is not None else purpose_rows()
	if purpose and rows.get(purpose, {}).get("template") == template:
		return rows[purpose]["placeholder_map"]
	p = purpose_of(template, rows)
	return rows[p]["placeholder_map"] if p else {}


def template_info(name):
	if not name or not _has(WT) or not frappe.db.exists(WT, name):
		return None
	t = frappe.db.get_value(WT, name, ["name", "template_name", "status", "language_code", "template"], as_dict=True)
	return {"name": t.name, "template_name": t.template_name, "status": t.status, "approved": (t.status or "").upper() == "APPROVED",
		"language_code": t.language_code, "body": t.template or "", "placeholders": len(placeholders(t.template))}


def field_values(lead, settings=None):
	"""Every mappable value for a lead (strings; empty when not set)."""
	vals = {}
	l = frappe.db.get_value("CRM Lead", lead, [f for f, _ in LEAD_FIELDS if f != "missing_fields"] + ["lead_owner", "titan_spec_json"], as_dict=True) if lead else None
	if l:
		for f, _ in LEAD_FIELDS:
			if f != "missing_fields":
				vals[f] = str(l.get(f) or "").strip()
		from titan_desk.desk import missing_fields
		try:
			spec = json.loads(l.titan_spec_json or "{}") or {}
		except ValueError:
			spec = {}
		vals["missing_fields"] = " and ".join(m.lower() for m in missing_fields(l.titan_product_line, spec)[:3])
	s = settings or frappe.get_single("Titan Desk Settings")
	vals["company_website"] = (s.company_website or "").strip()
	vals["company_email"] = (s.company_email or "").strip()
	user = (l.lead_owner if l else None) or frappe.session.user
	vals["user_full_name"] = frappe.utils.get_fullname(user) if user and user != "Guest" else ""
	return vals


def fill(template, placeholder_map=None, lead=None, settings=None, info=None, no_lead=False, extra=None):
	"""Fill a template body. Returns {text, missing, params, approved, status}.
	missing: placeholders ("{{2}}") with no mapping, or (with a lead) whose value is empty.
	params: the ordered body_param dict frappe_whatsapp sends ({"1": "...", "2": "..."}).
	settings / info: Titan Desk Settings and template_info(template) when the caller already has them.
	no_lead: filling for a real send that has no lead (a held message with no lead, BR13): only Settings values and the
	sender's name exist, so a placeholder mapped to a lead field is missing (never sent as "[First name]").
	extra: more values for this send ({"document_title": …}, dispatch.py); they win over the lead's."""
	info = info or template_info(template)
	if not info:
		frappe.throw(f"WhatsApp template {template} not found.")
	m = parse_map(placeholder_map) if placeholder_map is not None else map_for(template)
	vals = field_values(lead, settings) if lead or no_lead else {}
	if extra and (lead or no_lead):
		vals.update({k: str(v or "").strip() for k, v in extra.items()})
	filled = bool(lead or no_lead)
	missing, params = [], {}
	def sub(match):
		n = match.group(1)
		field = m.get(n)
		if not field:
			missing.append("{{%s}}" % n)
			return "{{%s}}" % n
		if not filled:
			return f"[{FIELD_LABELS.get(field, field)}]"
		v = vals.get(field) or ""
		if not v:
			missing.append("{{%s}}" % n)
			return "{{%s}}" % n
		return v
	text = PLACEHOLDER.sub(sub, info["body"])
	if filled:
		for n in placeholders(info["body"]):
			if m.get(n) and vals.get(m[n]):
				params[n] = vals[m[n]]
	# Unique, in order of first appearance
	missing = list(dict.fromkeys(missing))
	return {"text": text, "missing": missing, "params": params, "approved": info["approved"], "status": info["status"],
		"labels": {n: FIELD_LABELS.get(m.get(n), m.get(n)) for n in placeholders(info["body"]) if m.get(n)}}


def resolve(lead, purpose=None, template=None, rows=None, settings=None, no_lead=False, extra=None):
	"""The template that will be sent for a lead outside the window (C1/C4).
	purpose: the approval's purpose; "Reply" (or no row) falls back to Follow-up. template: the approver's pick.
	rows / settings: purpose_rows() and Titan Desk Settings when the caller already has them (lists of approvals).
	no_lead: for a held message with no lead (see fill).
	Returns {name, purpose, approved, status, preview, missing, body_param, blocked}; name None when none is set."""
	rows = rows if rows is not None else purpose_rows(settings)
	# A reply has no template purpose of its own: outside the window it goes as the Follow-up template.
	# Other purposes use their own template only; with none set, approval is blocked (BR6).
	own = purpose if purpose in PURPOSES else DEFAULT_PURPOSE
	if template:
		use_purpose = own if rows.get(own, {}).get("template") == template else (purpose_of(template, rows) or own)
		name = template
	else:
		use_purpose = own
		name = rows.get(own, {}).get("template")
	info = template_info(name) if name else None
	if not info:
		return {"name": None, "purpose": use_purpose, "approved": False, "status": None, "preview": None, "missing": [],
			"body_param": None, "blocked": f"No approved WhatsApp template for {use_purpose}. Set one on the WhatsApp page."}
	f = fill(name, map_for(name, use_purpose, rows), lead, settings=settings, info=info, no_lead=no_lead and not lead, extra=extra)
	blocked = None
	if not f["approved"]:
		blocked = f"The template {name} is not approved by Meta yet (status: {f['status'] or 'unknown'}). Only an approved template can be sent outside the 24-hour window."
	elif f["missing"] and no_lead and not lead:
		blocked = f"The template {name} needs a lead's details ({', '.join(f['missing'])}) and this message has no lead. Choose a template without them."
	elif f["missing"]:
		blocked = f"The template {name} has no value for {', '.join(f['missing'])}. Fill the lead's details or set the placeholder mapping on the WhatsApp page."
	return {"name": name, "purpose": use_purpose, "approved": f["approved"], "status": f["status"], "preview": f["text"],
		"missing": f["missing"], "body_param": json.dumps(f["params"]) if f["params"] else None, "blocked": blocked}


# ---------------------------------------------------------------- whitelisted (titan_desk.wa_templates.*)
@frappe.whitelist()
def get_template_purposes():
	require_desk_user()
	rows = purpose_rows()
	purposes = []
	for p in PURPOSES:
		r = rows.get(p) or {}
		info = template_info(r.get("template")) if r.get("template") else None
		purposes.append({"purpose": p, "template": r.get("template"), "placeholder_map": r.get("placeholder_map") or {},
			"status": info["status"] if info else None, "approved": bool(info and info["approved"])})
	templates = []
	if _has(WT):
		for name in frappe.get_all(WT, pluck="name", order_by="template_name asc", limit=500):
			info = template_info(name)
			info["purpose"] = purpose_of(name, rows)
			templates.append(info)
	fields = [{"value": v, "label": l} for v, l in LEAD_FIELDS + EXTRA_FIELDS]
	fields += [{"value": v, "label": l, "purposes": DOCUMENT_PURPOSES} for v, l in DOCUMENT_FIELDS]
	return {"purposes": purposes, "templates": templates, "fields": fields}


@frappe.whitelist(methods=["POST"])
def save_template_purpose(purpose, template=None, placeholder_map=None):
	"""Managers: set (or clear, with no template) the template used for a purpose and its placeholder mapping (BR7).
	A template not yet approved by Meta can be assigned; it can't be sent until it is approved."""
	require_manager()
	if purpose not in PURPOSES:
		frappe.throw(f"Purpose must be one of: {', '.join(PURPOSES)}.")
	m = parse_map(placeholder_map)
	if template:
		info = template_info(template)
		if not info:
			frappe.throw(f"WhatsApp template {template} not found.")
		have = set(placeholders(info["body"]))
		for k, v in m.items():
			if k not in have:
				frappe.throw(f"The template {template} has no placeholder {{{{{k}}}}}.")
			if v and v not in FIELD_LABELS:
				frappe.throw(f"{v} can't be used in a template.")
			if v in dict(DOCUMENT_FIELDS) and purpose not in DOCUMENT_PURPOSES:
				frappe.throw(f"{FIELD_LABELS[v]} can only be used in the {' and '.join(DOCUMENT_PURPOSES)} templates.")
		m = {k: v for k, v in sorted(m.items(), key=lambda kv: int(kv[0])) if v}
	s = frappe.get_single("Titan Desk Settings")
	rows = [r for r in s.get("template_purposes") or [] if r.purpose != purpose]
	s.set("template_purposes", [])
	for r in rows:
		s.append("template_purposes", {"purpose": r.purpose, "template": r.template, "placeholder_map": r.placeholder_map})
	if template:
		s.append("template_purposes", {"purpose": purpose, "template": template, "placeholder_map": json.dumps(m)})
	s.save(ignore_permissions=True)
	return get_template_purposes()


@frappe.whitelist()
def preview_template(template, placeholder_map=None, lead=None):
	"""Preview a template; with a lead, filled from the lead and Settings. {text, missing}."""
	require_desk_user()
	if lead:
		require_lead_access(lead)
	f = fill(template, placeholder_map if placeholder_map not in (None, "", "null") else None, lead or None)
	return {"text": f["text"], "missing": f["missing"]}
