"""1.1.2 (Direct chats, plan section 1; owner answers 10 Dec 2026).

A WhatsApp message from a number that isn't on any lead is saved by Frappe CRM with no reference (crm/api/whatsapp.py
`validate` links by number through Contacts). These are "Direct chats":
- listed in the Inbox's All tab only, for every desk user (test numbers: admins only, BR9); spam numbers are left out;
- a person can Create lead, Link to existing lead (the number is kept on the lead, later messages follow) or Mark as
  spam. FlowForge decides first: its API user may mark spam too.
- whenever a CRM Lead gets a number (insert or mobile_no / phone change, by anyone), that number's earlier unlinked
  chats move onto it.

Numbers are grouped on their last 10 digits (digits only), so "+91 98221 40517", "919822140517" and "9822140517" are
one number; two numbers that both carry a country code (more than 10 digits) must match in full (same_number), so
"+1 982 214 0517" is not "+91 98221 40517". Messages are moved with frappe.db.set_value: nothing is sent and no send logic runs again.
Unlinked WhatsApp Messages are read here with explicit desk-user checks (frappe.get_all / SQL)."""

import re

import frappe
from frappe.utils import cint, cstr, get_datetime, now_datetime

from titan_desk.permissions import (is_admin, is_manager, require_desk_user, require_lead_access)

WA = "WhatsApp Message"
SPAM = "Titan Spam Number"
KEY_LEN = 10
LIST_LIMIT = 5000  # unlinked incoming messages read for the list (newest first)


# ---------------------------------------------------------------- numbers
def digits(number):
	return re.sub(r"\D", "", cstr(number))


def number_key(number):
	"""The part of a number two spellings of it share: its last 10 digits (all of them when shorter)."""
	d = digits(number)
	return d[-KEY_LEN:] if len(d) > KEY_LEN else d


def _intl(d):
	"""Digits in a comparable form (review, 10 Dec 2026): "00" international prefix dropped ("0091 98221…" = "9198221…");
	an 11-digit number with a trunk 0 ("098221…") is a local number, so only its last 10 digits count."""
	if d.startswith("00"):
		d = d[2:]
	if len(d) == KEY_LEN + 1 and d.startswith("0"):
		d = d[1:]
	return d


def same_number(a, b):
	"""Two spellings of one number: all digits equal when both carry a country code (more than 10 digits), else the last
	10 digits (a local number without country code matches any country's)."""
	da, db_ = _intl(digits(a)), _intl(digits(b))
	if not da or not db_:
		return False
	if len(da) > KEY_LEN and len(db_) > KEY_LEN:
		return da == db_
	return number_key(da) == number_key(db_)


def _sql_key(column):
	return f"right(regexp_replace(ifnull({column}, ''), '[^0-9]', ''), {KEY_LEN})"


def _tail(key):
	"""LIKE pattern that every spelling of a number ending in `key` matches (its last 6 digits, separators allowed
	between them): a cheap pre-filter run before the regexp key comparison (B, 10 Dec 2026 review)."""
	return "%" + "%".join(cstr(key)[-6:]) + "%"


def _valid_key(number):
	key = number_key(number)
	if len(key) < 6:
		frappe.throw("Enter a valid WhatsApp number.")
	return key


def spam_keys():
	if not frappe.db.exists("DocType", SPAM):
		return set()
	return {number_key(n) for n in frappe.get_all(SPAM, pluck="number")}


def is_spam(number):
	return number_key(number) in spam_keys()


def _test_keys():
	from titan_desk.events import test_phone_keys
	return {number_key(k) for k in test_phone_keys()}


def is_test_key(key):
	return key in _test_keys()


