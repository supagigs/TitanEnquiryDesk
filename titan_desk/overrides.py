import json

import frappe
from frappe.utils import cint, cstr
from frappe_whatsapp.frappe_whatsapp.doctype.whatsapp_message.whatsapp_message import WhatsAppMessage
from frappe_whatsapp.frappe_whatsapp.doctype.whatsapp_notification.whatsapp_notification import WhatsAppNotification

from titan_desk.phone import checked_whatsapp_number, default_country, lead_country

SIMULATED = "Simulated"
HELD = "Held"
HELD_REJECTED = "Rejected"  # a held message whose approval was rejected (never sent), see desk._reject
# The only status a client may give a new outgoing message: frappe_whatsapp's bulk sender queues its messages with it.
# It means "not sent yet" and is replaced by the send itself (Success / Failed / Held / Simulated).
CLIENT_STATUSES = {"Queued"}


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
		if self.type == "Outgoing":
			self._drop_client_send_state()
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
		if not self.is_new():
			self._keep_stored_send_state()
		# BR13: a later save (REST, CRM form) can't mark a message as a person's send either.
		if not self.is_new() and not self.flags.get("titan_by_person"):
			stored = frappe.db.get_value(self.doctype, self.name, "titan_by_person")
			if stored is not None and cint(stored) != cint(self.get("titan_by_person")):
				self.titan_by_person = cint(stored)

	def after_insert(self):
		if self.flags.get("titan_held"):
			self._create_held_approval()

	# ---------------------------------------------------------------- client-supplied send state (security review, item 1)
	def _drop_client_send_state(self):
		"""A new outgoing message can't arrive already "sent". A client (REST, CRM form, import) can't give it a status,
		a Meta message id, or message_type "Template" without a template (frappe_whatsapp sends nothing for those
		shapes, so the record would only look sent). The send itself sets them (Meta's id, Success / Failed, or
		Held / Simulated here).
		One shape is kept, outside supervised mode only: a template with a message id, exactly what frappe_whatsapp's
		WhatsApp Notification records after it has sent the template itself. While supervised mode is active that path
		never sends (TitanWhatsAppNotification holds it instead), so the shape can only come from a client: its id is
		dropped and the message is held like any other automated send (BR13)."""
		if self.message_type == "Template" and not self.template:
			self.message_type = "Manual"
		if not (self.template and self.message_id) or _supervised():
			self.message_id = None
		if cstr(self.status) not in CLIENT_STATUSES:
			self.status = None

	def _keep_stored_send_state(self):
		"""Saves of an existing message (REST, CRM form, frappe_whatsapp's unsigned status webhook) can't rewrite how it
		was sent. Only the desk releasing a held message (flags.titan_release, desk._release_held) changes these:
		- a Held or Rejected message keeps its status and has no Meta id (G10, BR5, BR13);
		- a Simulated message keeps "Simulated": Meta never saw it, so no delivery status can apply (E1);
		- the Meta message id and frappe_whatsapp's bulk reference never change on a save (frappe_whatsapp itself only
		  changes them with db_update), so a record can't be made to look like a failed bulk send to retry."""
		if self.flags.get("titan_release"):
			return
		stored = frappe.db.get_value(self.doctype, self.name, ["status", "message_id", "bulk_message_reference",
			"conversation_id"], as_dict=True)
		if not stored:
			return
		if stored.status in (HELD, HELD_REJECTED, SIMULATED):
			self.status = stored.status
			self.conversation_id = stored.conversation_id
		self.message_id = stored.message_id
		self.bulk_message_reference = stored.bulk_message_reference

	def _refuse_unreleased_send(self):
		"""BR13: while supervised mode is active, no outgoing message reaches Meta (or the simulation) unless a person
		sent it in the desk or an approval released it (in-process flags set by the desk). Whatever calls the send:
		frappe_whatsapp's bulk retry (retry_failed → resend_single_message → send_outgoing), a direct send_outgoing /
		send_template / notify, or any other code. New messages never get here unreleased: before_insert holds them."""
		if self.type != "Outgoing" or self.flags.get("titan_by_person") or self.flags.get("titan_release"):
			return
		if not _supervised():
			return
		frappe.log_error(title="Titan Desk: unapproved WhatsApp send refused (supervised mode)",
			message=json.dumps({"message": self.name, "bulk_message_reference": self.get("bulk_message_reference"),
				"user": frappe.session.user}), reference_doctype=self.doctype, reference_name=self.name)
		frappe.throw("Supervised mode is on: this WhatsApp message can only be sent by approving it in Titan Desk.",
			frappe.PermissionError, title="Not sent")

	# ---------------------------------------------------------------- send
	def send_outgoing(self):
		if self.type == "Outgoing" and (self.message_type != "Template" or not self.message_id):
			self._refuse_unreleased_send()  # before frappe_whatsapp touches the status
		super().send_outgoing()
		if self.type == "Outgoing" and self.flags.get("titan_simulated"):
			self.status = SIMULATED

	def send_template(self):
		self._refuse_unreleased_send()
		send = self.flags.get("titan_notification_send")
		if send:
			return self._send_notification_request(send)
		return super().send_template()

	def _send_notification_request(self, send):
		"""Owner decision (7 Dec 2026): a WhatsApp Notification's send that was held in supervised mode is sent, once
		approved, exactly as the notification built it: the WhatsApp request it would have posted (its template, body
		values, header / attachment and buttons), recorded when it was held (TitanWhatsAppNotification._hold). Only the
		number is this held message's (the one the approver saw, checked for its country code). desk._release_notification
		sets the in-process flag; clients can't."""
		from frappe_whatsapp.utils import format_number
		data = json.loads(json.dumps(send.get("data") or {}))
		if not (data.get("template") or {}).get("name"):
			frappe.throw("The held WhatsApp Notification message has no template to send.")
		data["to"] = format_number(self.to)
		body = next((c for c in data["template"].get("components") or [] if c.get("type") == "body"), None)
		params = [p.get("text") for p in (body or {}).get("parameters") or [] if p.get("type") == "text"]
		self.template_parameters = json.dumps(params, default=str) if params else None
		return self.notify(data)

	def notify(self, data):
		"""The only call to Meta. In Simulated mode it is skipped; nothing else changes.
		Supervised mode: refused unless a person or an approval released the message (_refuse_unreleased_send).
		frappe.flags.titan_wa_accepted is set to this message once Meta (or the simulation) has taken it, so a caller
		can tell a failed send from a later step that failed after the message went out (desk.decide_approval)."""
		self._refuse_unreleased_send()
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
		return _supervised()

	def frappe_whatsapp_will_not_send(self):
		"""True exactly when frappe_whatsapp's send_outgoing would not call Meta for this new outgoing message:
		a template message (before_insert turns a set template into message_type "Template") that already has a
		message id. A text, media, reaction … message is always sent whatever message_id a client puts on it (BR13).
		_drop_client_send_state keeps such an id only outside supervised mode (WhatsApp Notification's record)."""
		return bool(self.message_id) and bool(self.template)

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
		if self.flags.get("titan_notification") and frappe.db.exists("WhatsApp Notification", self.flags.titan_notification):
			# Held WhatsApp Notification send (owner, 7 Dec 2026): approving sends it as the notification built it.
			a.notification = self.flags.titan_notification
			a.notification_send = json.dumps(self.flags.get("titan_notification_send") or {}, default=str)
		from titan_desk.titan_desk.doctype.titan_reply_approval.titan_reply_approval import desk_write
		desk_write(a).insert(ignore_permissions=True)
		log_event("Reply held", lead, {"message": self.name, "template": self.template, "approval": a.name,
			"to": None if lead else self.to, "reference": None if lead else [self.reference_doctype, self.reference_name]})

	def _country(self):
		if self.reference_doctype == "CRM Lead" and self.reference_name:
			lead = frappe.db.get_value("CRM Lead", self.reference_name, ["titan_country", "organization"], as_dict=True)
			if lead:
				return lead_country(lead)
		return default_country()


