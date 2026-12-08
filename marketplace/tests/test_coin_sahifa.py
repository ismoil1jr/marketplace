"""Coin sahifasi (mobil): referal statistikasi (`referal_coin`), har doim ko'rinadigan statistika qatori, matndagi ‘ belgisi,
coin buyurtmasi qatori (order_row), texnik coin tovari sharhga kirmaydi."""
import re
from pathlib import Path

import frappe
from frappe.tests import UnitTestCase
from frappe.utils import now_datetime

from marketplace import coin, orders, sharh
from marketplace.tests import test_coin
from marketplace.tests.test_coin import make_customer_member, make_coin_tovar
from marketplace.tests.test_sharh import delivered_order, make_items

APP = Path(__file__).resolve().parents[1]
MACROS = '{% from "marketplace/templates/storefront/macros.html" import coin_stats, order_row %}'


class CoinSahifaCase(UnitTestCase):
	setUp = test_coin.CoinCase.setUp
	tearDown = test_coin.CoinCase.tearDown

	def test_referal_coin_counts_only_positive_referal(self):
		owner, cust = make_customer_member(self.shop, "+998900000611", coin=0)
		coin.harakat(owner, 5, "Referal", dost_telefon="+998900000612")
		coin.harakat(owner, 5, "Referal", dost_telefon="+998900000613")
		coin.harakat(owner, 0, "Referal: oldin bor", dost_telefon="+998900000614")
		coin.harakat(owner, -4, "Xarid")
		coin.harakat(owner, 4, "Qaytarildi")
		coin.harakat(owner, 7, "Admin")
		s = coin.sahifa(cust, self.shop)
		self.assertEqual(s["referal_coin"], 10)
		self.assertEqual((s["taklif_soni"], s["xarid_soni"]), (3, 2))

	def test_referal_coin_zero_without_history_or_member(self):
		cust = test_coin.make_customer("+998900000615", "Yo'q")
		self.assertEqual(coin.sahifa(cust, self.shop)["referal_coin"], 0)
		owner, cust2 = make_customer_member(self.shop, "+998900000616", coin=3)
		self.assertEqual(coin.sahifa(cust2, self.shop)["referal_coin"], 0)

	def test_stats_row_shows_zeros_for_fresh_customer(self):
		owner, cust = make_customer_member(self.shop, "+998900000617", coin=0)
		s = coin.sahifa(cust, self.shop)
		out = frappe.render_template(MACROS + "{{ coin_stats(s) }}", {"s": s})
		for label in ("Taklif qilganlar", "Xarid qilganlar", "Topilgan coin"):
			self.assertIn(label, out)
		self.assertEqual(len(re.findall(r'class="cn-stat"', out)), 3)
		self.assertEqual(re.findall(r"<b[^>]*>(\d+)</b>", out), ["0", "0", "0"])

	def test_stats_row_shows_numbers(self):
		owner, cust = make_customer_member(self.shop, "+998900000618", coin=0)
		coin.harakat(owner, 5, "Referal", dost_telefon="+998900000619")
		coin.harakat(owner, 0, "Referal: oldin bor", dost_telefon="+998900000620")
		out = frappe.render_template(MACROS + "{{ coin_stats(s) }}", {"s": coin.sahifa(cust, self.shop)})
		self.assertEqual(re.findall(r"<b[^>]*>(\d+)</b>", out), ["2", "1", "5"])

	def test_tarix_row_marks_new_vs_existing(self):
		row = lambda **h: frappe.render_template(
			'{% from "marketplace/templates/storefront/macros.html" import coin_tarix_row %}{{ coin_tarix_row(h) }}',
			{"h": {"sana": "01.01.2026", "izoh": "", "telefon": "+998 90 *** ** 11", **h}},
		)
		new = row(miqdor=5, turi="Referal")
		self.assertIn("Xarid qildi", new)
		self.assertIn("+5", new)
		old = row(miqdor=0, turi="Referal: oldin bor")
		self.assertIn("Oldin ro‘yxatdan o‘tgan", old)
		self.assertIn("+0", old)

	def test_intro_card_outside_hero_with_close(self):
		html = (APP / "www/storefront/coin.html").read_text()
		intro, hero = html.index('class="cn-intro"'), html.index('class="cn-hero"')
		self.assertLess(intro, hero)
		hero_html = html[hero : html.index('class="pf-tabs"')]
		self.assertNotIn("cn-steps", hero_html)
		self.assertNotIn("<details", hero_html)
		block = html[intro:hero]
		self.assertIn("Coin qanday ishlaydi?", block)
		self.assertIn('aria-label="Yopish"', block)
		self.assertIn("data-coin-intro-close", block)
		self.assertEqual(block.count("<li>"), 3)

	def test_coin_copy_uses_typographic_apostrophe(self):
		"""coin sahifasi va coin makrolarida to'g'ri apostrof (') yo'q: o'zbekcha so'z ichida faqat ‘ (U+2018)."""
		html = (APP / "www/storefront/coin.html").read_text()
		macros = (APP / "templates/storefront/macros.html").read_text()
		start = macros.index("{% macro coin_tovar_card")
		coin_macros = macros[start : macros.index("{% macro coin_card")] + macros[macros.index("{% macro coin_card") :][:900]
		for text in (html, coin_macros):
			bad = re.findall(r"[A-Za-z]'[A-Za-z]", re.sub(r"\{[{%#].*?[}%#]\}", "", text, flags=re.S))
			self.assertEqual(bad, [])


