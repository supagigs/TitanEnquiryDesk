# Copyright (c) 2026, Renocrew Solutions LLP
# License: MIT

import frappe
from frappe.model.document import Document


class TitanSpecTemplate(Document):
	def on_update(self):
		# 1.1.0 (A1, BR1): the template's fields changed, so the requirement % of every lead on this product line is
		# recalculated in the background (straight away in tests and migrations).
		frappe.enqueue("titan_desk.leads.recalculate_product_line", product_line=self.name, queue="default",
			enqueue_after_commit=True, now=bool(frappe.flags.in_test or frappe.flags.in_migrate or frappe.flags.in_install))
