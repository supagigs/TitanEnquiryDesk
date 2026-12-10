# Copyright (c) 2026, Renocrew Solutions LLP
# License: MIT

import frappe
from frappe.model.document import Document
from frappe.utils import cint, cstr, flt, get_datetime, getdate

# Fields only the desk changes (desk.decide_approval / bulk_reject, the supervised-mode hold, create_approval,
# follow-ups): what was approved, what was sent and by whom. A save from REST or the Frappe form (System Manager
# included) can't change them on an existing approval, nor set them on a new one (1.1.0 security review, item 5: a
# reopened Sent approval sent twice, a swapped held_message released a message the approver never saw).
DECISION_FIELDS = ("status", "held_message", "sent_message", "decided_by", "decided_on", "chosen_option", "sent_text",
	"edited", "send_note", "template_before",
	# 1.1.2: why an auto_send reply waits, and the newer approval that superseded this one (desk only, titan_desk.autosend)
	"auto_send_hold", "superseded_by")
# 1.1.1: is_quote, quote_reference and send_after are part of the proposal (FlowForge sets them on the draft) and can
# change while it is Pending; once decided (Scheduled, Sent, Rejected, Failed) nothing changes outside the desk.
# send_note is written by the desk only (why a scheduled time was brought forward); so is template_before (the template
# the approval had before it was scheduled, put back by Cancel).
# A supervised-mode hold of a WhatsApp Notification's send (owner, 7 Dec 2026): which notification, and what it would have
# sent. Approving sends exactly that (desk._release_notification), so only the hold itself sets them: a new approval
# from outside the desk can't have them, and once set they never change outside the desk.
NOTIFICATION_FIELDS = ("notification", "notification_send")
# 1.1.2: FlowForge sets auto_send / supersedes_pending on a new approval; they act once, on insert, and never change after.
AUTO_FIELDS = ("auto_send", "supersedes_pending")
PROTECTED = DECISION_FIELDS + ("template", "lead") + NOTIFICATION_FIELDS + AUTO_FIELDS
# A Pending approval for a supervised-mode held message: the held text is what approving sends (desk._release_held),
# so its draft (and options) only change through the desk too (1.1.0 security review, follow-up).
HELD_PROTECTED = PROTECTED + ("draft", "channel")  # a held WhatsApp message is released on WhatsApp only
DESK_FLAG = "titan_desk_write"


def desk_write(doc):
	"""Mark an approval as written by the desk's own code (in-process flag; clients can't set it)."""
	doc.flags[DESK_FLAG] = True
	return doc


class TitanReplyApproval(Document):
	def validate(self):
		# 1.1.2: mentions_price (FlowForge's flag) is the same as contains_price: never auto-sent, shown with the price chip.
		if cint(self.get("mentions_price")):
			self.contains_price = 1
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
		bad = [f for f in DECISION_FIELDS + NOTIFICATION_FIELDS if f != "status" and _norm(f, self.get(f))]
		if (self.status or "Pending") != "Pending":
			bad.insert(0, "status")
		if bad:
			frappe.throw(f"A new approval starts as Pending; these are set by Titan Desk when it is decided: {', '.join(bad)}.",
				frappe.PermissionError, title="Not allowed")

	def _refuse_protected_changes(self):
		"""Outside the desk (REST, the Frappe form, any save without the desk's flag):
		- an approval that is no longer Pending (Approved / Sent / Rejected / Failed) is a record of what was decided
		  and sent: no field changes at all;
		- a Pending approval for a held message: the decision fields, the template, the lead, the draft, the channel and the options
		  (approving sends the held text);
		- any other Pending approval: the decision fields, the template, the lead and the options (as before)."""
		before = self.get_doc_before_save()
		if not before:
			return
		if (before.status or "Pending") != "Pending":
			changed = [f for f in _value_fields(self) if _norm(f, self.get(f), self, strict=True)
				!= _norm(f, before.get(f), self, strict=True)]
			if cint(self.docstatus) != cint(before.docstatus):
				changed.append("docstatus")
			if _options(self) != _options(before):
				changed.append("options")
			if changed:
				frappe.throw(f"This approval was already decided ({before.status}), so it can't be changed: "
					f"{', '.join(changed)}.", frappe.PermissionError, title="Not allowed")
			return
		fields = HELD_PROTECTED if before.held_message else PROTECTED
		changed = [f for f in fields if _norm(f, self.get(f), self) != _norm(f, before.get(f), self)]
		if _options(self) != _options(before):
			changed.append("options")
		if changed:
			frappe.throw(f"Approvals are decided in Titan Desk. These can't be changed here: {', '.join(changed)}.",
				frappe.PermissionError, title="Not allowed")


def _value_fields(doc):
	"""Every stored field of the approval itself (the options table is compared separately)."""
	from frappe.model import no_value_fields, table_fields
	return [df.fieldname for df in doc.meta.fields if df.fieldtype not in no_value_fields and df.fieldtype not in table_fields]


def _norm(field, value, doc=None, strict=False):
	"""Compare values as stored: 0 / "0" / None for checks, any datetime format, None / "" for text.
	strict: text is compared as is (a decided approval can't change at all, whitespace included)."""
	df = doc.meta.get_field(field) if doc else None
	fieldtype = df.fieldtype if df else None
	if field == "edited" or fieldtype in ("Check", "Int"):
		return cint(value)
	if fieldtype in ("Float", "Currency", "Percent"):
		return flt(value)
	if field == "decided_on" or fieldtype == "Datetime":
		return str(get_datetime(value)) if value else ""
	if fieldtype == "Date":
		return str(getdate(value)) if value else ""
	if fieldtype == "JSON":
		return _json_norm(value)
	return cstr(value) if strict else cstr(value).strip()


def _json_norm(value):
	"""A JSON field as stored, whether it is given as text or as a dict / list."""
	import json
	if value in (None, ""):
		return ""
	if isinstance(value, str):
		try:
			value = json.loads(value)
		except ValueError:
			return value.strip()
	return json.dumps(value, sort_keys=True, default=str)


def _options(doc):
	return [(cstr(o.label), cstr(o.text)) for o in (doc.get("options") or [])]
