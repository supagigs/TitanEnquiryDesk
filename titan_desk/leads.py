"""Lead housekeeping for the desk (1.1.0): requirement % recalculation (A1), test leads (E2, E5) and archive (E4)."""

import json

import frappe
from frappe.utils import cint, now_datetime

from titan_desk import zoho
from titan_desk.events import log_event, set_lead, spec_dict, sync_approval_test_flag
from titan_desk.permissions import require_admin, require_lead_access, require_manager

WA = "WhatsApp Message"


def _has(doctype):
	return bool(frappe.db.exists("DocType", doctype))


# ---------------------------------------------------------------- A1: requirement %
def recalculate_product_line(product_line):
	"""Background job after a Spec Template is saved: store the requirement % for every lead on that product line."""
	from titan_desk.desk import completeness

	changed = 0
	for row in frappe.get_all("CRM Lead", filters={"titan_product_line": product_line},
			fields=["name", "titan_spec_json", "titan_spec_completeness"]):
		pct = completeness(product_line, spec_dict(row.titan_spec_json))
		if (row.titan_spec_completeness or 0) != pct:
			frappe.db.set_value("CRM Lead", row.name, "titan_spec_completeness", pct, update_modified=False)
			changed += 1
	return changed


# ---------------------------------------------------------------- E4: archive and restore
def _lead(lead):
	if not frappe.db.exists("CRM Lead", lead):
		frappe.throw("Lead not found.", frappe.DoesNotExistError)
	return frappe.db.get_value("CRM Lead", lead, ["name", "titan_archived", "titan_ai_status", "titan_escalation_reason",
		"titan_is_test", "status", "converted"], as_dict=True)


@frappe.whitelist(methods=["POST"])
def archive_lead(lead):
	"""Managers (BR10): hide the lead, stop the AI, end any escalation; every record is kept. Restore undoes it."""
	require_manager()
	require_lead_access(lead)
	l = _lead(lead)
	if cint(l.titan_archived):
		return {"name": lead, "archived": True}
	from titan_desk.escalation import end_escalation

	end_escalation(lead, "Archived", ai_status="Stopped")
	frappe.db.set_value("CRM Lead", lead, {"titan_archived": 1, "titan_archived_on": now_datetime()})
	log_event("Archived", lead, {"ai_status": l.titan_ai_status, "escalation_reason": l.titan_escalation_reason})
	zoho.push_lead(lead)
	return {"name": lead, "archived": True}


def _status_before_archive(lead):
	for data in frappe.get_all("Titan Desk Event", filters={"lead": lead, "event": "Archived"}, pluck="data",
			order_by="creation desc", limit=1):
		try:
			return (json.loads(data or "{}") or {}).get("ai_status")
		except Exception:
			return None
	return None


@frappe.whitelist(methods=["POST"])
def restore_lead(lead):
	"""Managers (BR10): show the lead again and put back the AI status it had before it was archived."""
	require_manager()
	require_lead_access(lead)
	l = _lead(lead)
	if not cint(l.titan_archived):
		return {"name": lead, "archived": False}
	previous = _status_before_archive(lead) or "Paused"
	if previous == "Paused (escalated)":
		# Archive ended the escalation (BR3), so there's no reason left: back on hold (owner, 7 Dec 2026).
		previous = "Paused"
	if (l.titan_ai_status or "Stopped") != "Stopped":
		# A person took over, paused or booked a call while it was archived: keep that hold, don't switch the AI on.
		previous = l.titan_ai_status
	elif (l.status in ("Lost", "Junk", "Converted") or cint(l.converted)
			or frappe.db.get_value("CRM Lead Status", l.status, "type") in ("Won", "Lost")):
		# Closed while archived (a closed stage, converted to a deal by Frappe CRM, or a stage of type Won/Lost such as
		# "Unqualified"): its AI stays off.
		previous = "Stopped"
	frappe.db.set_value("CRM Lead", lead, {"titan_archived": 0, "titan_archived_on": None})
	set_lead(lead, {"titan_ai_status": previous}, how="Restored")
	log_event("Restored", lead, {"ai_status": previous})
	# Chats from the lead's number received while it was archived (Direct chats) come back onto it (owner, 10 Dec 2026).
	try:
		from titan_desk.direct import sweep_lead_numbers
		sweep_lead_numbers(lead)
	except Exception:
		frappe.log_error(title="Titan Desk: chats not moved back on restore", reference_doctype="CRM Lead", reference_name=lead)
	zoho.push_lead(lead)
	return {"name": lead, "archived": False}