def lead_for_number(number):
	"""The lead a number belongs to: its mobile or phone, else one of its other WhatsApp numbers (titan_other_numbers).
	The most recently created lead wins, as Frappe CRM links to the newest lead with the number. Archived leads are
	skipped (owner, 10 Dec 2026): a customer of an archived lead who writes again shows in the Direct tab."""
	key = number_key(number)
	if len(key) < 6:
		return None
	for name, mobile, phone in frappe.db.sql(f"""select name, mobile_no, phone from `tabCRM Lead`
			where ifnull(titan_archived, 0) = 0 and (mobile_no like %(tail)s or phone like %(tail)s)
			and ({_sql_key('mobile_no')} = %(k)s or {_sql_key('phone')} = %(k)s) order by creation desc""",
			{"k": key, "tail": _tail(key)}):
		if same_number(mobile, number) or same_number(phone, number):
			return name
	if frappe.db.has_column("CRM Lead", "titan_other_numbers"):
		for name, other in frappe.db.sql("""select name, titan_other_numbers from `tabCRM Lead`
				where ifnull(titan_archived, 0) = 0 and titan_other_numbers like %(like)s order by creation desc""", {"like": f"%{key[-6:]}%"}):
			if any(same_number(n, number) for n in cstr(other).splitlines() if n.strip()):
				return name
	return None


def _lead_keys():
	"""Keys of every number on a lead that isn't archived (mobile, phone, other WhatsApp numbers)."""
	keys = set()
	for m, p in frappe.db.sql("select mobile_no, phone from `tabCRM Lead` where ifnull(titan_archived, 0) = 0"):
		keys.update(k for k in (number_key(m), number_key(p)) if len(k) >= 6)
	if frappe.db.has_column("CRM Lead", "titan_other_numbers"):
		for (other,) in frappe.db.sql("select titan_other_numbers from `tabCRM Lead` where ifnull(titan_archived, 0) = 0 and ifnull(titan_other_numbers, '') != ''"):
			keys.update(number_key(n) for n in cstr(other).splitlines() if n.strip())
	return keys


# ---------------------------------------------------------------- messages of a number with no lead
UNLINKED = "ifnull(reference_name, '') = ''"
# Messages from / to the number with key %(k)s; the LIKE on %(tail)s narrows the rows before the regexp runs.
OF_KEY = f"""((type = 'Incoming' and `from` like %(tail)s and {_sql_key('`from`')} = %(k)s)
	or (type = 'Outgoing' and `to` like %(tail)s and {_sql_key('`to`')} = %(k)s))"""


def _unlinked_names(key):
	"""Unlinked messages from (incoming) or to (outgoing) the number."""
	return [r[0] for r in frappe.db.sql(f"""select name from `tab{WA}` where {UNLINKED} and {OF_KEY}""",
		{"k": key, "tail": _tail(key)})]


def _profile_name(key, rows=None):
	for r in rows or []:
		if r.get("profile_name"):
			return r.profile_name
	if frappe.db.exists("DocType", "WhatsApp Profiles"):
		row = frappe.db.sql(f"""select profile_name from `tabWhatsApp Profiles` where {_sql_key('number')} = %(k)s
			and ifnull(profile_name, '') != '' order by modified desc limit 1""", {"k": key})
		if row:
			return row[0][0]
	return None


def _preview(m):
	text = (m.get("message") or "").strip()
	if text:
		return text
	ct = (m.get("content_type") or "").lower()
	return {"image": "Photo", "video": "Video", "audio": "Audio", "document": "Document"}.get(ct, "Message") if ct else "Message"


