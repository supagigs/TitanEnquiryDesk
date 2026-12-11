"""1.1.3: working days and holidays (titan_desk/holidays.py) and Titan Desk's timing reading the year's Holiday List.

A test company ("V113 HolCo ...", made with db_insert like test_v111) stands in for the default company, so the lists
made here ("<test company> <year>") never touch real data. tearDownClass deletes only those lists and the test company,
and restores Titan Desk Settings › working days exactly.
"""

import datetime as _dt
import random
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import getdate

from titan_desk import dispatch, followups, holidays as H
from titan_desk.tests.test_desk import make_user


FULLNAME = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def rnd():
	return str(random.randint(10000, 99999))


def sat_sun(year):
	d, n = _dt.date(year, 1, 1), 0
	while d.year == year:
		n += d.weekday() >= 5
		d += _dt.timedelta(days=1)
	return n


class TestV113Holidays(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		cls.admin = make_user("v113.hol.admin@example.com", ["Titan Desk Admin"])
		cls.mgr = make_user("v113.hol.mgr@example.com", ["Titan Sales Manager"])
		cls._working = frappe.db.get_single_value("Titan Desk Settings", "working_days")
		cls._replaced = frappe.db.get_default(H.REPLACED_KEY)
		cls._hours = frappe.db.get_value("Titan Desk Settings", "Titan Desk Settings", ["business_hours_start", "business_hours_end"])
		co = frappe.new_doc("Company")
		co.update({"company_name": f"V113 HolCo {rnd()}", "abbr": f"H{rnd()}"[:5], "default_currency": "INR", "country": "India"})
		co.name = co.company_name
		co.db_insert()
		cls.company = co.name
		frappe.db.commit()
		cls._p = patch("titan_desk.dispatch.default_company", return_value=cls.company)
		cls._p.start()

	@classmethod
	def tearDownClass(cls):
		cls._p.stop()
		frappe.set_user("Administrator")
		frappe.db.set_value("Company", cls.company, "default_holiday_list", None)
		for name in frappe.get_all("Holiday List", filters={"name": ["like", f"{cls.company} %"]}, pluck="name"):
			frappe.delete_doc("Holiday List", name, force=True, ignore_permissions=True)
		frappe.db.delete("Company", {"name": cls.company})
		cls.reset_defaults()
		frappe.db.set_single_value("Titan Desk Settings", "working_days", cls._working)
		frappe.db.set_single_value("Titan Desk Settings", "business_hours_start", cls._hours[0])
		frappe.db.set_single_value("Titan Desk Settings", "business_hours_end", cls._hours[1])
		frappe.clear_document_cache("Titan Desk Settings", "Titan Desk Settings")
		dispatch.clear_holiday_cache()
		frappe.db.commit()
		super().tearDownClass()

	@classmethod
	def reset_defaults(cls):
		"""Put the replaced-lists default back as it was and drop the test company's was-off records."""
		if cls._replaced:
			frappe.db.set_default(H.REPLACED_KEY, cls._replaced)
		else:
			frappe.defaults.clear_default(key=H.REPLACED_KEY, parent="__default")
		for key in frappe.get_all("DefaultValue", filters={"parent": "__default",
				"defkey": ["like", f"{H.WAS_OFF_PREFIX}{cls.company}%"]}, pluck="defkey"):
			frappe.defaults.clear_default(key=key, parent="__default")

	def setUp(self):
		self.reset_defaults()
		frappe.set_user(self.admin)
		frappe.db.set_single_value("Titan Desk Settings", "working_days", "Mon,Tue,Wed,Thu,Fri,Sat")
		frappe.clear_document_cache("Titan Desk Settings", "Titan Desk Settings")
		for name in frappe.get_all("Holiday List", filters={"name": ["like", f"{self.company} %"]}, pluck="name"):
			frappe.db.set_value("Company", self.company, "default_holiday_list", None)
			frappe.delete_doc("Holiday List", name, force=True, ignore_permissions=True)
		dispatch.clear_holiday_cache()

	def tearDown(self):
		frappe.set_user("Administrator")

	def rows(self, name):
		return frappe.get_all("Holiday", filters={"parent": name}, fields=["holiday_date", "description", "weekly_off"],
			order_by="holiday_date asc", limit=0)

	# ---------------------------------------------------------------- lists
	def test_read_without_list_shows_settings_weekly_offs(self):
		r = H.get_holidays(2031)
		self.assertEqual((r["exists"], r["list"], r["list_name"]), (False, None, f"{self.company} 2031"))
		self.assertEqual(r["weekly_offs"], ["Sun"])
		self.assertEqual(r["holidays"], [])
		self.assertFalse(frappe.db.exists("Holiday List", f"{self.company} 2031"), "reading creates nothing")
		self.assertTrue({getdate().year, getdate().year + 1} <= set(r["years"]))

	def test_weekly_offs_create_the_list_for_the_calendar_year(self):
		r = H.set_weekly_offs(2031, ["Sat", "Sun"])
		name = f"{self.company} 2031"
		hl = frappe.get_doc("Holiday List", name)
		self.assertEqual((str(hl.from_date), str(hl.to_date)), ("2031-01-01", "2031-12-31"))
		self.assertEqual(r["weekly_offs"], ["Sat", "Sun"])
		self.assertEqual(len(hl.holidays), sat_sun(2031))
		self.assertEqual(hl.total_holidays, sat_sun(2031), "ERPNext's validate counted them")
		self.assertTrue(all(h.weekly_off and h.description in ("Saturday", "Sunday") for h in hl.holidays))
		self.assertIn(2031, r["years"])
		# 2031 is not the current year: the company default is left alone, and so are Settings › working days
		self.assertIsNone(frappe.db.get_value("Company", self.company, "default_holiday_list"))
		self.assertEqual(frappe.db.get_single_value("Titan Desk Settings", "working_days"), "Mon,Tue,Wed,Thu,Fri,Sat")

	def test_changing_weekly_offs_replaces_only_weekly_rows(self):
		H.set_weekly_offs(2032, ["Sat", "Sun"])
		H.add_holiday(2032, "2032-08-16", "Independence Day (observed)")  # a Monday
		H.add_holiday(2032, "2032-08-15", "Independence Day")  # a Sunday: the weekly-off row becomes the holiday
		r = H.set_weekly_offs(2032, ["Fri"])
		rows = self.rows(f"{self.company} 2032")
		weekly = [x for x in rows if x.weekly_off]
		self.assertTrue(weekly and all(getdate(x.holiday_date).weekday() == 4 and x.description == "Friday" for x in weekly))
		self.assertEqual([(x["date"], x["description"]) for x in r["holidays"]],
			[("2032-08-15", "Independence Day"), ("2032-08-16", "Independence Day (observed)")])
		self.assertEqual([x["weekly_off_day"] for x in r["holidays"]], [False, False], "Sunday is no longer a weekly off")
		r = H.set_weekly_offs(2032, [])
		self.assertEqual((r["weekly_offs"], len(r["holidays"])), ([], 2), "no weekly offs is allowed")
		self.assertRaises(frappe.ValidationError, H.set_weekly_offs, 2032, ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])
		self.assertRaises(frappe.ValidationError, H.set_weekly_offs, 2032, ["Funday"])

	def test_add_and_remove_public_holiday(self):
		H.set_weekly_offs(2031, ["Sun"])
		r = H.add_holiday(2031, "2031-08-15", "Independence Day")  # a Friday
		self.assertEqual(r["holidays"], [{"date": "2031-08-15", "description": "Independence Day", "weekly_off_day": False, "half_day": 0}])
		r = H.add_holiday(2031, "2031-01-26", "Republic Day")  # a Sunday: weekly off anyway
		self.assertEqual([(x["date"], x["weekly_off_day"]) for x in r["holidays"]], [("2031-01-26", True), ("2031-08-15", False)])
		self.assertEqual(r["weekly_offs"], ["Sun"])
		name = f"{self.company} 2031"
		self.assertEqual(frappe.db.count("Holiday", {"parent": name, "holiday_date": "2031-01-26"}), 1, "one row per date")
		self.assertRaisesRegex(frappe.ValidationError, "already a holiday", H.add_holiday, 2031, "2031-08-15", "Again")
		self.assertRaisesRegex(frappe.ValidationError, "in 2031", H.add_holiday, 2031, "2032-01-01", "New Year")
		self.assertRaises(frappe.ValidationError, H.add_holiday, 2031, "2031-03-03", "  ")
		r = H.remove_holiday(2031, "2031-01-26")
		row = frappe.db.get_value("Holiday", {"parent": name, "holiday_date": "2031-01-26"}, ["weekly_off", "description"], as_dict=True)
		self.assertEqual((row.weekly_off, row.description), (1, "Sunday"), "the weekly off comes back")
		r = H.remove_holiday(2031, "2031-08-15")
		self.assertEqual(r["holidays"], [])
		self.assertFalse(frappe.db.exists("Holiday", {"parent": name, "holiday_date": "2031-08-15"}))
		self.assertRaises(frappe.ValidationError, H.remove_holiday, 2031, "2031-01-05")  # a weekly off, not a public holiday

	def test_non_admin_can_read_but_not_change(self):
		frappe.set_user(self.mgr)
		self.assertFalse(H.get_holidays(2031)["can_edit"])
		self.assertRaises(frappe.PermissionError, H.set_weekly_offs, 2031, ["Sun"])
		self.assertRaises(frappe.PermissionError, H.add_holiday, 2031, "2031-08-15", "X")
		self.assertRaises(frappe.PermissionError, H.remove_holiday, 2031, "2031-08-15")
		frappe.set_user("Guest")
		self.assertRaises(frappe.PermissionError, H.get_holidays, 2031)

	def test_company_default_only_for_the_current_year(self):
		y = getdate().year
		H.set_weekly_offs(y + 1, ["Sun"])
		self.assertIsNone(frappe.db.get_value("Company", self.company, "default_holiday_list"))
		H.set_weekly_offs(y, ["Sat", "Sun"])
		self.assertEqual(frappe.db.get_value("Company", self.company, "default_holiday_list"), f"{self.company} {y}")
		self.assertEqual(frappe.db.get_single_value("Titan Desk Settings", "working_days"), "Mon,Tue,Wed,Thu,Fri", "Settings follow")

	def test_new_year_list_starts_from_the_company_default_list(self):
		src = f"{self.company} src{rnd()}"
		frappe.get_doc({"doctype": "Holiday List", "holiday_list_name": src, "from_date": "2031-04-01", "to_date": "2032-03-31",
			"holidays": [{"holiday_date": "2031-08-15", "description": "Independence Day", "weekly_off": 0},
				{"holiday_date": "2031-04-06", "description": "Sunday", "weekly_off": 1},
				{"holiday_date": "2032-01-26", "description": "Republic Day", "weekly_off": 0}]}).insert(ignore_permissions=True)
		frappe.db.set_value("Company", self.company, "default_holiday_list", src)
		r = H.get_holidays(2031)
		# the source's rows are kept as they are (one Sunday off inside its span); only 1 Jan to 31 Mar (outside its
		# From/To) gets Settings' weekly offs (Sundays): Sunday is partly off, not all off
		self.assertEqual((r["exists"], r["weekly_offs"], r["partial_offs"], [x["date"] for x in r["holidays"]]),
			(False, [], ["Sun"], ["2031-08-15"]))
		hol = dispatch.holidays()
		before = [dispatch.is_business_day(d, hol) for d in ("2031-01-05", "2031-04-06", "2031-04-13", "2031-08-15")]
		self.assertEqual(before, [False, False, True, False])
		r = H.add_holiday(2031, "2031-10-02", "Gandhi Jayanti")
		self.assertEqual([x["date"] for x in r["holidays"]], ["2031-08-15", "2031-10-02"])
		self.assertEqual((r["exists"], r["weekly_offs"], r["partial_offs"]), (True, [], ["Sun"]))
		rows = {str(x.holiday_date): x.weekly_off for x in self.rows(f"{self.company} 2031")}
		self.assertEqual((rows.get("2031-01-05"), rows.get("2031-03-30"), rows.get("2031-04-06"), rows.get("2031-04-13")),
			(1, 1, 1, None), "weekly offs filled only outside the source's span")
		hol = dispatch.holidays()
		self.assertEqual([dispatch.is_business_day(d, hol) for d in ("2031-01-05", "2031-04-06", "2031-04-13", "2031-08-15")],
			before, "creating the year's list changed no business day")
		# the admin clicking the partly-off chip makes every Sunday off
		r = H.set_weekly_offs(2031, ["Sun"])
		self.assertEqual((r["weekly_offs"], r["partial_offs"]), (["Sun"], []))
		self.assertFalse(dispatch.is_business_day("2031-04-13"))
		frappe.delete_doc("Holiday List", f"{self.company} 2031", force=True, ignore_permissions=True)
		frappe.db.set_value("Company", self.company, "default_holiday_list", None)
		frappe.delete_doc("Holiday List", src, force=True, ignore_permissions=True)

	# ---------------------------------------------------------------- timing
	def test_business_days_follow_the_year_list(self):
		H.set_weekly_offs(2031, ["Sat", "Sun"])
		H.add_holiday(2031, "2031-08-15", "Independence Day")  # Friday
		hol = dispatch.holidays()
		self.assertFalse(dispatch.is_business_day("2031-08-15", hol), "public holiday")
		self.assertFalse(dispatch.is_business_day("2031-08-16", hol), "weekly off (Saturday)")
		self.assertTrue(dispatch.is_business_day("2031-08-14", hol))
		self.assertEqual(dispatch.add_business_days("2031-08-14", 1, hol), getdate("2031-08-18"))
		self.assertEqual(dispatch.working_days(2031), ["Mon", "Tue", "Wed", "Thu", "Fri"])
		# 2032 has no list and the company has no default list: Titan Desk Settings › working days (Mon to Sat)
		self.assertTrue(dispatch.is_business_day("2032-01-03", hol), "a Saturday works")
		self.assertFalse(dispatch.is_business_day("2032-01-04", hol), "a Sunday is off")
		frappe.db.set_single_value("Titan Desk Settings", "working_days", "Mon,Tue,Wed,Thu")
		frappe.clear_document_cache("Titan Desk Settings", "Titan Desk Settings")
		self.assertFalse(dispatch.is_business_day("2032-01-02", dispatch.holidays()), "no longer a fixed 'not Sunday'")

	def test_year_list_wins_over_the_company_default(self):
		other = f"{self.company} other{rnd()}"
		frappe.get_doc({"doctype": "Holiday List", "holiday_list_name": other, "from_date": "2031-01-01", "to_date": "2031-12-31",
			"holidays": [{"holiday_date": "2031-03-03", "description": "Off", "weekly_off": 0}]}).insert(ignore_permissions=True)
		frappe.db.set_value("Company", self.company, "default_holiday_list", other)
		self.assertFalse(dispatch.is_business_day("2031-03-03"), "the company default decides while there is no year list")
		H.set_weekly_offs(2031, [])  # creates the year list from the default list (2031-03-03 is copied)
		H.remove_holiday(2031, "2031-03-03")
		self.assertEqual(dispatch.default_holiday_list(2031), f"{self.company} 2031")
		self.assertTrue(dispatch.is_business_day("2031-03-03"), "the year's list decides, by name")
		frappe.db.set_value("Company", self.company, "default_holiday_list", None)
		frappe.delete_doc("Holiday List", other, force=True, ignore_permissions=True)

	def test_in_business_hours_honours_the_list(self):
		frappe.db.set_single_value("Titan Desk Settings", "business_hours_start", "09:00:00")
		frappe.db.set_single_value("Titan Desk Settings", "business_hours_end", "18:00:00")
		frappe.clear_document_cache("Titan Desk Settings", "Titan Desk Settings")
		H.set_weekly_offs(2031, ["Sat", "Sun"])
		H.add_holiday(2031, "2031-08-15", "Independence Day")
		self.assertTrue(followups.in_business_hours("2031-08-14 10:00:00"))
		self.assertFalse(followups.in_business_hours("2031-08-14 20:00:00"), "business hours still apply")
		self.assertFalse(followups.in_business_hours("2031-08-15 10:00:00"), "public holiday")
		self.assertFalse(followups.in_business_hours("2031-08-16 10:00:00"), "weekly off from the list")
		# no list for 2032: Settings › working days (Mon to Sat)
		self.assertTrue(followups.in_business_hours("2032-01-03 10:00:00"))
		self.assertFalse(followups.in_business_hours("2032-01-04 10:00:00"))

	def test_switch_year_on_1_january(self):
		# owner H2 (11 Dec 2026): from 1 January the company default is the new year's list, created if missing
		from titan_desk import dispatch, holidays

		name = holidays.switch_year("2031-01-01")
		self.assertEqual(name, dispatch.year_list_name(2031, self.company))
		self.assertEqual(frappe.db.get_value("Company", self.company, "default_holiday_list"), name)
		self.assertTrue(frappe.db.exists("Holiday List", name))
		self.assertEqual(holidays.switch_year("2031-06-01"), name)  # already the default: nothing more
		self.assertEqual(len(frappe.get_all("Holiday List", filters={"name": name})), 1)

	def test_switch_year_keeps_a_default_that_still_covers_today(self):
		fy = f"{self.company} fy{rnd()}"
		frappe.get_doc({"doctype": "Holiday List", "holiday_list_name": fy, "from_date": "2030-04-01", "to_date": "2031-03-31",
			"holidays": [{"holiday_date": "2031-01-26", "description": "Republic Day", "weekly_off": 0}]}).insert(ignore_permissions=True)
		frappe.db.set_value("Company", self.company, "default_holiday_list", fy)
		name = H.switch_year("2031-01-01")
		self.assertEqual(name, f"{self.company} 2031")
		self.assertTrue(frappe.db.exists("Holiday List", name), "the year's list is still made (owner H2)")
		self.assertEqual(frappe.db.get_value("Company", self.company, "default_holiday_list"), fy, "still covers today")
		self.assertEqual(H.switch_year("2031-04-01"), name)
		self.assertEqual(frappe.db.get_value("Company", self.company, "default_holiday_list"), name, "switched once it ended")
		frappe.db.set_value("Company", self.company, "default_holiday_list", None)
		frappe.delete_doc("Holiday List", fy, force=True, ignore_permissions=True)

	def test_partly_off_weekday(self):
		# 2nd and 4th Saturdays off (made in ERPNext): Saturday is partly off; Sunday is off
		name = f"{self.company} 2031"
		rows = []
		d = _dt.date(2031, 1, 1)
		while d.year == 2031:
			if d.weekday() == 6 or (d.weekday() == 5 and (d.day - 1) // 7 in (1, 3)):
				rows.append({"holiday_date": d, "description": FULLNAME[d.weekday()], "weekly_off": 1})
			d += _dt.timedelta(days=1)
		frappe.get_doc({"doctype": "Holiday List", "holiday_list_name": name, "from_date": "2031-01-01", "to_date": "2031-12-31",
			"holidays": rows}).insert(ignore_permissions=True)
		r = H.get_holidays(2031)
		self.assertEqual((r["weekly_offs"], r["partial_offs"]), (["Sun"], ["Sat"]))
		r = H.add_holiday(2031, "2031-08-15", "Independence Day")
		self.assertEqual((r["weekly_offs"], r["partial_offs"]), (["Sun"], ["Sat"]), "adding a holiday keeps 2nd/4th Saturdays")
		hol = dispatch.holidays()
		self.assertFalse(dispatch.is_business_day("2031-01-11", hol), "2nd Saturday")
		self.assertTrue(dispatch.is_business_day("2031-01-18", hol), "3rd Saturday works")
		r = H.set_weekly_offs(2031, ["Sat", "Sun"])
		self.assertEqual((r["weekly_offs"], r["partial_offs"]), (["Sat", "Sun"], []))

	def test_in_business_hours_by_date_not_by_weekday(self):
		# a Saturday that is not a weekly-off row inside the list's span is a working day, even with other Saturdays off
		frappe.db.set_single_value("Titan Desk Settings", "business_hours_start", "09:00:00")
		frappe.db.set_single_value("Titan Desk Settings", "business_hours_end", "18:00:00")
		frappe.clear_document_cache("Titan Desk Settings", "Titan Desk Settings")
		frappe.get_doc({"doctype": "Holiday List", "holiday_list_name": f"{self.company} 2031", "from_date": "2031-01-01",
			"to_date": "2031-12-31", "holidays": [{"holiday_date": "2031-01-11", "description": "Saturday", "weekly_off": 1}]}
			).insert(ignore_permissions=True)
		hol = dispatch.holidays()
		self.assertFalse(followups.in_business_hours("2031-01-11 10:00:00", hol=hol))
		self.assertTrue(followups.in_business_hours("2031-01-18 10:00:00", hol=hol))
		self.assertTrue(followups.in_business_hours("2031-01-19 10:00:00", hol=hol), "a Sunday with no row in the list works")

	def test_non_calendar_year_list_is_widened(self):
		name = f"{self.company} 2031"
		frappe.get_doc({"doctype": "Holiday List", "holiday_list_name": name, "from_date": "2031-04-01", "to_date": "2031-12-31",
			"holidays": [{"holiday_date": "2031-08-15", "description": "Independence Day", "weekly_off": 0}]}).insert(ignore_permissions=True)
		r = H.set_weekly_offs(2031, ["Sun"])
		hl = frappe.get_doc("Holiday List", name)
		self.assertEqual((str(hl.from_date), str(hl.to_date)), ("2031-01-01", "2031-12-31"))
		self.assertEqual((r["weekly_offs"], [x["date"] for x in r["holidays"]]), (["Sun"], ["2031-08-15"]))
		self.assertTrue(frappe.db.exists("Holiday", {"parent": name, "holiday_date": "2031-01-05", "weekly_off": 1}))

	def test_concurrent_first_insert_asks_to_reload(self):
		name = f"{self.company} 2031"
		H.set_weekly_offs(2031, ["Sun"])  # "the other request" made it
		real = frappe.db.exists

		def exists(*args, **kwargs):  # this request looked before the other one committed
			return None if args[:2] == ("Holiday List", name) else real(*args, **kwargs)

		# its row is invisible under REPEATABLE READ, so no re-read: the admin is asked to reload
		with patch.object(H.frappe.db, "exists", side_effect=exists):
			self.assertRaisesRegex(frappe.ValidationError, "Another admin just created the 2031 holiday list: reload and try again",
				H._get_list, 2031, self.company, create=True)
		self.assertEqual(len(frappe.get_all("Holiday List", filters={"name": name})), 1, "rolled back to the savepoint only")
		self.assertEqual(frappe.get_doc("Holiday List", name).holidays[0].weekly_off, 1)

	# ---------------------------------------------------------------- review fixes (1.1.3)
	def test_widen_adds_weekly_offs_for_the_newly_covered_dates_only(self):
		# an April-to-December "<Co> 2031" made in ERPNext with Sundays off and one Sunday (13 Apr) left working
		name = f"{self.company} 2031"
		rows = [{"holiday_date": d, "description": "Sunday", "weekly_off": 1}
			for d in H._dates(2031) if d.weekday() == 6 and d >= _dt.date(2031, 4, 1) and d != _dt.date(2031, 4, 13)]
		frappe.get_doc({"doctype": "Holiday List", "holiday_list_name": name, "from_date": "2031-04-01", "to_date": "2031-12-31",
			"holidays": rows}).insert(ignore_permissions=True)
		H.add_holiday(2031, "2031-08-15", "Independence Day")  # widens the list
		got = {str(x.holiday_date): (x.weekly_off, x.description) for x in self.rows(name)}
		self.assertEqual((got.get("2031-01-05"), got.get("2031-03-30")), ((1, "Sunday"), (1, "Sunday")),
			"Sundays in Jan to Mar stay off")
		self.assertNotIn("2031-04-13", got, "a date in the old span is left as it was")
		self.assertFalse(any(getdate(d).weekday() != 6 for d, (w, _x) in got.items() if w), "only the list's weekly offs")
		hol = dispatch.holidays()
		self.assertFalse(dispatch.is_business_day("2031-01-05", hol))
		self.assertTrue(dispatch.is_business_day("2031-04-13", hol))

	def test_remove_holiday_on_a_year_without_list_uses_the_copied_default(self):
		src = f"{self.company} src{rnd()}"
		frappe.get_doc({"doctype": "Holiday List", "holiday_list_name": src, "from_date": "2031-01-01", "to_date": "2031-12-31",
			"holidays": [{"holiday_date": "2031-08-15", "description": "Independence Day", "weekly_off": 0}]}).insert(ignore_permissions=True)
		frappe.db.set_value("Company", self.company, "default_holiday_list", src)
		self.assertEqual([x["date"] for x in H.get_holidays(2031)["holidays"]], ["2031-08-15"], "shown from the default")
		r = H.remove_holiday(2031, "2031-08-15")
		self.assertEqual((r["exists"], r["holidays"]), (True, []))
		self.assertFalse(frappe.db.exists("Holiday", {"parent": f"{self.company} 2031", "holiday_date": "2031-08-15"}))
		self.assertTrue(frappe.db.exists("Holiday", {"parent": src, "holiday_date": "2031-08-15"}), "the default is untouched")
		frappe.delete_doc("Holiday List", f"{self.company} 2031", force=True, ignore_permissions=True)
		frappe.db.set_value("Company", self.company, "default_holiday_list", None)
		frappe.delete_doc("Holiday List", src, force=True, ignore_permissions=True)

	def test_new_year_list_copies_the_replaced_financial_year_default(self):
		y = getdate().year
		fy = f"{self.company} fy{rnd()}"
		frappe.get_doc({"doctype": "Holiday List", "holiday_list_name": fy, "from_date": f"{y}-04-01", "to_date": f"{y + 1}-03-31",
			"holidays": [{"holiday_date": f"{y}-08-15", "description": "Independence Day", "weekly_off": 0},
				{"holiday_date": f"{y + 1}-01-26", "description": "Republic Day", "weekly_off": 0}]}).insert(ignore_permissions=True)
		frappe.db.set_value("Company", self.company, "default_holiday_list", fy)
		H.set_weekly_offs(y, ["Sun"])  # H1: "<Co> <y>" becomes the default and the FY list is remembered
		self.assertEqual(frappe.db.get_value("Company", self.company, "default_holiday_list"), f"{self.company} {y}")
		self.assertEqual(H.replaced_lists()[-1:], [fy])
		H.set_weekly_offs(y, ["Sat", "Sun"])  # no second entry
		self.assertEqual(H.replaced_lists().count(fy), 1)
		name = H.switch_year(f"{y + 1}-01-01")  # the next year's list is made on 1 Jan
		self.assertEqual(name, f"{self.company} {y + 1}")
		rows = {str(x.holiday_date): (x.weekly_off, x.description) for x in self.rows(name)}
		self.assertEqual(rows.get(f"{y + 1}-01-26"), (0, "Republic Day"), "the FY list's Jan to Mar holidays carry over")
		self.assertIn(f"{self.company} {y}", H.replaced_lists(), "switch_year remembers the default it replaced")
		frappe.db.set_value("Company", self.company, "default_holiday_list", None)
		frappe.delete_doc("Holiday List", fy, force=True, ignore_permissions=True)

	def test_add_then_remove_on_a_partly_off_date_restores_the_weekly_off(self):
		# 2nd Saturdays off: Saturday is partly off, not a full weekly off
		name = f"{self.company} 2031"
		rows = [{"holiday_date": d, "description": FULLNAME[d.weekday()], "weekly_off": 1} for d in H._dates(2031)
			if d.weekday() == 6 or (d.weekday() == 5 and (d.day - 1) // 7 == 1)]
		frappe.get_doc({"doctype": "Holiday List", "holiday_list_name": name, "from_date": "2031-01-01", "to_date": "2031-12-31",
			"holidays": rows}).insert(ignore_permissions=True)
		H.add_holiday(2031, "2031-03-08", "Holi")  # a 2nd Saturday
		self.assertEqual(H.was_off_dates(name), ["2031-03-08"])
		r = H.remove_holiday(2031, "2031-03-08")
		row = frappe.db.get_value("Holiday", {"parent": name, "holiday_date": "2031-03-08"}, ["weekly_off", "description"], as_dict=True)
		self.assertEqual((row.weekly_off, row.description), (1, "Saturday"), "the 2nd Saturday is off again")
		self.assertEqual((r["weekly_offs"], r["partial_offs"]), (["Sun"], ["Sat"]))
		self.assertEqual(H.was_off_dates(name), [], "dropped from the record")
		# a holiday on a working Saturday is simply removed
		H.add_holiday(2031, "2031-03-15", "Other")
		H.remove_holiday(2031, "2031-03-15")
		self.assertFalse(frappe.db.exists("Holiday", {"parent": name, "holiday_date": "2031-03-15"}))

	def test_current_year_change_syncs_settings_and_clears_cache_after_commit(self):
		y = getdate().year
		frappe.get_doc({"doctype": "Holiday List", "holiday_list_name": f"{self.company} {y}", "from_date": f"{y}-01-01",
			"to_date": f"{y}-12-31", "holidays": [{"holiday_date": d, "description": "Friday", "weekly_off": 1}
				for d in H._dates(y) if d.weekday() == 4]}).insert(ignore_permissions=True)
		queued = len(frappe.db.after_commit._functions)
		H.add_holiday(y, f"{y}-01-01" if _dt.date(y, 1, 1).weekday() != 4 else f"{y}-01-02", "New Year")
		self.assertIn(dispatch._forget_holiday_lists, list(frappe.db.after_commit._functions)[queued:],
			"the cache is cleared again after the commit")
		self.assertEqual(frappe.db.get_single_value("Titan Desk Settings", "working_days"), "Mon,Tue,Wed,Thu,Sat,Sun",
			"_after_save synced Settings › working days for the current year")
		dispatch.load_holiday_list(f"{self.company} {y}")
		ttl = frappe.cache.ttl(frappe.cache.make_key(dispatch.LIST_CACHE_KEY))
		self.assertTrue(0 < ttl <= dispatch.LIST_CACHE_EXPIRES, f"the cached lists expire (ttl {ttl})")
