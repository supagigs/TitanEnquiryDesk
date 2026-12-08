"""1.1.0 security review (item 4): media customers sent before this release was saved by frappe_whatsapp's webhook as
public Files attached to the incoming WhatsApp Message. Make each one private and point the message's attach (and the
File's thumbnail) at the private copy. A public file that another File record also uses is copied, not moved, so that
record keeps working. Outgoing messages' files stay public (Meta fetches them by link)."""

import os
import shutil

import frappe

from titan_desk.files import WA, is_customer_media


def execute():
	if not frappe.db.exists("DocType", WA):
		return
	moved = []  # (source, target) of moves, undone if the patch is rolled back

	def undo():
		for src, dst in reversed(moved):
			if os.path.exists(dst) and not os.path.exists(src):
				shutil.move(dst, src)

	frappe.db.after_rollback.add(undo)
	for f in frappe.get_all("File", filters={"attached_to_doctype": WA, "is_private": 0, "is_folder": 0},
			fields=["name", "file_url", "thumbnail_url", "attached_to_doctype", "attached_to_name", "is_private", "is_folder"]):
		if not is_customer_media(f):
			continue
		new_url = _to_private(f.name, f.file_url, moved)
		if not new_url:
			continue
		values = {"is_private": 1, "file_url": new_url}
		if (f.thumbnail_url or "").startswith("/files/"):
			values["thumbnail_url"] = _to_private(f.name, f.thumbnail_url, moved) or None
		frappe.db.set_value("File", f.name, values, update_modified=False)
		frappe.db.sql(f"update `tab{WA}` set attach = %s where name = %s and attach = %s", (new_url, f.attached_to_name, f.file_url))


def _to_private(file_name, url, moved):
	from frappe.core.doctype.file.utils import generate_file_name
	from frappe.utils import get_files_path
	name = url[len("/files/"):]
	src = get_files_path(name, is_private=0)
	if not os.path.exists(src):
		frappe.log_error(title="Titan Desk: WhatsApp media file missing on disk",
			message=f"File {file_name}: {url} not found; left as it is.")
		return None
	target_name = generate_file_name(name, suffix=frappe.generate_hash(length=6), is_private=1)
	dst = get_files_path(target_name, is_private=1)
	shared = frappe.db.sql("""select count(*) from `tabFile` where name != %s and (file_url = %s or thumbnail_url = %s)""",
		(file_name, url, url))[0][0]
	if shared:
		shutil.copy2(src, dst)
	else:
		shutil.move(src, dst)
		moved.append((src, dst))
	return f"/private/files/{target_name}"
