"""1.1.1 (3): dispatch and documents (MTC, LR, invoice) on a lead.

Owner answers (8 Dec 2026): one dispatch per lead (a dispatch date; MTC, LR and invoice each sent or not, with the date).
MTC and invoice are due on the dispatch date; LR within 1 business day of it. Business days come from the ERPNext
Holiday List for the date's year ("<Company> <year>", 1.1.3; else the company's default list), weekly offs and holidays;
the working days in Titan Desk Settings when there is none. A document is overdue
when it is not sent and its due day has ended.

Sending (Send MTC / Send LR / Send invoice in the chat; owner answer 8 Dec 2026, replacing the WhatsApp sending): the
files are sensitive, so they stay private and go by EMAIL ONLY, as an attachment. Nothing is made public and no document
goes on WhatsApp. A lead with no email: the customer is asked for it on WhatsApp instead, and nothing is sent.
Right after the email, a WhatsApp message asks the customer to confirm they received it, then reminders after 1, 2 and 4
business days until a person marks it received (Customer confirmed receipt); after the third reminder the document is
"Receipt not confirmed". Free text inside the 24-hour window; outside it, the approved template for "Document sent".
These acknowledgement messages go out directly even in supervised mode (owner exception to BR13, only for them) and are
never a person's reply.
"""

import frappe
import datetime as _dt

from frappe.utils import add_days, cint, get_datetime, getdate, now_datetime

from titan_desk.events import log_event
from titan_desk.permissions import require_lead_access

def _spec(key, label, title, lag):
	return {"field": f"titan_{key}_sent_on", "received": f"titan_{key}_received_on", "reminders": f"titan_{key}_reminders",
		"last_reminder": f"titan_{key}_last_reminder", "waiting": f"titan_{key}_waiting", "email": f"titan_{key}_email",
		"opened": f"titan_{key}_opened_on", "label": label, "title": title, "lag": lag}


DOCS = {
	"MTC": _spec("mtc", "MTC", "Test certificate (MTC)", 0),
	"LR": _spec("lr", "LR", "Lorry receipt (LR)", 1),
	"Invoice": _spec("invoice", "Invoice", "Invoice", 0),
}
ORDER = ("MTC", "LR", "Invoice")
RECEIPT_FIELDS = [DOCS[d][k] for d in ORDER for k in ("received", "reminders", "last_reminder", "waiting", "email", "opened")]
LEAD_FIELDS = ["titan_dispatch_date"] + [DOCS[d]["field"] for d in ORDER] + RECEIPT_FIELDS
SUNDAY = 6
NOT_SENT = ("Held", "Rejected")

# Owner answer (8 Dec 2026): reminders after 1, 2 and 4 business days, then "Receipt not confirmed". Counted from when the
# acknowledgement actually went out (lead, review 8 Dec 2026): each reminder is due 1, 1 and 2 business days after the
# message before it, so a message that went out late moves the later ones and none is skipped or sent twice.
REMINDER_BUSINESS_DAYS = (1, 2, 4)
REMINDER_GAPS = (1, 1, 2)  # business days after the previous message (the acknowledgement, then each reminder)
MAX_REMINDERS = len(REMINDER_BUSINESS_DAYS)
DOCUMENT_SENT_PURPOSE = "Document sent"
ASK_FOR_EMAIL_PURPOSE = "Ask for email"
ACK_TEXT = "We've emailed you the {title} at {email}. Please confirm you received it."
ASK_EMAIL_TEXT = "Please share your email address so we can send you the {title}."


# ---------------------------------------------------------------- business days
# 1.1.3 (owner, 11 Dec 2026, H1): working days and holidays are set in Titan Desk (Settings › Holidays) and kept in ERPNext,
# one Holiday List per calendar year named "<Company> <year>" (titan_desk/holidays.py). A date's year picks its list by
# name, whatever the company default is; with no list for that year, the company's default Holiday List (inside its From
# and To dates); with neither, the working days in Titan Desk Settings.
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
LIST_CACHE_KEY = "titan_desk:holiday_lists"
LIST_CACHE_EXPIRES = 3600  # the Redis hash also expires after an hour, so a missed clear can't keep stale lists for long


def default_company():
	"""ERPNext's default company (Global Defaults), or None."""
	if not frappe.db.exists("DocType", "Company"):
		return None
	company = frappe.defaults.get_global_default("company") or frappe.db.get_single_value("Global Defaults", "default_company")
	return company if company and frappe.db.exists("Company", company) else None


