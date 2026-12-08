"""Knowledge base: Titan's own reference material for sales staff and FlowForge.

Entries (Titan Knowledge Entry) are FAQs, product notes, documents and policies, kept in this app and edited
by managers only. Product data comes from ERPNext on the same site (Item, Item Variant Attribute, Item Price,
Bin) and is read, never written. Only enabled sales Items in the Item Groups chosen in Titan Desk Settings
appear. Prices are internal: shown to desk users; FlowForge may use them to draft a reply, but any reply that
contains a price must go through titan_desk.desk.create_approval.
"""

import frappe
import json
from urllib.parse import quote

from frappe.utils import add_days, cint, flt, getdate, now_datetime, nowdate, strip_html

from titan_desk.permissions import is_manager, require_desk_user, require_manager

ENTRY = "Titan Knowledge Entry"
ENTRY_TYPES = ("FAQ", "Product note", "Document", "Policy")
ENTRY_FIELDS = ["name", "entry_type", "title", "content", "attachment", "active", "customer_facing",
	"product_line", "item_group", "modified", "creation", "keywords", "entry_owner", "last_reviewed_on", "source"]
CATALOGUE_FIELDS = ["titan_product_line", "titan_grade_equivalents", "titan_size_range", "titan_supply_condition",
	"titan_testing_documents"]
PRICE_POLICY = ("Prices are internal. Use them to draft a reply only; any reply containing a price must be "
	"queued with titan_desk.desk.create_approval for a person to approve.")


def erpnext_installed():
	return "erpnext" in frappe.get_installed_apps()


def allowed_groups():
	"""Chosen Item Groups and all their sub-groups."""
	if not erpnext_installed():
		return []
	chosen = [r.item_group for r in frappe.get_single("Titan Desk Settings").get("knowledge_item_groups") or []]
	groups = set()
	for g in chosen:
		lft, rgt = frappe.db.get_value("Item Group", g, ["lft", "rgt"]) or (None, None)
		if lft is None:
			continue
		groups.update(frappe.get_all("Item Group", filters={"lft": [">=", lft], "rgt": ["<=", rgt]}, pluck="name"))
	return sorted(groups)


def _item_filters(groups):
	return {"item_group": ["in", groups], "disabled": 0, "is_sales_item": 1}


def _check_item(item_code):
	groups = allowed_groups()
	if not groups or not frappe.db.exists("Item", {"name": item_code, **_item_filters(groups)}):
		frappe.throw("This item is not in the knowledge base.", frappe.DoesNotExistError)


# ---------------------------------------------------------------- read (desk users)
@frappe.whitelist()
def get_catalogue_state():
	"""F1: why the catalogue might be empty: ERPNext missing, no groups chosen, or no enabled sales items in them."""
	require_desk_user()
	if not erpnext_installed():
		return {"erpnext": False, "groups": [], "items_in_groups": 0, "item_list_link": None}
	chosen = [r.item_group for r in frappe.get_single("Titan Desk Settings").get("knowledge_item_groups") or []]
	groups = allowed_groups()
	count = frappe.db.count("Item", _item_filters(groups)) if groups else 0
	link = None
	if chosen:
		group_filter = chosen[0] if len(chosen) == 1 else json.dumps(["in", groups])
		link = f"/app/item?item_group={quote(group_filter)}"
	return {"erpnext": True, "groups": chosen, "items_in_groups": count, "item_list_link": link}


@frappe.whitelist()
def get_meta():
	require_desk_user()
	settings_groups = [r.item_group for r in frappe.get_single("Titan Desk Settings").get("knowledge_item_groups") or []]
	return {
		"erpnext": erpnext_installed(),
		"item_groups": settings_groups,
		"product_lines": frappe.get_all("Titan Spec Template", filters={"enabled": 1}, pluck="name", order_by="name asc"),
		"entry_types": ENTRY_TYPES,
		"can_edit": is_manager(),
		"counts": {t: frappe.db.count(ENTRY, {"entry_type": t}) for t in ENTRY_TYPES},
	}


@frappe.whitelist()
def search_items(txt=None, item_group=None, limit=50):
	require_desk_user()
	groups = allowed_groups()
	if not groups:
		return []
	if item_group:
		if item_group not in groups:
			return []
		lft, rgt = frappe.db.get_value("Item Group", item_group, ["lft", "rgt"])
		groups = frappe.get_all("Item Group", filters={"lft": [">=", lft], "rgt": ["<=", rgt]}, pluck="name")
	or_filters = None
	if txt:
		like = f"%{txt}%"
		or_filters = {"name": ["like", like], "item_name": ["like", like], "description": ["like", like]}
	return frappe.get_all("Item", filters=_item_filters(groups), or_filters=or_filters,
		fields=["name as item_code", "item_name", "item_group", "stock_uom", "image", "has_variants", "variant_of"],
		order_by="item_name asc", limit=max(1, min(cint(limit) or 50, 200)))


