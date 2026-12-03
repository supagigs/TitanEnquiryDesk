import frappe
from frappe_whatsapp.frappe_whatsapp.doctype.whatsapp_message.whatsapp_message import WhatsAppMessage

from titan_desk.phone import checked_whatsapp_number, default_country, lead_country


class TitanWhatsAppMessage(WhatsAppMessage):
	"""frappe_whatsapp sends in before_insert; check the country code first, whatever created the message."""

	def before_insert(self):
		if self.type == "Outgoing" and self.to:
			self.to = checked_whatsapp_number(self.to, self._country())
		super().before_insert()

	def _country(self):
		if self.reference_doctype == "CRM Lead" and self.reference_name:
			lead = frappe.db.get_value("CRM Lead", self.reference_name, ["titan_country", "organization"], as_dict=True)
			if lead:
				return lead_country(lead)
		return default_country()
