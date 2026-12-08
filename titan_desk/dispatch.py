"""1.1.1 (3): dispatch and documents (MTC, LR, invoice) on a lead.

Owner answers (8 Dec 2026): one dispatch per lead (a dispatch date; MTC, LR and invoice each sent or not, with the date).
MTC and invoice are due on the dispatch date; LR within 1 business day of it. Business days come from the default
company's Holiday List in ERPNext (weekly offs and holidays); Monday to Saturday when none is set. A document is overdue
when it is not sent and its due day has ended.

Sending (Send MTC / Send LR / Send invoice in the chat): a file uploaded to the lead goes out on WhatsApp (a document
with a caption, only inside the 24-hour window, as a person's send: supervised mode lets it through, BR13) or by email
(attachment). A successful send marks the document sent with the date.
"""

import frappe
from frappe.utils import add_days, cint, get_datetime, getdate, now_datetime

from titan_desk.events import log_event
from titan_desk.permissions import require_lead_access

DOCS = {
	"MTC": {"field": "titan_mtc_sent_on", "label": "MTC", "title": "Test certificate (MTC)", "lag": 0},
	"LR": {"field": "titan_lr_sent_on", "label": "LR", "title": "Lorry receipt (LR)", "lag": 1},
	"Invoice": {"field": "titan_invoice_sent_on", "label": "Invoice", "title": "Invoice", "lag": 0},
}
ORDER = ("MTC", "LR", "Invoice")
LEAD_FIELDS = ["titan_dispatch_date"] + [DOCS[d]["field"] for d in ORDER]
SUNDAY = 6
NOT_SENT = ("Held", "Rejected")


# ---------------------------------------------------------------- business days
def default_holiday_list():
	"""The default company's Holiday List (ERPNext Company.default_holiday_list), or None."""
	if not frappe.db.exists("DocType", "Company") or not frappe.db.exists("DocType", "Holiday List"):
		return None
	company = frappe.defaults.get_global_default("company") or frappe.db.get_single_value("Global Defaults", "default_company")
	if not company:
		return None
	hl = frappe.db.get_value("Company", company, "default_holiday_list")
	return hl if hl and frappe.db.exists("Holiday List", hl) else None


def holidays():
	"""Non-business days: {"list": name or None, "dates": set of dates}. With no Holiday List, only Sundays are off
	(Monday to Saturday, owner answer 8 Dec 2026)."""
	hl = default_holiday_list()
	if not hl:
		return {"list": None, "dates": None}
	dates = {getdate(d) for d in frappe.get_all("Holiday", filters={"parent": hl, "parenttype": "Holiday List"},
		pluck="holiday_date", limit=0)}
	return {"list": hl, "dates": dates}


def is_business_day(day, hol=None):
	hol = hol if hol is not None else holidays()
	day = getdate(day)
	if hol.get("list"):
		return day not in hol["dates"]
	return day.weekday() != SUNDAY


def add_business_days(day, n, hol=None):
	"""The n-th business day after `day` (n >= 1). Bounded so a Holiday List that marks every day can't loop forever."""
	hol = hol if hol is not None else holidays()
	day = getdate(day)
	for _ in range(n):
		for _i in range(366):
			day = getdate(add_days(day, 1))
			if is_business_day(day, hol):
				break
	return day


# ---------------------------------------------------------------- status
def documents_status(lead_row, hol=None, now=None):
	"""{dispatch_date, items: [{doc, label, title, due_on, sent_on, overdue}]} for a lead row (or dict) that has the
	dispatch fields. Overdue = not sent and now is past the end of the due day."""
	hol = hol if hol is not None else holidays()
	now = get_datetime(now or now_datetime())
	dispatch = lead_row.get("titan_dispatch_date")
	dispatch = getdate(dispatch) if dispatch else None
	items = []
	for d in ORDER:
		spec = DOCS[d]
		sent_on = lead_row.get(spec["field"])
		due_on = None
		if dispatch:
			due_on = add_business_days(dispatch, spec["lag"], hol) if spec["lag"] else dispatch
		overdue = bool(due_on and not sent_on and now.date() > due_on)
		items.append({"doc": d, "label": spec["label"], "title": spec["title"], "due_on": str(due_on) if due_on else None,
			"sent_on": sent_on, "overdue": overdue})
	return {"dispatch_date": str(dispatch) if dispatch else None, "items": items}


def overdue_labels(status):
	return [i["label"] for i in status["items"] if i["overdue"]]


def due_labels(status, today=None):
	"""Not sent, not overdue, due today or earlier (i.e. due today)."""
	today = getdate(today) if today else getdate()
	return [i["label"] for i in status["items"]
		if not i["sent_on"] and not i["overdue"] and i["due_on"] and getdate(i["due_on"]) <= today]


# ---------------------------------------------------------------- actions
@frappe.whitelist(methods=["POST"])
def set_dispatch_date(lead, date=None):
	"""Set (or clear with an empty value) the lead's dispatch date; logged as "Dispatch set"."""
	from titan_desk.desk import get_conversation

	require_lead_access(lead)
	new = getdate(date) if date else None
	old = frappe.db.get_value("CRM Lead", lead, "titan_dispatch_date")
	old = getdate(old) if old else None
	if new != old:
		frappe.db.set_value("CRM Lead", lead, "titan_dispatch_date", new)
		log_event("Dispatch set", lead, {"date": str(new) if new else None}, field="titan_dispatch_date",
			old=str(old) if old else "", new=str(new) if new else "")
	return get_conversation(lead)


