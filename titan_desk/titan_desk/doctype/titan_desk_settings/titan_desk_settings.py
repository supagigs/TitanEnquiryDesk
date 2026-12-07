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
		self.validate_escalation_managers()
		if self.knowledge_review_days is not None and cint(self.knowledge_review_days) < 0:
			frappe.throw("Knowledge review days can't be negative.")

	def validate_escalation_managers(self):
		"""1.1.0 (G16, BR21): only Titan Sales Managers can be chosen as managers to notify."""
		seen = set()
		for row in self.get("escalation_managers") or []:
			if not row.user:
				continue
			if row.user in seen:
				frappe.throw(f"{row.user} is chosen twice in Managers to notify.")
			seen.add(row.user)
			if "Titan Sales Manager" not in frappe.get_roles(row.user):
				frappe.throw(f"{frappe.utils.get_fullname(row.user)} ({row.user}) doesn't have the Titan Sales Manager role, "
					"so can't be chosen in Managers to notify.")