def _attributes(item):
	rows = frappe.get_all("Item Variant Attribute", filters={"parent": item.name, "parenttype": "Item"},
		fields=["attribute", "attribute_value", "numeric_values", "from_range", "to_range", "increment"], order_by="idx asc")
	out = []
	for r in rows:
		if r.attribute_value:
			value = r.attribute_value
		elif cint(r.numeric_values):
			value = f"{flt(r.from_range):g} to {flt(r.to_range):g}" + (f" (step {flt(r.increment):g})" if flt(r.increment) else "")
		else:
			value = ", ".join(frappe.get_all("Item Attribute Value", filters={"parent": r.attribute},
				pluck="attribute_value", order_by="idx asc"))  # template: list the possible values
		out.append({"attribute": r.attribute, "value": value})
	return out


def _prices(item_code):
	today = getdate(nowdate())
	enabled = frappe.get_all("Price List", filters={"enabled": 1, "selling": 1}, pluck="name")
	if not enabled:
		return []
	rows = frappe.get_all("Item Price", filters={"item_code": item_code, "selling": 1, "price_list": ["in", enabled]},
		fields=["price_list", "price_list_rate", "currency", "uom", "valid_from", "valid_upto", "customer"], order_by="price_list asc")
	return [r for r in rows if not r.customer and (not r.valid_from or getdate(r.valid_from) <= today)
		and (not r.valid_upto or getdate(r.valid_upto) >= today)]


def _stock(item_code):
	rows = frappe.get_all("Bin", filters={"item_code": item_code},
		fields=["warehouse", "actual_qty", "reserved_qty", "projected_qty", "stock_uom"], order_by="warehouse asc")
	for r in rows:
		r["available_qty"] = flt(r.actual_qty) - flt(r.reserved_qty)
	return rows


def _entries_for_item(item, active_only=False):
	linked = frappe.get_all("Titan Knowledge Item", filters={"item": ["in", [item.name, item.variant_of or item.name]],
		"parenttype": ENTRY}, pluck="parent")
	filters = {"active": 1} if active_only else {}
	by_link = frappe.get_all(ENTRY, filters={"name": ["in", linked or [""]], **filters}, fields=ENTRY_FIELDS)
	lft, rgt = frappe.db.get_value("Item Group", item.item_group, ["lft", "rgt"]) or (None, None)
	groups = frappe.get_all("Item Group", filters={"lft": ["<=", lft], "rgt": [">=", rgt]}, pluck="name") if lft is not None else [item.item_group]
	by_group = frappe.get_all(ENTRY, filters={"item_group": ["in", groups or [""]], **filters}, fields=ENTRY_FIELDS)
	seen, out = set(), []
	for e in by_link + by_group:
		if e.name not in seen:
			seen.add(e.name)
			out.append(e)
	return _with_items(out)


def _catalogue_fields(item):
	"""F2: Titan catalogue fields on ERPNext Item (custom fields; empty when they aren't installed)."""
	return {f: item.get(f) for f in CATALOGUE_FIELDS}


def item_details(item_code, active_only=False):
	item = frappe.get_doc("Item", item_code)
	return {
		**_catalogue_fields(item),
		"item_code": item.name, "item_name": item.item_name, "item_group": item.item_group,
		"description": strip_html(item.description or "").strip(), "stock_uom": item.stock_uom, "image": item.image,
		"has_variants": item.has_variants, "variant_of": item.variant_of,
		"variants": frappe.get_all("Item", filters={"variant_of": item.name, "disabled": 0}, fields=["name as item_code", "item_name"],
			limit=100) if item.has_variants else [],
		"specs": _attributes(item),
		"prices": _prices(item.name),
		"stock": _stock(item.name),
		"entries": _entries_for_item(item, active_only),
	}


@frappe.whitelist()
def get_item(item_code):
	require_desk_user()
	_check_item(item_code)
	return item_details(item_code)