def year_list_name(year, company=None):
	"""The name of a year's Holiday List: "<Company> <year>" (owner, H1)."""
	company = company or default_company()
	return f"{company} {int(year)}" if company else None


def year_holiday_list(year):
	"""The Titan Desk list for `year` ("<Company> <year>") when it exists, else None."""
	if not frappe.db.exists("DocType", "Holiday List"):
		return None
	name = year_list_name(year)
	return name if name and frappe.db.exists("Holiday List", name) else None


def default_holiday_list(year=None):
	"""The Holiday List for dates in `year`: "<Company> <year>" when it exists (1.1.3), else the company's default list
	(ERPNext Company.default_holiday_list), else None."""
	if not frappe.db.exists("DocType", "Company") or not frappe.db.exists("DocType", "Holiday List"):
		return None
	company = default_company()
	if not company:
		return None
	if year:
		yl = year_holiday_list(year)
		if yl:
			return yl
	hl = frappe.db.get_value("Company", company, "default_holiday_list")
	return hl if hl and frappe.db.exists("Holiday List", hl) else None


def load_holiday_list(name):
	"""A Holiday List's span, dates and weekly offs (weekdays with a weekly-off row), cached until a list is saved."""
	cached = frappe.cache.hget(LIST_CACHE_KEY, name)
	if cached is None:
		span = frappe.db.get_value("Holiday List", name, ["from_date", "to_date"], as_dict=True) or {}
		rows = frappe.get_all("Holiday", filters={"parent": name, "parenttype": "Holiday List"},
			fields=["holiday_date", "weekly_off"], limit=0)
		cached = {"from": str(span.get("from_date") or ""), "to": str(span.get("to_date") or ""),
			"rows": [[str(r.holiday_date), cint(r.weekly_off)] for r in rows if r.holiday_date]}
		frappe.cache.hset(LIST_CACHE_KEY, name, cached)
		try:
			frappe.cache.expire_key(LIST_CACHE_KEY, LIST_CACHE_EXPIRES)
		except Exception:  # noqa: BLE001 (Redis down: the cache is only a shortcut)
			pass
	return {"from": getdate(cached["from"]) if cached["from"] else None, "to": getdate(cached["to"]) if cached["to"] else None,
		"dates": {getdate(d) for d, _w in cached["rows"]},
		"offs": {DAYS[getdate(d).weekday()] for d, w in cached["rows"] if w}}


def _forget_holiday_lists():
	frappe.cache.delete_value(LIST_CACHE_KEY)


def clear_holiday_cache(doc=None, method=None, *args, **kwargs):
	"""doc_events on Holiday List (save, delete, rename) and Titan Desk's own changes: forget the cached lists now and
	again after the commit (1.1.3 review: another worker may re-cache the old rows between the save and the commit)."""
	_forget_holiday_lists()
	frappe.db.after_commit.add(_forget_holiday_lists)


def settings_working_days():
	"""Titan Desk Settings › working days (Monday to Saturday when blank)."""
	raw = frappe.db.get_single_value("Titan Desk Settings", "working_days") or "Mon,Tue,Wed,Thu,Fri,Sat"
	return [d.strip() for d in raw.split(",") if d.strip() in DAYS]


def working_days(year, hol=None):
	"""Working weekdays ("Mon".."Sun") in `year`: the days that are not weekly offs in that year's "<Company> <year>" list
	when it exists, else Titan Desk Settings › working days."""
	cache = hol.setdefault("_working", {}) if isinstance(hol, dict) else {}
	year = int(year)
	if year not in cache:
		yl = year_holiday_list(year)
		cache[year] = [d for d in DAYS if d not in load_holiday_list(yl)["offs"]] if yl else settings_working_days()
	return cache[year]


def _year_entry(hol, year):
	"""The list facts for `year` in a holidays() map, loaded once per map. A plain dict (older callers) is used as is."""
	if "_years" not in hol:
		return hol
	years = hol["_years"]
	if year not in years:
		hl = default_holiday_list(year)
		years[year] = dict(load_holiday_list(hl), list=hl) if hl else {"list": None, "dates": None, "from": None, "to": None}
	return years[year]