# ---------------------------------------------------------------- 1.1.1 (4): repeat buyer
CLOSED_STAGES = ("Lost", "Junk", "Converted")


def closed_stages():
	"""Closed lead stages: Lost, Junk, Converted, and every CRM Lead Status of type Won or Lost (e.g. "Unqualified")."""
	closed = set(CLOSED_STAGES)
	if _has("CRM Lead Status"):
		closed |= set(frappe.get_all("CRM Lead Status", filters={"type": ["in", ["Won", "Lost"]]}, pluck="name"))
	return sorted(closed)


def _won_stages():
	"""Stages that mean the buyer really ordered (owner, 8 Dec 2026): only "Converted". Frappe CRM's "Qualified" (a stage of
	type Won) doesn't count; a lead converted to a deal in Frappe CRM counts through its converted flag."""
	return ["Converted"]


def _org_key(value):
	"""A company name compared ignoring case and spaces (owner answer, 8 Dec 2026)."""
	import re

	return re.sub(r"\s+", "", str(value or "")).lower()


def _digits(value):
	"""A mobile number as digits only (ASCII 0-9), the one form numbers are compared in (Python only, so new leads and the
	patch match numbers the same way)."""
	import re

	return re.sub(r"[^0-9]", "", str(value or ""))


MIN_MOBILE_DIGITS = 6  # shorter numbers are too ambiguous to match on


def _mobile_key(value):
	digits = _digits(value)
	return digits if len(digits) >= MIN_MOBILE_DIGITS else ""


def _won_lead_rows(before=None):
	"""Earlier won leads (orders): converted to a deal in Frappe CRM, or stage "Converted"; test leads never count (BR9).
	One query, only the columns compared, bounded to won leads (and to leads created before `before`)."""
	conds = ["ifnull(titan_is_test, 0) = 0", "(ifnull(converted, 0) = 1 or status in %(won)s)"]
	params = {"won": tuple(_won_stages())}
	if before:
		conds.append("creation < %(before)s")
		params["before"] = before
	return frappe.db.sql(f"""select name, mobile_no, organization, creation from `tabCRM Lead`
		where {" and ".join(conds)}""", params, as_dict=True)


def won_keys(before=None):
	"""({mobile digits: earliest creation}, {company key: earliest creation}) of the won leads, built once."""
	mobiles, orgs = {}, {}
	for r in _won_lead_rows(before):
		for keys, key in ((mobiles, _mobile_key(r.mobile_no)), (orgs, _org_key(r.organization))):
			if key and (key not in keys or r.creation < keys[key]):
				keys[key] = r.creation
	return mobiles, orgs


def _matches(row, keys):
	"""Whether a lead row has an earlier won lead with the same mobile number or company (keys from won_keys)."""
	mobiles, orgs = keys
	for found, key in ((mobiles, _mobile_key(row.get("mobile_no"))), (orgs, _org_key(row.get("organization")))):
		if key and key in found and found[key] < row.get("creation"):
			return True
	return False


def is_repeat_buyer(lead):
	"""1.1.1 (4), owner answer 8 Dec 2026: the same mobile number, or the same company name (ignoring case and spaces),
	has an earlier lead that was won: converted to a deal in Frappe CRM, or stage "Converted" (owner, 8 Dec 2026: "Qualified" doesn't count).
	Earlier = created before this lead. Test leads never count as an earlier purchase (BR9). Numbers and names are
	compared in Python (digits only; case and spaces ignored), exactly as the one-time patch compares them."""
	l = frappe.db.get_value("CRM Lead", lead, ["name", "mobile_no", "organization", "creation"], as_dict=True)
	if not l or not (_mobile_key(l.mobile_no) or _org_key(l.organization)):
		return False
	return _matches(l, won_keys(before=l.creation))


