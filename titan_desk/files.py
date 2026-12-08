"""1.1.0 security review (item 4): customer media stays private.

frappe_whatsapp's webhook downloads the photo / document / audio / video a customer sends and saves it as a File attached
to the incoming WhatsApp Message (field "attach"), public by default: anyone with the URL could open it. Here such a File
is made private while it is inserted, so the URL the webhook then writes to the message's "attach" is the private one.
A private File attached to a WhatsApp Message is readable by whoever may read the message (Frappe's File permission
follows the parent's has_permission: permissions.related_has_permission), so the desk's thumbnails keep loading for
people who work the lead, and test-lead media stays admins-only (BR9).

Outgoing messages are left alone: frappe_whatsapp gives Meta a link to the file to fetch, which must stay public (see
the owner question in questions.md).
"""

import os

import frappe
from frappe.utils import cint

WA = "WhatsApp Message"


def is_customer_media(doc):
	"""A public, local File attached to a WhatsApp Message that is not an outgoing one."""
	if doc.get("is_folder") or doc.attached_to_doctype != WA or not doc.attached_to_name:
		return False
	if cint(doc.is_private) or not (doc.file_url or "").startswith("/files/"):
		return False
	return frappe.db.get_value(WA, doc.attached_to_name, "type") != "Outgoing"


def _public_path(url):
	from frappe.utils import get_files_path
	return get_files_path(url[len("/files/"):], is_private=0)


def on_file_before_insert(doc, method=None):
	"""Runs after File.before_insert, which has already written the content to public/files: write it again as a
	private file and remove the public copy (unless another File record uses that same public copy)."""
	if not is_customer_media(doc):
		return
	old_url = doc.file_url
	# The webhook passes the content, so File.before_insert has just written it (or reused another record's identical
	# public copy). Given only a URL, the public file existed before: it is copied and left where it is.
	written_now = bool(doc.get("content"))
	content = doc.get_content()
	shared = (not written_now) or frappe.db.exists("File", {"file_url": old_url})
	doc.is_private = 1
	doc.file_url = ""
	doc.save_file(content=content, ignore_existing_file_check=True)
	if not (doc.file_url or "").startswith("/private/files/"):
		frappe.throw("Could not store the WhatsApp attachment as a private file.")
	doc.flags.titan_public_url = old_url
	if not shared:
		path = _public_path(old_url)
		if os.path.exists(path):
			os.remove(path)


def on_file_after_insert(doc, method=None):
	"""If the message already points at the public URL, point it at the private file."""
	old_url = doc.flags.get("titan_public_url")
	if old_url and doc.file_url != old_url:
		frappe.db.sql(f"update `tab{WA}` set attach = %s where name = %s and attach = %s",
			(doc.file_url, doc.attached_to_name, old_url))
