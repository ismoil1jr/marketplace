from unittest.mock import MagicMock, patch

import frappe
from frappe.tests import UnitTestCase
from frappe.utils import now_datetime

from marketplace import coin, phone_login, tg_login
from marketplace.tests.test_phone_login import PhoneLoginCase, make_customer


def make_sayt_mijozi(shop, phone):
	return frappe.get_doc(
		{"doctype": "Sayt Mijozi", "shop": shop, "phone": phone, "full_name": "Coin sinov"}
	).insert(ignore_permissions=True).name


def make_customer_member(shop, phone, coin=0):
	"""Customer + shu do'kondagi Sayt Mijozi (balans «Admin» harakati bilan). (sayt_mijozi, customer)."""
	customer = make_customer(phone, "Coin mijoz " + phone[-4:])
	m = frappe.get_doc(
		{"doctype": "Sayt Mijozi", "shop": shop, "phone": phone, "customer": customer, "full_name": "Coin mijoz"}
	).insert(ignore_permissions=True).name
	if coin:
		from marketplace import coin as coin_mod

		coin_mod.harakat(m, coin, "Admin")
	return m, customer


def make_coin_tovar(shop, coin, faol=1, soni=3):
	"""Coin Tovar (o'z ombor tovari bilan); soni > 0 va do'konda ombor bo'lsa — shuncha dona kirim (mijoz olishi uchun)."""
	doc = frappe.get_doc(
		{"doctype": "Coin Tovar", "shop": shop, "nomi": "Sinov sovg'a", "rasm": "/files/test.png", "coin": coin, "faol": faol}
	).insert(ignore_permissions=True)
	if soni and frappe.db.get_value("Shop", shop, "warehouse"):
		from marketplace.coin_ombor import kirim_qil

		kirim_qil(doc, soni)
	return doc.name