def move_messages(key, lead, number=None):
	"""Put every unlinked message of the number on the lead (only those whose number is `number` by same_number, when
	given). Returns how many moved: the update is conditional (only rows still unlinked), so when two requests move the
	same chat at once only the one that changed rows reports them (A, 10 Dec 2026 review). No message is sent again and the insert events don't run again. The lead's last
	customer message time (24-hour window) is brought up to date only from messages sent from the lead's mobile_no:
	replies always go to that number (desk._insert_whatsapp), so a linked other number must not open its window."""
	rows = frappe.db.sql(f"""select name, type, `from`, `to`, creation from `tab{WA}` where {UNLINKED} and {OF_KEY}""",
		{"k": key, "tail": _tail(key)}, as_dict=True)
	if number:
		rows = [r for r in rows if same_number(r["from"] if r.type == "Incoming" else r["to"], number)]
	if not rows:
		return 0
	frappe.db.sql(f"""update `tab{WA}` set reference_doctype = 'CRM Lead', reference_name = %(lead)s
		where name in %(names)s and {UNLINKED}""", {"lead": lead, "names": tuple(r.name for r in rows)})
	changed = cint(frappe.db._cursor.rowcount)
	if changed:
		# Only the rows this call linked (a concurrent mover may have taken some): those now on this lead.
		mine = set(frappe.get_all(WA, filters={"name": ["in", [r.name for r in rows]], "reference_name": lead}, pluck="name"))
		rows = [r for r in rows if r.name in mine]
		mobile = frappe.db.get_value("CRM Lead", lead, "mobile_no")
		ins = [get_datetime(r.creation) for r in rows if r.type == "Incoming" and mobile and same_number(r["from"], mobile)]
		last_in = max(ins) if ins else None
		cur = frappe.db.get_value("CRM Lead", lead, "titan_last_inbound")
		if last_in and (not cur or last_in > get_datetime(cur)):
			frappe.db.set_value("CRM Lead", lead, "titan_last_inbound", last_in, update_modified=False)
	return changed


# ---------------------------------------------------------------- list (Inbox › All)
def _visible_key(key, admin, test_keys):
	return admin or key not in test_keys


@frappe.whitelist()
def get_direct_chats(search=None):
	"""Direct chats for the Inbox's All tab: unlinked incoming WhatsApp messages grouped by sender number, newest first.
	Spam numbers and numbers now on a lead are left out; test numbers only for admins (BR9)."""
	require_desk_user()
	rows = frappe.db.sql(f"""select name, `from`, profile_name, message, content_type, creation from `tab{WA}`
		where type = 'Incoming' and {UNLINKED} and ifnull(`from`, '') != '' order by creation desc limit {LIST_LIMIT}""",
		as_dict=True)
	if not rows:
		return []
	spam, on_lead, test_keys, admin = spam_keys(), _lead_keys(), _test_keys(), is_admin()
	groups = {}
	for r in rows:
		key = number_key(r["from"])
		if len(key) < 6 or key in spam or not _visible_key(key, admin, test_keys):
			continue
		groups.setdefault(key, []).append(r)
	for key in [k for k in groups if k in on_lead]:
		# A number now on a lead whose messages were saved unlinked (e.g. while the lead's insert was uncommitted):
		# move them onto the lead now instead of hiding them. Numbers of another country stay listed (same_number).
		left = _rehome(key, groups[key])
		if left:
			groups[key] = left
		else:
			del groups[key]
	q = (search or "").strip().lower()
	qd = digits(q)
	out = []
	for key, msgs in groups.items():
		last, first = msgs[0], msgs[-1]
		name = _profile_name(key, msgs)
		if q and not (q in (name or "").lower() or (qd and qd in digits(last["from"]))):
			continue
		out.append(frappe._dict(kind="direct", number=_display(last["from"]), key=key, profile_name=name,
			count=len(msgs), first_message=_preview(first), first_at=first.creation, is_test=key in test_keys,
			last=frappe._dict(message=_preview(last), creation=last.creation, type="Incoming")))
	return out


