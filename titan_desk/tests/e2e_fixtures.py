"""Staging-only fixtures for the end-to-end scripts in tests/e2e (owner, D7, 8 Dec 2026): the scripts add a dummy outgoing
email account when they start and remove it when they finish, so staging is left as it was. Its SMTP host never resolves,
so nothing leaves the machine. Run through `bench --site <staging-site> execute titan_desk.tests.e2e_fixtures.<fn>`."""
import frappe

NAME = "Titan E2E Outbox"
ADDRESS = "e2e-outbox@titan.invalid"


def _staging_only():
	if not (frappe.local.site or "").endswith(".localhost"):
		frappe.throw("The e2e fixtures run only on a local staging site.")


def add_outbox():
	"""Add the dummy outgoing account. Returns 1 when this call added it, 0 when it was already there (then the caller
	leaves it in place at the end)."""
	_staging_only()
	if frappe.db.exists("Email Account", NAME):
		return 0
	doc = frappe.get_doc({"doctype": "Email Account", "email_account_name": NAME, "email_id": ADDRESS,
		"enable_outgoing": 1, "enable_incoming": 0, "default_outgoing": 1, "smtp_server": "smtp.invalid", "smtp_port": 587,
		"no_smtp_authentication": 1})
	doc.flags.ignore_validate = True  # validation would try to connect to the SMTP host
	doc.insert(ignore_permissions=True)
	frappe.db.commit()
	return 1


def remove_outbox():
	"""Remove the dummy account and the emails queued through it (they can never be sent)."""
	_staging_only()
	queued = frappe.get_all("Email Queue", filters={"sender": ["like", f"%{ADDRESS}%"]}, pluck="name", limit=0)
	if queued:
		frappe.db.delete("Email Queue Recipient", {"parent": ["in", queued]})
		frappe.db.delete("Email Queue", {"name": ["in", queued]})
	if frappe.db.exists("Email Account", NAME):
		frappe.delete_doc("Email Account", NAME, force=True, ignore_permissions=True)
	frappe.db.commit()
	return 1


# ---------------------------------------------------------------- 1.1.2 Direct chats (tests/e2e/http_v112_test.py)
def direct_incoming(number, text="Hi", profile=None):
	"""Record an incoming WhatsApp message from `number` as frappe_whatsapp's webhook does (no reference: CRM links it
	only when the number is on a lead). Staging only; Simulated WhatsApp mode only. Returns the message name."""
	_staging_only()
	if (frappe.db.get_single_value("Titan Desk Settings", "whatsapp_mode") or "Simulated") != "Simulated":
		frappe.throw("Only in Simulated WhatsApp mode.")
	doc = frappe.get_doc({"doctype": "WhatsApp Message", "type": "Incoming", "from": str(number), "message": text,
		"content_type": "text", "profile_name": profile or None, "message_id": f"wamid.e2e{frappe.generate_hash(length=12)}",
		"whatsapp_account": frappe.db.get_single_value("Titan Desk Settings", "simulated_whatsapp_account") or None})
	doc.insert(ignore_permissions=True)
	frappe.db.commit()
	return doc.name


def direct_cleanup(*numbers):
	"""Remove the e2e Direct-chat messages, spam marks and leads of these numbers (staging only)."""
	_staging_only()
	from titan_desk.direct import number_key
	keys = {number_key(n) for n in numbers}
	for name, frm, to in frappe.get_all("WhatsApp Message", filters={"message_id": ["like", "wamid.e2e%"]},
			fields=["name", "from", "to"], as_list=True):
		if number_key(frm) in keys or number_key(to) in keys:
			frappe.delete_doc("WhatsApp Message", name, force=True, ignore_permissions=True)
	for name, num in frappe.get_all("Titan Spam Number", fields=["name", "number"], as_list=True):
		if number_key(num) in keys:
			frappe.delete_doc("Titan Spam Number", name, force=True, ignore_permissions=True)
	frappe.db.commit()
	return 1
