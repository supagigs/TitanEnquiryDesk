import frappe
from frappe.utils import cint

DESK_ROLES = {"Titan Sales User", "Titan Sales Manager", "Titan Desk Admin", "System Manager"}
MANAGER_ROLES = {"Titan Sales Manager", "Titan Desk Admin", "System Manager"}
ADMIN_ROLES = {"Titan Desk Admin", "System Manager"}


def roles(user=None):
	return set(frappe.get_roles(user or frappe.session.user))


def has_app_permission(user=None):
	return bool(roles(user) & DESK_ROLES)


def is_manager(user=None):
	return bool(roles(user) & MANAGER_ROLES)


def require_desk_user():
	if frappe.session.user == "Guest" or not has_app_permission():
		frappe.throw("You need a Titan desk role to use the Enquiry Desk.", frappe.PermissionError)


def is_admin(user=None):
	"""Titan Desk Admins (and System Managers) are the only people who see and work on test leads (1.1.0, E2)."""
	return bool(roles(user) & ADMIN_ROLES)


def require_admin():
	require_desk_user()
	if not is_admin():
		frappe.throw("Only a Titan Desk Admin can do this.", frappe.PermissionError)


def lead_filters(include_archived=False, user=None):
	"""Filters every desk list, count and report applies to CRM Lead (1.1.0, E2 and E4):
	archived leads are left out unless asked for; test leads are left out for everyone but admins."""
	f = {}
	if not include_archived:
		f["titan_archived"] = 0
	if not is_admin(user):
		f["titan_is_test"] = 0
	return f


def require_manager():
	require_desk_user()
	if not is_manager():
		frappe.throw("Only a Titan Sales Manager can do this.", frappe.PermissionError)


def can_act_on_lead(lead_owner, user=None):
	"""Sales users act on their own and unassigned leads; managers on all."""
	user = user or frappe.session.user
	return is_manager(user) or not lead_owner or lead_owner == user


def require_lead_access(lead):
	require_desk_user()
	owner = frappe.db.get_value("CRM Lead", lead, "lead_owner")
	if owner is None and not frappe.db.exists("CRM Lead", lead):
		frappe.throw("Lead not found.", frappe.DoesNotExistError)
	if not can_act_on_lead(owner):
		frappe.throw("This lead belongs to another salesperson.", frappe.PermissionError)
	if not is_admin() and frappe.db.get_value("CRM Lead", lead, "titan_is_test"):
		frappe.throw("Only a Titan Desk Admin can work on test leads.", frappe.PermissionError)


def lead_sql_conditions(alias="`tabCRM Lead`", include_archived=False, user=None):
	"""SQL form of lead_filters() for raw queries that join CRM Lead (1.1.0, E2 and E4)."""
	conds = []
	if not include_archived:
		conds.append(f"ifnull({alias}.titan_archived, 0) = 0")
	if not is_admin(user):
		conds.append(f"ifnull({alias}.titan_is_test, 0) = 0")
	return " and ".join(conds) or "1=1"


def _has_test_column():
	return frappe.db.has_column("CRM Lead", "titan_is_test")


def lead_query_conditions(user=None, doctype=None):
	"""permission_query_conditions for CRM Lead (1.1.0, E2): test leads are hidden from everyone but admins.
	Frappe ANDs this with Frappe CRM's own condition, so CRM's list keeps its rules for normal users."""
	user = user or frappe.session.user
	if user == "Administrator" or is_admin(user) or not _has_test_column():
		return ""
	return "ifnull(`tabCRM Lead`.`titan_is_test`, 0) = 0"


def lead_has_permission(doc, ptype=None, user=None, debug=False):
	"""has_permission for CRM Lead (1.1.0, E2): only admins may read or change a test lead.
	Returns True otherwise; Frappe hooks can only deny, so this never widens access."""
	user = user or frappe.session.user
	if user == "Administrator" or not doc.get("titan_is_test"):
		return True
	return is_admin(user)


# ---------------------------------------------------------------- records linked to a lead (1.1.0, E2, BR9)
# WhatsApp Message (reference_doctype = 'CRM Lead' → reference_name), Titan Reply Approval (lead) and Titan Desk Event (lead)
# follow their lead through standard REST (get_list, get_count, get_doc) and private File downloads (File checks the
# parent's has_permission): non-admins never see rows of test leads.
# Titan Reply Approval and Titan Desk Event (desk-only records): Titan Sales Users (not managers) only rows of their own
# or unassigned leads (the can_act_on_lead rule); managers every non-test lead. An approval of a supervised-mode held
# message with no lead (BR13) is for managers and admins only.
# WhatsApp Message: also visible when Frappe CRM itself lets the user open the lead (CRM's own permissions, which include
# the test-lead rule above), so CRM's WhatsApp panel (reply, react) works on every lead CRM shows the user. The desk rule
# stays too, so photos and documents keep opening in the desk for the people who work the lead there.
# Rows with no lead, or whose lead no longer exists, stay as before. The desk APIs read with frappe.get_all /
# ignore_permissions and keep their own checks.
SALES_ROLE = "Titan Sales User"
LEAD_LINK = {"WhatsApp Message": "reference_name", "Titan Reply Approval": "lead", "Titan Desk Event": "lead"}


def _owner_rule(user):
	r = roles(user)
	return SALES_ROLE in r and not (r & MANAGER_ROLES)


def _unrestricted(user):
	return user == "Administrator" or is_admin(user)