@frappe.whitelist(methods=["GET"])
def direct_count():
	"""Tab badge: how many Direct chats there are, cheaply. Approximate: counts the distinct numbers (last-10-digit keys)
	of unlinked incoming messages, leaving out spam numbers and (for non-admins) test numbers. It doesn't read leads or
	re-home anything, so a number that has just got a lead but whose messages get_direct_chats hasn't moved yet still
	counts until the list (or the sweep) moves them, and two country spellings of one 10-digit number count once."""
	require_desk_user()
	keys = frappe.db.sql_list(f"""select distinct {_sql_key('`from`')} from `tab{WA}`
		where type = 'Incoming' and {UNLINKED} and ifnull(`from`, '') != ''""")
	spam, admin = spam_keys(), is_admin()
	test_keys = set() if admin else _test_keys()
	return sum(1 for k in keys if k and len(k) >= 6 and k not in spam and k not in test_keys)


def _rehome(key, msgs):
	"""Move a group's messages onto the lead that has their number; returns the messages left with no lead."""
	moved_any, left = False, []
	for number in dict.fromkeys(m["from"] for m in msgs):
		lead = lead_for_number(number)
		if lead:
			moved = move_messages(key, lead, number)
			if moved:
				moved_any = True
				from titan_desk.events import log_event
				log_event("Chat linked", lead, {"number": _display(number), "messages": moved, "how": "Lead has the number"},
					actor="Automation")  # the list re-homed it, not the person viewing the list
		else:
			left.extend(m for m in msgs if m["from"] == number)
	if moved_any:
		frappe.local.flags.commit = True  # a GET request is rolled back otherwise (frappe.app.sync_database)
	return left


def sweep_lead_numbers(lead):
	"""Background job (after the lead's insert / number change commits): link that lead's numbers' unlinked messages
	that were saved while the insert was not yet committed (stragglers)."""
	row = frappe.db.get_value("CRM Lead", lead, ["mobile_no", "phone", "titan_archived"], as_dict=True)
	if not row or row.titan_archived:
		return 0  # archived leads don't take chats (owner, 10 Dec 2026)
	total = 0
	for value in (row.mobile_no, row.phone):
		key = number_key(value)
		if not value or len(key) < 6 or key in spam_keys():
			continue
		moved = move_messages(key, lead, value)
		if moved:
			total += moved
			from titan_desk.events import log_event
			log_event("Chat linked", lead, {"number": _display(value), "messages": moved, "how": "Lead has the number"},
				actor="Automation")
	return total


def _display(number):
	d = digits(number)
	return "+" + d if d else cstr(number)


# ---------------------------------------------------------------- one chat
def _chat_key(number):
	"""Checks shared by the calls on one chat: a desk user; test numbers for admins only."""
	require_desk_user()
	key = _valid_key(number)
	if is_test_key(key) and not is_admin():
		frappe.throw("Only a Titan Desk Admin can see chats from test numbers.", frappe.PermissionError)
	return key


@frappe.whitelist()
def get_direct_chat(number):
	"""The messages of a number with no lead (incoming, and outgoing to it without a lead), oldest first, and the
	"No lead yet" panel. When the number has meanwhile got a lead, `lead` names it so the Inbox can open it."""
	key = _chat_key(number)
	msgs = frappe.db.sql(f"""select name, type, `from`, `to`, message, content_type, attach, status, profile_name, creation
		from `tab{WA}` where {UNLINKED} and {OF_KEY} order by creation asc""", {"k": key, "tail": _tail(key)}, as_dict=True)
	incoming = [m for m in msgs if m.type == "Incoming"]
	shown = _display((incoming[-1]["from"] if incoming else None) or number)
	lead = lead_for_number(shown)
	for m in msgs:
		m.preview = _preview(m)
	return {"number": shown, "key": key, "profile_name": _profile_name(key, list(reversed(incoming))),
		"count": len(incoming), "first_message": incoming[0].preview if incoming else None,
		"first_at": incoming[0].creation if incoming else None, "messages": msgs, "spam": key in spam_keys(),
		"lead": lead, "is_test": is_test_key(key)}


def _refuse_spam_or_linked(key, number):
	if key in spam_keys():
		frappe.throw("This number is marked as spam. A manager can restore it in Settings › Spam numbers.")
	lead = lead_for_number(number)
	if lead:
		frappe.throw(f"This number is already on lead {lead}.", title="Already on a lead")