def holidays(year=None):
	"""Non-business days, looked up per year as dates need them: {"list", "dates", "from", "to"} of the current year's
	list (None with no list) plus the other years on demand (is_business_day)."""
	hol = {"_years": {}, "_working": {}}
	entry = _year_entry(hol, int(year or getdate().year))
	hol.update({k: entry.get(k) for k in ("list", "dates", "from", "to")})
	return hol


def is_business_day(day, hol=None):
	"""A business day by the Holiday List for the day's year (inside its From and To dates); with no list there, or
	outside them, a working day in Titan Desk Settings (1.1.3 review: no longer a fixed "not Sunday")."""
	hol = hol if hol is not None else holidays()
	day = getdate(day)
	e = _year_entry(hol, day.year)
	if e.get("list") and (not e.get("from") or day >= e["from"]) and (not e.get("to") or day <= e["to"]):
		return day not in e["dates"]
	return DAYS[day.weekday()] in working_days(day.year, hol)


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


def business_hours():
	"""(start, end) times from Titan Desk Settings, or None when either is blank (then any time of day is fine)."""
	from frappe.utils import get_time
	s = frappe.get_cached_doc("Titan Desk Settings")
	if not s.business_hours_start or not s.business_hours_end:
		return None
	return get_time(s.business_hours_start), get_time(s.business_hours_end)


def in_reminder_hours(dt, hol=None, hours=None):
	"""Document reminders go only on a business day, within the business hours in Titan Desk Settings (owner, D1, 8 Dec 2026)."""
	dt = get_datetime(dt)
	if not is_business_day(dt.date(), hol):
		return False
	if hours is None:
		hours = business_hours()
	return not hours or hours[0] <= dt.time() <= hours[1]


def into_reminder_hours(dt, hol=None, hours=None):
	"""dt if it is within reminder hours, else the start of the next business hours (same day if it is before the start)."""
	dt = get_datetime(dt)
	if hours is None:
		hours = business_hours()
	if in_reminder_hours(dt, hol, hours):
		return dt
	start = hours[0] if hours else _dt.time(0, 0)
	day = dt.date()
	if not (is_business_day(day, hol) and dt.time() < start):
		day = add_business_days(day, 1, hol)
	return _dt.datetime.combine(day, start)


# ---------------------------------------------------------------- status
def reminder_times(ack_at, hol=None):
	"""When reminders 1, 2 and 3 are due when each goes on time: 1, 2 and 4 business days after the acknowledgement, at
	its time of day."""
	hol = hol if hol is not None else holidays()
	ack_at = get_datetime(ack_at)
	return [_dt.datetime.combine(add_business_days(ack_at.date(), n, hol), ack_at.time()) for n in REMINDER_BUSINESS_DAYS]


def next_reminder_at(last, reminders, hol=None):
	"""When reminder `reminders + 1` is due: REMINDER_GAPS business days after the previous message (`last`)."""
	hol = hol if hol is not None else holidays()
	last = get_datetime(last)
	return _dt.datetime.combine(add_business_days(last.date(), REMINDER_GAPS[reminders], hol), last.time())


def _receipt_state(lead_row, d, hol, now, hours=None):
	"""Receipt tracking for one sent document: {received_on, reminders, ack_sent, next_reminder_on, receipt_not_confirmed,
	reminder_waiting, email_opened_on}.
	next_reminder_on: when the next WhatsApp message is due (the acknowledgement right after the email, then the reminders,
	timed from the message before), None when received or after the last reminder. reminder_waiting: the stored reason a
	due message couldn't go (None when none is waiting), read from the lead row, so lists need no extra queries."""
	spec = DOCS[d]
	sent_on = lead_row.get(spec["field"])
	received_on = lead_row.get(spec["received"])
	reminders = cint(lead_row.get(spec["reminders"]))
	last = lead_row.get(spec["last_reminder"])
	opened_on = lead_row.get(spec["opened"])
	out = {"received_on": received_on, "reminders": reminders, "ack_sent": bool(last), "next_reminder_on": None,
		"receipt_not_confirmed": False, "reminder_waiting": None, "email_opened_on": opened_on if sent_on else None}
	if not sent_on or received_on:
		return out
	if reminders >= MAX_REMINDERS:
		out["receipt_not_confirmed"] = True
		return out
	# Owner, D2 (8 Dec 2026): a due reminder (or acknowledgement) that couldn't go; the reason is stored by the send
	out["reminder_waiting"] = (lead_row.get(spec["waiting"]) or "").strip() or None
	if not last:
		out["next_reminder_on"] = get_datetime(sent_on)  # the acknowledgement: right after the email
	else:
		out["next_reminder_on"] = next_reminder_at(last, reminders, hol)
	if out["next_reminder_on"]:
		# Reminders, and an acknowledgement waiting to be retried, keep to business hours (owner, D1, 8 Dec 2026). The
		# acknowledgement a person's send triggers goes at once (send_document doesn't use this).
		out["next_reminder_on"] = into_reminder_hours(out["next_reminder_on"], hol, hours)
	return out