def _supervised():
	from titan_desk.api import supervised_mode_active
	return supervised_mode_active()


class TitanWhatsAppNotification(WhatsAppNotification):
	"""frappe_whatsapp's WhatsApp Notification (doc-event, scheduled and call_trigger_notifications sends) posts its
	template straight to Meta in notify().
	- While supervised mode is active (BR13) that send is held instead: an outgoing WhatsApp Message is created with the
	  same template, parameters, number and reference and no message id, so TitanWhatsAppMessage holds it and creates
	  its approval (one approval = one message, BR5). Nothing reaches Meta. The approval records this notification and
	  the WhatsApp request it built; approving sends exactly that request (inside or outside the 24-hour window) and then
	  applies "Set property after alert" (owner, 7 Dec 2026; desk.decide_approval).
	- Simulated mode (E1, BR12): the same message is created through the normal insert path, so TitanWhatsAppMessage
	  simulates the send like every desk send (status "Simulated", a sim-… message id, all events fire) and the
	  WhatsApp Notification Log is written. Nothing reaches Meta.
	- Live mode outside supervised mode: frappe_whatsapp's own notify, unchanged."""

	def notify(self, data, doc_data=None):
		if _supervised():
			return self._hold(data, doc_data)
		if whatsapp_mode() == SIMULATED:
			return self._simulate(data, doc_data)
		return super().notify(data, doc_data)

	def _simulate(self, data, doc_data=None):
		"""Simulated mode: record the message as the desk's simulated sends do; frappe_whatsapp's notify (the POST to the
		account's URL) is never called. As in frappe_whatsapp's notify, a failure is reported and logged, not raised, so
		the save that triggered the notification goes on."""
		msg, error = None, None
		frappe.db.savepoint("titan_simulated_notification")
		try:
			params = self._body_params(data)
			msg = self._message(data, doc_data)
			# The parameters exactly as given (none: "{}"), so the template is never re-filled from another record.
			msg.body_param = json.dumps({str(i + 1): v for i, v in enumerate(params)})
			msg.insert(ignore_permissions=True)
			self._set_property_after_alert(doc_data)
			frappe.msgprint("WhatsApp message recorded (simulated mode, not sent)", indicator="green", alert=True)
		except Exception as e:
			frappe.db.rollback(save_point="titan_simulated_notification")  # no half-recorded message or events
			error = cstr(e) or "Simulated send failed"
			frappe.msgprint(f"Failed to trigger whatsapp message: {error}", indicator="red", alert=True)
		meta = {"error": error} if error else {"simulated": True, "message": msg.name, "message_id": msg.message_id,
			"status": msg.status}
		frappe.get_doc({"doctype": "WhatsApp Notification Log", "template": self.template, "meta_data": meta}).insert(
			ignore_permissions=True)
		return msg if not error else None

	def _set_property_after_alert(self, doc_data):
		"""frappe_whatsapp's "Set property after alert", applied after a (simulated) send as its own notify does."""
		if not (doc_data and self.set_property_after_alert and self.property_value):
			return
		doctype, name = doc_data.get("doctype"), doc_data.get("name")
		if not (doctype and name):
			return
		df = frappe.get_meta(doctype).get_field(self.set_property_after_alert)
		if df:
			value = cint(self.property_value) if df.fieldtype in frappe.model.numeric_fieldtypes else self.property_value
			frappe.db.set_value(doctype, name, self.set_property_after_alert, value)

	def _body_params(self, data):
		tpl = data.get("template") or {}
		body = next((c for c in tpl.get("components") or [] if c.get("type") == "body"), None)
		return [cstr(p.get("text")) for p in (body or {}).get("parameters") or [] if p.get("type") == "text"]

	def _message(self, data, doc_data=None):
		"""An unsent outgoing WhatsApp Message with the notification's template, parameters, header, number and reference."""
		tpl = data.get("template") or {}
		components = tpl.get("components") or []
		params = self._body_params(data)
		attach = None
		for c in components:
			if c.get("type") == "header":
				for p in c.get("parameters") or []:
					attach = attach or (p.get(p.get("type")) or {}).get("link")
		account = self.whatsapp_account
		if not account:
			from frappe_whatsapp.utils import get_whatsapp_account
			acc = get_whatsapp_account(account_type="outgoing")
			account = acc.name if acc else None
		content_type = (self.get("content_type") or "text").lower()
		options = (frappe.get_meta("WhatsApp Message").get_field("content_type").options or "").split("\n")
		msg = frappe.get_doc({"doctype": "WhatsApp Message", "type": "Outgoing", "to": data.get("to"),
			"message": self._preview(params), "message_type": "Template", "use_template": 1, "template": self.template,
			"content_type": content_type if content_type in options else "text",
			"body_param": json.dumps({str(i + 1): v for i, v in enumerate(params)}) if params else None,
			"template_parameters": json.dumps(params) if params else None, "attach": attach,
			"whatsapp_account": account})
		if doc_data:
			msg.reference_doctype, msg.reference_name = doc_data.get("doctype"), doc_data.get("name")
			msg.flags.titan_reference = (msg.reference_doctype, msg.reference_name)
		msg.flags.titan_source = f"WhatsApp Notification: {self.name}"[:140]
		return msg

	def _hold(self, data, doc_data=None):
		msg = self._message(data, doc_data)
		# Owner decision (7 Dec 2026): approving this hold sends exactly what this notification would have sent now
		# (desk._release_notification), then applies its "Set property after alert" to the reference document.
		# Kept on the approval (Titan Reply Approval.notification / notification_send), written by the desk only.
		msg.flags.titan_notification = self.name
		msg.flags.titan_notification_send = {"data": data, "reference": {"doctype": msg.reference_doctype,
			"name": msg.reference_name} if doc_data else None}
		msg.insert(ignore_permissions=True)
		frappe.get_doc({"doctype": "WhatsApp Notification Log", "template": self.template,
			"meta_data": {"held_for_approval": msg.name, "status": msg.status}}).insert(ignore_permissions=True)
		# "Set property after alert" is not applied: nothing was sent yet. It is applied when the approval sends it.
		frappe.msgprint("WhatsApp message held for approval in Titan Desk (supervised mode)", indicator="orange", alert=True)
		return msg

	def _preview(self, params):
		"""The template text as the customer would read it, so the approver sees it (draft of the approval)."""
		from titan_desk.wa_templates import PLACEHOLDER
		body = frappe.db.get_value("WhatsApp Templates", self.template, "template") or ""
		def sub(m):
			i = int(m.group(1)) - 1
			return params[i] if 0 <= i < len(params) else m.group(0)
		return PLACEHOLDER.sub(sub, body) or f"Template {self.template}"