@frappe.whitelist()
def get_entries(entry_type=None, search=None, item=None, product_line=None, active_only=0, review_due=0, audience=None):
	"""G6/G8: audience "Customer" (customer_facing) or "Internal"; review_due=1 only entries due for review."""
	require_desk_user()
	filters = {}
	if audience in ("Customer", "Internal"):
		filters["customer_facing"] = 1 if audience == "Customer" else 0
	if cint(review_due):
		filters["name"] = ["in", _due_entry_names() or [""]]
	if entry_type:
		filters["entry_type"] = entry_type
	if product_line:
		filters["product_line"] = product_line
	if cint(active_only):
		filters["active"] = 1
	if item:
		filters["name"] = ["in", frappe.get_all("Titan Knowledge Item", filters={"item": item, "parenttype": ENTRY}, pluck="parent") or [""]]
	or_filters = {"title": ["like", f"%{search}%"], "content": ["like", f"%{search}%"], "keywords": ["like", f"%{search}%"]} if search else None
	if item and cint(review_due):
		filters["name"] = ["in", list(set(filters["name"][1]) & set(_due_entry_names())) or [""]]
	rows = frappe.get_all(ENTRY, filters=filters, or_filters=or_filters, fields=ENTRY_FIELDS, order_by="modified desc", limit=500)
	return _with_items(rows)


def _entry(name):
	return _with_items(frappe.get_all(ENTRY, filters={"name": name}, fields=ENTRY_FIELDS))[0]


def review_days():
	return cint(frappe.db.get_single_value("Titan Desk Settings", "knowledge_review_days")) or 90


def _reviewed_on(row):
	return getdate(row.get("last_reviewed_on") or row.get("creation"))


def _is_due(row, days=None):
	"""G8/BR18: not reviewed (or, never reviewed, not created) in the last N days."""
	return _reviewed_on(row) <= getdate(add_days(nowdate(), -(days or review_days())))


def _due_entry_names():
	cutoff = add_days(nowdate(), -review_days())
	return frappe.db.sql_list(f"""select name from `tab{ENTRY}` where active = 1
		and date(coalesce(last_reviewed_on, creation)) <= %s""", cutoff)


def _with_items(rows):
	items = {}
	for r in frappe.get_all("Titan Knowledge Item", filters={"parenttype": ENTRY, "parent": ["in", [r.name for r in rows] or [""]]},
			fields=["parent", "item", "item_name"], order_by="idx asc"):
		items.setdefault(r.parent, []).append({"item": r.item, "item_name": r.item_name})
	days = review_days()
	names = {}
	for r in rows:
		r["items"] = items.get(r.name, [])
		if r.get("entry_owner") and r.entry_owner not in names:
			names[r.entry_owner] = frappe.utils.get_fullname(r.entry_owner)
		r["owner_name"] = names.get(r.get("entry_owner")) if r.get("entry_owner") else None
		r["review_due"] = bool(r.get("active")) and _is_due(r, days)
	return rows


# ---------------------------------------------------------------- write (managers)
@frappe.whitelist(methods=["POST"])
def save_entry(entry_type, title, content=None, attachment=None, product_line=None, item_group=None, items=None,
		active=1, customer_facing=1, name=None, keywords=None, entry_owner=None, last_reviewed_on=None, source=None):
	require_manager()
	if entry_owner and not frappe.db.exists("User", {"name": entry_owner, "enabled": 1}):
		frappe.throw("Choose an active user as the entry's owner.")
	if entry_type not in ENTRY_TYPES:
		frappe.throw("Type must be FAQ, Product note, Document or Policy.")
	if not (title or "").strip():
		frappe.throw("A title (or the question, for an FAQ) is required.")
	if entry_type == "Document" and not attachment:
		frappe.throw("Attach the document.")
	if attachment and not str(attachment).startswith(("/files/", "/private/files/")):
		frappe.throw("The document must be a file uploaded to this site.")
	if entry_type != "Document" and not (content or "").strip():
		frappe.throw("Write the answer or text.")
	doc = frappe.get_doc(ENTRY, name) if name else frappe.new_doc(ENTRY)
	old_items = {r.item for r in doc.get("items") or []}
	if isinstance(items, str):
		items = frappe.parse_json(items) if items else None
	if items is not None:
		items = [i.get("item") if isinstance(i, dict) else i for i in items]
		new_items = [c for c in items if c not in old_items]
		if new_items and not erpnext_installed():
			frappe.throw("ERPNext is not installed on this site, so items cannot be linked.")
		for code in new_items:  # links that already exist stay valid even if the item left the knowledge base
			_check_item(code)
	if item_group and item_group != doc.get("item_group") and item_group not in allowed_groups():
		frappe.throw("Choose an Item Group that is in the knowledge base (Titan Desk Settings).")
	doc.update({"entry_type": entry_type, "title": title.strip(), "content": (content or "").strip(), "attachment": attachment or None,
		"product_line": product_line or None, "item_group": item_group or None, "active": cint(active),
		"customer_facing": cint(customer_facing), "keywords": (keywords or "").strip() or None, "entry_owner": entry_owner or None,
		"last_reviewed_on": getdate(last_reviewed_on) if last_reviewed_on else None, "source": (source or "").strip() or None})
	if items is not None:
		doc.set("items", [{"item": code} for code in items])
	doc.save(ignore_permissions=True)  # Frappe attaches the uploaded file to this entry on save
	return _entry(doc.name)