@frappe.whitelist(methods=["POST"])
def create_direct_lead(number, first_name=None, organization=None, product_line=None, city=None, owner=None, ai_active=1):
	"""Create lead from a Direct chat: source WhatsApp, mobile = the number, owner as Take over / Assign allow (yourself;
	someone else: managers only), AI status Active if ticked else "Paused (human)". The chat moves onto the new lead.
	Returns the lead's name. `city` is accepted for the prototype's form; CRM Lead has no city field, so it is kept in
	the lead's enquiry note only (questions.md P1)."""
	key = _chat_key(number)
	_refuse_spam_or_linked(key, number)
	first_name = cstr(first_name).strip() or _profile_name(key) or _display(number)
	owner = cstr(owner).strip() or frappe.session.user
	if owner != frappe.session.user and not is_manager():
		frappe.throw("Only a Titan Sales Manager can assign leads to someone else.", frappe.PermissionError)
	if not frappe.db.exists("User", {"name": owner, "enabled": 1}):
		frappe.throw("Unknown user.")
	if product_line and not frappe.db.exists("Titan Spec Template", product_line):
		frappe.throw("Unknown product line.")
	from titan_desk.events import log_event, set_lead
	chat = get_direct_chat(number)
	enquiry = " · ".join(m.preview for m in chat["messages"] if m.type == "Incoming")[:2000]
	if city and cstr(city).strip():
		enquiry = f"City: {cstr(city).strip()}\n{enquiry}"
	doc = frappe.get_doc({"doctype": "CRM Lead", "first_name": first_name[:140],
		"organization": cstr(organization).strip() or None, "mobile_no": chat["number"],
		"source": "WhatsApp" if frappe.db.exists("CRM Lead Source", "WhatsApp") else None, "lead_owner": owner,
		"titan_product_line": product_line or None, "titan_enquiry_message": enquiry or None,
		"titan_ai_status": "Active" if cint(ai_active) else "Paused (human)"})
	doc.flags.titan_direct_create = True  # on_lead_numbers moves the chat (below) once, with this event
	doc.insert(ignore_permissions=True)
	# on_lead_before_insert sets AI status from the automation sources; the person's tick decides here.
	want = "Active" if cint(ai_active) else "Paused (human)"
	if frappe.db.get_value("CRM Lead", doc.name, "titan_ai_status") != want:
		set_lead(doc.name, {"titan_ai_status": want}, how="Create lead from chat")
	moved = move_messages(key, doc.name, chat["number"])  # now: the Inbox opens the lead right away
	log_event("Lead created from chat", doc.name, {"number": chat["number"], "messages": moved})
	_enqueue_sweep(doc.name)  # stragglers saved while the insert was uncommitted
	return {"lead": doc.name, "moved": moved}


@frappe.whitelist(methods=["POST"])
def link_direct_chat(number, lead):
	"""Link a Direct chat to an existing lead (a customer writing from another number): the messages move onto it and the
	number is kept on the lead (titan_other_numbers), so later messages from it link to the lead too."""
	key = _chat_key(number)
	require_lead_access(lead)
	if cint(frappe.db.get_value("CRM Lead", lead, "titan_archived")):
		frappe.throw("This lead is archived: restore it before linking.", title="Lead archived")
	if key in spam_keys():
		frappe.throw("This number is marked as spam. A manager can restore it in Settings › Spam numbers.")
	other = lead_for_number(number)
	if other and other != lead:
		frappe.throw(f"This number is already on lead {other}.", title="Already on a lead")
	from titan_desk.events import log_event
	add_other_number(lead, number)
	moved = move_messages(key, lead, number)
	log_event("Chat linked", lead, {"number": _display(number), "messages": moved})
	return {"lead": lead, "moved": moved}