def documents_status(lead_row, hol=None, now=None, detail=False):
	"""{dispatch_date, items: [{doc, label, title, due_on, sent_on, overdue, received_on, reminders, max_reminders,
	next_reminder_on, receipt_not_confirmed, ack_sent, waiting_reason, reminder_waiting, email_opened_on,
	}]} for a lead row (or dict) that has the dispatch fields (LEAD_FIELDS).
	Overdue = not sent and now is past the end of the due day. reminder_waiting (bool, owner D2): a due acknowledgement or
	reminder couldn't go (the marker the send stores). waiting_reason: why; with detail=True (one lead: needs its name) it
	is worked out now (e.g. no "Document sent" template), else the stored reason."""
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
		r = _receipt_state(lead_row, d, hol, now)
		waiting = r["reminder_waiting"]
		if detail and r["next_reminder_on"] and r["next_reminder_on"] <= now and lead_row.get("name"):
			waiting = waiting_reason(lead_row.get("name"), d, now, stored=r["reminder_waiting"])
		items.append({"doc": d, "label": spec["label"], "title": spec["title"], "due_on": str(due_on) if due_on else None,
			"sent_on": sent_on, "overdue": overdue, "received_on": r["received_on"], "reminders": r["reminders"],
			"max_reminders": MAX_REMINDERS, "next_reminder_on": r["next_reminder_on"],
			"receipt_not_confirmed": r["receipt_not_confirmed"], "ack_sent": r["ack_sent"], "waiting_reason": waiting,
			"reminder_waiting": bool(r["reminder_waiting"]), "email_opened_on": r["email_opened_on"]})
	return {"dispatch_date": str(dispatch) if dispatch else None, "items": items}


def overdue_labels(status):
	return [i["label"] for i in status["items"] if i["overdue"]]


def receipt_not_confirmed_labels(status):
	"""Documents emailed, reminded three times and still not marked received."""
	return [i["label"] for i in status["items"] if i.get("receipt_not_confirmed")]


def reminder_waiting_labels(status):
	"""Documents whose due acknowledgement or reminder couldn't go (owner, D2, 8 Dec 2026)."""
	return [i["label"] for i in status["items"] if i.get("reminder_waiting")]


def reminder_waiting_reasons(status):
	"""[{label, reason}] for the documents in reminder_waiting_labels (the stored reason)."""
	return [{"label": i["label"], "reason": i.get("waiting_reason")} for i in status["items"] if i.get("reminder_waiting")]


def due_labels(status, today=None):
	"""Not sent, not overdue, due today or earlier (i.e. due today)."""
	today = getdate(today) if today else getdate()
	return [i["label"] for i in status["items"]
		if not i["sent_on"] and not i["overdue"] and i["due_on"] and getdate(i["due_on"]) <= today]


def receipt_filters():
	"""or_filters for leads with a document whose receipt is not confirmed after the last reminder, or whose due reminder
	is waiting (owner, D2: the stored marker) (rows still need receipt_not_confirmed_labels / reminder_waiting_labels: the
	received date is checked per row)."""
	return ([[DOCS[d]["reminders"], ">=", MAX_REMINDERS] for d in ORDER]
		+ [[DOCS[d]["waiting"], "is", "set"] for d in ORDER])


# ---------------------------------------------------------------- actions
def _client_date(value):
	"""A dispatch date from the desk ("YYYY-MM-DD"): None when empty; a clean ValidationError for anything else."""
	import datetime as dt

	if value in (None, "") or (isinstance(value, str) and not value.strip()):
		return None
	if isinstance(value, dt.date):
		return value.date() if isinstance(value, dt.datetime) else value
	text = str(value).strip()
	try:
		return dt.date.fromisoformat(text)
	except ValueError:
		pass
	try:
		return dt.datetime.fromisoformat(text).date()
	except ValueError:
		frappe.throw("The dispatch date isn't valid: use a date like 2026-12-09.", frappe.ValidationError, title="Invalid date")


