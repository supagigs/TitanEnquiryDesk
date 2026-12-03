import frappe
from frappe.tests import IntegrationTestCase

from titan_desk import desk, knowledge
from titan_desk.events import normalise_phone
from titan_desk.tests.test_desk import make_user

UAE = "United Arab Emirates"


def ensure(doctype, name, **values):
	if not frappe.db.exists(doctype, name):
		frappe.get_doc({"doctype": doctype, **values}).insert(ignore_permissions=True)
	return name


def item(code, group, **kw):
	if not frappe.db.exists("Item", code):
		frappe.get_doc({"doctype": "Item", "item_code": code, "item_name": kw.pop("item_name", code), "item_group": group,
			"stock_uom": "Nos", "is_stock_item": 0, "is_sales_item": 1, **kw}).insert(ignore_permissions=True)
	return code


class TestKnowledgeBase(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		if not knowledge.erpnext_installed():
			raise cls.skipTest(cls, "ERPNext is not installed on this site")
		frappe.set_user("Administrator")
		cls.sales = make_user("titan.sales@example.com", ["Titan Sales User"])
		cls.manager = make_user("titan.mgr@example.com", ["Titan Sales Manager"])
		ensure("UOM", "Nos", uom_name="Nos")
		ensure("Item Group", "All Item Groups", item_group_name="All Item Groups", is_group=1)
		ensure("Item Group", "Titan KB Flanges", item_group_name="Titan KB Flanges", parent_item_group="All Item Groups", is_group=1)
		ensure("Item Group", "Titan KB Weld Neck", item_group_name="Titan KB Weld Neck", parent_item_group="Titan KB Flanges")
		ensure("Item Group", "Titan KB Raw", item_group_name="Titan KB Raw", parent_item_group="All Item Groups")
		ensure("Item Attribute", "Titan KB Size", attribute_name="Titan KB Size",
			item_attribute_values=[{"attribute_value": "DN50", "abbr": "50"}, {"attribute_value": "DN80", "abbr": "80"}])
		item("TKB-FL-001", "Titan KB Weld Neck", item_name="Weld neck flange DN50 PN16", description="<p>ASTM A105 forged</p>")
		item("TKB-FL-T", "Titan KB Flanges", item_name="Slip-on flange", has_variants=1, attributes=[{"attribute": "Titan KB Size"}])
		item("TKB-RAW-1", "Titan KB Raw", item_name="Billet")
		item("TKB-FL-OLD", "Titan KB Flanges", item_name="Old flange", disabled=1)
		ensure("Currency", "INR", currency_name="INR", enabled=1)
		ensure("Price List", "Titan KB Selling", price_list_name="Titan KB Selling", selling=1, currency="INR", enabled=1)
		if not frappe.db.exists("Item Price", {"item_code": "TKB-FL-001", "price_list": "Titan KB Selling"}):
			frappe.get_doc({"doctype": "Item Price", "item_code": "TKB-FL-001", "price_list": "Titan KB Selling",
				"price_list_rate": 1250, "currency": "INR", "uom": "Nos"}).insert(ignore_permissions=True)
		if not frappe.db.exists("Bin", {"item_code": "TKB-FL-001"}):
			b = frappe.get_doc({"doctype": "Bin", "item_code": "TKB-FL-001", "warehouse": "Stores - TKB", "actual_qty": 40,
				"reserved_qty": 5, "projected_qty": 35, "stock_uom": "Nos"})
			b.db_insert()  # no Company/Warehouse on the test site; stock figures only
		s = frappe.get_single("Titan Desk Settings")
		s.set("knowledge_item_groups", [{"item_group": "Titan KB Flanges"}])
		s.save()
		frappe.db.commit()

	def tearDown(self):
		frappe.set_user("Administrator")

	def test_catalogue_limited_to_chosen_groups(self):
		frappe.set_user(self.sales)
		codes = [r.item_code for r in knowledge.search_items()]
		self.assertIn("TKB-FL-001", codes)       # sub-group of a chosen group
		self.assertIn("TKB-FL-T", codes)
		self.assertNotIn("TKB-RAW-1", codes)     # group not chosen
		self.assertNotIn("TKB-FL-OLD", codes)    # disabled
		self.assertEqual([r.item_code for r in knowledge.search_items("weld")], ["TKB-FL-001"])
		self.assertRaises(frappe.DoesNotExistError, knowledge.get_item, "TKB-RAW-1")

	def test_item_details_specs_prices_stock(self):
		frappe.set_user(self.sales)
		d = knowledge.get_item("TKB-FL-001")
		self.assertEqual(d["description"], "ASTM A105 forged")
		self.assertEqual([(p.price_list, p.price_list_rate) for p in d["prices"]], [("Titan KB Selling", 1250)])
		self.assertEqual(d["stock"][0]["available_qty"], 35)
		t = knowledge.get_item("TKB-FL-T")
		self.assertEqual(t["specs"], [{"attribute": "Titan KB Size", "value": "DN50, DN80"}])

	def test_only_managers_edit_entries(self):
		frappe.set_user(self.sales)
		self.assertRaises(frappe.PermissionError, knowledge.save_entry, "FAQ", "Do you supply 3.1 certificates?", "Yes")
		frappe.set_user(self.manager)
		e = knowledge.save_entry("FAQ", "Do you supply 3.1 certificates?", "Yes, EN 10204 3.1 on request.", items=["TKB-FL-001"])
		self.assertEqual([i["item"] for i in e["items"]], ["TKB-FL-001"])
		self.assertRaises(frappe.ValidationError, knowledge.save_entry, "Document", "Datasheet")           # no file
		self.assertRaises(frappe.DoesNotExistError, knowledge.save_entry, "FAQ", "Q", "A", items=["TKB-RAW-1"])
		self.assertRaises(frappe.ValidationError, knowledge.save_entry, "Policy", "Payment", "50% advance", item_group="Titan KB Raw")
		knowledge.save_entry("Policy", "Payment terms", "50% advance, balance before dispatch.")
		self.assertTrue(any(r.name == e["name"] for r in knowledge.get_entries(item="TKB-FL-001")))
		frappe.set_user(self.sales)
		self.assertTrue(any(x["name"] == e["name"] for x in knowledge.get_item("TKB-FL-001")["entries"]))
		self.assertRaises(frappe.PermissionError, knowledge.delete_entry, e["name"])
		frappe.set_user(self.manager)
		self.assertTrue(knowledge.delete_entry(e["name"]))

	def test_document_upload_is_attached_to_entry(self):
		frappe.set_user(self.manager)
		f = frappe.get_doc({"doctype": "File", "file_name": "tkb-datasheet.txt", "is_private": 1, "content": b"Weld neck flange datasheet"}).insert(ignore_permissions=True)
		e = knowledge.save_entry("Document", "Weld neck datasheet", attachment=f.file_url, items=["TKB-FL-001"], customer_facing=1)
		self.assertEqual(frappe.db.get_value("File", f.name, ["attached_to_doctype", "attached_to_name"]), ("Titan Knowledge Entry", e["name"]))
		frappe.set_user(self.sales)
		self.assertTrue(frappe.has_permission("File", "read", f.name))  # sales staff can open it through the entry

	def test_toggle_keeps_item_links_and_unsafe_attachment_rejected(self):
		frappe.set_user(self.manager)
		e = knowledge.save_entry("Product note", "Toggle check", "Note", items=["TKB-FL-001"])
		from_item = next(x for x in knowledge.get_item("TKB-FL-001")["entries"] if x["name"] == e["name"])
		self.assertEqual([i["item"] for i in from_item["items"]], ["TKB-FL-001"])
		r = knowledge.save_entry("Product note", "Toggle check", "Note", name=e["name"], active=0)  # items not passed
		self.assertEqual([i["item"] for i in r["items"]], ["TKB-FL-001"])
		self.assertRaises(frappe.ValidationError, knowledge.save_entry, "Document", "Bad link", attachment="javascript:alert(1)")
		frappe.set_user(self.sales)
		self.assertFalse(frappe.has_permission("Item", "read"))  # sales staff see items only through the knowledge base

	def test_automation_gets_active_entries_and_internal_prices(self):
		frappe.set_user(self.manager)
		on = knowledge.save_entry("Product note", "Weld neck lead time", "3 weeks from drawing approval.", items=["TKB-FL-001"])
		off = knowledge.save_entry("FAQ", "Old answer", "Retired.", items=["TKB-FL-001"], active=0)
		frappe.set_user(self.sales)
		self.assertRaises(frappe.PermissionError, knowledge.get_for_automation, "TKB-FL-001")
		frappe.set_user(self.manager)
		r = knowledge.get_for_automation(item_code="TKB-FL-001")
		names = [e["name"] for e in r["items"][0]["entries"]]
		self.assertIn(on["name"], names)
		self.assertNotIn(off["name"], names)
		self.assertTrue(r["items"][0]["prices_internal"])
		self.assertIn("create_approval", r["price_policy"])
		self.assertEqual(r["items"][0]["prices"][0]["price_list_rate"], 1250)


class TestCountryCodes(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		if not frappe.db.exists("Address Template", {"is_default": 1}):
			frappe.get_doc({"doctype": "Address Template", "country": "India", "is_default": 1}).insert(ignore_permissions=True)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.set_single_value("Titan Desk Settings", "default_country", "India")

	def test_country_decides_the_code(self):
		self.assertEqual(normalise_phone("050 123 4567", UAE), "+971501234567")
		self.assertEqual(normalise_phone("07911 123456", "United Kingdom"), "+447911123456")
		self.assertEqual(normalise_phone("+91 98765 43210", UAE), "+919876543210")   # existing code kept
		self.assertEqual(normalise_phone("9876543210", UAE), "9876543210")            # not a UAE number: left for a person
		self.assertEqual(normalise_phone("971501234567", UAE), "+971501234567")      # code written without +
		self.assertEqual(normalise_phone("919876543210", "India"), "+919876543210")
		self.assertEqual(normalise_phone("4915123456789", "Germany"), "4915123456789")  # two readings: left for a person

	def test_every_whatsapp_message_needs_country_code(self):
		msg = frappe.get_doc({"doctype": "WhatsApp Message", "type": "Outgoing", "to": "12345", "message": "x", "content_type": "text"})
		with self.assertRaises(frappe.ValidationError) as e:
			msg.insert(ignore_permissions=True)
		self.assertIn("country code", str(e.exception))

	def test_lead_country_chain(self):
		lead = frappe.get_doc({"doctype": "CRM Lead", "first_name": "Dubai", "titan_country": UAE, "mobile_no": "050 123 4567"}).insert(ignore_permissions=True)
		self.assertEqual(lead.mobile_no, "+971501234567")
		addr = frappe.get_doc({"doctype": "Address", "address_title": "Gulf Pipes", "address_line1": "JAFZA", "city": "Dubai",
			"country": UAE, "address_type": "Office"}).insert(ignore_permissions=True)
		org = frappe.get_doc({"doctype": "CRM Organization", "name": "Gulf Pipes TCC", "organization_name": "Gulf Pipes TCC", "address": addr.name})
		org.db_insert()  # CRM's own validate fetches an exchange rate from the internet
		lead2 = frappe.get_doc({"doctype": "CRM Lead", "first_name": "Org", "organization": org.name, "mobile_no": "0501234568"}).insert(ignore_permissions=True)
		self.assertEqual(lead2.mobile_no, "+971501234568")
		frappe.db.set_single_value("Titan Desk Settings", "default_country", UAE)
		lead3 = frappe.get_doc({"doctype": "CRM Lead", "first_name": "Default", "mobile_no": "050 123 4569"}).insert(ignore_permissions=True)
		self.assertEqual(lead3.mobile_no, "+971501234569")

	def test_contact_uses_address_country(self):
		addr = frappe.get_doc({"doctype": "Address", "address_title": "Contact addr", "address_line1": "Al Quoz", "city": "Dubai",
			"country": UAE, "address_type": "Office"}).insert(ignore_permissions=True)
		c = frappe.get_doc({"doctype": "Contact", "first_name": "Rashid", "address": addr.name,
			"phone_nos": [{"phone": "050 123 4570", "is_primary_mobile_no": 1}]}).insert(ignore_permissions=True)
		self.assertEqual(c.phone_nos[0].phone, "+971501234570")

	def test_send_stops_when_number_does_not_fit_country(self):
		frappe.db.set_single_value("Titan Desk Settings", "whatsapp_mode", "Simulated")
		lead = frappe.get_doc({"doctype": "CRM Lead", "first_name": "Mismatch", "mobile_no": "9876543210"}).insert(ignore_permissions=True)
		self.assertEqual(lead.mobile_no, "+919876543210")  # India by default
		desk.simulate_incoming(lead.name, "hi")
		frappe.db.set_value("CRM Lead", lead.name, {"titan_country": UAE, "mobile_no": "9876543210"})
		with self.assertRaises(frappe.ValidationError) as e:
			desk.send_reply(lead.name, "Thanks", "WhatsApp")
		self.assertIn(UAE, str(e.exception))