def add_other_number(lead, number):
	cur = cstr(frappe.db.get_value("CRM Lead", lead, "titan_other_numbers"))
	lines = [n for n in cur.splitlines() if n.strip()]
	key = number_key(number)
	lead_row = frappe.db.get_value("CRM Lead", lead, ["mobile_no", "phone"], as_dict=True) or {}
	if any(same_number(n, number) for n in lines + [lead_row.get("mobile_no"), lead_row.get("phone")] if n):
		return
	lines.append(_display(number))
	frappe.db.set_value("CRM Lead", lead, "titan_other_numbers", "\n".join(lines), update_modified=False)


# ---------------------------------------------------------------- spam
def _is_flowforge():
	from titan_desk.desk import is_flowforge_user
	return frappe.session.user != "Guest" and is_flowforge_user()


@frappe.whitelist(methods=["POST"])
def mark_spam(number, reason=None):
	"""Mark a number as spam: its messages stay out of the Inbox now and later. Desk users and the FlowForge API user
	(FlowForge decides first). A number already on a lead can't be marked."""
	if not _is_flowforge():
		require_desk_user()
	key = _valid_key(number)
	if is_test_key(key) and not (is_admin() or _is_flowforge()):
		frappe.throw("Only a Titan Desk Admin can see chats from test numbers.", frappe.PermissionError)
	lead = lead_for_number(number)
	if lead:
		frappe.throw(f"This number is on lead {lead}; it can't be marked as spam.", title="Number on a lead")
	if key in spam_keys():
		return {"number": _display(number), "already": 1}
	shown = _display(number)
	frappe.get_doc({"doctype": SPAM, "number": digits(number), "profile_name": _profile_name(key),
		"reason": cstr(reason).strip()[:500] or None, "marked_by": frappe.session.user,
		"marked_on": now_datetime()}).insert(ignore_permissions=True)
	from titan_desk.events import log_event
	test = is_test_key(key)
	# BR9: an event with no lead is readable by every desk user, so a test number is not written into it
	log_event("Marked spam", None, {"test_number": 1} if test else {"number": shown, "reason": reason})
	_publish_direct({"direct": key, "event": "Marked spam"}, test)
	return {"number": shown, "already": 0}


@frappe.whitelist(methods=["POST"])
def restore_spam(number):
	"""Restore a spam number (a manager can Restore, prototype): its new messages show in the Inbox again."""
	require_desk_user()
	if not is_manager():
		frappe.throw("Only a Titan Sales Manager or Titan Desk Admin can restore a spam number.", frappe.PermissionError)
	key = _valid_key(number)
	names = [n for n, num in frappe.get_all(SPAM, fields=["name", "number"], as_list=True) if number_key(num) == key]
	if not names:
		frappe.throw("This number isn't marked as spam.")
	for n in names:
		frappe.delete_doc(SPAM, n, ignore_permissions=True, force=True)
	from titan_desk.events import log_event
	test = is_test_key(key)
	log_event("Spam restored", None, {"test_number": 1} if test else {"number": _display(number)})
	_publish_direct({"direct": key, "event": "Spam restored"}, test)
	return {"number": _display(number)}


def _publish_direct(payload, test):
	"""Tell open desks a Direct chat changed; a test number only to admins (BR9, as events.publish_lead_update)."""
	if not test:
		frappe.publish_realtime("titan_desk_update", payload, after_commit=True)
		return
	from titan_desk.events import admin_users
	for u in admin_users():
		frappe.publish_realtime("titan_desk_update", payload, user=u, after_commit=True)


