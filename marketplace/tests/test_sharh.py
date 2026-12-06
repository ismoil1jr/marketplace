from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase

from marketplace import permissions


class SharhCase(UnitTestCase):
	"""Tovar sharhi: baho 1..5, do'kon javobi muallifi va vaqti, har do'konga alohida ko'rinish."""

	def setUp(self):
		shops = frappe.get_all("Shop", pluck="name", limit=2)
		if not shops:
			self.skipTest("Do'kon yo'q")
		self.shop = shops[0]
		self.item = frappe.db.get_value("Item", {"shop": self.shop}, "name") or make_item(self.shop)
		self.customer = make_customer("Sharh sinov mijozi")

	def tearDown(self):
		frappe.db.rollback()

	def test_baho_must_be_1_to_5(self):
		for bad in (0, 6):
			with self.assertRaises(frappe.ValidationError):
				make_review(self.shop, self.customer, self.item, baho=bad)

	def test_javob_sets_author_and_time(self):
		doc = make_review(self.shop, self.customer, self.item, baho=5)
		doc.javob = "Rahmat!"
		doc.save(ignore_permissions=True)
		self.assertEqual(doc.javob_bergan, frappe.session.user)
		self.assertTrue(doc.javob_vaqti)

	def test_permission_query_is_shop_scoped(self):
		with patch("marketplace.permissions.get_user_shop", return_value=self.shop), patch(
			"marketplace.permissions._no_shop_access", return_value=False
		):
			self.assertIn(frappe.db.escape(self.shop), permissions.tovar_sharhi_query("x@y.uz"))


def make_review(shop, customer, item, baho=5, matn="Yaxshi tovar"):
	return frappe.get_doc(
		{
			"doctype": "Tovar Sharhi",
			"shop": shop,
			"item": item,
			"customer": customer,
			"mijoz_ismi": "Sinov",
			"baho": baho,
			"matn": matn,
		}
	).insert(ignore_permissions=True)


def make_customer(name):
	return (
		frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": name,
				"customer_type": "Individual",
				"customer_group": frappe.db.get_single_value("Selling Settings", "customer_group") or "Individual",
				"territory": frappe.db.get_single_value("Selling Settings", "territory") or "Uzbekistan",
			}
		)
		.insert(ignore_permissions=True)
		.name
	)


def make_item(shop):
	"""Do'konda tovar bo'lmasa — minimal qator (tearDown'da rollback)."""
	doc = frappe.get_doc(
		{
			"doctype": "Item",
			"item_code": "SHARH-SINOV",
			"item_name": "Sharh sinov tovari",
			"item_group": frappe.db.get_value("Item Group", {"is_group": 0}, "name"),
			"stock_uom": frappe.db.get_value("UOM", {}, "name"),
			"shop": shop,
		}
	)
	doc.db_insert()
	return doc.name