def lead_visible_sql(alias, user):
	"""SQL that is true when the CRM Lead row `alias` may be seen through related records by `user`."""
	conds = [lead_sql_conditions(alias, include_archived=True, user=user)]
	if _owner_rule(user):
		conds.append(f"(ifnull({alias}.lead_owner, '') = '' or {alias}.lead_owner = {frappe.db.escape(user)})")
	return " and ".join(conds)


def related_query_conditions(doctype, user=None):
	user = user or frappe.session.user
	if _unrestricted(user) or not _has_test_column():
		return ""
	col = f"`tab{doctype}`.`{LEAD_LINK[doctype]}`"
	hidden = f"""exists (select 1 from `tabCRM Lead` tl where tl.name = {col} and not ({lead_visible_sql("tl", user)}))"""
	cond = f"(ifnull({col}, '') = '' or not {hidden})"
	if doctype == "WhatsApp Message":
		crm = _crm_visible_leads_sql(user)
		if crm:
			cond = f"({cond} or {col} in ({crm}))"
		cond = f"(ifnull(`tabWhatsApp Message`.`reference_doctype`, '') != 'CRM Lead' or {cond})"
		test = _unlinked_test_sql()
		if test:
			cond = f"({cond} and not {test})"
	return cond


def _unlinked_test_sql():
	"""SQL true for a WhatsApp Message with no lead from (incoming) or to (outgoing) a test number (BR9, 1.1.2 Direct
	chats): admins only. Numbers compare on their last 10 digits, as titan_desk.direct does."""
	from titan_desk.direct import _test_keys
	keys = sorted(k for k in _test_keys() if len(k) >= 6)
	if not keys:
		return None
	num = ("right(regexp_replace(ifnull(case when `tabWhatsApp Message`.`type` = 'Outgoing' then `tabWhatsApp Message`.`to` "
		"else `tabWhatsApp Message`.`from` end, ''), '[^0-9]', ''), 10)")
	return (f"(ifnull(`tabWhatsApp Message`.`reference_name`, '') = '' and {num} in "
		f"({', '.join(frappe.db.escape(k) for k in keys)}))")


def _unlinked_test_message(doc):
	if doc.get("reference_name"):
		return False
	from titan_desk.direct import is_test_key, number_key
	number = doc.get("to") if doc.get("type") == "Outgoing" else doc.get("from")
	key = number_key(number)
	return len(key) >= 6 and is_test_key(key)


def _crm_visible_leads_sql(user):
	"""SQL listing the CRM Leads `user` may read under Frappe CRM's own rules (role permissions, user permissions, shares
	and every CRM Lead permission hook, Titan's test-lead rule included), or None when they can read none."""
	if not frappe.has_permission("CRM Lead", "read", user=user):
		return None
	return frappe.qb.get_query("CRM Lead", fields=["name"], ignore_permissions=False, user=user).get_sql()


def crm_lead_readable(lead, ptype="read", user=None):
	"""Frappe CRM's own answer: may `user` open this lead (test-lead rule included, via lead_has_permission)?"""
	try:
		return bool(frappe.has_permission("CRM Lead", ptype, doc=lead, user=user))
	except frappe.DoesNotExistError:
		return False


def whatsapp_query_conditions(user=None, doctype=None):
	return related_query_conditions("WhatsApp Message", user)


def approval_query_conditions(user=None, doctype=None):
	user = user or frappe.session.user
	cond = related_query_conditions("Titan Reply Approval", user)
	if not is_manager(user) and not _unrestricted(user):
		# BR13: approvals of held messages with no lead are for managers and admins
		no_lead = "(ifnull(`tabTitan Reply Approval`.`lead`, '') != '' or ifnull(`tabTitan Reply Approval`.`held_message`, '') = '')"
		cond = f"{cond} and {no_lead}" if cond else no_lead
	return cond


def event_query_conditions(user=None, doctype=None):
	return related_query_conditions("Titan Desk Event", user)


def related_lead_allowed(lead, user=None):
	"""has_permission rule for a record linked to `lead` (True when no lead / lead gone)."""
	user = user or frappe.session.user
	if not lead or _unrestricted(user):
		return True
	l = frappe.db.get_value("CRM Lead", lead, ["lead_owner", "titan_is_test"], as_dict=True)
	if not l:
		return True
	if l.titan_is_test:
		return False
	if _owner_rule(user) and l.lead_owner and l.lead_owner != user:
		return False
	return True


READ_LIKE = {None, "read", "select", "print", "email", "export", "report"}


def related_has_permission(doc, ptype=None, user=None, debug=False):
	"""has_permission for WhatsApp Message, Titan Reply Approval and Titan Desk Event. Frappe hooks can only deny."""
	user = user or frappe.session.user
	if doc.doctype == "WhatsApp Message":
		if _unlinked_test_message(doc) and not _unrestricted(user):
			return False  # BR9: a Direct chat message of a test number (no lead): admins only
		if doc.get("reference_doctype") != "CRM Lead":
			return True
		lead = doc.get("reference_name")
		if related_lead_allowed(lead, user):
			return True
		# Frappe CRM lets the user open this lead (CRM's rules plus the test-lead rule): its messages follow.
		return bool(lead) and crm_lead_readable(lead, "read" if ptype in READ_LIKE else "write", user)
	if doc.doctype == "Titan Reply Approval" and not doc.get("lead") and doc.get("held_message"):
		# BR13: a held message with no lead: managers and admins; flagged test (its lead was deleted): admins
		if _unrestricted(user):
			return True
		return is_manager(user) and not cint(doc.get("is_test"))
	return related_lead_allowed(doc.get(LEAD_LINK.get(doc.doctype, "lead")), user)
