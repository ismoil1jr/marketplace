import frappe

from marketplace import oferta, phone_login
from marketplace.tests.test_phone_login import PHONE, PhoneLoginCase


class TestOferta(PhoneLoginCase):
	def setUp(self):
		super().setUp()
		shops = frappe.get_all("Shop", pluck="name", limit=1)
		if not shops:
			self.skipTest("bazada do'kon yo'q")
		self.shop = shops[0]

	def test_login_needs_oferta(self):
		with self.assertRaises(frappe.ValidationError):
			phone_login.check_oferta("login", 0)
		phone_login.check_oferta("login", 1)  # xato yo'q

	def test_phone_change_needs_no_oferta(self):
		phone_login.check_oferta("phone", 0)

	def test_login_records_oferta_time(self):
		out = phone_login.send_code(PHONE, captcha="ok")
		phone_login.login(PHONE, self.last_code(), out["rid"], shop=self.shop, oferta=True)
		self.assertTrue(frappe.db.get_value("Sayt Mijozi", {"shop": self.shop, "phone": PHONE}, "oferta_rozilik"))

	def test_default_text_uses_shop_details(self):
		frappe.db.set_value("Shop", self.shop, {"oferta_matni": "", "legal_name": "TEST MCHJ", "stir": "123456789", "qaytarish_komissiya": 10})
		html = oferta.oferta_html(self.shop)
		for s in ("TEST MCHJ", "123456789", "10%"):
			self.assertIn(s, html)

	def test_custom_text_wins(self):
		frappe.db.set_value("Shop", self.shop, "oferta_matni", "<p>Bizning shartlar</p>")
		self.assertEqual(oferta.oferta_html(self.shop), "<p>Bizning shartlar</p>")

	def test_default_text_without_legal_info(self):
		frappe.db.set_value("Shop", self.shop, {"oferta_matni": "", "legal_name": "", "stir": ""})
		html = oferta.oferta_html(self.shop)
		self.assertIn(frappe.db.get_value("Shop", self.shop, "shop_name"), html)
		self.assertNotIn("STIR:", html)

	def test_sms_login_needs_oferta(self):
		import inspect
		from unittest.mock import patch

		from marketplace import api

		fn = inspect.unwrap(api.sms_login)  # rate_limit/whitelist qoplamasiz
		with patch("marketplace.phone_login.login") as login:
			with self.assertRaises(frappe.ValidationError):
				fn(self.shop, PHONE, "4444", "rid")
			login.assert_not_called()
			fn(self.shop, PHONE, "4444", "rid", oferta=1)
			self.assertTrue(login.call_args.kwargs["oferta"])

	def test_hostile_legal_name_is_escaped(self):
		frappe.db.set_value("Shop", self.shop, {"oferta_matni": "", "legal_name": "<script>x</script>"})
		html = oferta.oferta_html(self.shop)
		self.assertNotIn("<script>x</script>", html)
		self.assertIn("&lt;script&gt;", html)

	def test_empty_editor_html_falls_back_to_default(self):
		frappe.db.set_value("Shop", self.shop, "oferta_matni", "<p><br></p>")
		self.assertIn("Umumiy qoidalar", oferta.oferta_html(self.shop))

	def test_route(self):
		from marketplace import hooks

		self.assertIn({"from_route": "/s/<shop>/oferta", "to_route": "storefront/oferta"}, hooks.website_route_rules)