@frappe.whitelist(methods=["POST"])
def set_dispatch_date(lead, date=None):
	"""Set (or clear with an empty value) the lead's dispatch date; logged as "Dispatch set"."""
	from titan_desk.desk import get_conversation

	require_lead_access(lead)
	new = _client_date(date)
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


# ---------------------------------------------------------------- the WhatsApp acknowledgement and reminders
def _send_document_message(lead, text, template=None, body_param=None):
	"""The one way the acknowledgement / reminder messages are sent. Owner answer (8 Dec 2026): they go out DIRECTLY even
	in supervised mode, a deliberate exception to BR13 limited to these desk-generated reminders: the in-process release
	flag (overrides.TitanWhatsAppMessage: flags.titan_release) lets them through. They are never a person's reply
	(titan_by_person 0), whoever pressed Send."""
	from titan_desk.desk import _insert_whatsapp
	return _insert_whatsapp(lead, text=text, template=template, body_param=body_param, by_person=False, release=True)


def _remember_wait(lead, d, reason):
	"""Owner, D2 (8 Dec 2026): store why a due acknowledgement / reminder couldn't go on the lead (titan_<doc>_waiting), so
	Today, the Pipeline and the chat show "Reminder waiting" without working it out per lead; None clears it (it went, the
	document was received, or it was sent again). Written only when it changes; never fails a send."""
	field = DOCS[d]["waiting"]
	reason = (reason or "")[:300] or None
	try:
		if (frappe.db.get_value("CRM Lead", lead, field) or None) != reason:
			frappe.db.set_value("CRM Lead", lead, field, reason, update_modified=False)
	except Exception:
		frappe.log_error(title="Titan Desk: document reminder marker not saved", reference_doctype="CRM Lead",
			reference_name=lead)


def ack_message(lead, d, now=None):
	"""What to send to ask for confirmation of document `d`: {text, template, body_param}, or {blocked: reason}."""
	from titan_desk.desk import in_session_window
	from titan_desk.wa_templates import resolve

	l = frappe.db.get_value("CRM Lead", lead, ["mobile_no", "email"], as_dict=True) or frappe._dict()
	if not l.mobile_no:
		return {"blocked": "This lead has no mobile number, so the WhatsApp message asking to confirm receipt can't be sent."}
	title = DOCS[d]["title"]
	if in_session_window(lead, now):
		return {"text": ACK_TEXT.format(title=title, email=(l.email or "").strip()), "template": None, "body_param": None}
	t = resolve(lead, purpose=DOCUMENT_SENT_PURPOSE, extra={"document_title": title})
	if t["blocked"]:
		return {"blocked": "More than 24 hours since the customer's last message, so only an approved template can be "
			f"sent: {t['blocked']} The reminder waits until then."}
	return {"text": t["preview"], "template": t["name"], "body_param": t["body_param"]}


def waiting_reason(lead, d, now=None, stored=None):
	"""Why a due acknowledgement / reminder hasn't gone out: what blocks it now, else the last send's error (stored: the
	lead's titan_<doc>_waiting, read here when not given)."""
	m = ack_message(lead, d, now)
	if m.get("blocked"):
		return m["blocked"]
	if stored is None:
		stored = frappe.db.get_value("CRM Lead", lead, DOCS[d]["waiting"])
	return stored or None


def send_acknowledgement(lead, d, now=None):
	"""Send the WhatsApp acknowledgement (or the next reminder) for document `d` now. Returns (message name, None) or
	(None, reason). A failed send is undone (its Error Log kept) and the reason remembered for the chat."""
	from titan_desk.desk import _restore_send_error

	m = ack_message(lead, d, now)
	if m.get("blocked"):
		_remember_wait(lead, d, m["blocked"])
		return None, m["blocked"]
	frappe.flags.titan_send_error = None
	frappe.flags.titan_wa_accepted = None
	frappe.db.savepoint("titan_document_ack")
	try:
		name = _send_document_message(lead, m["text"], m["template"], m["body_param"])
	except Exception as e:
		accepted = frappe.flags.pop("titan_wa_accepted", None)
		if accepted is not None and accepted.name and frappe.db.exists("WhatsApp Message", accepted.name):
			name = accepted.name  # it went out; a later step failed
		else:
			frappe.db.rollback(save_point="titan_document_ack")
			frappe.local.message_log = []
			_restore_send_error()
			reason = (frappe.utils.strip_html(str(e)) or "WhatsApp did not send")[:300]
			_remember_wait(lead, d, reason)
			return None, reason
	frappe.flags.titan_wa_accepted = None
	_remember_wait(lead, d, None)
	return name, None