class CoinCase(UnitTestCase):
	"""Coin hisobi: harakat() qulflaydi va tarixga yozadi; qo'lda o'zgartirish «Admin» qatori; ichki saqlash coin'ga tegmaydi."""

	def setUp(self):
		shops = frappe.get_all("Shop", pluck="name", limit=2)
		if not shops:
			self.skipTest("Do'kon yo'q")
		self.shop = shops[0]
		self.other_shop = shops[1] if len(shops) > 1 else None

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_harakat_updates_balance_and_ledger(self):
		m = make_sayt_mijozi(self.shop, "+998900000101")
		coin.harakat(m, 5, "Referal", dost_telefon="+998900000102")
		coin.harakat(m, -3, "Xarid")
		self.assertEqual(frappe.db.get_value("Sayt Mijozi", m, "coin"), 2)
		rows = frappe.get_all("Coin Harakati", {"sayt_mijozi": m}, ["miqdor", "qoldiq"], order_by="creation asc")
		self.assertEqual([(r.miqdor, r.qoldiq) for r in rows], [(5, 5), (-3, 2)])

	def test_harakat_never_negative(self):
		m = make_sayt_mijozi(self.shop, "+998900000103")
		with self.assertRaises(frappe.ValidationError):
			coin.harakat(m, -1, "Xarid")
		self.assertEqual(frappe.db.get_value("Sayt Mijozi", m, "coin"), 0)

	def test_harakat_rejects_bad_turi_and_extra(self):
		m = make_sayt_mijozi(self.shop, "+998900000107")
		with self.assertRaises(frappe.ValidationError):
			coin.harakat(m, 1, "Boshqa")
		with self.assertRaises(frappe.ValidationError):
			coin.harakat(m, 1, "Referal", shop="X")

	def test_all_turlar_accepted(self):
		m = make_sayt_mijozi(self.shop, "+998900000111")
		for t in ("Referal", "Referal: oldin bor", "Referal: kutilmoqda", "Xarid", "Qaytarildi", "Admin"):
			coin.harakat(m, 0, t)
		self.assertEqual(frappe.db.count("Coin Harakati", {"sayt_mijozi": m}), 6)
		self.assertEqual(
			frappe.get_meta("Coin Harakati").get_field("turi").options.split("\n"), list(coin.TURLAR)
		)

	def test_admin_edit_writes_ledger(self):
		m = make_sayt_mijozi(self.shop, "+998900000104")
		doc = frappe.get_doc("Sayt Mijozi", m)
		doc.coin = 12
		doc.save(ignore_permissions=True)
		row = frappe.get_all("Coin Harakati", {"sayt_mijozi": m}, ["miqdor", "turi", "izoh", "qoldiq"])[0]
		self.assertEqual((row.miqdor, row.turi, row.qoldiq), (12, "Admin", 12))
		self.assertIn(frappe.session.user, row.izoh)

	def test_admin_cannot_set_negative(self):
		doc = frappe.get_doc("Sayt Mijozi", make_sayt_mijozi(self.shop, "+998900000105"))
		doc.coin = -1
		with self.assertRaises(frappe.ValidationError):
			doc.save(ignore_permissions=True)

	def test_ensure_kod_is_stable_and_valid(self):
		m = make_sayt_mijozi(self.shop, "+998900000106")
		k = coin.ensure_kod(m)
		self.assertRegex(k, r"^[ABCDEFGHJKLMNPQRSTUVWXYZ23456789]{8}$")
		self.assertEqual(coin.ensure_kod(m), k)

	def test_mask_phone(self):
		self.assertEqual(coin.mask_phone("+998901234567"), "+998 90 *** ** 67")

	def test_internal_save_keeps_concurrent_balance(self):
		m = make_sayt_mijozi(self.shop, "+998900000108")
		doc = frappe.get_doc("Sayt Mijozi", m)
		coin.harakat(m, 5, "Referal")
		tg_login._save_listed(doc)  # eskirgan nusxa (coin=0)
		self.assertEqual(frappe.db.get_value("Sayt Mijozi", m, "coin"), 5)
		self.assertFalse(frappe.get_all("Coin Harakati", {"sayt_mijozi": m, "turi": "Admin"}))

	def test_ledger_row_is_immutable(self):
		m = make_sayt_mijozi(self.shop, "+998900000109")
		row = frappe.get_doc("Coin Harakati", coin.harakat(m, 5, "Referal"))
		row.izoh = "o'zgardi"
		with self.assertRaises(frappe.PermissionError):
			row.save(ignore_permissions=True)

	def _seller(self):
		email = "coin.sotuvchi@example.com"
		user = frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": "Coin", "send_welcome_email": 0}
		).insert(ignore_permissions=True)
		# Rolni User validatsiyasi o'tkazmaydi (do'konga biriktirish orqali beriladi) — to'g'ridan-to'g'ri
		frappe.get_doc(
			{"doctype": "Has Role", "parent": email, "parenttype": "User", "parentfield": "roles", "role": "Shop Seller"}
		).insert(ignore_permissions=True)
		frappe.clear_cache(user=email)
		frappe.get_doc(
			{
				"doctype": "Shop Member", "parent": self.shop, "parenttype": "Shop", "parentfield": "members",
				"user": email, "role": "Xodim",
			}
		).insert(ignore_permissions=True)
		return email

	def test_seller_can_change_only_coin(self):
		m = make_sayt_mijozi(self.shop, "+998900000110")
		email = self._seller()
		frappe.set_user(email)
		doc = frappe.get_doc("Sayt Mijozi", m)
		doc.phone = "+998900000199"
		with self.assertRaises(frappe.PermissionError):
			doc.save()
		doc = frappe.get_doc("Sayt Mijozi", m)
		doc.coin = 7
		doc.save()
		self.assertEqual(frappe.db.get_value("Sayt Mijozi", m, "coin"), 7)
		row = frappe.get_all("Coin Harakati", {"sayt_mijozi": m}, ["miqdor", "izoh"])[0]
		self.assertEqual(row.miqdor, 7)
		self.assertIn(email, row.izoh)


def past_order(shop, phone=None, customer=None, docstatus=1):
	"""Do'konda oldingi buyurtma (db_insert — ERPNext tekshiruvisiz; tearDown'da rollback)."""
	vals = {
		"doctype": "Sales Order", "name": frappe.generate_hash(length=10), "shop": shop,
		"customer": customer or "Sinov", "customer_phone": phone, "docstatus": docstatus,
		"transaction_date": frappe.utils.today(), "creation": now_datetime(), "modified": now_datetime(),
		"owner": "Administrator", "modified_by": "Administrator",
	}
	frappe.get_doc(vals).db_insert()


