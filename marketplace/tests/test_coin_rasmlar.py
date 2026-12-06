import frappe
from frappe.tests import UnitTestCase

from marketplace import coin
from marketplace.tests import test_coin
from marketplace.tests.test_phone_login import make_customer

CARD = '{% from "marketplace/templates/storefront/macros.html" import coin_tovar_card %}{{ coin_tovar_card(t) }}'


def card(rasmlar, nomi="Sovg'a"):
	t = {"name": "CT-1", "nomi": nomi, "tavsif": "", "rasm": rasmlar[0] if rasmlar else "", "rasmlar": rasmlar,
		"coin": 3, "yetadi": True, "kerak": 0}
	return frappe.render_template(CARD, {"t": t})


class CoinRasmlarCase(UnitTestCase):
	"""Coin Tovar: 5 tagacha rasm (rasm + rasm_2..rasm_5) — sahifa() `rasmlar` ro'yxati va kartadagi galereya."""

	setUp = test_coin.CoinCase.setUp
	tearDown = test_coin.CoinCase.tearDown

	def _sahifa_tovar(self, **rasmlar):
		d = {"doctype": "Coin Tovar", "shop": self.shop, "nomi": "Rasmli", "coin": 4, "faol": 1, "rasm": "/files/a.png"}
		d.update(rasmlar)
		name = frappe.get_doc(d).insert(ignore_permissions=True).name
		cust = make_customer("+998900000951", "Rasm")
		return [x for x in coin.sahifa(cust, self.shop)["tovarlar"] if x["name"] == name][0]

	def test_rasmlar_order_skips_empty_and_dedups(self):
		t = self._sahifa_tovar(rasm_2="", rasm_3="/files/c.png", rasm_4="/files/a.png", rasm_5="/files/e.png")
		self.assertEqual(t["rasmlar"], ["/files/a.png", "/files/c.png", "/files/e.png"])
		self.assertEqual(t["rasm"], "/files/a.png")

	def test_only_rasm_gives_single_item(self):
		t = self._sahifa_tovar()
		self.assertEqual(t["rasmlar"], ["/files/a.png"])
		self.assertEqual(t["rasm"], "/files/a.png")

	def test_card_gallery_with_three_images(self):
		out = card(["/files/a.png", "/files/b.png", "/files/c.png"])
		self.assertEqual(out.count("<img"), 3)
		self.assertEqual(out.count('loading="lazy"'), 2)
		self.assertIn('aria-label="Oldingi rasm"', out)
		self.assertIn('aria-label="Keyingi rasm"', out)
		self.assertEqual(out.count("data-cn-dot"), 3)
		self.assertIn("cn-price", out)
		# har rasmga o'z alt'i «<nomi> — rasm i/n»; ko'rinmas jonli hisoblagich; lenta klaviatura bilan fokuslanadi
		for i in (1, 2, 3):
			self.assertIn(f'rasm {i}/3"', out)
		self.assertIn("data-cn-count", out)
		self.assertIn('aria-live="polite"', out)
		self.assertIn('tabindex="0"', out)
		self.assertNotIn("data-cn-gal", card(["/files/a.png"]))

	def test_card_single_image_has_no_controls(self):
		out = card(["/files/a.png"])
		self.assertEqual(out.count("<img"), 1)
		self.assertNotIn("Oldingi rasm", out)
		self.assertNotIn("data-cn-dot", out)

	def test_card_without_rasmlar_key_falls_back_to_rasm(self):
		t = {"name": "CT-1", "nomi": "X", "tavsif": "", "rasm": "/files/a.png", "coin": 3, "yetadi": True, "kerak": 0}
		out = frappe.render_template(CARD, {"t": t})
		self.assertEqual(out.count("<img"), 1)

	def test_card_escapes_urls_and_name(self):
		out = card(['/files/"><script>x</script>.png', "/files/b.png"], nomi="<b>x</b>")
		self.assertNotIn("<script>x", out)
		self.assertNotIn("<b>x", out)