def _record_reminder(lead, d, reminders, now=None):
	spec = DOCS[d]
	frappe.db.set_value("CRM Lead", lead, {spec["reminders"]: reminders, spec["last_reminder"]: get_datetime(now or now_datetime())},
		update_modified=False)


def send_document_reminders(now=None, leads=None):
	"""Scheduler, hourly: for every document emailed and not yet marked received, send the acknowledgement if it hasn't
	gone yet (it is reminder 0, whenever it goes), else the next reminder when it is due (1, 2 and 4 business days after
	the acknowledgement: see REMINDER_GAPS), at most 3 reminders, one message per document per run. Archived leads are
	skipped; test leads are included, so admins can test the flow end to end (lead, review 8 Dec 2026). A reminder that
	can't go (no "Document sent" template outside the window, a failed send) waits and is tried again next run.
	leads: only these (tests). Returns the number of messages sent.
	First, document emails that were opened are recorded (owner, D5b: a safety net for the tracking image)."""
	now = get_datetime(now or now_datetime())
	try:
		record_opened_emails()
	except Exception:
		frappe.log_error(title="Titan Desk: opened document emails not checked")
	conds =" or ".join(f"({DOCS[d]['field']} is not null and {DOCS[d]['received']} is null and "
		f"ifnull({DOCS[d]['reminders']}, 0) < {MAX_REMINDERS})" for d in ORDER)
	only = "and name in %(leads)s" if leads else ""
	rows = frappe.db.sql(f"""select name, {', '.join(LEAD_FIELDS)} from `tabCRM Lead`
		where ifnull(titan_archived, 0) = 0 and ({conds}) {only}""",
		{"leads": tuple(leads or ())}, as_dict=True)
	if not rows:
		return 0
	hol = holidays()
	if not in_reminder_hours(now, hol):
		return 0  # outside business hours: the next run inside them sends what is due (owner, D1, 8 Dec 2026)
	sent = 0
	for row in rows:
		for d in ORDER:
			r = _receipt_state(row, d, hol, now)
			if not r["next_reminder_on"] or r["next_reminder_on"] > now:
				continue
			try:
				name, _why = send_acknowledgement(row.name, d, now)
				if name:
					_record_reminder(row.name, d, r["reminders"] + 1 if r["ack_sent"] else 0, now)
					sent += 1
			except Exception:
				frappe.log_error(title="Titan Desk: document reminder not sent", reference_doctype="CRM Lead",
					reference_name=row.name)
			if not frappe.flags.in_test:
				frappe.db.commit()  # one message at a time: a later failure never undoes one that went out
	return sent


# ---------------------------------------------------------------- actions: send by email, mark received
def ask_for_email(lead, d):
	"""The lead has no email: ask the customer for it on WhatsApp (free text inside the 24-hour window; outside it, the
	approved template for "Ask for email"; none set → a clear message to set one). A person's send from the desk (BR13:
	it goes out; send_document refuses the FlowForge user). Returns (message name, held)."""
	from titan_desk.desk import WA, _insert_whatsapp, in_session_window
	from titan_desk.wa_templates import resolve

	title = DOCS[d]["title"]
	if in_session_window(lead):
		name = _insert_whatsapp(lead, text=ASK_EMAIL_TEXT.format(title=title), by_person=True)
	else:
		t = resolve(lead, purpose=ASK_FOR_EMAIL_PURPOSE, extra={"document_title": title})
		if t["blocked"]:
			frappe.throw(f"This lead has no email address, so the {title} can't be sent, and it is more than 24 hours since "
				"the customer's last message, so asking for it on WhatsApp needs an approved template. Set one for "
				f"\"{ASK_FOR_EMAIL_PURPOSE}\" on the WhatsApp page. ({t['blocked']})", title="No email address")
		name = _insert_whatsapp(lead, text=t["preview"], template=t["name"], body_param=t["body_param"], by_person=True)
	return name, frappe.db.get_value(WA, name, "status") in NOT_SENT


