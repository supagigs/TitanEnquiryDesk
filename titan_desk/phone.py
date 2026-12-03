"""Phone numbers with the country code, which WhatsApp needs.

A number that already has a country code (+… or 00…) keeps it. A number without one gets the code of the
record's country: lead Country field → the lead's Organization address → Titan Desk Settings "Default country".
Contacts use their address (or an address linked to them, or a linked Organization's address) → the default.
Anything that is not clearly one valid phone number is returned unchanged so a person can fix it.
"""

import re

import frappe
import phonenumbers

FALLBACK_COUNTRY = "India"


def default_country():
	return frappe.db.get_single_value("Titan Desk Settings", "default_country") or FALLBACK_COUNTRY


def region_for(country):
	"""ISO 3166 code (e.g. "IN") for a Country name, or None."""
	if not country:
		return None
	code = frappe.db.get_value("Country", country, "code")
	return code.upper() if code else None


def normalise(value, country=None):
	if not value:
		return value
	raw = str(value).strip()
	if re.search(r"[,;/]|ext|\bx\s*\d", raw, re.IGNORECASE):
		return raw  # several numbers or an extension
	digits = re.sub(r"\D", "", raw)
	if len(digits) < 6:
		return raw
	international = raw.startswith("+") or digits.startswith("00")
	region = None if international else (region_for(country) or region_for(default_country()) or "IN")
	text = raw.replace("(0)", "")
	if digits.startswith("00"):
		text = "+" + digits[2:]
	candidates = [text]
	if region:
		cc = str(phonenumbers.country_code_for_region(region))
		if digits.startswith("0") and digits[1:].startswith(cc):
			# "091 98765 43210": trunk 0 followed by the country's own code.
			candidates.append("+" + digits[1:])
		elif digits.startswith(cc):
			# "971501234567": the country code written without "+".
			candidates.append("+" + digits)
	results = set()
	for c in candidates:
		try:
			n = phonenumbers.parse(c, region)
		except phonenumbers.NumberParseException:
			continue
		if phonenumbers.is_valid_number(n):
			results.add(phonenumbers.format_number(n, phonenumbers.PhoneNumberFormat.E164))
	# One clear reading only; two different valid readings (e.g. German "4915123456789") are left for a person.
	return results.pop() if len(results) == 1 else raw


def checked_whatsapp_number(number, country=None):
	"""The number with its country code, or a clear error: WhatsApp must never get a number without one."""
	out = normalise(number, country)
	if not re.fullmatch(r"\+\d{8,15}", str(out or "")):
		frappe.throw(f"WhatsApp needs the country code. The number {number!r} is not a valid number for "
			f"{country or default_country()}. Correct the number (with + and country code) or the Country, then send again.",
			title="Country code missing")
	return out


def _address_country(address):
	return frappe.db.get_value("Address", address, "country") if address else None


def _organization_country(organization):
	if not organization or not frappe.db.exists("DocType", "CRM Organization"):
		return None
	if not frappe.db.exists("CRM Organization", organization):
		return None
	return _address_country(frappe.db.get_value("CRM Organization", organization, "address"))


def lead_country(doc):
	"""Country for a CRM Lead (doc or dict-like with titan_country and organization)."""
	return doc.get("titan_country") or _organization_country(doc.get("organization")) or default_country()


def contact_country(doc):
	country = _address_country(doc.get("address"))
	if not country and doc.get("name"):
		linked = frappe.get_all("Dynamic Link", filters={"parenttype": "Address", "link_doctype": "Contact",
			"link_name": doc.get("name")}, pluck="parent", limit=1)
		country = _address_country(linked[0]) if linked else None
	if not country:
		for link in doc.get("links") or []:
			if link.get("link_doctype") == "CRM Organization":
				country = _organization_country(link.get("link_name"))
				if country:
					break
	return country or default_country()