@frappe.whitelist(methods=["POST"])
def mark_reviewed(name):
	"""G8: the entry was checked today. Managers, or the entry's owner."""
	require_desk_user()
	owner = frappe.db.get_value(ENTRY, name, "entry_owner")
	if owner is None and not frappe.db.exists(ENTRY, name):
		frappe.throw("Entry not found.", frappe.DoesNotExistError)
	if not is_manager() and owner != frappe.session.user:
		frappe.throw("Only a Titan Sales Manager or the entry's owner can mark it reviewed.", frappe.PermissionError)
	frappe.db.set_value(ENTRY, name, "last_reviewed_on", nowdate())
	return _entry(name)


@frappe.whitelist(methods=["POST"])
def delete_entry(name):
	require_manager()
	frappe.delete_doc(ENTRY, name, ignore_permissions=True)
	return True


# ---------------------------------------------------------------- FlowForge
@frappe.whitelist()
def get_for_automation(item_code=None, query=None, product_line=None):
	"""What FlowForge may use to answer a customer: active entries (with whether each may be shared), matching items with
	specs, stock and prices. Prices are marked internal; see PRICE_POLICY. Managers and the FlowForge API user only."""
	require_manager()
	entries = get_entries(search=query, product_line=product_line, active_only=1)
	items = []
	if erpnext_installed():
		codes = [item_code] if item_code else [i.item_code for i in search_items(txt=query, limit=10)] if query else []
		for code in codes:
			_check_item(code)
			d = item_details(code, active_only=True)
			d["prices_internal"] = True
			items.append(d)
	return {"entries": entries, "items": items, "price_policy": PRICE_POLICY, "erpnext": erpnext_installed()}


@frappe.whitelist()
def list_knowledge(modified_since=None):
	"""G7: every active entry (with keywords, audience, owner, review date, source and linked items) changed since
	modified_since, so FlowForge can build and refresh its own search-by-meaning index. "removed" lists entries that
	were switched off or deleted since then. Pass back "as_of" next time. Managers and the FlowForge API user only."""
	require_manager()
	as_of = now_datetime()
	filters = {"active": 1}
	removed = []
	if modified_since:
		from titan_desk.desk import parse_client_datetime
		since = parse_client_datetime(modified_since, "modified_since time")  # a "Z" / "+05:30" value → the site's time zone
		filters["modified"] = [">=", since]
		removed = frappe.get_all(ENTRY, filters={"active": 0, "modified": [">=", since]}, pluck="name")
		removed += frappe.get_all("Deleted Document", filters={"deleted_doctype": ENTRY, "creation": [">=", since]}, pluck="deleted_name")
	rows = _with_items(frappe.get_all(ENTRY, filters=filters, fields=ENTRY_FIELDS, order_by="modified asc"))
	for r in rows:
		r["audience"] = "Customer" if r.customer_facing else "Internal"
	return {"entries": rows, "removed": sorted(set(removed)), "as_of": str(as_of)}


# ---------------------------------------------------------------- G8: review reminders (daily)
def _managers():
	from titan_desk.api import manager_candidates
	return [u.name for u in manager_candidates()]


def send_review_reminders():
	"""Daily: an active entry not reviewed in knowledge_review_days gets one bell notification per review period, to its
	owner, or to every Titan Sales Manager when it has no (enabled) owner, and a "Review due" event."""
	days = review_days()
	sent = 0
	for row in frappe.get_all(ENTRY, filters={"name": ["in", _due_entry_names() or [""]]},
			fields=["name", "title", "entry_owner", "last_reviewed_on", "creation"]):
		since = _reviewed_on(row)
		if frappe.db.exists("Titan Desk Event", {"event": "Review due", "data": ["like", f'%"entry": {json.dumps(row.name)}%'],
				"creation": [">=", f"{since} 00:00:00"]}):
			continue  # already reminded for this review period
		owner_ok = row.entry_owner and frappe.db.get_value("User", row.entry_owner, "enabled")
		recipients = [row.entry_owner] if owner_ok else _managers()
		for user in recipients:
			frappe.get_doc({"doctype": "Notification Log", "for_user": user, "type": "Alert", "document_type": ENTRY,
				"document_name": row.name, "subject": f"Knowledge entry due for review: {row.title}",
				"email_content": f"\"{row.title}\" hasn't been reviewed in {days} days. Check it and mark it reviewed."}).insert(ignore_permissions=True)
		from titan_desk.events import log_event
		log_event("Review due", None, {"entry": row.name, "title": row.title, "notified": recipients}, user="Administrator")
		sent += 1
	return sent
