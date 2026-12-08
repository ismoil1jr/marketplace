"""Yakuniy tekshiruv tuzatishlari: Desk'da coin tahriri, variantli tovar sharhlari, coin sahifasi CTA, ..."""

import json
import secrets
from unittest.mock import MagicMock, patch

import frappe
from frappe.tests import UnitTestCase
from frappe.utils import now_datetime, today

from marketplace import api, coin, phone_login, sharh
from marketplace.tests import test_coin, test_phone_login, test_sharh

# Sinf nomi bu modulda bo'lmasin: aks holda sinov yuguruvchisi ularning testlarini qayta yuritadi
make_coin_tovar, make_sayt_mijozi = test_coin.make_coin_tovar, test_coin.make_sayt_mijozi
make_customer = test_phone_login.make_customer
delivered_order, make_sharh_customer, make_items = test_sharh.delivered_order, test_sharh.make_customer, test_sharh.make_items


class DeskCoinCase(UnitTestCase):
	"""C1: Desk formasi hujjatni JSON'dan quradi (sana/vaqt satr bo'lib keladi) — baribir faqat coin o'zgaradi."""

	setUp = test_coin.CoinCase.setUp
	tearDown = test_coin.CoinCase.tearDown
	_seller = test_coin.CoinCase._seller

	def _roundtrip(self, name):
		doc = frappe.get_doc("Sayt Mijozi", name)
		return frappe.get_doc(json.loads(frappe.as_json(doc.as_dict())))

	def _member(self, phone):
		m = make_sayt_mijozi(self.shop, phone)
		frappe.db.set_value(
			"Sayt Mijozi", m,
			{"last_login": now_datetime(), "oferta_rozilik": now_datetime(), "login_count": 3, "first_login": now_datetime()},
		)
		return m

	def test_desk_json_roundtrip_seller_changes_coin(self):
		m = self._member("+998900000501")
		email = self._seller()
		frappe.set_user(email)
		doc = self._roundtrip(m)
		doc.coin = 9
		doc.save()
		self.assertEqual(frappe.db.get_value("Sayt Mijozi", m, "coin"), 9)
		row = frappe.get_all("Coin Harakati", {"sayt_mijozi": m, "turi": "Admin"}, ["miqdor", "izoh"])[0]
		self.assertEqual(row.miqdor, 9)
		self.assertIn(email, row.izoh)

	def test_desk_json_roundtrip_seller_cannot_change_phone(self):
		m = self._member("+998900000502")
		email = self._seller()
		frappe.set_user(email)
		doc = self._roundtrip(m)
		doc.phone = "+998900000599"
		with self.assertRaises(frappe.PermissionError):
			doc.save()


