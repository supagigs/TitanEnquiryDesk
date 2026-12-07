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


def app_secret():
	try:
		return frappe.utils.password.get_decrypted_password("Titan Desk Settings", "Titan Desk Settings", "meta_app_secret",
			raise_exception=False) or ""
	except Exception:
		return ""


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
		if secret and not signature_ok(frappe.request.get_data(), frappe.get_request_header("X-Hub-Signature-256"), secret):
			frappe.local.response.http_status_code = 401
			frappe.log_error(title="Titan Desk: WhatsApp webhook with a missing or wrong signature refused",
				message=f"From {frappe.local.request_ip}. Nothing was recorded.")
			return {"ok": False}
	return upstream.webhook()
