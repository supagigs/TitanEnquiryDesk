import frappe


def execute():
	"""Desk-simulated outgoing messages were saved as "Sent"; mark them "Simulated" so they aren't taken as delivered."""
	if not frappe.db.exists("DocType", "WhatsApp Message"):
		return
	frappe.db.sql(
		"""update `tabWhatsApp Message` set status='Simulated'
		where type='Outgoing' and message_id like 'sim-%%' and status='Sent'"""
	)