class VariantReviewCase(UnitTestCase):
	"""I1: variantli tovar — sharh shablon kodi ostida, bitta."""

	def setUp(self):
		shops = frappe.get_all("Shop", pluck="name", limit=1)
		if not shops:
			self.skipTest("Do'kon yo'q")
		self.shop = shops[0]
		self.customer = make_sharh_customer("Variant sharh mijozi")
		group = frappe.db.get_value("Item Group", {"is_group": 0}, "name")
		uom = frappe.db.get_value("UOM", {}, "name")
		self.template = "VSHARH-SHABLON"
		self.v1, self.v2 = "VSHARH-SHABLON-KOK", "VSHARH-SHABLON-QIZ"
		for code, variant_of, has_variants in ((self.template, None, 1), (self.v1, self.template, 0), (self.v2, self.template, 0)):
			frappe.get_doc(
				{
					"doctype": "Item", "item_code": code, "item_name": "Variant sinov " + ("shablon" if not variant_of else code[-3:]),
					"item_group": group, "stock_uom": uom, "shop": self.shop, "is_published": 1,
					"has_variants": has_variants, "variant_of": variant_of,
				}
			).db_insert()

	def tearDown(self):
		frappe.db.rollback()

	def test_two_variants_one_baholanmagan_entry_keyed_by_template(self):
		delivered_order(self.shop, self.customer, self.v1)
		delivered_order(self.shop, self.customer, self.v2)
		rows = sharh.baholanmagan(self.customer, self.shop)
		self.assertEqual([r["item"] for r in rows], [self.template])
		self.assertEqual(rows[0]["item_name"], "Variant sinov shablon")

	def test_review_under_template_shows_on_page_and_card(self):
		delivered_order(self.shop, self.customer, self.v1)
		delivered_order(self.shop, self.customer, self.v2)
		sharh.yozish(self.customer, self.shop, self.template, 4, "Zo‘r")
		self.assertEqual(sharh.baholanmagan(self.customer, self.shop), [])
		with self.assertRaises(frappe.ValidationError):  # ikkinchi variant orqali ham qayta baholab bo'lmaydi
			sharh.yozish(self.customer, self.shop, self.template, 5, "yana")
		with self.assertRaises(frappe.ValidationError):  # variant kodi ostida yozib bo'lmaydi
			sharh.yozish(self.customer, self.shop, self.v1, 5, "yana")
		r = sharh.tovar_sharhlari(self.shop, self.template)
		self.assertEqual((r["soni"], r["ortacha"]), (1, 4.0))
		self.assertEqual(sharh.reytinglar(self.shop)[self.template], (4.0, 1))


class CoinJoinCase(UnitTestCase):
	"""I2(a): boshqa do'konda kirgan mijoz bu do'konning coin sahifasida «Havolamni olish» bilan a'zo bo'ladi."""

	def setUp(self):
		test_phone_login.PhoneLoginCase.setUp(self)
		self._request = getattr(frappe.local, "request", None)
		# rate_limit sanagichi keshda yashaydi — har yurgizishda yangi IP, aks holda qayta yurgizishlar chegaraga uriladi
		frappe.local.request_ip = f"10.{secrets.randbelow(250)}.{secrets.randbelow(250)}.{secrets.randbelow(250) + 1}"

	def tearDown(self):
		frappe.local.request = self._request
		test_phone_login.PhoneLoginCase.tearDown(self)

	_fake_send = test_phone_login.PhoneLoginCase._fake_send

	def _shops(self):
		shops = frappe.get_all("Shop", pluck="name", limit=2)
		if not shops:
			self.skipTest("Do'kon yo'q")
		return shops

	def _as(self, customer, phone, cookie=None):
		frappe.local.request = MagicMock(cookies={"mp_ref": cookie} if cookie else {})
		return patch(
			"marketplace.customers.current_customer", return_value=frappe._dict(customer=customer, phone=phone, name="X")
		)

	def test_creates_row_with_code_and_is_idempotent(self):
		shop = self._shops()[0]
		phone = "+998900000601"
		cust = make_customer(phone, "Join mijoz")
		with self._as(cust, phone):
			self.assertTrue(api.coin_qoshil(shop)["ok"])
			row = frappe.db.get_value("Sayt Mijozi", {"shop": shop, "phone": phone}, ["name", "referal_kod", "customer"], as_dict=True)
			self.assertTrue(row and row.referal_kod and row.customer == cust)
			self.assertTrue(api.coin_qoshil(shop)["ok"])
		self.assertEqual(frappe.db.count("Sayt Mijozi", {"shop": shop, "phone": phone}), 1)
		self.assertEqual(frappe.db.get_value("Sayt Mijozi", row.name, "login_count"), 1)

	def test_same_shop_cookie_links_friend_once(self):
		# Coin do'st xarid qilganda tushadi (test_referal_xarid); qo'shilishda — bitta «kutilmoqda» qatori
		shop = self._shops()[0]
		owner = make_sayt_mijozi(shop, "+998900000602")
		kod = coin.ensure_kod(owner)
		phone = "+998900000603"
		cust = make_customer(phone, "Join do'st")
		with self._as(cust, phone, cookie=kod):
			api.coin_qoshil(shop)
			api.coin_qoshil(shop)
		self.assertEqual(frappe.db.get_value("Sayt Mijozi", owner, "coin"), 0)
		self.assertEqual(
			frappe.get_all("Coin Harakati", {"sayt_mijozi": owner}, pluck="turi"), ["Referal: kutilmoqda"]
		)
		frappe.local.cookie_manager.delete_cookie.assert_any_call("mp_ref")

	def test_other_shop_cookie_is_ignored(self):
		shops = self._shops()
		if len(shops) < 2:
			self.skipTest("Ikkinchi do'kon yo'q")
		owner = make_sayt_mijozi(shops[1], "+998900000604")
		kod = coin.ensure_kod(owner)
		phone = "+998900000605"
		cust = make_customer(phone, "Join boshqa")
		with self._as(cust, phone, cookie=kod):
			api.coin_qoshil(shops[0])
		self.assertEqual(frappe.db.get_value("Sayt Mijozi", owner, "coin"), 0)

	def test_guest_refused(self):
		shop = self._shops()[0]
		with patch("marketplace.customers.current_customer", return_value=None):
			with self.assertRaises(frappe.AuthenticationError):
				api.coin_qoshil(shop)
		self.assertIn(api.coin_qoshil, frappe.guest_methods)
		self.assertEqual(frappe.allowed_http_methods_for_whitelisted_func[api.coin_qoshil], ["POST"])

	def test_get_page_writes_nothing(self):
		shop = self._shops()[0]
		phone = "+998900000606"
		cust = make_customer(phone, "Join GET")
		self.assertIsNone(coin.sahifa(cust, shop)["havola"])
		self.assertFalse(frappe.db.exists("Sayt Mijozi", {"shop": shop, "phone": phone}))


