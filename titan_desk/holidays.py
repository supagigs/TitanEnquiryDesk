"""1.1.3: working days and holidays (Settings › Holidays).

Owner (11 Dec 2026): admins set the weekly offs and public holidays in Titan Desk only; ERPNext's Holiday List is the
single source of truth. Owner answer H1: one list per CALENDAR year for the default company, named "<Company> <year>"
(1 Jan to 31 Dec). Titan Desk creates the year's list on the first change and makes it the company's default Holiday
List only when the year is the current calendar year (questions.md H: switching on 1 Jan). Titan Desk's own timing picks
a date's list by that name whatever the company default is (dispatch.default_holiday_list).

ERPNext Holiday List fields used: holiday_list_name, from_date, to_date, total_holidays (set by its validate), and the
child table `holidays` (Holiday: holiday_date, description, weekly_off, is_half_day). ERPNext refuses two rows on the same
date, so a public holiday on a weekly off turns that weekly-off row into the public holiday (weekly_off = 0, its name);
removing it puts the weekly-off row back. A weekly off is a weekday whose dates in the year all have a row (weekly off or
a public holiday) with at least one weekly-off row; a weekday with weekly-off rows on only some dates (e.g. 2nd and 4th
Saturdays, or a list copied from a company default that covers part of the year) is "partly off" (partial_offs).
"""

import calendar
import datetime as _dt

import frappe
from frappe.utils import cint, formatdate, getdate, strip_html_tags

from titan_desk import dispatch
from titan_desk.permissions import require_admin, require_desk_user, is_admin

DAYS = dispatch.DAYS
FULL = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MAX_NAME = 140


def _year(year):
	y = cint(year) if year not in (None, "") else getdate().year
	if not 2000 <= y <= 2100:
		frappe.throw("Choose a year between 2000 and 2100.")
	return y


def _company():
	company = dispatch.default_company()
	if not company:
		frappe.throw("Set a default company in ERPNext (Global Defaults) first: holiday lists are named after it.")
	return company


def _dates(year):
	d = _dt.date(year, 1, 1)
	while d.year == year:
		yield d
		d += _dt.timedelta(days=1)


def _text(desc):
	return (strip_html_tags(desc or "") or "").strip()


def _doc_year(doc):
	return getdate(doc.from_date).year if doc.get("from_date") else getdate().year


def _off_split(doc, year=None):
	"""(weekly offs, partly-off weekdays) of a list for `year`: a weekday is off when every one of its dates in the year
	has a row (weekly off or public holiday) and at least one is a weekly-off row; partly off with weekly-off rows on
	only some of its dates."""
	year = year or _doc_year(doc)
	rows = {getdate(r.holiday_date): cint(r.weekly_off) for r in doc.holidays if r.holiday_date}
	full, part = [], []
	for i, day in enumerate(DAYS):
		dates = [d for d in _dates(year) if d.weekday() == i]
		weekly = sum(1 for d in dates if rows.get(d) == 1)
		if not weekly:
			continue
		(full if all(d in rows for d in dates) else part).append(day)
	return full, part


def _offs(doc, year=None):
	return _off_split(doc, year)[0]


def _add_weekly(doc, year, offs, skip=None):
	"""One weekly-off row per date in the year on a weekday in `offs` (as ERPNext's "Add to Holidays", description = the
	weekday's name), except dates that already have a row and dates inside `skip` = (from, to)."""
	taken = {getdate(r.holiday_date) for r in doc.holidays}
	for d in _dates(year):
		if skip and skip[0] <= d <= skip[1]:
			continue
		if DAYS[d.weekday()] in offs and d not in taken:
			doc.append("holidays", {"holiday_date": d, "description": FULL[d.weekday()], "weekly_off": 1, "is_half_day": 0})


def _fill_weekly(doc, year, offs):
	"""Replace the year's weekly-off rows with one per date in the year on a weekday in `offs` (the admin's explicit choice:
	partly-off weekdays become all off or all working); public holidays stay, and their dates get no second row."""
	doc.set("holidays", [r for r in doc.holidays if not (cint(r.weekly_off) and getdate(r.holiday_date).year == year)])
	_add_weekly(doc, year, offs)


def _widen(doc, year):
	"""An existing "<Company> <year>" list made elsewhere may not span the calendar year: widen its From/To to cover
	1 Jan to 31 Dec (never narrowing, so its rows stay inside) before Titan Desk changes it."""
	start, end = _dt.date(year, 1, 1), _dt.date(year, 12, 31)
	if not doc.from_date or getdate(doc.from_date) > start:
		doc.from_date = start
	if not doc.to_date or getdate(doc.to_date) < end:
		doc.to_date = end


