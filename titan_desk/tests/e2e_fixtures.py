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
