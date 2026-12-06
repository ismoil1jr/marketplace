import frappe
from frappe.tests import UnitTestCase

from marketplace import coin, tg_login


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
