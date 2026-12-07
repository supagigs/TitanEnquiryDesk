# Copyright (c) 2026, Renocrew Solutions LLP
# License: MIT

import frappe
from frappe.model.document import Document


class TitanReplyApproval(Document):
	def validate(self):
		# 1.1.0 (BR13): an approval is for a lead, or for a supervised-mode held message that has no lead
		# (e.g. sent from a CRM Deal or Contact page). An approval whose lead was later deleted keeps working as before
		# (CRM Lead on_trash clears the link directly in the database).
		if not self.lead and not self.held_message and self.is_new():
			frappe.throw("Choose the lead for this approval.", frappe.MandatoryError)
