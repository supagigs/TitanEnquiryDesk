import frappe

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
