"""magazinlar.uz bosh sahifasi — B varianti (2026-12-08): do'kon egasining og'rig'idan boshlanadi.

«Narxi qancha?» sarlavhasi, direktdagi tartibsizlik → tayyor, to'langan buyurtma, «Nima o'zgaradi» (4 qator),
ishlab turgan namuna do'kon (Pandoo — haqiqiy skrinshotlar). Do'konlar ro'yxati faqat namunadan boshqa do'kon
bo'lsa chiqadi (bitta kartali bo'sh ro'yxat ishonch bermaydi); Google uchun ItemList baribir hammasini sanaydi.
"""

import importlib.util
from pathlib import Path
from unittest.mock import MagicMock, patch

import frappe
from frappe.tests import UnitTestCase

APP = Path(__file__).resolve().parents[1]


def _page():
	spec = importlib.util.spec_from_file_location("_mh_page", APP / "www" / "magazinlar.py")
	mod = importlib.util.module_from_spec(spec)
	spec.loader.exec_module(mod)
	return mod


class BoshSahifaCase(UnitTestCase):
	def setUp(self):
		self.page = _page()
		self._req = getattr(frappe.local, "request", None)
		self._cookies = getattr(frappe.local, "cookie_manager", None)
		frappe.local.cookie_manager = MagicMock()

	def tearDown(self):
		frappe.form_dict.pop("til", None)
		frappe.local.request = self._req
		frappe.local.cookie_manager = self._cookies
		frappe.db.rollback()

	def render(self, til="uz", namuna=None):
		frappe.form_dict.til = til
		ctx = frappe._dict()
		with patch.object(self.page, "SHOWCASE", namuna or "Yo'q-do'kon"):
			self.page.get_context(ctx)
		return ctx, frappe.render_template("marketplace/templates/home.html", ctx)

	def active_shops(self):
		return frappe.get_all("Shop", {"status": "Active"}, pluck="name", order_by="shop_name asc")


class TestMatnlar(BoshSahifaCase):
	def test_uz_and_ru_have_same_keys_and_shapes(self):
		uz, ru = self.page.T["uz"], self.page.T["ru"]
		self.assertEqual(set(uz), set(ru))
		for k in ("dm", "rows", "track", "steps"):
			self.assertEqual(len(uz[k]), len(ru[k]), k)
		self.assertEqual(len(uz["rows"]), 4)

	def test_uz_page_has_b_sections(self):
		_ctx, html = self.render("uz")
		self.assertIn("«Narxi qancha?»", html)
		self.assertIn('class="mh-compare"', html)
		self.assertEqual(html.count('class="mh-row"'), 4)
		self.assertIn("Kuryerga berish", html)
		self.assertIn("Nima o‘zgaradi", html)

	def test_ru_page_is_russian(self):
		_ctx, html = self.render("ru")
		self.assertIn("Что изменится", html)
		self.assertNotIn("Nima o‘zgaradi", html)
		self.assertNotIn("Kuryerga berish", html)

	def test_no_items_method_leak(self):
		# Jinja: _dict kaliti «items/get» built-in metodga aylanib qolmasin (frappe-dict-jinja-gotcha)
		_ctx, html = self.render("uz")
		self.assertNotIn("built-in method", html)


class TestNamuna(BoshSahifaCase):
	def test_showcase_when_shop_active(self):
		shops = self.active_shops()
		if not shops:
			self.skipTest("Faol do'kon yo'q")
		ctx, html = self.render("uz", namuna=shops[0])
		self.assertEqual(ctx.showcase.name, shops[0])
		self.assertIn('id="namuna"', html)
		self.assertIn(f'href="/s/{shops[0]}"', html)
		self.assertIn("/assets/marketplace/images/landing/pandoo-katalog.webp", html)

	def test_no_showcase_for_missing_shop_list_shown(self):
		ctx, html = self.render("uz", namuna="Yo'q-do'kon")
		self.assertIsNone(ctx.showcase)
		self.assertNotIn('id="namuna"', html)
		if self.active_shops():
			self.assertTrue(ctx.show_list)
			self.assertIn('id="dokonlar"', html)

	def test_list_hidden_when_only_showcase_shop(self):
		shops = self.active_shops()
		if not shops:
			self.skipTest("Faol do'kon yo'q")
		keep = shops[0]
		frappe.db.sql("update `tabShop` set status='Inactive' where status='Active' and name != %s", (keep,))
		ctx, html = self.render("uz", namuna=keep)
		self.assertFalse(ctx.show_list)
		self.assertNotIn('id="dokonlar"', html)
		self.assertIn('href="#namuna"', html)  # hero tugmasi namunaga olib boradi

	def test_list_shown_with_more_shops(self):
		shops = self.active_shops()
		if len(shops) < 2:
			self.skipTest("Ikkinchi faol do'kon yo'q")
		ctx, html = self.render("uz", namuna=shops[0])
		self.assertTrue(ctx.show_list)
		self.assertIn('id="dokonlar"', html)

	def test_landing_images_exist(self):
		for name in ("pandoo-katalog.webp", "pandoo-tovar.webp", "pandoo-thumb.webp"):
			self.assertTrue((APP / "public" / "images" / "landing" / name).is_file(), name)
