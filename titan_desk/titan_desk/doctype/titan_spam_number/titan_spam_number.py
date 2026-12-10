# Copyright (c) 2026, Renocrew Solutions LLP
# License: MIT

from frappe.model.document import Document


class TitanSpamNumber(Document):
	"""1.1.2 (Direct chats): a WhatsApp number marked as spam. Its messages stay out of the Inbox now and later.
	Written only by titan_desk.direct (mark_spam / restore_spam)."""
	pass