class ReferalCase(CoinCase):
	"""Referal (ro'yxatdan o'tish): yangi do'st — «kutilmoqda» (+0, coin xariddan keyin — test_referal_xarid), bazada bor +0,
	o'zi taklif qilish va boshqa do'kon kodi e'tiborsiz."""

	def test_new_friend_is_pending_without_coin(self):
		owner = make_sayt_mijozi(self.shop, "+998900000201"); kod = coin.ensure_kod(owner)
		self.assertTrue(coin.yangi_mijozmi(self.shop, "+998900000202"))
		friend = make_sayt_mijozi(self.shop, "+998900000202")
		coin.referal(self.shop, "+998900000202", True, kod)
		self.assertEqual(frappe.db.get_value("Sayt Mijozi", owner, "coin"), 0)
		self.assertEqual(frappe.db.get_value("Coin Harakati", {"sayt_mijozi": owner}, "turi"), "Referal: kutilmoqda")
		self.assertEqual(frappe.db.get_value("Sayt Mijozi", friend, "taklif_qilgan"), owner)
		self.assertEqual(frappe.db.get_value("Sayt Mijozi", friend, "coin"), 0)

	def test_known_friend_gives_0_row(self):
		owner = make_sayt_mijozi(self.shop, "+998900000203"); kod = coin.ensure_kod(owner)
		make_sayt_mijozi(self.shop, "+998900000204")
		self.assertFalse(coin.yangi_mijozmi(self.shop, "+998900000204"))
		coin.referal(self.shop, "+998900000204", False, kod)
		rows = frappe.get_all("Coin Harakati", {"sayt_mijozi": owner}, ["miqdor", "turi"])
		self.assertEqual([(r.miqdor, r.turi) for r in rows], [(0, "Referal: oldin bor")])

	def test_friend_with_past_order_is_known(self):
		past_order(self.shop, "+998 90 000 02 05")
		self.assertFalse(coin.yangi_mijozmi(self.shop, "+998900000205"))

	def test_draft_order_does_not_count(self):
		past_order(self.shop, "+998 90 000 02 15", docstatus=0)
		self.assertTrue(coin.yangi_mijozmi(self.shop, "+998900000215"))

	def test_customer_mp_phone_order_is_known(self):
		cust = frappe.db.get_value("Customer", {}, "name")
		if not cust:
			self.skipTest("Customer yo'q")
		old = frappe.db.get_value("Customer", cust, "mp_phone")
		frappe.db.set_value("Customer", cust, "mp_phone", "+998900000216", update_modified=False)
		past_order(self.shop, None, customer=cust)
		self.assertFalse(coin.yangi_mijozmi(self.shop, "+998900000216"))
		if self.other_shop:
			self.assertTrue(coin.yangi_mijozmi(self.other_shop, "+998900000216"))

	def test_member_of_other_shop_is_new_here(self):
		if not self.other_shop:
			self.skipTest("Ikkinchi do'kon yo'q")
		make_sayt_mijozi(self.other_shop, "+998900000206")
		self.assertTrue(coin.yangi_mijozmi(self.shop, "+998900000206"))

	def test_self_referral_ignored(self):
		owner = make_sayt_mijozi(self.shop, "+998900000207")
		self.assertIsNone(coin.referal(self.shop, "+998900000207", False, coin.ensure_kod(owner)))

	def test_code_from_other_shop_ignored(self):
		if not self.other_shop:
			self.skipTest("Ikkinchi do'kon yo'q")
		owner = make_sayt_mijozi(self.other_shop, "+998900000208")
		self.assertIsNone(coin.referal(self.shop, "+998900000209", True, coin.ensure_kod(owner)))
		self.assertEqual(frappe.db.get_value("Sayt Mijozi", owner, "coin"), 0)

	def test_once_per_pair(self):
		owner = make_sayt_mijozi(self.shop, "+998900000210"); kod = coin.ensure_kod(owner)
		make_sayt_mijozi(self.shop, "+998900000211")
		coin.referal(self.shop, "+998900000211", True, kod)
		self.assertIsNone(coin.referal(self.shop, "+998900000211", True, kod))
		self.assertEqual(frappe.db.count("Coin Harakati", {"sayt_mijozi": owner}), 1)

	def test_ref_cookie_only_for_valid_code(self):
		old = frappe.local.cookie_manager if hasattr(frappe.local, "cookie_manager") else None
		frappe.local.cookie_manager = MagicMock()
		try:
			for bad in ("<script>", "A" * 200, "abcdefgh", ""):
				frappe.form_dict.ref = bad; coin.remember_ref()
			frappe.local.cookie_manager.set_cookie.assert_not_called()
			frappe.form_dict.ref = "ABCD2345"; coin.remember_ref()
			self.assertEqual(frappe.local.cookie_manager.set_cookie.call_args.args[:2], ("mp_ref", "ABCD2345"))
		finally:
			frappe.form_dict.pop("ref", None)
			frappe.local.cookie_manager = old

	def test_havola(self):
		owner = make_sayt_mijozi(self.shop, "+998900000217")
		url = coin.havola(owner)
		self.assertIn("?ref=" + coin.ensure_kod(owner), url)
		self.assertIn("/s/", url)


