"""Yakuniy ko'rik tuzatishlari (coin): I1 — coin tovarlari umumiy kategoriyada emas (har do'konning yashirin
«Coin sovg‘alari» kategoriyasi), I2 — bog'langan buyurtmada «Bajarildi» faqat yetkazishdan, va mayda tuzatishlar."""

from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase

from marketplace import coin_ombor, setup
from marketplace.tests.test_coin import make_coin_tovar


def make_group(name, shop=None):
	"""Umumiy (do'konsiz) oxirgi kategoriya; shop berilsa — keyin migratsiya biriktirgandek yoziladi."""
	if not frappe.db.exists("Item Group", name):
		root = frappe.db.get_value("Item Group", {"lft": 1}, "name")
		frappe.get_doc(
			{"doctype": "Item Group", "item_group_name": name, "parent_item_group": root, "is_group": 0}
		).insert(ignore_permissions=True)
	if shop:
		frappe.db.set_value("Item Group", name, "shop", shop, update_modified=False)
	return name


def make_item(code, group, shop, coin_sovga=0):
	return frappe.get_doc(
		{
			"doctype": "Item", "item_code": code, "item_name": code, "item_group": group, "shop": shop,
			"stock_uom": frappe.db.get_single_value("Stock Settings", "stock_uom") or "Nos", "is_stock_item": 0,
			"include_item_in_manufacturing": 0, "is_published": 0, "mp_coin_sovga": coin_sovga,
		}
	).insert(ignore_permissions=True).name


class CoinGuruhCase(UnitTestCase):
	"""I1: ikki do'kon — har birining coin tovarlari o'z yashirin kategoriyasida; umumiy kategoriya do'konga
	biriktirilmaydi, eskilari patch bilan tuzatiladi."""

	def setUp(self):
		shops = frappe.get_all("Shop", filters={"warehouse": ["is", "set"]}, pluck="name", order_by="creation", limit=2)
		if len(shops) < 2:
			self.skipTest("Ombori bor ikki do'kon kerak")
		self.a, self.b = shops

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_each_shop_gets_own_hidden_coin_group(self):
		ta = frappe.get_doc("Coin Tovar", make_coin_tovar(self.a, coin=5, soni=0))
		tb = frappe.get_doc("Coin Tovar", make_coin_tovar(self.b, coin=5, soni=0))
		ga, gb = (frappe.db.get_value("Item", t.item, "item_group") for t in (ta, tb))
		self.assertNotEqual(ga, gb)
		for group, shop in ((ga, self.a), (gb, self.b)):
			self.assertEqual(frappe.db.get_value("Item Group", group, ["shop", "mp_coin_guruh", "is_group"]), (shop, 1, 0))
		self.assertNotEqual(ga, "Services")

	def test_assign_item_groups_skips_coin_items(self):
		group = make_group("T4 I1 umumiy")
		make_item("t4-i1-eski-coin-a", group, self.a, coin_sovga=1)
		real_group = make_group("T4 I1 haqiqiy")
		make_item("t4-i1-haqiqiy-a", real_group, self.a)
		setup.assign_item_groups_to_shops()
		self.assertFalse(frappe.db.get_value("Item Group", group, "shop"))
		self.assertEqual(frappe.db.get_value("Item Group", real_group, "shop"), self.a)

	def test_patch_moves_coin_items_and_frees_global_group(self):
		from marketplace.patches import coin_guruh_tuzatish

		# Eski holat: umumiy kategoriyada ikki do'konning texnik coin tovari, kategoriya A'ga biriktirilib qolgan
		services = make_group("T4 I1 Services", shop=self.a)
		old_a = make_item("t4-i1-texnik-a", services, self.a, coin_sovga=1)
		old_b = make_item("t4-i1-texnik-b", services, self.b, coin_sovga=1)
		# Haqiqiy tovari bor kategoriya: coin tovari ko'chadi, kategoriya va haqiqiy tovar o'zgarmaydi
		mixed = make_group("T4 I1 aralash", shop=self.a)
		old_mixed = make_item("t4-i1-texnik-a2", mixed, self.a, coin_sovga=1)
		real = make_item("t4-i1-haqiqiy-a2", mixed, self.a)

		coin_guruh_tuzatish.execute()

		for code, shop in ((old_a, self.a), (old_b, self.b), (old_mixed, self.a)):
			self.assertEqual(frappe.db.get_value("Item", code, "item_group"), coin_ombor.coin_group(shop))
		self.assertFalse(frappe.db.get_value("Item Group", services, "shop"))
		self.assertEqual(frappe.db.get_value("Item Group", mixed, "shop"), self.a)
		self.assertEqual(frappe.db.get_value("Item", real, "item_group"), mixed)

		# Takror — hech narsa o'zgarmaydi
		before = frappe.get_all("Item", filters={"mp_coin_sovga": 1}, fields=["name", "item_group"], order_by="name")
		coin_guruh_tuzatish.execute()
		self.assertEqual(frappe.get_all("Item", filters={"mp_coin_sovga": 1}, fields=["name", "item_group"], order_by="name"), before)
		self.assertEqual(frappe.db.get_value("Item Group", mixed, "shop"), self.a)
		from pathlib import Path

		patches = (Path(__file__).resolve().parents[1] / "patches.txt").read_text()
		self.assertIn("marketplace.patches.coin_guruh_tuzatish", patches)

	def test_ordinary_item_cannot_use_coin_group(self):
		group = coin_ombor.coin_group(self.a)
		with self.assertRaisesRegex(frappe.ValidationError, "coin sovg‘alari uchun"):
			make_item("t4-i1-oddiy-coin-guruhda", group, self.a)