@frappe.whitelist(methods=["POST"])
def send_document(lead, doc_type, file_url=None, caption=None):
	"""Email the MTC, LR or invoice to the customer (a private file attached to the email; nothing is made public) and mark
	it sent; then the WhatsApp acknowledgement goes at once (see send_acknowledgement). A lead with no email: nothing is
	sent; the customer is asked for their email on WhatsApp (ask_for_email). Returns get_conversation(lead), with "note"
	when something more needs saying (no email; the acknowledgement waits).
	Owner answer (8 Dec 2026): documents are sent only by a person; the FlowForge API user is refused. The acknowledgement
	and reminders that follow a person's send still go out automatically."""
	from titan_desk.desk import _email_lead, get_conversation, is_flowforge_user

	require_lead_access(lead)
	if is_flowforge_user():
		frappe.throw("Documents are sent by a person from the chat.", frappe.PermissionError)
	if doc_type not in DOCS:
		frappe.throw("Document must be MTC, LR or Invoice.")
	spec = DOCS[doc_type]
	l = frappe.db.get_value("CRM Lead", lead, ["email", "titan_archived"], as_dict=True) or frappe._dict()
	email = (l.email or "").strip()
	f = _file_for(lead, file_url) if (file_url or email) else None
	if not email:
		_name, held = ask_for_email(lead, doc_type)
		c = get_conversation(lead)
		c["note"] = (f"This lead has no email address, so the {spec['title']} wasn't sent. "
			+ ("The WhatsApp message asking for it is held for approval (supervised mode). " if held else
				"We asked the customer for their email on WhatsApp. ")
			+ f"Send the {spec['label']} again once the email is added.")
		return c
	caption = (caption or "").strip()[:1000] or None
	text = caption or f"Please find the {spec['title']} attached."
	# Owner, D5b: the email asks for a read receipt and carries Frappe's open tracking (see record_email_open)
	comm = _email_lead(lead, email, f"{spec['title']} from Titan Steel & Engineers", text, attachments=[f.name],
		read_receipt=1)
	now = now_datetime()
	# A new send starts the receipt tracking again, on the new email (an open of an earlier one no longer counts).
	frappe.db.set_value("CRM Lead", lead, {spec["field"]: now, spec["received"]: None, spec["reminders"]: 0,
		spec["last_reminder"]: None, spec["waiting"]: None, spec["email"]: (comm or {}).get("name"), spec["opened"]: None})
	log_event("Document sent", lead, {"doc": doc_type, "channel": "Email", "file": f.name, "file_name": f.file_name,
		"communication": (comm or {}).get("name"), "email": email})
	note = None
	if cint(l.titan_archived):
		note = f"The {spec['title']} was emailed. The lead is archived, so no WhatsApp reminders are sent."
	else:
		name, why = send_acknowledgement(lead, doc_type, now)
		if name:
			_record_reminder(lead, doc_type, 0, now)
		else:
			note = f"The {spec['title']} was emailed. The WhatsApp message asking to confirm receipt waits: {why}"
	c = get_conversation(lead)
	if note:
		c["note"] = note
	return c


@frappe.whitelist(methods=["POST"])
def mark_received(lead, doc_type):
	"""Customer confirmed receipt (a person, from the chat): the document is received and its reminders stop. Only a
	person marks it: the FlowForge API user is refused (a customer reply doesn't stop the reminders by itself)."""
	from titan_desk.desk import get_conversation, is_flowforge_user

	require_lead_access(lead)
	if is_flowforge_user():
		frappe.throw("Only a person can mark a document as received.", frappe.PermissionError)
	if doc_type not in DOCS:
		frappe.throw("Document must be MTC, LR or Invoice.")
	spec = DOCS[doc_type]
	cur = frappe.db.get_value("CRM Lead", lead, [spec["field"], spec["received"], spec["reminders"]], as_dict=True) or {}
	if not cur.get(spec["field"]):
		frappe.throw(f"The {spec['title']} hasn't been sent yet.")
	if not cur.get(spec["received"]):
		now = now_datetime()
		frappe.db.set_value("CRM Lead", lead, spec["received"], now)
		_remember_wait(lead, doc_type, None)
		log_event("Document received", lead, {"doc": doc_type, "sent_on": str(cur.get(spec["field"])),
			"reminders": cint(cur.get(spec["reminders"]))})
	return get_conversation(lead)