class ReferalLoginCase(PhoneLoginCase):
	"""login(): cookie'dagi kod bo'yicha egasiga coin; boshqa do'kon kodi cookie'da qoladi; xato kirishni buzmaydi."""

	def setUp(self):
		super().setUp()
		shops = frappe.get_all("Shop", pluck="name", limit=2)
		if not shops:
			self.skipTest("Do'kon yo'q")
		self.shop = shops[0]
		self.other_shop = shops[1] if len(shops) > 1 else None
		self._request = getattr(frappe.local, "request", None)

	def tearDown(self):
		frappe.local.request = self._request
		super().tearDown()

	def _login(self, phone, kod):
		frappe.local.request = MagicMock(cookies={"mp_ref": kod} if kod else {})
		out = phone_login.send_code(phone, captcha="ok")
		return phone_login.login(phone, self.last_code(), out["rid"], shop=self.shop, oferta=True)

	def test_login_links_friend_from_cookie_coin_comes_later(self):
		owner = make_sayt_mijozi(self.shop, "+998900000212")
		kod = coin.ensure_kod(owner)
		self._login("+998900000213", kod)
		self.assertEqual(frappe.db.get_value("Sayt Mijozi", owner, "coin"), 0)
		self.assertEqual(frappe.db.get_value("Coin Harakati", {"sayt_mijozi": owner}, "turi"), "Referal: kutilmoqda")
		friend = frappe.db.get_value("Sayt Mijozi", {"shop": self.shop, "phone": "+998900000213"}, "taklif_qilgan")
		self.assertEqual(friend, owner)
		frappe.local.cookie_manager.delete_cookie.assert_any_call("mp_ref")

	def test_login_keeps_cookie_of_other_shop(self):
		if not self.other_shop:
			self.skipTest("Ikkinchi do'kon yo'q")
		owner = make_sayt_mijozi(self.other_shop, "+998900000218")
		self._login("+998900000219", coin.ensure_kod(owner))
		self.assertEqual(frappe.db.get_value("Sayt Mijozi", owner, "coin"), 0)
		for c in frappe.local.cookie_manager.delete_cookie.call_args_list:
			self.assertNotEqual(c.args[0], "mp_ref")

	def test_login_drops_junk_cookie(self):
		self._login("+998900000220", "ZZZZZZZZ")
		frappe.local.cookie_manager.delete_cookie.assert_any_call("mp_ref")

	def test_login_survives_referral_error(self):
		owner = make_sayt_mijozi(self.shop, "+998900000221")
		kod = coin.ensure_kod(owner)
		with patch("marketplace.coin.referal", side_effect=Exception("boom")) as ref, patch("frappe.log_error") as log:
			out = self._login("+998900000214", kod)
		ref.assert_called_once()
		log.assert_called()
		self.assertIn("phone_masked", out)

	def test_login_survives_yangi_error_and_keeps_cookie(self):
		owner = make_sayt_mijozi(self.shop, "+998900000222")
		kod = coin.ensure_kod(owner)
		with patch("marketplace.coin.yangi_mijozmi", side_effect=Exception("boom")) as yn, patch("frappe.log_error") as log:
			out = self._login("+998900000223", kod)
		yn.assert_called_once()
		log.assert_called()
		self.assertIn("phone_masked", out)
		self.assertEqual(frappe.db.get_value("Sayt Mijozi", owner, "coin"), 0)
		for c in frappe.local.cookie_manager.delete_cookie.call_args_list:
			self.assertNotEqual(c.args[0], "mp_ref")

	def test_login_skips_yangi_check_without_valid_cookie(self):
		for i, kod in enumerate((None, "<script>", "abcdefgh", "A" * 200)):
			with patch("marketplace.coin.yangi_mijozmi") as yn:
				self._login(f"+99890000023{i}", kod)
			yn.assert_not_called()


