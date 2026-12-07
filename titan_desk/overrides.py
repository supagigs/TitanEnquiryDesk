import frappe
from frappe.utils import cint
from frappe_whatsapp.frappe_whatsapp.doctype.whatsapp_message.whatsapp_message import WhatsAppMessage

from titan_desk.phone import checked_whatsapp_number, default_country, lead_country

SIMULATED = "Simulated"
HELD = "Held"


def whatsapp_mode():
	return frappe.db.get_single_value("Titan Desk Settings", "whatsapp_mode") or SIMULATED


class TitanWhatsAppMessage(WhatsAppMessage):
	"""Every WhatsApp Message on the site, whatever created it (desk, CRM panel, FlowForge, API):

	- the country code is checked before it is sent;
	- Simulated mode (1.1.0, E1, BR12): the normal insert path runs (all events fire) and only the call to Meta
	  is skipped; outgoing messages get status "Simulated" and a sim-… message id;
	- supervised mode (1.1.0, G10, BR13): while it is active, an automated outgoing message (one not flagged
	  titan_by_person by the desk or an approval) is saved as "Held", not sent, and a Titan Reply Approval is
	  created for it. Approving that approval sends this same message (desk.decide_approval).
	"""

	def before_insert(self):
		# BR13: "sent by a person" is decided in-process by the desk (desk._insert_whatsapp / desk._release_held set
		# flags.titan_by_person), never by the value a client puts in the field.
		self.titan_by_person = 1 if (self.type == "Outgoing" and self.flags.get("titan_by_person")) else 0
		if self.type == "Outgoing" and self.to:
			self.to = checked_whatsapp_number(self.to, self._country())
		if self._should_hold():
			self.set_whatsapp_account()
			if self.template:
				self.message_type = "Template"
			self.status = HELD
			# Not sent, so it has no Meta id. A client-supplied id would also stop frappe_whatsapp from sending a
			# template when the approval releases it (send_outgoing skips a template that already has an id).
			self.message_id = None
			self.flags.titan_held = True
			return
		super().before_insert()

	def before_save(self):
		# The CRM app re-links a message to the newest lead or deal with the same number (validate hook);
		# keep the lead the desk chose for messages it creates.
		ref = self.flags.get("titan_reference")
		if ref:
			self.reference_doctype, self.reference_name = ref
		# BR13: a later save (REST, CRM form) can't mark a message as a person's send either.
		if not self.is_new() and not self.flags.get("titan_by_person"):
			stored = frappe.db.get_value(self.doctype, self.name, "titan_by_person")
			if stored is not None and cint(stored) != cint(self.get("titan_by_person")):
				self.titan_by_person = cint(stored)

	def after_insert(self):
		if self.flags.get("titan_held"):
			self._create_held_approval()

	# ---------------------------------------------------------------- send
	def send_outgoing(self):
		super().send_outgoing()
		if self.type == "Outgoing" and self.flags.get("titan_simulated"):
			self.status = SIMULATED

	def notify(self, data):
		"""The only call to Meta. In Simulated mode it is skipped; nothing else changes.
		frappe.flags.titan_wa_accepted is set to this message once Meta (or the simulation) has taken it, so a caller
		can tell a failed send from a later step that failed after the message went out (desk.decide_approval)."""
		if whatsapp_mode() == SIMULATED:
			self.message_id = self.message_id or f"sim-{frappe.generate_hash(length=10)}"
			self.flags.titan_simulated = True
			frappe.flags.titan_wa_accepted = self
			return
		out = super().notify(data)
		frappe.flags.titan_wa_accepted = self
		return out

	def set_whatsapp_account(self):
		"""Simulated mode (E1): with no account given and no default for this direction, use the placeholder account
		from Settings; with none at all, store the message without one (as before 1.1.0) instead of failing."""
		if not self.whatsapp_account and whatsapp_mode() == SIMULATED:
			from frappe_whatsapp.utils import get_whatsapp_account
			if not get_whatsapp_account(account_type="outgoing" if self.type == "Outgoing" else "incoming"):
				self.whatsapp_account = frappe.db.get_single_value("Titan Desk Settings", "simulated_whatsapp_account") or None
				if not self.whatsapp_account:
					return
		super().set_whatsapp_account()

	# ---------------------------------------------------------------- supervised mode
	def _should_hold(self):
		if self.type != "Outgoing" or self.flags.get("titan_by_person") or self.flags.get("titan_release"):
			return False
		if self.frappe_whatsapp_will_not_send():
			# Already delivered by another path: frappe_whatsapp's WhatsApp Notification sends a template first, then
			# records it with Meta's id. frappe_whatsapp never sends such a record, so there is nothing to hold.
			return False
		from titan_desk.api import supervised_mode_active
		return supervised_mode_active()

	def frappe_whatsapp_will_not_send(self):
		"""True exactly when frappe_whatsapp's send_outgoing would not call Meta for this new outgoing message:
		a template message (before_insert turns a set template into message_type "Template") that already has a
		message id. A text, media, reaction … message is always sent whatever message_id a client puts on it (BR13)."""
		return bool(self.message_id) and (bool(self.template) or self.message_type == "Template")

	def _create_held_approval(self):
		from titan_desk.events import log_event
		from titan_desk.wa_templates import purpose_of
		lead = self.reference_name if self.reference_doctype == "CRM Lead" and self.reference_name else None
		if lead and not frappe.db.exists("CRM Lead", lead):
			lead = None
		# BR13: every held message gets an approval, with or without a lead. One with no lead (e.g. sent from a CRM
		# Deal or Contact) is shown to managers and admins only, titled by its number (desk.get_approvals).
		purpose = self.flags.get("titan_purpose") or (purpose_of(self.template) if self.template else None) or "Reply"
		text = (self.message or "").strip()
		a = frappe.get_doc({"doctype": "Titan Reply Approval", "lead": lead, "channel": "WhatsApp", "draft": text or None,
			"purpose": purpose, "template": self.template or None, "held_message": self.name,
			"source": self.flags.get("titan_source") or "Supervised hold"})
		a.insert(ignore_permissions=True)
		log_event("Reply held", lead, {"message": self.name, "template": self.template, "approval": a.name,
			"to": None if lead else self.to, "reference": None if lead else [self.reference_doctype, self.reference_name]})

	def _country(self):
		if self.reference_doctype == "CRM Lead" and self.reference_name:
			lead = frappe.db.get_value("CRM Lead", self.reference_name, ["titan_country", "organization"], as_dict=True)
			if lead:
				return lead_country(lead)
		return default_country()