def open_lead_names():
	"""Leads still open: not converted to a deal and not in a closed stage (Lost, Junk, Converted, or a stage of type Won
	or Lost). Used by the one-time repeat-buyer patch (owner answer, 8 Dec 2026)."""
	return frappe.get_all("CRM Lead", filters={"converted": ["!=", 1], "status": ["not in", closed_stages()]},
		pluck="name", order_by="creation asc", limit=0)


def repeat_buyer_before_insert(doc):
	"""CRM Lead before_insert: Repeat buyer ticked by hand when the lead is created (CRM form, REST) is a manual choice:
	it sticks (review, 8 Dec 2026)."""
	if cint(doc.get("titan_repeat_buyer")):
		doc.titan_repeat_buyer_manual = 1


def mark_repeat_buyers(names=None):
	"""Mark open leads (default: leads.open_lead_names()) whose rule says Repeat buyer, skipping leads set or cleared by
	hand. The won leads are read once (one query), then every lead is checked in Python. Returns the names marked."""
	names = open_lead_names() if names is None else names
	if not names:
		return []
	keys = won_keys()
	marked = []
	for i in range(0, len(names), 1000):
		rows = frappe.get_all("CRM Lead", filters={"name": ["in", names[i:i + 1000]]}, fields=["name", "mobile_no",
			"organization", "creation", "titan_repeat_buyer", "titan_repeat_buyer_manual"], limit=0)
		for r in rows:
			if cint(r.titan_repeat_buyer_manual) or cint(r.titan_repeat_buyer) or not _matches(r, keys):
				continue
			frappe.db.set_value("CRM Lead", r.name, "titan_repeat_buyer", 1, update_modified=False)
			marked.append(r.name)
	return marked


def mark_repeat_buyer_on_insert(doc):
	"""CRM Lead after_insert: set Repeat buyer by the rule, unless it was set or cleared by hand."""
	if cint(doc.get("titan_repeat_buyer_manual")):
		return
	value = 1 if is_repeat_buyer(doc.name) else 0
	if value != cint(doc.get("titan_repeat_buyer")):
		frappe.db.set_value("CRM Lead", doc.name, "titan_repeat_buyer", value, update_modified=False)
		doc.titan_repeat_buyer = value
	if value:
		log_event("Repeat buyer", doc.name, {"value": 1, "how": "Automatic"}, field="titan_repeat_buyer", old=0, new=1)


@frappe.whitelist(methods=["POST"])
def set_repeat_buyer(lead, value):
	"""Set or clear Repeat buyer by hand (chat ⋯ menu): it sticks (titan_repeat_buyer_manual = 1)."""
	require_lead_access(lead)
	_lead(lead)
	old = cint(frappe.db.get_value("CRM Lead", lead, "titan_repeat_buyer"))
	new = 1 if _truthy(value) else 0
	frappe.db.set_value("CRM Lead", lead, {"titan_repeat_buyer": new, "titan_repeat_buyer_manual": 1})
	log_event("Repeat buyer", lead, {"value": new, "how": "Set by hand"}, field="titan_repeat_buyer", old=old, new=new)
	from titan_desk.desk import get_conversation

	return get_conversation(lead)


def _truthy(v):
	if isinstance(v, str):
		return v.strip().lower() in ("1", "true", "yes", "on")
	return bool(v)


