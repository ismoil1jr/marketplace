"""Referal havola do'stni darhol ro'yxatdan o'tish (telefon raqami) oynasiga olib kelishi kerak.

2026-12-07: havola do'kon katalogini ochardi — do'st kirish joyini o'zi qidirishi kerak edi, ko'pchilik ro'yxatdan
o'tmay chiqib ketadi. Endi: yangi havola — /s/<do'kon>/profil?ref=KOD; eski (katalog) havola kirmagan odamni o'sha
oynaga yo'naltiradi; allaqachon kirgan odam do'konning o'zini ko'radi (qayta ro'yxatdan o'tmaydi).
"""

import importlib.util
from pathlib import Path
from unittest.mock import MagicMock, patch

import frappe
from frappe.tests import UnitTestCase

from marketplace import coin
from marketplace.tests import test_coin as helpers  # faqat yordamchilar (klasslarni import qilsak — testlari ikki marta yuradi)

WWW = Path(__file__).resolve().parents[1] / "www" / "storefront"
KOD = "ABCD2345"


def _page(name):
	spec = importlib.util.spec_from_file_location(f"_sf_{name}", WWW / f"{name}.py")
	mod = importlib.util.module_from_spec(spec)
	spec.loader.exec_module(mod)
	return mod


class ReferalHavolaCase(UnitTestCase):
	def setUp(self):
		self.shop = (frappe.get_all("Shop", pluck="name", limit=1) or [None])[0]
		if not self.shop:
			self.skipTest("Do'kon yo'q")
		self._cookies = getattr(frappe.local, "cookie_manager", None)
		frappe.local.cookie_manager = MagicMock()
		self._redirect = frappe.local.flags.get("redirect_location")

	def tearDown(self):
		frappe.form_dict.pop("ref", None)
		frappe.form_dict.pop("shop", None)
		frappe.local.cookie_manager = self._cookies
		frappe.local.flags.redirect_location = self._redirect
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def kirgan(self, yes):
		return patch("marketplace.customers.current_customer", return_value=(frappe._dict(customer="X", phone="+998900000299") if yes else None))


class TestHavola(ReferalHavolaCase):
	def test_new_link_opens_registration(self):
		owner = helpers.make_sayt_mijozi(self.shop, "+998900000291")
		kod = coin.ensure_kod(owner)
		self.assertTrue(coin.havola(owner).endswith(f"/s/{self.shop}/profil?ref={kod}"))


class TestYonaltirish(ReferalHavolaCase):
	def test_catalog_sends_guest_to_registration(self):
		frappe.form_dict.ref = KOD
		with self.kirgan(False):
			self.assertEqual(coin.ref_yonaltirish(self.shop, "katalog"), f"/s/{self.shop}/profil?ref={KOD}")

	def test_catalog_keeps_logged_in_visitor(self):
		frappe.form_dict.ref = KOD
		with self.kirgan(True):
			self.assertIsNone(coin.ref_yonaltirish(self.shop, "katalog"))

	def test_registration_page_sends_logged_in_visitor_to_shop(self):
		frappe.form_dict.ref = KOD
		with self.kirgan(True):
			self.assertEqual(coin.ref_yonaltirish(self.shop, "profil"), f"/s/{self.shop}")

	def test_registration_page_keeps_guest(self):
		frappe.form_dict.ref = KOD
		with self.kirgan(False):
			self.assertIsNone(coin.ref_yonaltirish(self.shop, "profil"))

	def test_no_or_bad_code_no_redirect(self):
		with self.kirgan(False):
			for bad in (None, "", "<script>", "abcdefgh", "A" * 200):
				frappe.form_dict.ref = bad
				self.assertIsNone(coin.ref_yonaltirish(self.shop, "katalog"))


class TestSahifalar(ReferalHavolaCase):
	def test_old_catalog_link_redirects_guest_and_remembers_code(self):
		frappe.form_dict.update({"shop": self.shop, "ref": KOD})
		with self.kirgan(False), self.assertRaises(frappe.Redirect) as r:
			_page("catalog").get_context(frappe._dict())
		self.assertEqual(r.exception.http_status_code, 302)  # kirish holatiga bog'liq — «doimiy» (301) emas
		self.assertEqual(frappe.local.flags.redirect_location, f"/s/{self.shop}/profil?ref={KOD}")
		self.assertEqual(frappe.local.cookie_manager.set_cookie.call_args.args[:2], ("mp_ref", KOD))

	def test_registration_page_remembers_code_for_guest(self):
		frappe.form_dict.update({"shop": self.shop, "ref": KOD})
		ctx = frappe._dict()
		with self.kirgan(False):
			_page("profil").get_context(ctx)
		self.assertEqual(frappe.local.cookie_manager.set_cookie.call_args.args[:2], ("mp_ref", KOD))
		self.assertIsNone(ctx.customer)

	def test_registration_page_sends_logged_in_visitor_to_shop(self):
		frappe.form_dict.update({"shop": self.shop, "ref": KOD})
		with self.kirgan(True), self.assertRaises(frappe.Redirect) as r:
			_page("profil").get_context(frappe._dict())
		self.assertEqual(r.exception.http_status_code, 302)
		self.assertEqual(frappe.local.flags.redirect_location, f"/s/{self.shop}")
