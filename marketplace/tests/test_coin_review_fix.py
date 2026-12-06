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


class CoinHolatCase(UnitTestCase):
	"""I2: buyurtma bog'langan Coin Buyurtma'da «Bajarildi» faqat buyurtma yetkazilganda (orders.coin_order_sync) —
	qo'lda emas; yetkazish (Delivery Note) bekor qilinsa — yana «Yangi»; «topshirilgan»mi — buyurtmaning o'zidan."""

	def setUp(self):
		shops = frappe.get_all("Shop", filters={"warehouse": ["is", "set"]}, pluck="name", order_by="creation", limit=1)
		if not shops:
			self.skipTest("Ombori bor do'kon yo'q")
		self.shop = shops[0]
		self.patches = [patch("marketplace.sotuv.murojaat._notify"), patch("marketplace.orders._notify_coin_order")]
		for p in self.patches:
			p.start()

	def tearDown(self):
		for p in self.patches:
			p.stop()
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def _buy(self, phone):
		from marketplace import coin
		from marketplace.tests.test_coin import make_customer_member

		m, cust = make_customer_member(self.shop, phone, coin=30)
		r = coin.sotib_ol(cust, self.shop, make_coin_tovar(self.shop, coin=30))
		return m, r["buyurtma"], r["order"]

	def _seller(self):
		from marketplace.tests.test_coin_order import make_user

		email = "t4.i2.ega@example.com"
		if frappe.db.exists("Shop Member", {"parent": self.shop, "user": email}):
			return email
		return make_user(self.shop, email, "Shop Seller", "Ega")

	def _refunds(self, m):
		return frappe.db.count("Coin Harakati", {"sayt_mijozi": m, "turi": "Qaytarildi"})

	def _set_holat(self, cb, holat):
		doc = frappe.get_doc("Coin Buyurtma", cb)
		doc.holat = holat
		doc.save()

	def test_shop_user_cannot_set_bajarildi_by_hand(self):
		from marketplace import seller_desk

		_m, cb, so = self._buy("+998900000861")
		frappe.set_user(self._seller())
		with self.assertRaisesRegex(frappe.ValidationError, "Holat buyurtma yetkazilganda avtomatik o‘zgaradi"):
			self._set_holat(cb, "Bajarildi")
		frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value("Coin Buyurtma", cb, "holat"), "Yangi")
		# Yetkazilgandan keyin — «Bajarildi» o'zi; qo'lda «Yangi»ga ham qaytarilmaydi
		seller_desk.mark_delivered(so)
		self.assertEqual(frappe.db.get_value("Coin Buyurtma", cb, "holat"), "Bajarildi")
		frappe.set_user(self._seller())
		with self.assertRaisesRegex(frappe.ValidationError, "Holat buyurtma yetkazilganda avtomatik o‘zgaradi"):
			self._set_holat(cb, "Yangi")

	def test_shop_user_can_cancel_undelivered_order_marked_bajarildi_earlier(self):
		"""Eski yozuv: «Bajarildi» qo'lda qo'yilgan, buyurtma esa yetkazilmagan — do'kon xodimi bekor qila oladi."""
		m, cb, so = self._buy("+998900000862")
		frappe.db.set_value("Coin Buyurtma", cb, "holat", "Bajarildi", update_modified=False)
		frappe.set_user(self._seller())
		self._set_holat(cb, "Bekor")
		frappe.set_user("Administrator")
		self.assertEqual(self._refunds(m), 1)
		self.assertEqual(frappe.db.get_value("Sales Order", so, "docstatus"), 2)

	def test_cancelled_delivery_returns_coin_buyurtma_to_yangi(self):
		from marketplace import seller_desk

		m, cb, so = self._buy("+998900000863")
		dn = seller_desk.mark_delivered(so)
		self.assertEqual(frappe.db.get_value("Coin Buyurtma", cb, "holat"), "Bajarildi")
		frappe.get_doc("Delivery Note", dn).cancel()
		self.assertEqual(frappe.db.get_value("Coin Buyurtma", cb, "holat"), "Yangi")
		# Endi topshirilmagan — do'kon xodimi bekor qila oladi
		frappe.set_user(self._seller())
		self._set_holat(cb, "Bekor")
		frappe.set_user("Administrator")
		self.assertEqual(self._refunds(m), 1)

	def test_delivered_order_still_admin_only_cancel(self):
		from marketplace import seller_desk

		m, cb, so = self._buy("+998900000864")
		seller_desk.mark_delivered(so)
		frappe.set_user(self._seller())
		with self.assertRaises(frappe.PermissionError):
			self._set_holat(cb, "Bekor")
		frappe.set_user("Administrator")
		self.assertEqual(self._refunds(m), 0)
		self._set_holat(cb, "Bekor")
		self.assertEqual(self._refunds(m), 1)