def _file_for(lead, file_url):
	"""The File behind file_url: attached to this CRM Lead and readable by the user, or a file the user has just uploaded
	from the desk (unattached, theirs), which is then attached to the lead. Uploading straight onto the lead needs Frappe
	CRM's edit permission on it, which Titan managers may not have; lead access is checked by the caller."""
	if not file_url:
		frappe.throw("Choose the file to send.")
	name = frappe.db.get_value("File", {"file_url": file_url, "attached_to_doctype": "CRM Lead", "attached_to_name": lead,
		"is_folder": 0}, "name", order_by="creation desc")
	if not name:
		own = frappe.db.get_value("File", {"file_url": file_url, "owner": frappe.session.user, "is_folder": 0,
			"attached_to_doctype": ["in", ["", None]]}, "name", order_by="creation desc")
		if not own:
			frappe.throw("Upload the file from this chat first.", frappe.PermissionError)
		frappe.db.set_value("File", own, {"attached_to_doctype": "CRM Lead", "attached_to_name": lead}, update_modified=False)
		name = own
	f = frappe.get_doc("File", name)
	if not frappe.has_permission("File", "read", doc=f):
		frappe.throw("You can't open this file.", frappe.PermissionError)
	return f


def _public_copy(f, lead):
	"""WhatsApp: Meta fetches the document from a link, so it must be public (owner, 8 Dec 2026, 1.1.0 question 28:
	outgoing WhatsApp media stays public for now). A private upload is copied to a public File on the lead; the private
	original is kept as it is."""
	if not cint(f.is_private):
		return f.file_url
	copy = frappe.get_doc({"doctype": "File", "file_name": f.file_name, "content": f.get_content(), "is_private": 0,
		"attached_to_doctype": "CRM Lead", "attached_to_name": lead})
	copy.flags.ignore_permissions = True
	copy.insert(ignore_permissions=True)
	return copy.file_url


@frappe.whitelist(methods=["POST"])
def send_document(lead, doc_type, file_url, channel="WhatsApp", caption=None):
	"""Send the MTC, LR or invoice to the customer and mark it sent (1.1.1, 3).
	WhatsApp: only inside the 24-hour window (outside it a free-form document can't be sent), as a person's send.
	Email: the file as an attachment of the email to the lead."""
	from titan_desk.desk import WA, _email_lead, _insert_whatsapp, get_conversation, in_session_window

	require_lead_access(lead)
	if doc_type not in DOCS:
		frappe.throw("Document must be MTC, LR or Invoice.")
	if channel not in ("WhatsApp", "Email"):
		frappe.throw("Channel must be WhatsApp or Email.")
	spec = DOCS[doc_type]
	f = _file_for(lead, file_url)
	caption = (caption or "").strip()[:1000] or None
	ref = {"doc": doc_type, "channel": channel, "file": f.name, "file_name": f.file_name}
	if channel == "WhatsApp":
		if not in_session_window(lead):
			frappe.throw("More than 24 hours since the customer's last message: WhatsApp only allows an approved template "
				"now, so the document can't be sent on WhatsApp. Send it by email instead.", title="Can't send on WhatsApp")
		link = _public_copy(f, lead)
		name = _insert_whatsapp(lead, text=caption or spec["title"], by_person=True, attach=link, content_type="document")
		ref["message"] = name
		if frappe.db.get_value(WA, name, "status") in NOT_SENT:
			# Supervised mode held it (an automation's call, BR13): not sent, so not marked sent.
			log_event("Document sent", lead, {**ref, "held": True})
			return get_conversation(lead)
	else:
		email = frappe.db.get_value("CRM Lead", lead, "email")
		if not email:
			frappe.throw("This lead has no email address.")
		text = caption or f"Please find the {spec['title']} attached."
		comm = _email_lead(lead, email, f"{spec['title']} from Titan Steel & Engineers", text, attachments=[f.name])
		ref["communication"] = (comm or {}).get("name")
	frappe.db.set_value("CRM Lead", lead, spec["field"], now_datetime())
	log_event("Document sent", lead, ref)
	return get_conversation(lead)


def mark_held_document_sent(message):
	"""Owner, 8 Dec 2026: a document held in supervised mode counts as sent when the held message is approved and sent.
	Called after a held WhatsApp message is released; does nothing for messages that weren't held documents."""
	import json

	for ev in frappe.get_all("Titan Desk Event", filters={"event": "Document sent", "data": ["like", f"%{message}%"]},
			fields=["lead", "data"], order_by="creation desc", limit=5):
		try:
			d = json.loads(ev.data or "{}") or {}
		except (TypeError, ValueError):
			continue
		if d.get("message") == message and d.get("held") and d.get("doc") in DOCS and ev.lead:
			frappe.db.set_value("CRM Lead", ev.lead, DOCS[d["doc"]]["field"], now_datetime())
			log_event("Document sent", ev.lead, {**d, "held": False, "released": True})
			return d["doc"]
	return None