# ---------------------------------------------------------------- received by email open (owner, D5b, 8 Dec 2026)
# Each document email asks for a read receipt (Disposition-Notification-To) and carries Frappe's email-open tracking: with
# "Track Email Status" on the sending Email Account, Frappe's footer has a 1x1 image pointing at
# frappe.core.doctype.communication.email.mark_email_as_seen?name=<Communication>, which sets the Communication's
# read_by_recipient / read_by_recipient_on / delivery_status "Read" (with frappe.db.set_value, so no doc event fires).
# Frappe doesn't read returned read receipts (MDN) from incoming mail, so only the open tracking marks a document received.
# The lead stores which Communication carries each document (titan_<doc>_email), so only that email's open counts; a new
# send points it at the new email.

def record_email_open(communication):
	"""The email `communication` was opened: record when on the document it carries (if it is still that document's latest
	email), shown as "Email opened HH:MM". It does not mark the document received and the reminders keep going, because
	some mail apps and mail scanners open emails on their own (owner, E1, 8 Dec 2026): the customer or a person confirms
	receipt. Safe as Guest (the tracking image is anonymous): no permission checks, nothing raised for unknown names;
	idempotent (the first open is kept). Archived leads are recorded too. Returns the documents whose open was recorded."""
	if not communication or not isinstance(communication, str):
		return []
	c = frappe.db.get_value("Communication", communication, ["read_by_recipient", "read_by_recipient_on", "reference_doctype",
		"reference_name", "sent_or_received"], as_dict=True)
	if not c or not cint(c.read_by_recipient) or c.reference_doctype != "CRM Lead" or not c.reference_name \
			or c.sent_or_received != "Sent":
		return []
	lead = c.reference_name
	fields = [DOCS[d][k] for d in ORDER for k in ("field", "email", "opened")]
	row = frappe.db.get_value("CRM Lead", lead, fields, as_dict=True)
	if not row:
		return []
	opened = get_datetime(c.read_by_recipient_on or now_datetime())
	done = []
	for d in ORDER:
		spec = DOCS[d]
		if row.get(spec["email"]) != communication or not row.get(spec["field"]) or row.get(spec["opened"]):
			continue
		frappe.db.set_value("CRM Lead", lead, spec["opened"], opened, update_modified=False)
		done.append(d)
	return done


def _record_after_open(name):
	try:
		record_email_open(name)
	except Exception:
		frappe.log_error(title="Titan Desk: document email open not recorded", reference_doctype="Communication",
			reference_name=name if isinstance(name, str) else None)


@frappe.whitelist(allow_guest=True, methods=("GET",))
def mark_email_as_seen(name: str | None = None):
	"""Overrides Frappe's email-open tracking image (hooks.override_whitelisted_methods): Frappe's own handler runs as
	before (it marks the Communication read and returns the 1x1 image), then the open is recorded on the document the
	email carries (shown only: owner, E1). Both run after the response, each on its own, so ours can never undo Frappe's or fail the image."""
	from frappe.core.doctype.communication import email as frappe_email
	from frappe.database.utils import commit_after_response

	frappe_email.mark_email_as_seen(name)
	commit_after_response(lambda: _record_after_open(name))


def on_communication_update(doc, method=None):
	"""doc_events: a sent email to a lead saved as read (e.g. read_by_recipient set by a save, not the tracking image)."""
	if cint(doc.get("read_by_recipient")) and doc.reference_doctype == "CRM Lead" and doc.sent_or_received == "Sent":
		_record_after_open(doc.name)


def record_opened_emails():
	"""Safety net for the hourly job: documents whose latest email is marked read (by any path) but not yet recorded."""
	done = 0
	for d in ORDER:
		spec = DOCS[d]
		for comm in frappe.db.sql_list(f"""select c.name from `tabCRM Lead` l
			join `tabCommunication` c on c.name = l.{spec['email']}
			where l.{spec['field']} is not null and l.{spec['opened']} is null and c.read_by_recipient = 1"""):
			try:
				done += len(record_email_open(comm))
			except Exception:
				frappe.log_error(title="Titan Desk: document email open not recorded",
					reference_doctype="Communication", reference_name=comm)
	return done