def _new_list(year, company):
	"""An unsaved "<Company> <year>" list. It starts from what Titan Desk's timing uses for that year today, so creating it
	changes nothing until the admin does: the company default Holiday List's rows that fall in the year, kept as they are,
	and for the dates outside that list's From/To (all dates with no default list) weekly-off rows for the weekdays that
	are not Titan Desk Settings › working days."""
	doc = frappe.new_doc("Holiday List")
	doc.holiday_list_name = dispatch.year_list_name(year, company)
	doc.from_date, doc.to_date = _dt.date(year, 1, 1), _dt.date(year, 12, 31)
	src = frappe.db.get_value("Company", company, "default_holiday_list")
	rows, skip = [], None
	if src and frappe.db.exists("Holiday List", src):
		span = frappe.db.get_value("Holiday List", src, ["from_date", "to_date"], as_dict=True)
		if span.from_date and span.to_date:
			skip = (getdate(span.from_date), getdate(span.to_date))
		rows = frappe.get_all("Holiday", filters={"parent": src, "parenttype": "Holiday List",
			"holiday_date": ["between", [doc.from_date, doc.to_date]]}, fields=["holiday_date", "description", "weekly_off", "is_half_day"],
			order_by="holiday_date asc", limit=0)
	seen = set()
	for r in rows:
		if getdate(r.holiday_date) not in seen:
			seen.add(getdate(r.holiday_date))
			doc.append("holidays", {"holiday_date": r.holiday_date, "description": r.description, "weekly_off": cint(r.weekly_off),
				"is_half_day": cint(r.is_half_day)})
	_add_weekly(doc, year, [d for d in DAYS if d not in dispatch.settings_working_days()], skip=skip)
	return doc


def _get_list(year, company, create=False):
	name = dispatch.year_list_name(year, company)
	if frappe.db.exists("Holiday List", name):
		return frappe.get_doc("Holiday List", name)
	if not create:
		return None
	doc = _new_list(year, company)
	frappe.db.savepoint("titan_holiday_list")
	try:
		doc.insert(ignore_permissions=True)
	except frappe.DuplicateEntryError:
		# Another request made the same list a moment ago (two admins' first change at once): use theirs.
		frappe.db.rollback(save_point="titan_holiday_list")
		frappe.local.message_log = []
		return frappe.get_doc("Holiday List", name)
	return doc


def _editable_list(year, company):
	"""The year's list to change (created if missing), widened to the calendar year when it was made elsewhere."""
	doc = _get_list(year, company, create=True)
	_widen(doc, year)
	return doc


def _after_save(doc, year, company):
	"""The current year's list is the company's default Holiday List (owner H1; other years: questions.md H), and Titan
	Desk Settings › working days follow its weekly offs (_sync_settings acts for the current year only)."""
	if year == getdate().year and frappe.db.get_value("Company", company, "default_holiday_list") != doc.name:
		frappe.db.set_value("Company", company, "default_holiday_list", doc.name)
		frappe.clear_document_cache("Company", company)
	_sync_settings(_offs(doc, year), year)
	dispatch.clear_holiday_cache()  # now and after the commit


def _sync_settings(offs, year):
	"""Titan Desk Settings › working days follows the current year's weekly offs, so anything still reading it agrees."""
	if year != getdate().year:
		return
	frappe.db.set_single_value("Titan Desk Settings", "working_days", ",".join(d for d in DAYS if d not in offs))
	frappe.clear_document_cache("Titan Desk Settings", "Titan Desk Settings")


def _years(company):
	now = getdate().year
	ys = {now, now + 1}
	prefix = f"{company} "
	for name in frappe.get_all("Holiday List", filters={"name": ["like", f"{prefix}%"]}, pluck="name", limit=0):
		tail = name[len(prefix):]
		if len(tail) == 4 and tail.isdigit():
			ys.add(int(tail))
	return sorted(ys)


@frappe.whitelist(methods=["GET"])
def get_holidays(year=None):
	"""The year's weekly offs and public holidays. Every desk user can read them (the card is read-only for non-admins);
	only Titan Desk Admins change them. A year with no list yet shows what Titan Desk uses for it today."""
	require_desk_user()
	y = _year(year)
	company = dispatch.default_company()
	if not company:
		# No default company yet (a new site): show the weekly offs Titan Desk uses today, read-only, with a note; no
		# error, so the Settings page loads cleanly. Changes need the company (lists are named after it).
		return {"year": y, "company": None, "needs_company": True, "list": None, "list_name": None, "exists": False,
			"company_default": None, "weekly_offs": [d for d in DAYS if d not in dispatch.settings_working_days()],
			"partial_offs": [], "holidays": [], "years": [y], "can_edit": False}
	doc = _get_list(y, company)
	exists = bool(doc)
	doc = doc or _new_list(y, company)
	offs, partial = _off_split(doc, y)
	return {
		"year": y, "company": company, "list": doc.holiday_list_name if exists else None,
		"list_name": doc.holiday_list_name, "exists": exists,
		"company_default": frappe.db.get_value("Company", company, "default_holiday_list"),
		"weekly_offs": offs, "partial_offs": partial,
		"holidays": [{"date": str(getdate(r.holiday_date)), "description": _text(r.description),
			"weekly_off_day": DAYS[getdate(r.holiday_date).weekday()] in offs, "half_day": cint(r.is_half_day)}
			for r in sorted(doc.holidays, key=lambda r: getdate(r.holiday_date)) if not cint(r.weekly_off)],
		"years": _years(company), "can_edit": is_admin(),
	}