class CoinOrderRowCase(UnitTestCase):
	def test_order_row_coin_case(self):
		o = {"name": "SAL-ORD-1", "date": "01.01.2026", "count": 1, "grand_total": 0, "state": "coin", "state_label": "Coin bilan olingan",
			"payment_method": "Coin", "payment_status": "To'langan", "docstatus": 1, "coin_miqdor": 30}
		out = frappe.render_template(MACROS + "{{ order_row(o, '/s/x') }}", {"o": o})
		self.assertIn("30 coin", out)
		self.assertNotIn("so‘m", out)
		self.assertNotIn("sf-pdf", out)
		self.assertIn("sf-status--coin", out)
		self.assertIn("/s/x/buyurtma/SAL-ORD-1", out)

	def test_order_row_normal_unchanged(self):
		o = {"name": "SAL-ORD-2", "date": "01.01.2026", "count": 2, "grand_total": 5000, "state": "paid", "state_label": "To‘langan",
			"payment_method": "Click", "payment_status": "To'langan", "docstatus": 1}
		out = frappe.render_template(MACROS + "{{ order_row(o, '/s/x') }}", {"o": o})
		self.assertIn("so‘m", out)
		self.assertIn("sf-pdf", out)

	def test_orders_page_has_no_local_coin_macro(self):
		self.assertNotIn("macro coin_row", (APP / "www/storefront/orders.html").read_text())


class CoinItemSharhCase(UnitTestCase):
	def setUp(self):
		shops = frappe.get_all("Shop", pluck="name", limit=1)
		if not shops:
			self.skipTest("Do'kon yo'q")
		self.shop = shops[0]

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_technical_coin_item_never_reviewable(self):
		from marketplace.tests.test_sharh import make_customer

		real = make_items(self.shop, 1)[0]
		cust = make_customer("Coin sharh mijoz")
		coin_item = frappe.db.get_value("Coin Tovar", make_coin_tovar(self.shop, coin=5), "item")  # sovg'aning ombor tovari
		o1 = delivered_order(self.shop, cust, coin_item, payment_method="Coin")
		o2 = delivered_order(self.shop, cust, real)
		items = [r["item"] for r in sharh.baholanmagan(cust, self.shop)]
		self.assertNotIn(coin_item, items)
		self.assertIn(real, items)
		with self.assertRaises(frappe.ValidationError):
			sharh.yozish(cust, self.shop, coin_item, 5, "yaxshi")
		self.assertEqual(frappe.db.count("Tovar Sharhi", {"item": coin_item}), 0)
		self.assertNotIn(coin_item, sharh.reytinglar(self.shop))

	def test_item_flagged_coin_excluded_even_if_payment_method_differs(self):
		from marketplace.tests.test_sharh import make_customer

		cust = make_customer("Coin sharh mijoz 2")
		coin_item = frappe.db.get_value("Coin Tovar", make_coin_tovar(self.shop, coin=5), "item")  # sovg'aning ombor tovari
		delivered_order(self.shop, cust, coin_item)
		self.assertEqual([r for r in sharh.baholanmagan(cust, self.shop) if r["item"] == coin_item], [])


class MandatoryMustCodesCase(UnitTestCase):
	"""get_cart `mandatory.must_codes`: savatdagi qaysi qatorlar majburiy tovarni «ushlab turibdi» (M7: o'chirish oynasida
	«To'lovga o'tish» darhol yopilishi uchun) — variant qatori ham shablon bo'yicha."""

	def setUp(self):
		shops = frappe.get_all("Shop", pluck="name", limit=1)
		if not shops:
			self.skipTest("Do'kon yo'q")
		self.shop = frappe.get_doc("Shop", shops[0])

	def tearDown(self):
		frappe.db.rollback()

	def _status(self, mandatory, codes, bought=None):
		from unittest.mock import patch

		catalog = {"items": [{"code": c, "name": c, "stock_qty": None} for c in mandatory]}
		with patch("marketplace.orders.mandatory_items", return_value=list(mandatory)), patch(
			"marketplace.orders.mandatory_bought", return_value=bought or {}
		), patch("marketplace.storefront.get_catalog", return_value=catalog):
			return orders.mandatory_status(self.shop, frappe._dict(phone="+998900000699"), codes)

	def test_must_codes_maps_cart_line_to_mandatory_template(self):
		tmpl, other = make_items(self.shop.name, 2)
		st = self._status([tmpl], [tmpl, other])
		self.assertFalse(st["required"])
		self.assertEqual(st["must_codes"], {tmpl: tmpl})

	def test_must_codes_variant_line_maps_to_template(self):
		tmpl, var = make_items(self.shop.name, 2)
		frappe.db.set_value("Item", var, "variant_of", tmpl, update_modified=False)
		st = self._status([tmpl], [var])
		self.assertEqual(st["must_codes"], {var: tmpl})

	def test_must_codes_empty_when_already_bought_or_not_in_cart(self):
		tmpl, other = make_items(self.shop.name, 2)
		self.assertEqual(self._status([tmpl], [tmpl], bought={tmpl: "SO-1"})["must_codes"], {})
		st = self._status([tmpl], [other])
		self.assertTrue(st["required"])
		self.assertEqual(st["must_codes"], {})
