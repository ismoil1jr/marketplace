"""Referal coin faqat do'st xarid qilganda (CEO, 2026-12-08).

Avval do'st havola orqali ro'yxatdan o'tishi bilan havola egasiga +5 yozilardi: do'st-tanishlarni ro'yxatdan
o'tkazib, coin yig'ib, do'kondan tekinga narsa olish mumkin edi — do'kon zararga qoladi. Endi: ro'yxatdan o'tganda
egasiga coin yo'q, tarixda «Buyurtma kutilmoqda» (+0). Do'stning buyurtmasi tasdiqlansa — menejer «Oladi» dedi yoki
do'st Click/Payme bilan to'ladi — egasiga +5, do'st boshiga bir marta. Bekor qilingan va coin bilan olingan buyurtma
hisoblanmaydi; boshqa do'kondagi buyurtma ham.
"""

from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase

from marketplace import coin
from marketplace.tests import test_coin as helpers  # faqat yordamchilar (klasslarni import qilsak — testlari ikki marta yuradi)

FRIEND = "+998900000702"


class ReferalXaridCase(UnitTestCase):
	def setUp(self):
		shops = frappe.get_all("Shop", pluck="name", limit=2)
		if not shops:
			self.skipTest("Do'kon yo'q")
		self.shop = shops[0]
		self.other_shop = shops[1] if len(shops) > 1 else None
		self.owner = helpers.make_sayt_mijozi(self.shop, "+998900000701")
		self.kod = coin.ensure_kod(self.owner)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def dost(self, phone=FRIEND, yangi=True):
		"""Havola orqali kirgan do'st (Customer + shu do'kondagi Sayt Mijozi). (sayt_mijozi, customer)"""
		m, cust = helpers.make_customer_member(self.shop, phone)
		coin.referal(self.shop, phone, yangi, self.kod)
		return m, cust

	def order(self, customer, **kw):
		return frappe._dict(
			{"name": "SO-REF-1", "docstatus": 1, "shop": self.shop, "customer": customer, "payment_method": "Naqd",
			 "payment_status": "Kutilmoqda", "mp_aloqa_natija": None, **kw}
		)

	def balans(self):
		return frappe.db.get_value("Sayt Mijozi", self.owner, "coin")

	def rows(self):
		return [(r.miqdor, r.turi) for r in frappe.get_all("Coin Harakati", {"sayt_mijozi": self.owner}, ["miqdor", "turi"],
		                                                    order_by="creation asc, name asc")]


class TestRoyxatdan(ReferalXaridCase):
	def test_registration_gives_no_coin_only_pending_row(self):
		m, _c = self.dost()
		self.assertEqual(self.balans(), 0)
		self.assertEqual(self.rows(), [(0, "Referal: kutilmoqda")])
		self.assertEqual(frappe.db.get_value("Sayt Mijozi", m, "taklif_qilgan"), self.owner)

	def test_registration_once_per_pair(self):
		self.dost()
		self.assertIsNone(coin.referal(self.shop, FRIEND, True, self.kod))
		self.assertEqual(self.rows(), [(0, "Referal: kutilmoqda")])

	def test_pending_type_is_a_doctype_option(self):
		self.assertIn("Referal: kutilmoqda", coin.TURLAR)
		self.assertEqual(frappe.get_meta("Coin Harakati").get_field("turi").options.split("\n"), list(coin.TURLAR))


class TestXarid(ReferalXaridCase):
	def test_manager_oladi_gives_5(self):
		_m, cust = self.dost()
		coin.referal_xarid(self.order(cust, mp_aloqa_natija="Oladi"))
		self.assertEqual(self.balans(), 5)
		row = frappe.get_all("Coin Harakati", {"sayt_mijozi": self.owner, "turi": "Referal"}, ["miqdor", "dost_telefon", "dost", "izoh"])
		self.assertEqual(len(row), 1)
		self.assertEqual((row[0].miqdor, row[0].dost_telefon, row[0].izoh), (5, FRIEND, "SO-REF-1"))

	def test_online_payment_gives_5(self):
		_m, cust = self.dost()
		coin.referal_xarid(self.order(cust, payment_method="Click", payment_status="To'langan"))
		self.assertEqual(self.balans(), 5)

	def test_unconfirmed_order_gives_nothing(self):
		_m, cust = self.dost()
		for natija in (None, "", "Keyinroq", "Javob bermadi", "Olmaydi"):
			coin.referal_xarid(self.order(cust, mp_aloqa_natija=natija))
		self.assertEqual(self.balans(), 0)

	def test_cancelled_order_gives_nothing(self):
		_m, cust = self.dost()
		coin.referal_xarid(self.order(cust, mp_aloqa_natija="Oladi", docstatus=2))
		coin.referal_xarid(self.order(cust, mp_aloqa_natija="Oladi", payment_status="Bekor"))
		coin.referal_xarid(self.order(cust, mp_aloqa_natija="Oladi", docstatus=0))
		self.assertEqual(self.balans(), 0)

	def test_coin_order_gives_nothing(self):
		_m, cust = self.dost()
		coin.referal_xarid(self.order(cust, payment_method="Coin", mp_aloqa_natija="Oladi"))
		self.assertEqual(self.balans(), 0)

	def test_only_first_order_counts(self):
		_m, cust = self.dost()
		coin.referal_xarid(self.order(cust, mp_aloqa_natija="Oladi"))
		coin.referal_xarid(self.order(cust, name="SO-REF-2", payment_method="Payme", payment_status="To'langan"))
		coin.referal_xarid(self.order(cust, mp_aloqa_natija="Oladi"))  # o'sha buyurtma qayta (har db_set'da on_change)
		self.assertEqual(self.balans(), 5)
		self.assertEqual(frappe.db.count("Coin Harakati", {"sayt_mijozi": self.owner, "turi": "Referal"}), 1)

	def test_known_friend_never_credited(self):
		_m, cust = self.dost(yangi=False)  # do'kon uni oldindan tanirdi — «oldin bor» (+0)
		coin.referal_xarid(self.order(cust, mp_aloqa_natija="Oladi"))
		self.assertEqual(self.balans(), 0)
		self.assertEqual(self.rows(), [(0, "Referal: oldin bor")])

	def test_customer_without_referral_ignored(self):
		_m, cust = helpers.make_customer_member(self.shop, "+998900000703")
		coin.referal_xarid(self.order(cust, mp_aloqa_natija="Oladi"))
		self.assertEqual(self.rows(), [])

	def test_order_in_other_shop_ignored(self):
		if not self.other_shop:
			self.skipTest("Ikkinchi do'kon yo'q")
		_m, cust = self.dost()
		coin.referal_xarid(self.order(cust, shop=self.other_shop, mp_aloqa_natija="Oladi"))
		self.assertEqual(self.balans(), 0)

	def test_error_never_breaks_order_flow(self):
		_m, cust = self.dost()
		with patch("marketplace.coin.harakat", side_effect=Exception("boom")), patch("frappe.log_error") as log:
			coin.referal_xarid(self.order(cust, mp_aloqa_natija="Oladi"))  # xato tashqariga chiqmaydi
		log.assert_called()
		self.assertEqual(self.balans(), 0)
		# keyingi tasdiqda (masalan to'lovda) coin baribir tushadi
		coin.referal_xarid(self.order(cust, mp_aloqa_natija="Oladi"))
		self.assertEqual(self.balans(), 5)


