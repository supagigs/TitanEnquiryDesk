"""1.1.0 security (owner, 7 Dec 2026): Meta's signature on the WhatsApp webhook.

frappe_whatsapp's webhook is open to Guest and doesn't check Meta's X-Hub-Signature-256, so anyone who finds the URL
could post fake customer messages or delivery statuses. This wraps it (hooks.override_whitelisted_methods): a POST must
carry a valid signature, an HMAC-SHA256 of the raw body with the Meta app secret from Titan Desk Settings.
Until the secret is entered, posts are let in as before and the desk shows a warning (owner, 7 Dec 2026).
GET (Meta's verification handshake) is unchanged.
"""

import hashlib
import hmac

import frappe


SECRET_UNREADABLE = object()


def app_secret():
	"""The Meta app secret, "" when none is stored, or SECRET_UNREADABLE when one is stored but can't be decrypted
	(e.g. a site restored with another encryption key): then the webhook refuses posts rather than switching the check off."""
	stored = frappe.db.exists("__Auth", {"doctype": "Titan Desk Settings", "name": "Titan Desk Settings",
		"fieldname": "meta_app_secret"})
	if not stored:
		return ""
	# Frappe's decrypt() leaves "Failed to decrypt key ... check site_config.json" in the message log even when it doesn't
	# raise; that text must never reach a webhook caller or a desk page, so the log is put back as it was.
	saved_log = list(getattr(frappe.local, "message_log", None) or [])
	try:
		secret = frappe.utils.password.get_decrypted_password("Titan Desk Settings", "Titan Desk Settings", "meta_app_secret",
			raise_exception=False)
	except Exception:
		secret = None
	finally:
		frappe.local.message_log = saved_log
	return secret or SECRET_UNREADABLE  # undecryptable: refuse, don't fall back to "not set up"


def secret_state():
	"""For the desk: "not set", "set" or "unreadable" (stored but can't be decrypted: incoming messages are refused)."""
	secret = app_secret()
	return "unreadable" if secret is SECRET_UNREADABLE else ("set" if secret else "not set")


def signature_ok(body, header, secret):
	if not header or not header.startswith("sha256="):
		return False
	expected = hmac.new(secret.encode(), body or b"", hashlib.sha256).hexdigest()
	return hmac.compare_digest(expected, header.split("=", 1)[1].strip())


@frappe.whitelist(allow_guest=True)
def webhook():
	from frappe_whatsapp.utils import webhook as upstream

	if frappe.request.method != "GET":
		secret = app_secret()
		if secret is SECRET_UNREADABLE or (secret and not signature_ok(frappe.request.get_data(),
				frappe.get_request_header("X-Hub-Signature-256"), secret)):
			frappe.local.response.http_status_code = 401
			# Logged to the app log, not the Error Log, so refused posts can't flood it.
			frappe.logger("titan_desk").warning("WhatsApp webhook post refused (%s) from %s; nothing was recorded.",
				"secret undecryptable" if secret is SECRET_UNREADABLE else "missing or wrong signature", frappe.local.request_ip)
			return {"ok": False}
	return upstream.webhook()