class OfertaGuardCase(UnitTestCase):
	"""M1: noma'lum purpose rozilik tekshiruvini chetlab o'tolmaydi."""

	def setUp(self):
		self._ip = getattr(frappe.local, "request_ip", None)
		frappe.local.request_ip = f"10.{secrets.randbelow(250)}.{secrets.randbelow(250)}.{secrets.randbelow(250) + 1}"  # rate_limit kaliti (keshda qoladi)

	def tearDown(self):
		frappe.local.request_ip = self._ip
		frappe.db.rollback()

	def test_unknown_purpose_without_oferta_refused(self):
		shop = frappe.get_all("Shop", pluck="name", limit=1)
		if not shop:
			self.skipTest("Do'kon yo'q")
		with patch("marketplace.phone_login.enabled", return_value=True), patch(
			"marketplace.phone_login.send_code"
		) as send:
			with self.assertRaisesRegex(frappe.ValidationError, "oferta"):
				api.sms_code(shop[0], "+998900000701", "ok", purpose="x", oferta=0)
			send.assert_not_called()
		self.assertFalse(frappe.db.exists("OTP Request", {"phone": "+998900000701"}))

	def test_phone_change_still_exempt(self):
		shop = frappe.get_all("Shop", pluck="name", limit=1)
		if not shop:
			self.skipTest("Do'kon yo'q")
		with patch("marketplace.phone_login.enabled", return_value=True), patch(
			"marketplace.phone_login.send_code", return_value={"rid": "r"}
		) as send, patch("marketplace.customers.current_customer", return_value=frappe._dict(customer="C")):
			api.sms_code(shop[0], "+998900000702", "ok", purpose="phone", oferta=0)
			send.assert_called_once()


