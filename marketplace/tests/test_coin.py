from unittest.mock import MagicMock, patch

import frappe
from frappe.tests import UnitTestCase
from frappe.utils import now_datetime

from marketplace import coin, phone_login, tg_login
from marketplace.tests.test_phone_login import PhoneLoginCase


def make_sayt_mijozi(shop, phone):
	return frappe.get_doc(
		{"doctype": "Sayt Mijozi", "shop": shop, "phone": phone, "full_name": "Coin sinov"}
	).insert(ignore_permissions=True).name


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

	def test_all_five_turlar_accepted(self):
		m = make_sayt_mijozi(self.shop, "+998900000111")
		for t in ("Referal", "Referal: oldin bor", "Xarid", "Qaytarildi", "Admin"):
			coin.harakat(m, 0, t)
		self.assertEqual(frappe.db.count("Coin Harakati", {"sayt_mijozi": m}), 5)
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
	"""Referal: yangi do'st +5, bazada bor +0, o'zi taklif qilish va boshqa do'kon kodi e'tiborsiz."""

	def test_new_friend_gives_5(self):
		owner = make_sayt_mijozi(self.shop, "+998900000201"); kod = coin.ensure_kod(owner)
		self.assertTrue(coin.yangi_mijozmi(self.shop, "+998900000202"))
		friend = make_sayt_mijozi(self.shop, "+998900000202")
		coin.referal(self.shop, "+998900000202", True, kod)
		self.assertEqual(frappe.db.get_value("Sayt Mijozi", owner, "coin"), 5)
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
		self.assertEqual(frappe.db.get_value("Sayt Mijozi", owner, "coin"), 5)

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

	def test_login_credits_owner_from_cookie(self):
		owner = make_sayt_mijozi(self.shop, "+998900000212")
		kod = coin.ensure_kod(owner)
		self._login("+998900000213", kod)
		self.assertEqual(frappe.db.get_value("Sayt Mijozi", owner, "coin"), 5)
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