# ---------------------------------------------------------------- E2 / E5: test leads (admins only)
@frappe.whitelist(methods=["POST"])
def set_test_lead(lead, is_test):
	require_admin()
	old = cint(_lead(lead).titan_is_test)
	new = 1 if cint(is_test) else 0
	if old != new:
		frappe.db.set_value("CRM Lead", lead, "titan_is_test", new)
		sync_approval_test_flag(lead, new)
		if new:
			from titan_desk.events import revoke_test_lead_shares
			revoke_test_lead_shares(lead)
		log_event("Field changed", lead, {"label": "Test lead", "how": "Set by admin"}, field="titan_is_test", old=old, new=new)
	return {"name": lead, "is_test": bool(new)}


def _require_test_lead(lead):
	require_admin()
	if not cint(_lead(lead).titan_is_test):
		frappe.throw("This is a real lead. Only test leads can be deleted or reset; archive a real lead instead.",
			frappe.PermissionError)


def _delete_messages(lead):
	if _has(WA):
		for name in frappe.get_all(WA, filters={"reference_doctype": "CRM Lead", "reference_name": lead}, pluck="name"):
			frappe.delete_doc(WA, name, ignore_permissions=True, force=True, delete_permanently=True)
	for name in frappe.get_all("Communication", filters={"reference_doctype": "CRM Lead", "reference_name": lead}, pluck="name"):
		frappe.delete_doc("Communication", name, ignore_permissions=True, force=True, delete_permanently=True)


def _delete_titan_records(lead):
	"""Delete the lead's Titan records with their child rows (e.g. an approval's Titan Reply Option rows), no orphans."""
	from titan_desk.events import linked_titan_fields

	for doctype, field in linked_titan_fields():
		tables = [df.options for df in frappe.get_meta(doctype).get_table_fields()]
		if tables:
			names = frappe.get_all(doctype, filters={field: lead}, pluck="name")
			for child in tables:
				if names:
					frappe.db.delete(child, {"parenttype": doctype, "parent": ["in", names]})
		frappe.db.delete(doctype, {field: lead})


@frappe.whitelist(methods=["POST"])
def delete_test_lead(lead):
	"""Admins only, test leads only (E5, BR9): delete the lead with its messages, approvals, events, sync logs,
	calls, notes and tasks."""
	_require_test_lead(lead)
	_delete_messages(lead)
	_delete_titan_records(lead)
	from titan_desk.events import remove_lead_from_events
	remove_lead_from_events(lead)
	for doctype in ("FCRM Note", "CRM Task"):
		if _has(doctype):
			for name in frappe.get_all(doctype, filters={"reference_doctype": "CRM Lead", "reference_docname": lead}, pluck="name"):
				frappe.delete_doc(doctype, name, ignore_permissions=True, force=True, delete_permanently=True)
	frappe.db.delete("ToDo", {"reference_type": "CRM Lead", "reference_name": lead})
	frappe.delete_doc("CRM Lead", lead, ignore_permissions=True, force=True, delete_permanently=True)
	return {"ok": True}


@frappe.whitelist(methods=["POST"])
def reset_test_lead(lead):
	"""Admins only, test leads only (E5): clear messages, approvals, events, the captured requirement, stage, AI status
	and escalation, so the lead can be tested again from the first message."""
	_require_test_lead(lead)
	_delete_messages(lead)
	_delete_titan_records(lead)
	source = frappe.db.get_value("CRM Lead", lead, "source")
	from titan_desk.events import automation_sources

	first_stage = (frappe.get_all("CRM Lead Status", order_by="position asc", pluck="name", limit=1) or [None])[0] \
		if _has("CRM Lead Status") else None
	values = {
		"titan_spec_json": None, "titan_spec_original_json": None, "titan_spec_completeness": 0,
		"titan_escalation_reason": None, "titan_ai_status": "Active" if source and source in automation_sources() else "Paused",
		"titan_ai_summary": None, "titan_summary_original": None, "titan_next_followup": None, "titan_followup_count": 0,
		"titan_last_inbound": None,
	}
	if first_stage:
		values["status"] = first_stage
	frappe.db.set_value("CRM Lead", lead, values)
	log_event("Test lead reset", lead)
	return {"ok": True}