class LoginCommitCase(UnitTestCase):
	"""M2: referal qismidagi DB xatosi sessiya qatorini bekor qilmasligi uchun avval commit."""

	setUp = test_phone_login.PhoneLoginCase.setUp
	tearDown = test_phone_login.PhoneLoginCase.tearDown
	_fake_send = test_phone_login.PhoneLoginCase._fake_send
	last_code = test_phone_login.PhoneLoginCase.last_code

	def test_commit_between_remember_and_referal(self):
		shop = frappe.get_all("Shop", pluck="name", limit=1)
		if not shop:
			self.skipTest("Do'kon yo'q")
		calls = []
		frappe.db.commit.side_effect = lambda: calls.append("commit")
		out = phone_login.send_code("+998900000801", captcha="ok")
		with patch("marketplace.phone_login._remember", side_effect=lambda *a, **k: calls.append("remember")), patch(
			"marketplace.phone_login._settle_referal", side_effect=lambda *a, **k: calls.append("settle")
		), patch("marketplace.customers.start_session", side_effect=lambda *a, **k: calls.append("session")):
			calls.clear()
			phone_login.login("+998900000801", self.last_code(), out["rid"], shop=shop[0], oferta=True)
		self.assertEqual(calls, ["session", "remember", "commit", "settle"])


class TelegramLinkCase(UnitTestCase):
	"""M3: sharh xabaridagi havola site_url() + /desk/ bilan."""

	def test_review_message_uses_site_url_and_desk(self):
		shop = frappe.get_all("Shop", pluck="name", limit=1)
		if not shop:
			self.skipTest("Do'kon yo'q")
		item = make_items(shop[0], 1)[0]
		r = test_sharh.make_review(shop[0], make_sharh_customer("TG havola mijozi"), item)
		with patch("marketplace.telegram_bot.site_url", return_value="https://site.example"), patch(
			"marketplace.telegram_bot.send_to_shop"
		) as send:
			sharh.xabar(r.name)
		text = send.call_args.args[1]
		self.assertIn(f"https://site.example/desk/tovar-sharhi/{r.name}", text)
		frappe.db.rollback()


class CoinTextCase(UnitTestCase):
	"""M5: Coin Tovar matni o'qishda unescape, ko'rsatishda bir marta escape."""

	setUp = test_coin.CoinCase.setUp
	tearDown = test_coin.CoinCase.tearDown

	def test_tovar_text_escaped_exactly_once(self):
		# Doc orqali saqlanadi (Frappe matnni ekranlab yozadi) — set_value emas
		t = frappe.get_doc(
			{"doctype": "Coin Tovar", "shop": self.shop, "nomi": "A & B <i>x</i>", "tavsif": "C & D <b>y</b>",
			 "rasm": "/files/test.png", "coin": 3, "faol": 1}
		).insert(ignore_permissions=True).name
		cust = make_customer("+998900000901", "Matn")
		s = coin.sahifa(cust, self.shop)
		tov = [x for x in s["tovarlar"] if x["name"] == t][0]
		out = frappe.render_template(
			'{% from "marketplace/templates/storefront/macros.html" import coin_tovar_card %}{{ coin_tovar_card(t) }}', {"t": tov}
		)
		self.assertIn("A &amp; B &lt;i&gt;x&lt;/i&gt;", out)
		self.assertNotIn("&amp;amp;", out)
		self.assertNotIn("&amp;lt;", out)


class CoinLeadStatsCase(UnitTestCase):
	"""M6: coin bilan olish so'rovlari sotuv statistikasiga kirmaydi."""

	def test_coin_leads_excluded_from_stats(self):
		from marketplace.sotuv import nazorat

		shop = frappe.get_all("Shop", pluck="name", limit=1)
		if not shop:
			self.skipTest("Do'kon yo'q")
		names = {}
		for manba in ("Coin", "Sayt"):
			names[manba] = frappe.get_doc(
				{"doctype": "Murojaat", "shop": shop[0], "telefon": "+998900001001", "ism": "Lid", "manba": manba, "holat": "Yangi"}
			).insert(ignore_permissions=True).name
		got = [r.name for r in nazorat._leads(shop[0], today(), today())]
		self.assertIn(names["Sayt"], got)
		self.assertNotIn(names["Coin"], got)
		frappe.db.rollback()