@frappe.whitelist(methods=["POST"])
def set_weekly_offs(year, days):
	"""Replace the year's weekly offs (one row per matching date); public holidays stay. No weekly offs is allowed; all
	seven is not (there would be no working day left)."""
	require_admin()
	y, company = _year(year), _company()
	days = frappe.parse_json(days) if isinstance(days, str) else (days or [])
	bad = [d for d in days if d not in DAYS]
	if bad:
		frappe.throw(f"Unknown weekday: {', '.join(map(str, bad))}. Use Mon, Tue, Wed, Thu, Fri, Sat or Sun.")
	offs = [d for d in DAYS if d in days]
	if len(offs) == 7:
		frappe.throw("At least one day of the week must be a working day.")
	doc = _editable_list(y, company)
	_fill_weekly(doc, y, offs)
	doc.save(ignore_permissions=True)
	_after_save(doc, y, company)
	return get_holidays(y)


@frappe.whitelist(methods=["POST"])
def add_holiday(year, date, description):
	"""Add a public holiday. On a weekly off the weekly-off row becomes the holiday (ERPNext allows one row per date); it
	shows "(weekly off anyway)". A second public holiday on the same date is refused."""
	require_admin()
	y, company = _year(year), _company()
	desc = _text(description)
	if not desc:
		frappe.throw("Give the holiday a name.")
	if len(desc) > MAX_NAME:
		frappe.throw(f"Keep the holiday's name under {MAX_NAME} characters.")
	try:
		d = getdate(date)
	except Exception:
		frappe.throw("Choose a valid date.")
	if not date or d.year != y:
		frappe.throw(f"Choose a date in {y}.")
	doc = _editable_list(y, company)
	row = next((r for r in doc.holidays if getdate(r.holiday_date) == d), None)
	if row and not cint(row.weekly_off):
		frappe.throw(f"{formatdate(d, 'd MMM yyyy')} is already a holiday: {_text(row.description)}.")
	if row:
		row.weekly_off, row.description = 0, desc
	else:
		doc.append("holidays", {"holiday_date": d, "description": desc, "weekly_off": 0, "is_half_day": 0})
	doc.save(ignore_permissions=True)
	_after_save(doc, y, company)
	return get_holidays(y)


@frappe.whitelist(methods=["POST"])
def remove_holiday(year, date):
	"""Remove a public holiday (weekly offs are changed with set_weekly_offs). On a weekly off, the weekly-off row comes back."""
	require_admin()
	y, company = _year(year), _company()
	d = getdate(date)
	doc = _get_list(y, company)
	if doc:
		_widen(doc, y)
	row = doc and next((r for r in doc.holidays if getdate(r.holiday_date) == d and not cint(r.weekly_off)), None)
	if not row:
		frappe.throw(f"There is no public holiday on {formatdate(d, 'd MMM yyyy')} in {y}.")
	if DAYS[d.weekday()] in _offs(doc, y):
		row.weekly_off, row.description, row.is_half_day = 1, FULL[d.weekday()], 0
	else:
		doc.remove(row)
	doc.save(ignore_permissions=True)
	_after_save(doc, y, company)
	return get_holidays(y)


def switch_year(today=None):
	"""Daily job (owner H2, 11 Dec 2026): from 1 January the year's "<Company> <year>" list exists (created from what
	Titan Desk uses for that year when an admin hasn't made it: the company default's rows in the year, else the weekly
	offs from Settings; public holidays are added by the admin). The company default switches to it only when the current
	default doesn't cover today (missing, or today outside its From/To), so a list that still runs (e.g. April to March)
	isn't replaced mid-span. Does nothing without a default company. Titan Desk's own timing picks the year's list by
	name either way. Returns the year list's name."""
	today = getdate(today)
	company = dispatch.default_company()
	if not company or not frappe.db.exists("Company", company):
		return None
	doc = _get_list(today.year, company, create=True)
	current = frappe.db.get_value("Company", company, "default_holiday_list")
	if current == doc.name:
		return doc.name
	span = frappe.db.get_value("Holiday List", current, ["from_date", "to_date"], as_dict=True) if current else None
	if span and span.from_date and span.to_date and getdate(span.from_date) <= today <= getdate(span.to_date):
		return doc.name  # the current default still covers today
	frappe.db.set_value("Company", company, "default_holiday_list", doc.name)
	frappe.clear_document_cache("Company", company)
	_sync_settings(_offs(doc, today.year), today.year)  # only acts for the current year
	dispatch.clear_holiday_cache()
	return doc.name