class CoinShopCase(UnitTestCase):
	"""Coin do'koni: Coin Tovar, sotib olish, Coin Buyurtma bekor qilinsa qaytarish."""

	setUp = CoinCase.setUp
	tearDown = CoinCase.tearDown
	_seller = CoinCase._seller

	def test_sotib_ol_deducts_and_creates_order_not_lead(self):
		m, cust = make_customer_member(self.shop, "+998900000301", coin=30)
		t = make_coin_tovar(self.shop, coin=30)
		leads = frappe.db.count("Murojaat")
		with patch("marketplace.sotuv.murojaat._notify") as lead_n:
			r = coin.sotib_ol(cust, self.shop, t)
		self.assertEqual(r["qoldiq"], 0)
		b = frappe.get_doc("Coin Buyurtma", r["buyurtma"])
		self.assertEqual((b.holat, b.coin), ("Yangi", 30))
		self.assertTrue(b.sales_order)
		# Murojaat yaratilmaydi: coin xaridi — «Buyurtmalar»da (Sales Order), «Murojaatlar»da emas
		self.assertFalse(b.murojaat)
		self.assertEqual(frappe.db.count("Murojaat"), leads)
		lead_n.assert_not_called()

	def test_sotib_ol_notifies_once(self):
		"""Bitta xarid — bitta xabar (buyurtma haqida, «Coin bilan olingan»); murojaat yaratilmaydi."""
		m, cust = make_customer_member(self.shop, "+998900000306", coin=30)
		with patch("marketplace.sotuv.murojaat._notify") as lead_n, patch("marketplace.orders._notify_coin_order") as order_n:
			coin.sotib_ol(cust, self.shop, make_coin_tovar(self.shop, coin=30))
		self.assertEqual((order_n.call_count, lead_n.call_count), (1, 0))

	def test_sotib_ol_not_enough(self):
		m, cust = make_customer_member(self.shop, "+998900000302", coin=10)
		with self.assertRaises(frappe.ValidationError):
			coin.sotib_ol(cust, self.shop, make_coin_tovar(self.shop, coin=30))
		self.assertEqual(frappe.db.count("Coin Buyurtma", {"sayt_mijozi": m}), 0)

	def test_sotib_ol_rejects_inactive_and_foreign(self):
		if not self.other_shop:
			self.skipTest("Ikkinchi do'kon yo'q")
		m, cust = make_customer_member(self.shop, "+998900000303", coin=100)
		for t in (make_coin_tovar(self.shop, coin=5, faol=0), make_coin_tovar(self.other_shop, coin=5)):
			with self.assertRaises(frappe.ValidationError):
				coin.sotib_ol(cust, self.shop, t)
		self.assertEqual(frappe.db.count("Coin Buyurtma", {"sayt_mijozi": m}), 0)

	def test_sotib_ol_twice_balance_for_one(self):
		m, cust = make_customer_member(self.shop, "+998900000304", coin=30)
		t = make_coin_tovar(self.shop, coin=30)
		with patch("marketplace.sotuv.murojaat._notify"):
			coin.sotib_ol(cust, self.shop, t)
			with self.assertRaises(frappe.ValidationError):
				coin.sotib_ol(cust, self.shop, t)
		self.assertEqual(frappe.db.get_value("Sayt Mijozi", m, "coin"), 0)
		self.assertEqual(frappe.db.count("Coin Buyurtma", {"sayt_mijozi": m}), 1)

	def _order(self, phone, price=30, balance=30):
		m, cust = make_customer_member(self.shop, phone, coin=balance)
		with patch("marketplace.sotuv.murojaat._notify"):
			r = coin.sotib_ol(cust, self.shop, make_coin_tovar(self.shop, coin=price))
		return m, frappe.get_doc("Coin Buyurtma", r["buyurtma"])

	def test_bekor_refunds_once(self):
		m, b = self._order("+998900000305")
		b.holat = "Bekor"
		b.save(ignore_permissions=True)
		b.reload()
		b.save(ignore_permissions=True)  # qayta saqlash
		self.assertEqual(frappe.db.get_value("Sayt Mijozi", m, "coin"), 30)
		self.assertEqual(frappe.db.count("Coin Harakati", {"sayt_mijozi": m, "turi": "Qaytarildi"}), 1)
		b.holat = "Yangi"
		with self.assertRaises(frappe.ValidationError):
			b.save(ignore_permissions=True)

	def test_bajarildi_then_bekor_refunds(self):
		m, b = self._order("+998900000307")
		b.holat = "Bajarildi"
		b.save(ignore_permissions=True)
		self.assertEqual(frappe.db.get_value("Sayt Mijozi", m, "coin"), 0)
		b.holat = "Bekor"
		b.save(ignore_permissions=True)
		self.assertEqual(frappe.db.get_value("Sayt Mijozi", m, "coin"), 30)

	def test_seller_cannot_inflate_coin_on_order(self):
		m, b = self._order("+998900000308")
		email = self._seller()
		frappe.set_user(email)
		doc = frappe.get_doc("Coin Buyurtma", b.name)
		doc.coin = 9999
		with self.assertRaises(frappe.PermissionError):
			doc.save()
		# Holatni o'zgartira oladi (bekor qilish; «Bajarildi» esa faqat buyurtma yetkazilganda — test_coin_review_fix)
		doc = frappe.get_doc("Coin Buyurtma", b.name)
		doc.holat = "Bekor"
		doc.save()
		self.assertEqual(frappe.db.get_value("Coin Buyurtma", b.name, "holat"), "Bekor")

	def test_coin_tovar_price_positive(self):
		with self.assertRaises(frappe.ValidationError):
			make_coin_tovar(self.shop, coin=0)

	def test_coin_tovar_needs_shop(self):
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc(
				{"doctype": "Coin Tovar", "nomi": "X", "rasm": "/files/test.png", "coin": 5}
			).insert(ignore_permissions=True)

	def test_admin_picks_shop_for_coin_tovar(self):
		"""Server tomoni o'zgarmagan (xato formada edi) — bu himoya testi: set_shop adminning tanlagan do'konini bosib ketmasin."""
		frappe.set_user("Administrator")
		doc = frappe.get_doc(
			{"doctype": "Coin Tovar", "shop": self.other_shop, "nomi": "Admin tanlagan", "rasm": "/files/test.png", "coin": 7}
		).insert()
		self.assertEqual(doc.shop, self.other_shop)

	def test_admin_without_shop_gets_clear_message(self):
		frappe.set_user("Administrator")
		with self.assertRaises(frappe.ValidationError) as cm:
			frappe.get_doc({"doctype": "Coin Tovar", "nomi": "X", "rasm": "/files/test.png", "coin": 5}).insert()
		self.assertIn("Do‘konni tanlang", str(cm.exception))

	def test_shop_user_cannot_pick_other_shop(self):
		user = frappe.db.get_value("Shop Member", {"parenttype": "Shop", "parent": self.shop, "role": "Ega"}, "user")
		self.assertTrue(user)
		values = {"doctype": "Coin Tovar", "shop": self.other_shop, "nomi": "Boshqa do'kon", "rasm": "/files/test.png", "coin": 7}
		frappe.set_user(user)
		try:
			# ruxsat tekshiruvi boshqa do'kon hujjatini yaratishga yo'l qo'ymaydi
			with self.assertRaises(frappe.PermissionError):
				frappe.get_doc(values).insert()
			# ruxsat tekshiruvi o'tkazilsa ham set_shop do'konni o'zinikiga majburlaydi
			doc = frappe.get_doc(values).insert(ignore_permissions=True)
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(doc.shop, self.shop)

	def test_coin_tovar_shop_field_form_rules(self):
		"""Xatoning asl sababi — Desk formasi (shop JSON'da read_only). coin_tovar.js'ni node'da stub bilan ishga tushiramiz:
		admin (do'kon panelisiz, yangi hujjat) — tahrirlanadi va majburiy; sotuvchi, shop-view admin, mavjud hujjat — yopiq."""
		import json
		import shutil
		import subprocess

		node = shutil.which("node")
		if not node:
			self.skipTest("node yo'q")
		self.assertEqual(frappe.get_meta("Coin Tovar").get_field("shop").read_only, 1)
		js = frappe.get_app_path("marketplace", "marketplace", "doctype", "coin_tovar", "coin_tovar.js")
		harness = """
const fs = require("fs");
const run = (roles, boot_shop, is_new) => {
  const props = {};
  let handlers;
  global.frappe = {
    ui: { form: { on: (dt, h) => { handlers = h; } } },
    user: { has_role: (r) => roles.includes(r) },
    boot: { marketplace_shop: boot_shop },
  };
  eval(fs.readFileSync(process.argv[1], "utf8"));
  handlers.refresh({ is_new: () => is_new, set_df_property: (f, k, v) => { props[k] = v; } });
  return props;
};
console.log(JSON.stringify({
  admin_new: run(["Marketplace Manager"], undefined, true),
  sysman_new: run(["System Manager"], undefined, true),
  seller_new: run(["Shop Seller"], { name: "x" }, true),
  admin_shop_view: run(["System Manager"], { name: "x", admin_view: 1 }, true),
  admin_existing: run(["System Manager"], undefined, false),
}));
"""
		out = json.loads(subprocess.check_output([node, "-e", harness, js]))
		self.assertEqual(out["admin_new"], {"read_only": 0, "reqd": 1})
		self.assertEqual(out["sysman_new"], {"read_only": 0, "reqd": 1})
		for locked in ("seller_new", "admin_shop_view", "admin_existing"):
			self.assertEqual(out[locked], {"read_only": 1, "reqd": 0}, locked)

	def test_murojaat_manba_has_coin(self):
		opts = frappe.get_meta("Murojaat").get_field("manba").options.split("\n")
		self.assertIn("Coin", opts)
		self.assertLess(opts.index("Coin"), opts.index("Boshqa"))

	def test_harakat_coin_buyurtma_is_link(self):
		f = frappe.get_meta("Coin Harakati").get_field("coin_buyurtma")
		self.assertEqual((f.fieldtype, f.options), ("Link", "Coin Buyurtma"))