@frappe.whitelist()
def list_spam_numbers():
	"""Settings › Spam numbers: every desk user sees the list; can_restore says whether this user may Restore.
	Test numbers are listed for admins only (BR9)."""
	require_desk_user()
	admin, test_keys = is_admin(), _test_keys()
	rows = frappe.get_all(SPAM, fields=["number", "profile_name", "reason", "marked_by", "marked_on"],
		order_by="marked_on desc", limit=500)
	names = {u.name: u.full_name for u in frappe.get_all("User", filters={"name": ["in", list({r.marked_by for r in rows if r.marked_by}) or [""]]},
		fields=["name", "full_name"])}
	out = []
	for r in rows:
		if not admin and number_key(r.number) in test_keys:
			continue
		r.number = _display(r.number)
		r.marked_by_name = names.get(r.marked_by) or r.marked_by
		out.append(r)
	return {"numbers": out, "can_restore": is_manager()}


# ---------------------------------------------------------------- hooks
def on_message_validate(doc, method=None):
	"""WhatsApp Message validate (after Frappe CRM's own validate hook, which links by number through Contacts): a new
	incoming message CRM left unlinked goes to the lead that has its number (mobile, phone or one of its other WhatsApp
	numbers). Only new messages, only when CRM left it unlinked. A message CRM linked to an ARCHIVED lead is taken off it
	(owner, 10 Dec 2026): it goes to a lead with the number that isn't archived, else it shows as a Direct chat."""
	if doc.type != "Incoming" or not doc.get("from"):
		return
	if not doc.is_new():
		# frappe_whatsapp saves a media message a second time (to set the file), and CRM's validate links it again by
		# number: only a message that was unlinked before this save is looked at (3rd review, 10 Dec 2026); a message
		# already on a lead (its history) is never moved.
		if frappe.db.get_value(doc.doctype, doc.name, "reference_name") or doc.get("reference_doctype") != "CRM Lead":
			return
	if doc.get("reference_name"):
		if doc.get("reference_doctype") != "CRM Lead":
			return
		arch = frappe.db.get_value("CRM Lead", doc.reference_name, ["titan_archived", "titan_is_test"], as_dict=True) or {}
		if not arch.get("titan_archived") or arch.get("titan_is_test"):
			return  # not archived; or a test lead, which keeps its messages (BR9: a Direct chat would show them to everyone)
		doc.reference_doctype = doc.reference_name = None  # archived: re-matched below
	try:
		lead = lead_for_number(doc.get("from"))
	except Exception:
		frappe.log_error(title="Titan Desk: direct chat link failed")
		return
	if lead:
		doc.reference_doctype, doc.reference_name = "CRM Lead", lead


def on_lead_numbers(doc, method=None):
	"""CRM Lead after_insert / on_update: when a lead gets a number (created by FlowForge, CRM or the desk, or its mobile
	or phone changed), that number's earlier unlinked chats move onto it. The desk's Create lead moves them itself.
	A sweep after commit also links messages saved unlinked while this insert was not yet committed (stragglers)."""
	if doc.flags.get("titan_direct_create") or (method == "on_update" and doc.flags.get("in_insert")):
		return  # create_direct_lead moves the chat itself, then queues the sweep
	before = doc.get_doc_before_save() if method == "on_update" else None
	for field in ("mobile_no", "phone"):
		value = doc.get(field)
		if not value or (before is not None and number_key(before.get(field)) == number_key(value)):
			continue
		key = number_key(value)
		if len(key) < 6 or key in spam_keys():
			continue
		# Move now (conditional, so idempotent) and again after commit for stragglers: a lead's chat never waits for a
		# worker or for someone to open the Direct tab (3rd review, 10 Dec 2026).
		sweep_lead_numbers(doc.name)
		if not frappe.in_test:
			_enqueue_sweep(doc.name)
		return


def _enqueue_sweep(lead):
	"""Queue sweep_lead_numbers after commit. Tests (nothing commits) and a failed enqueue sweep now instead."""
	if frappe.in_test:
		sweep_lead_numbers(lead)
		return
	try:
		frappe.enqueue("titan_desk.direct.sweep_lead_numbers", lead=lead, queue="short", enqueue_after_commit=True)
	except Exception:
		frappe.log_error(title="Titan Desk: direct chat sweep not queued")
		sweep_lead_numbers(lead)
