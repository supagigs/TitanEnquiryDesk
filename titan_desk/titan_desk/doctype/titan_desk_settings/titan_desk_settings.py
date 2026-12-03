# Copyright (c) 2026, Renocrew Solutions LLP
# License: MIT

import frappe
from frappe.model.document import Document
from frappe.utils import add_days, cint


class TitanDeskSettings(Document):
	def validate(self):
		hours = [h.strip() for h in str(self.default_followup_hours or "").split(",") if h.strip()]
		if any(not h.isdigit() or int(h) <= 0 for h in hours):
			frappe.throw("Follow-up intervals must be positive whole hours separated by commas, e.g. 4,24,72,168.")
		self.supervised_end = (
			add_days(self.supervised_start, cint(self.supervised_weeks) * 7)
			if self.supervised_mode and self.supervised_start and cint(self.supervised_weeks)
			else None
		)
		seen = set()
		for row in self.zoho_owner_map or []:
			key = (row.zoho_owner or "").strip().lower()
			if key in seen:
				frappe.throw(f"Zoho owner '{row.zoho_owner}' is mapped twice.")
			seen.add(key)