class CoinPageCase(UnitTestCase):
	"""Mijoz sahifasi: coin.sahifa() ma'lumotlari, Profil konteksti va ko'rsatishdagi escape."""

	setUp = CoinCase.setUp
	tearDown = CoinCase.tearDown

	def test_sahifa_lists_history_and_products(self):
		owner, cust = make_customer_member(self.shop, "+998900000401", coin=0)
		coin.harakat(owner, 5, "Referal", dost_telefon="+998900000402")
		coin.harakat(owner, 0, "Referal: oldin bor", dost_telefon="+998900000403")
		make_coin_tovar(self.shop, coin=3)
		make_coin_tovar(self.shop, coin=50)
		make_coin_tovar(self.shop, coin=1, faol=0)
		if self.other_shop:
			make_coin_tovar(self.other_shop, coin=1)
		s = coin.sahifa(cust, self.shop)
		self.assertEqual(
			set(s), {"qoldiq", "havola", "tovarlar", "tarix", "taklif_soni", "xarid_soni", "referal_coin"}
		)
		self.assertEqual((s["qoldiq"], s["taklif_soni"], s["xarid_soni"]), (5, 2, 1))
		self.assertEqual(
			[(t["coin"], t["yetadi"], t["kerak"]) for t in s["tovarlar"]], [(3, True, 0), (50, False, 45)]
		)
		self.assertEqual(s["tarix"][0]["telefon"], "+998 90 *** ** 03")
		self.assertIn("?ref=", s["havola"])

	def test_sahifa_tarix_newest_first_with_date_and_xarid(self):
		owner, cust = make_customer_member(self.shop, "+998900000404", coin=10)
		coin.harakat(owner, -4, "Xarid", izoh="Sovg'a")
		t = coin.sahifa(cust, self.shop)["tarix"]
		self.assertEqual([(r["turi"], r["miqdor"]) for r in t], [("Xarid", -4), ("Admin", 10)])
		self.assertEqual(t[0]["izoh"], "Sovg'a")
		self.assertRegex(t[0]["sana"], r"^\d{2}\.\d{2}\.\d{4}$")

	def test_sahifa_without_sayt_mijozi_is_empty(self):
		cust = make_customer("+998900000405", "Coin yo'q")
		make_coin_tovar(self.shop, coin=3)
		s = coin.sahifa(cust, self.shop)
		self.assertEqual((s["qoldiq"], s["havola"], s["tarix"], s["taklif_soni"], s["xarid_soni"]), (0, None, [], 0, 0))
		self.assertEqual([(t["coin"], t["yetadi"], t["kerak"]) for t in s["tovarlar"]], [(3, False, 3)])

	def test_page_context_has_coin_balance(self):
		owner, cust = make_customer_member(self.shop, "+998900000406", coin=7)
		ctx = frappe._dict()
		frappe.form_dict.shop = self.shop
		with patch("marketplace.phone_login.auth_context"), patch(
			"marketplace.customers.current_customer", return_value=frappe._dict(customer=cust)
		):
			phone_login.page_context(ctx)
		self.assertEqual(ctx.coin, 7)
		with patch("marketplace.phone_login.auth_context"), patch(
			"marketplace.customers.current_customer", return_value=None
		):
			ctx2 = frappe._dict()
			phone_login.page_context(ctx2)
		self.assertEqual(ctx2.coin, 0)

	def test_macros_escape_admin_and_user_text(self):
		evil = "<script>x</script>"
		out = frappe.render_template(
			'{% from "marketplace/templates/storefront/macros.html" import coin_tovar_card, coin_tarix_row %}'
			"{{ coin_tovar_card(t) }}{{ coin_tarix_row(h) }}",
			{
				"t": {"name": "CT-1", "nomi": evil, "tavsif": evil, "rasm": "", "coin": 3, "yetadi": True, "kerak": 0},
				"h": {"miqdor": -3, "turi": "Xarid", "telefon": "", "sana": "01.01.2026", "izoh": evil},
			},
		)
		self.assertNotIn("<script>x", out)
		self.assertIn("&lt;script&gt;x&lt;/script&gt;", out)
		self.assertIn("i-image", out)  # rasm yo'q — placeholder