class TestHaqiqiyBuyurtma(ReferalXaridCase):
	"""hooks.py: Sales Order on_change — menejer natijasi va to'lov «Oladi»ni db_set bilan yozadi."""

	def test_db_set_oladi_on_real_order_credits_owner(self):
		name = frappe.db.get_value(
			"Sales Order", {"docstatus": 1, "shop": self.shop, "payment_method": ["!=", "Coin"], "payment_status": ["!=", "Bekor"]}
		)
		if not name:
			self.skipTest("Buyurtma yo'q")
		_m, cust = self.dost()
		frappe.db.set_value("Sales Order", name, {"customer": cust, "mp_aloqa_natija": None, "payment_status": "Kutilmoqda"},
		                    update_modified=False)
		so = frappe.get_doc("Sales Order", name)
		so.db_set("mp_aloqa_kanal", "Telefon", update_modified=False)  # boshqa o'zgarish — coin yo'q
		self.assertEqual(self.balans(), 0)
		so.db_set({"mp_aloqa_natija": "Oladi"}, update_modified=False)
		self.assertEqual(self.balans(), 5)


class TestSahifa(ReferalXaridCase):
	def owner_customer(self):
		cust = helpers.make_customer("+998900000701", "Havola egasi")
		frappe.db.set_value("Sayt Mijozi", self.owner, "customer", cust, update_modified=False)
		return cust

	def test_stats_pending_then_bought(self):
		cust = self.owner_customer()
		_m, fc = self.dost()
		s = coin.sahifa(cust, self.shop)
		self.assertEqual((s["taklif_soni"], s["xarid_soni"], s["referal_coin"]), (1, 0, 0))
		self.assertTrue(s["tarix"][0]["kutilmoqda"])
		coin.referal_xarid(self.order(fc, mp_aloqa_natija="Oladi"))
		s = coin.sahifa(cust, self.shop)
		self.assertEqual((s["taklif_soni"], s["xarid_soni"], s["referal_coin"]), (1, 1, 5))
		self.assertEqual([(r["turi"], r["miqdor"]) for r in s["tarix"]], [("Referal", 5), ("Referal: kutilmoqda", 0)])
		self.assertFalse(s["tarix"][1]["kutilmoqda"])

	def test_rendered_rows(self):
		row = lambda **h: frappe.render_template(
			'{% from "marketplace/templates/storefront/macros.html" import coin_tarix_row %}{{ coin_tarix_row(h) }}',
			{"h": {"sana": "01.01.2026", "izoh": "", "telefon": "+998 90 *** ** 02", **h}},
		)
		self.assertIn("Buyurtma kutilmoqda", row(miqdor=0, turi="Referal: kutilmoqda", kutilmoqda=True))
		self.assertIn("Ro‘yxatdan o‘tdi", row(miqdor=0, turi="Referal: kutilmoqda", kutilmoqda=False))
		bought = row(miqdor=5, turi="Referal")
		self.assertIn("Xarid qildi", bought)
		self.assertIn("+5", bought)

	def test_copy_says_coin_comes_after_purchase(self):
		from pathlib import Path

		app = Path(__file__).resolve().parents[1]
		html = (app / "www/storefront/coin.html").read_text() + (app / "templates/storefront/macros.html").read_text()
		self.assertNotIn("har bir yangi do‘st uchun", html)
		self.assertIn("xarid qilgan har bir do‘st uchun", html)
		self.assertIn("Xarid qilganlar", html)
