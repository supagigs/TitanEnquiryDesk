# Copyright (c) 2026, Renocrew Solutions LLP
# License: MIT

import frappe
from frappe.model.document import Document
from frappe.utils import cint, cstr, get_datetime

# Fields only the desk changes (desk.decide_approval / bulk_reject, the supervised-mode hold, create_approval,
# follow-ups): what was approved, what was sent and by whom. A save from REST or the Frappe form (System Manager
# included) can't change them on an existing approval, nor set them on a new one (1.1.0 security review, item 5: a
# reopened Sent approval sent twice, a swapped held_message released a message the approver never saw).
DECISION_FIELDS = ("status", "held_message", "sent_message", "decided_by", "decided_on", "chosen_option", "sent_text",
	"edited")
PROTECTED = DECISION_FIELDS + ("template", "lead")
DESK_FLAG = "titan_desk_write"


def desk_write(doc):
	"""Mark an approval as written by the desk's own code (in-process flag; clients can't set it)."""
	doc.flags[DESK_FLAG] = True
	return doc


class TitanReplyApproval(Document):
	def validate(self):
		# 1.1.0 (BR13): an approval is for a lead, or for a supervised-mode held message that has no lead
		# (e.g. sent from a CRM Deal or Contact page). An approval whose lead was later deleted keeps working as before
		# (CRM Lead on_trash clears the link directly in the database).
		if not self.lead and not self.held_message and self.is_new():
			frappe.throw("Choose the lead for this approval.", frappe.MandatoryError)
		if self.flags.get(DESK_FLAG):
			return
		if self.is_new():
			self._refuse_decided_new()
		else:
			self._refuse_protected_changes()

	def _refuse_decided_new(self):
		"""A new approval from outside the desk (e.g. FlowForge's REST insert) is a pending proposal, nothing more."""
		bad = [f for f in DECISION_FIELDS if f != "status" and _norm(f, self.get(f))]
		if (self.status or "Pending") != "Pending":
			bad.insert(0, "status")
		if bad:
			frappe.throw(f"A new approval starts as Pending; these are set by Titan Desk when it is decided: {', '.join(bad)}.",
				frappe.PermissionError, title="Not allowed")

	def _refuse_protected_changes(self):
		before = self.get_doc_before_save()
		if not before:
			return
		changed = [f for f in PROTECTED if _norm(f, self.get(f)) != _norm(f, before.get(f))]
		if _options(self) != _options(before):
			changed.append("options")
		if changed:
			frappe.throw(f"Approvals are decided in Titan Desk. These can't be changed here: {', '.join(changed)}.",
				frappe.PermissionError, title="Not allowed")


def _norm(field, value):
	if field == "edited":
		return cint(value)
	if field == "decided_on":
		return str(get_datetime(value)) if value else ""
	return cstr(value).strip()


def _options(doc):
	return [(cstr(o.label), cstr(o.text)) for o in (doc.get("options") or [])]