class CoinKodCase(UnitTestCase):
	"""Referal kod Sayt Mijozi yaratilganda beriladi; sahifa GET'da hech narsa yozmaydi; telefon niqobi sahifada to'g'ri."""

	setUp = CoinCase.setUp
	tearDown = CoinCase.tearDown

	def test_new_sayt_mijozi_gets_valid_code(self):
		m = make_sayt_mijozi(self.shop, "+998900000501")
		kod = frappe.db.get_value("Sayt Mijozi", m, "referal_kod")
		self.assertTrue(coin.KOD_RE.match(kod or ""))
		self.assertEqual(coin.ensure_kod(m), kod)

	def test_patch_backfills_missing_codes(self):
		from marketplace.patches import referal_kod_toldirish

		m = make_sayt_mijozi(self.shop, "+998900000502")
		frappe.db.set_value("Sayt Mijozi", m, "referal_kod", None, update_modified=False)
		referal_kod_toldirish.execute()
		self.assertTrue(coin.KOD_RE.match(frappe.db.get_value("Sayt Mijozi", m, "referal_kod") or ""))

	def test_sahifa_is_read_only(self):
		owner, cust = make_customer_member(self.shop, "+998900000503", coin=5)
		frappe.db.set_value("Sayt Mijozi", owner, "referal_kod", None, update_modified=False)
		before = frappe.db.get_value("Sayt Mijozi", owner, ["referal_kod", "modified"], as_dict=True)
		counts = (frappe.db.count("Sayt Mijozi"), frappe.db.count("Coin Harakati"))
		s = coin.sahifa(cust, self.shop)
		self.assertIsNone(s["havola"])
		self.assertEqual(frappe.db.get_value("Sayt Mijozi", owner, ["referal_kod", "modified"], as_dict=True), before)
		self.assertEqual((frappe.db.count("Sayt Mijozi"), frappe.db.count("Coin Harakati")), counts)

	def test_rendered_history_shows_full_mask(self):
		out = frappe.render_template(
			'{% from "marketplace/templates/storefront/macros.html" import coin_tarix_row %}{{ coin_tarix_row(h) }}',
			{"h": {"miqdor": 5, "turi": "Referal", "telefon": coin.mask_phone("+998900000502"), "sana": "01.01.2026", "izoh": ""}},
		)
		self.assertIn("+998 90 *** ** 02", out)
		self.assertIn("Xarid qildi", out)


class ReferalHisobotCase(UnitTestCase):
	"""Script Report «Referal Hisobot»: do'kon bo'yicha, do'kon xodimi boshqa do'konni ko'rmaydi."""

	setUp = CoinCase.setUp
	tearDown = CoinCase.tearDown
	_seller = CoinCase._seller

	def _run(self, filters):
		from marketplace.marketplace.report.referal_hisobot.referal_hisobot import execute

		return execute(filters)

	def test_referal_hisobot_counts(self):
		owner = make_sayt_mijozi(self.shop, "+998900000501")
		coin.harakat(owner, 5, "Referal", dost_telefon="+998900000502")
		coin.harakat(owner, 5, "Referal", dost_telefon="+998900000503")
		coin.harakat(owner, 0, "Referal: oldin bor", dost_telefon="+998900000504")
		coin.harakat(owner, -4, "Xarid")
		# Ro'yxatdan o'tgan, xarid qilmagan do'st — «kutilmoqda»; xarid qilgani (503) kutilmoqda'da sanalmaydi
		coin.harakat(owner, 0, "Referal: kutilmoqda", dost_telefon="+998900000506")
		coin.harakat(owner, 0, "Referal: kutilmoqda", dost_telefon="+998900000503")
		make_sayt_mijozi(self.other_shop, "+998900000505")
		cols, data = self._run({"shop": self.shop})
		row = next(r for r in data if r["sayt_mijozi"] == owner)
		self.assertEqual(
			(row["yangi"], row["kutilmoqda"], row["oldin_bor"], row["olgan"], row["sarflagan"], row["qoldiq"]), (2, 1, 1, 10, 4, 6)
		)
		self.assertEqual(
			[c["fieldname"] for c in cols],
			["sayt_mijozi", "telefon", "yangi", "kutilmoqda", "oldin_bor", "olgan", "sarflagan", "qoldiq"],
		)

	def test_refunded_purchase_is_neither_earned_nor_spent(self):
		m, cust = make_customer_member(self.shop, "+998900000541")
		frappe.db.set_value("Sayt Mijozi", m, "coin", 30)  # boshlang'ich balans — daftarsiz, olganga kirmasin
		with patch("marketplace.sotuv.murojaat._notify"):
			r = coin.sotib_ol(cust, self.shop, make_coin_tovar(self.shop, coin=30))
		b = frappe.get_doc("Coin Buyurtma", r["buyurtma"])
		b.holat = "Bekor"
		b.save(ignore_permissions=True)
		coin.harakat(m, 5, "Referal", dost_telefon="+998900000542")
		_, data = self._run({"shop": self.shop})
		row = next(x for x in data if x["sayt_mijozi"] == m)
		self.assertEqual((row["olgan"], row["sarflagan"], row["qoldiq"]), (5, 0, 35))

	def test_no_ledger_rows_excluded_and_sorted(self):
		empty = make_sayt_mijozi(self.shop, "+998900000511")
		a = make_sayt_mijozi(self.shop, "+998900000512")
		b = make_sayt_mijozi(self.shop, "+998900000513")
		coin.harakat(a, 5, "Referal", dost_telefon="+998900000514")
		for i in range(3):
			coin.harakat(b, 5, "Referal", dost_telefon=f"+99890000052{i}")
		_, data = self._run({"shop": self.shop})
		names = [r["sayt_mijozi"] for r in data]
		self.assertNotIn(empty, names)
		self.assertLess(names.index(b), names.index(a))

	def test_shop_user_cannot_pass_other_shop(self):
		if not self.other_shop:
			self.skipTest("Ikkinchi do'kon yo'q")
		mine = make_sayt_mijozi(self.shop, "+998900000531")
		theirs = make_sayt_mijozi(self.other_shop, "+998900000532")
		coin.harakat(mine, 5, "Referal", dost_telefon="+998900000533")
		coin.harakat(theirs, 5, "Referal", dost_telefon="+998900000534")
		email = self._seller()
		frappe.set_user(email)
		_, data = self._run({"shop": self.other_shop})
		names = {r["sayt_mijozi"] for r in data}
		self.assertIn(mine, names)
		self.assertNotIn(theirs, names)
