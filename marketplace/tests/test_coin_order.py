"""Coin bilan olingan tovar — haqiqiy buyurtma (Sales Order): mijozning «Aktiv» tabida, Desk «Buyurtmalar»da va
menejer panelida «Coin bilan olingan» bo'lib turadi; ikki tomonlama sinxron (bekor — coin bir marta qaytadi)."""

import json
from pathlib import Path
from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase
from frappe.utils import add_days, now_datetime

from marketplace import coin, orders
from marketplace.tests.test_coin import make_customer_member, make_coin_tovar

APP = Path(__file__).resolve().parents[1]


def _quiet():
	"""Xabarlar (Desk, Telegram, murojaat) sinovda yuborilmaydi."""
	return [
		patch("marketplace.sotuv.murojaat._notify"),
		patch("marketplace.orders._notify_coin_order"),
	]


def make_user(shop, email, role, member_role):
	"""Do'kon a'zosi: rol (Has Role) + Shop Member qatori."""
	if not frappe.db.exists("User", email):
		frappe.get_doc({"doctype": "User", "email": email, "first_name": email.split("@")[0], "send_welcome_email": 0}).insert(
			ignore_permissions=True
		)
	frappe.get_doc({"doctype": "Has Role", "parent": email, "parenttype": "User", "parentfield": "roles", "role": role}).insert(
		ignore_permissions=True
	)
	frappe.get_doc(
		{"doctype": "Shop Member", "parent": shop, "parenttype": "Shop", "parentfield": "members", "user": email, "role": member_role}
	).insert(ignore_permissions=True)
	frappe.clear_cache(user=email)
	return email


def make_manager(shop, email="t1.menejer@example.com"):
	return make_user(shop, email, "Shop Sales Manager", "Sotuv menejer")


class CoinOrderCase(UnitTestCase):
	def setUp(self):
		shops = frappe.get_all("Shop", filters={"warehouse": ["is", "set"]}, pluck="name", order_by="creation", limit=2)
		if not shops:
			self.skipTest("Ombori bor do'kon yo'q")
		self.shop = shops[0]
		self.other_shop = shops[1] if len(shops) > 1 else None
		self.patches = _quiet()
		for p in self.patches:
			p.start()

	def tearDown(self):
		for p in self.patches:
			p.stop()
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def _buy(self, phone, price=30, balance=None, nomi=None):
		m, cust = make_customer_member(self.shop, phone, coin=price if balance is None else balance)
		t = make_coin_tovar(self.shop, coin=price)
		if nomi:
			frappe.db.set_value("Coin Tovar", t, "nomi", nomi)
		r = coin.sotib_ol(cust, self.shop, t)
		b = frappe.get_doc("Coin Buyurtma", r["buyurtma"])
		return m, cust, b, r

	def _refunds(self, m):
		return frappe.db.count("Coin Harakati", {"sayt_mijozi": m, "turi": "Qaytarildi"})

	# ---------- Yaratish ----------

	def test_purchase_creates_submitted_order_in_shop(self):
		leads = frappe.db.count("Murojaat")
		m, cust, b, r = self._buy("+998900000401", price=30, nomi="Termos")
		self.assertEqual(r["order"], b.sales_order)
		so = frappe.get_doc("Sales Order", b.sales_order)
		self.assertEqual(so.docstatus, 1)
		self.assertEqual(
			(so.shop, so.customer, so.customer_phone, so.payment_method, so.payment_status, so.order_source, so.mp_placed),
			(self.shop, cust, "+998900000401", "Coin", "To'langan", "Coin", 1),
		)
		self.assertEqual((so.coin_buyurtma, so.coin_miqdor), (b.name, 30))
		self.assertEqual(so.grand_total, 0)
		self.assertEqual(len(so.items), 1)
		line = so.items[0]
		self.assertEqual(line.rate, 0)
		self.assertIn("Termos", line.item_name)
		self.assertIn("(30 coin)", line.item_name)
		self.assertIn("Termos", line.description)
		item = frappe.db.get_value(
			"Item", line.item_code, ["shop", "is_stock_item", "is_published", "mp_majburiy", "mp_coin_sovga", "disabled"], as_dict=True
		)
		# Satr — shu sovg'aning o'z ombor tovari (qoldig'i bor), do'kon omboridan
		self.assertEqual(
			(item.shop, item.is_stock_item, item.is_published, item.mp_majburiy, item.mp_coin_sovga, item.disabled),
			(self.shop, 1, 0, 0, 1, 0),
		)
		self.assertEqual(line.item_code, frappe.db.get_value("Coin Tovar", b.coin_tovar, "item"))
		self.assertEqual(line.warehouse, frappe.db.get_value("Shop", self.shop, "warehouse"))
		# Murojaat yaratilmaydi — ish «Buyurtmalar»da (Coin Buyurtma.murojaat — faqat eski yozuvlar uchun)
		self.assertFalse(b.murojaat)
		self.assertEqual(frappe.db.count("Murojaat"), leads)
		self.assertEqual(frappe.db.get_value("Sayt Mijozi", m, "coin"), 0)

	def test_gift_item_is_one_per_coin_tovar_and_never_public(self):
		_m, _c, b1, _r = self._buy("+998900000402")
		_m, _c, b2, _r = self._buy("+998900000403")
		code1 = frappe.db.get_value("Sales Order Item", {"parent": b1.sales_order}, "item_code")
		code2 = frappe.db.get_value("Sales Order Item", {"parent": b2.sales_order}, "item_code")
		self.assertNotEqual(code1, code2)  # har sovg'aning o'z ombor tovari
		self.assertEqual(frappe.db.get_value("Item", code1, "mp_coin_tovar"), b1.coin_tovar)
		self.assertEqual(frappe.db.count("Item", {"mp_coin_tovar": b1.coin_tovar}), 1)
		from marketplace import storefront

		shop = storefront.get_shop(self.shop)
		catalog = storefront._build_catalog(shop)
		self.assertNotIn(code1, [i["code"] for i in catalog["items"]])
		self.assertNotIn(code1, orders.mandatory_items(self.shop))
		self.assertEqual(storefront.get_cart_lines(shop, [{"code": code1, "qty": 1}]), [])
		with self.assertRaises(Exception):
			storefront.get_product(shop, code1)

	def test_gift_item_cannot_be_published(self):
		_m, _c, b, _r = self._buy("+998900000404")
		code = frappe.db.get_value("Sales Order Item", {"parent": b.sales_order}, "item_code")
		item = frappe.get_doc("Item", code)
		item.is_published = 1
		item.mp_majburiy = 1
		item.save(ignore_permissions=True)
		self.assertEqual(frappe.db.get_value("Item", code, ["is_published", "mp_majburiy"]), (0, 0))

	def test_delivery_copied_from_last_order_in_shop(self):
		m, cust = make_customer_member(self.shop, "+998900000405", coin=30)
		past = frappe.get_doc(
			{
				"doctype": "Sales Order", "name": frappe.generate_hash(length=10), "shop": self.shop, "customer": cust,
				"docstatus": 1, "mp_placed": 1, "delivery_method": "Kuryer", "delivery_address": "Chilonzor 5, 12-uy",
				"transaction_date": frappe.utils.today(), "creation": add_days(now_datetime(), -3), "modified": now_datetime(),
				"owner": "Administrator", "modified_by": "Administrator",
			}
		)
		past.db_insert()
		r = coin.sotib_ol(cust, self.shop, make_coin_tovar(self.shop, coin=30))
		so = frappe.db.get_value("Sales Order", r["order"], ["delivery_method", "delivery_address"], as_dict=True)
		self.assertEqual((so.delivery_method, so.delivery_address), ("Kuryer", "Chilonzor 5, 12-uy"))

	def test_delivery_default_is_courier_without_address(self):
		_m, _c, b, _r = self._buy("+998900000406")
		so = frappe.db.get_value("Sales Order", b.sales_order, ["delivery_method", "delivery_address"], as_dict=True)
		self.assertEqual(so.delivery_method, "Kuryer")
		self.assertFalse(so.delivery_address)

	def test_not_enough_coin_creates_nothing(self):
		m, cust = make_customer_member(self.shop, "+998900000407", coin=10)
		t = make_coin_tovar(self.shop, coin=30)
		items = frappe.db.count("Item", {"mp_coin_sovga": 1})
		bin_before = frappe.db.get_value("Bin", {"item_code": frappe.db.get_value("Coin Tovar", t, "item")}, ["actual_qty", "reserved_qty"])
		orders_before = frappe.db.count("Sales Order", {"customer": cust})
		with self.assertRaises(frappe.ValidationError):
			coin.sotib_ol(cust, self.shop, t)
		self.assertEqual(frappe.db.count("Sales Order", {"customer": cust}), orders_before)
		self.assertEqual(frappe.db.count("Item", {"mp_coin_sovga": 1}), items)
		self.assertEqual(
			frappe.db.get_value("Bin", {"item_code": frappe.db.get_value("Coin Tovar", t, "item")}, ["actual_qty", "reserved_qty"]),
			bin_before,
		)
		self.assertEqual(frappe.db.count("Coin Harakati", {"sayt_mijozi": m, "turi": "Xarid"}), 0)
		self.assertEqual(frappe.db.count("Coin Buyurtma", {"sayt_mijozi": m}), 0)

	def test_order_failure_charges_nothing(self):
		m, cust = make_customer_member(self.shop, "+998900000408", coin=30)
		t = make_coin_tovar(self.shop, coin=30)
		with patch("marketplace.orders.create_coin_order", side_effect=frappe.ValidationError("xato")):
			with self.assertRaises(frappe.ValidationError):
				coin.sotib_ol(cust, self.shop, t)
		self.assertEqual(frappe.db.get_value("Sayt Mijozi", m, "coin"), 30)
		self.assertEqual(frappe.db.count("Coin Buyurtma", {"sayt_mijozi": m}), 0)
		self.assertEqual(frappe.db.count("Coin Harakati", {"sayt_mijozi": m, "turi": "Xarid"}), 0)
		self.assertEqual(frappe.db.count("Murojaat", {"telefon": "+998900000408", "manba": "Coin"}), 0)

	# ---------- Mijoz tomoni ----------

	def test_customer_sees_coin_order_in_active(self):
		_m, cust, b, _r = self._buy("+998900000409", price=30)
		active, done = orders.list_orders_for_customer(frappe._dict(customer=cust), self.shop)
		row = next(o for o in active if o.name == b.sales_order)
		self.assertEqual((row.state, row.state_label), ("coin", "Coin bilan olingan"))
		self.assertEqual(row.coin_miqdor, 30)
		self.assertIn("coin", orders.ACTIVE_STATES)
		detail = orders.get_order_for_customer(b.sales_order, frappe._dict(customer=cust))
		self.assertEqual((detail.state, detail.coin_miqdor), ("coin", 30))

	def test_order_state_keeps_cancelled_and_delivered(self):
		base = {"payment_method": "Coin", "payment_status": "To'langan", "docstatus": 1, "status": "To Deliver and Bill", "per_delivered": 0}
		self.assertEqual(orders.order_state(frappe._dict(base))[0], "coin")
		self.assertEqual(orders.order_state(frappe._dict(base, docstatus=2))[0], "cancelled")
		self.assertEqual(orders.order_state(frappe._dict(base, payment_status="Bekor"))[0], "cancelled")
		self.assertEqual(orders.order_state(frappe._dict(base, per_delivered=100)), ("delivered", "Topshirildi · coin bilan"))

	def test_choose_payment_refuses_coin_order(self):
		_m, cust, b, _r = self._buy("+998900000410")
		# Holat qandaydir «Kutilmoqda»ga qaytib qolsa ham: «allaqachon to'langan» tekshiruvi emas, coin himoyasi to'xtatadi
		frappe.db.set_value("Sales Order", b.sales_order, "payment_status", "Kutilmoqda", update_modified=False)
		for method in ("Payme", "Click", "Naqd"):
			with self.assertRaisesRegex(frappe.ValidationError, "coin bilan olingan"):
				orders.choose_payment(b.sales_order, method, frappe._dict(customer=cust))
		self.assertEqual(frappe.db.get_value("Sales Order", b.sales_order, "payment_method"), "Coin")

	def test_customer_can_set_address_until_handed_to_courier(self):
		_m, cust, b, _r = self._buy("+998900000411")
		who = frappe._dict(customer=cust)
		r = orders.update_address(b.sales_order, "  Yunusobod 4,   7-uy ", who)
		self.assertEqual(r["address"], "Yunusobod 4, 7-uy")
		self.assertEqual(frappe.db.get_value("Sales Order", b.sales_order, "delivery_address"), "Yunusobod 4, 7-uy")
		self.assertTrue(orders.coin_address_editable(orders.get_order_for_customer(b.sales_order, who)))
		# Menejer «Oladi» dedi — buyurtma kuryer va upakovkachiga o'tdi: manzil endi faqat do'kon orqali
		for values in ({"mp_aloqa_natija": "Oladi"}, {"mp_packed": 1}, {"per_delivered": 100}):
			frappe.db.set_value("Sales Order", b.sales_order, {"mp_aloqa_natija": None, "mp_packed": 0, "per_delivered": 0, **values})
			with self.assertRaises(frappe.ValidationError):
				orders.update_address(b.sales_order, "Boshqa manzil 1", who)
			self.assertFalse(orders.coin_address_editable(orders.get_order_for_customer(b.sales_order, who)))
		self.assertEqual(frappe.db.get_value("Sales Order", b.sales_order, "delivery_address"), "Yunusobod 4, 7-uy")

	# ---------- Sinxron: bekor va topshirish ----------

	def test_seller_cancel_refunds_once(self):
		from marketplace import seller_desk

		m, _c, b, _r = self._buy("+998900000412", price=30)
		seller_desk.cancel_order(b.sales_order, "sinov")
		self.assertEqual(frappe.db.get_value("Sales Order", b.sales_order, "docstatus"), 2)
		self.assertEqual(frappe.db.get_value("Coin Buyurtma", b.name, "holat"), "Bekor")
		self.assertEqual(frappe.db.get_value("Sayt Mijozi", m, "coin"), 30)
		self.assertEqual(self._refunds(m), 1)

	def test_payment_status_bekor_alone_refunds_once(self):
		m, _c, b, _r = self._buy("+998900000413", price=30)
		so = frappe.get_doc("Sales Order", b.sales_order)
		so.db_set("payment_status", "Bekor")
		so.db_set("payment_status", "Bekor")
		self.assertEqual(frappe.db.get_value("Coin Buyurtma", b.name, "holat"), "Bekor")
		self.assertEqual(self._refunds(m), 1)

	def test_desk_cancel_of_order_refunds_once(self):
		m, _c, b, _r = self._buy("+998900000414", price=30)
		so = frappe.get_doc("Sales Order", b.sales_order)
		so.flags.ignore_permissions = True
		so.cancel()
		self.assertEqual(frappe.db.get_value("Coin Buyurtma", b.name, "holat"), "Bekor")
		self.assertEqual(frappe.db.get_value("Sales Order", b.sales_order, "payment_status"), "Bekor")
		self.assertEqual(self._refunds(m), 1)

	def test_coin_buyurtma_bekor_cancels_order_once(self):
		m, _c, b, _r = self._buy("+998900000415", price=30)
		b.holat = "Bekor"
		b.save(ignore_permissions=True)
		so = frappe.db.get_value("Sales Order", b.sales_order, ["docstatus", "payment_status"], as_dict=True)
		self.assertEqual((so.docstatus, so.payment_status), (2, "Bekor"))
		self.assertEqual(frappe.db.get_value("Sayt Mijozi", m, "coin"), 30)
		self.assertEqual(self._refunds(m), 1)
		b.reload()
		b.save(ignore_permissions=True)
		self.assertEqual(self._refunds(m), 1)

	def test_refund_never_twice_even_if_ledger_already_has_it(self):
		m, _c, b, _r = self._buy("+998900000416", price=30)
		coin.harakat(m, 30, "Qaytarildi", coin_buyurtma=b.name, izoh="oldin")
		b.holat = "Bekor"
		b.save(ignore_permissions=True)
		self.assertEqual(self._refunds(m), 1)

	def test_delivered_marks_bajarildi(self):
		from marketplace import seller_desk

		m, cust, b, _r = self._buy("+998900000417", price=30)
		seller_desk.mark_delivered(b.sales_order)
		self.assertEqual(frappe.db.get_value("Coin Buyurtma", b.name, "holat"), "Bajarildi")
		self.assertGreaterEqual(frappe.db.get_value("Sales Order", b.sales_order, "per_delivered"), 100)
		self.assertEqual(frappe.db.get_value("Sayt Mijozi", m, "coin"), 0)
		active, done = orders.list_orders_for_customer(frappe._dict(customer=cust), self.shop)
		row = next(o for o in done if o.name == b.sales_order)
		self.assertEqual((row.state, row.state_label), ("delivered", "Topshirildi · coin bilan"))

	# ---------- Xavfsizlik ----------

	def test_abandoned_cleanup_skips_coin_orders(self):
		_m, _c, b, _r = self._buy("+998900000418")
		# Hatto holati buzilib qolsa ham (to'lanmagan, do'konga yuborilmagan, 2 kun oldin) — coin buyurtma tegilmaydi
		frappe.db.set_value(
			"Sales Order", b.sales_order,
			{"mp_placed": 0, "payment_status": "Kutilmoqda", "creation": add_days(now_datetime(), -2)}, update_modified=False,
		)
		self.assertNotIn(b.sales_order, orders.abandoned_orders())
		# Oddiy tashlab ketilgan sayt buyurtmasi (to'lov turi tanlanmagan) esa avvalgidek bekor qilinadi
		plain = frappe.get_doc(
			{
				"doctype": "Sales Order", "name": frappe.generate_hash(length=10), "shop": self.shop, "customer": _c,
				"docstatus": 1, "mp_placed": 0, "payment_status": "Kutilmoqda", "transaction_date": frappe.utils.today(),
				"creation": add_days(now_datetime(), -2), "modified": now_datetime(), "owner": "Administrator", "modified_by": "Administrator",
			}
		)
		plain.db_insert()
		self.assertIn(plain.name, orders.abandoned_orders())

	def test_gateways_refuse_coin_orders(self):
		from marketplace import click, payme, payments

		_m, _c, b, _r = self._buy("+998900000419")
		# «To'langan» tekshiruvlari ham to'xtatardi — himoyani alohida sinash uchun holatni «Kutilmoqda»ga qaytaramiz
		frappe.db.set_value("Sales Order", b.sales_order, "payment_status", "Kutilmoqda", update_modified=False)
		so = frappe.get_doc("Sales Order", b.sales_order)
		with self.assertRaisesRegex(frappe.ValidationError, "coin bilan olingan"):
			payments.checkout_url(so, "Payme")
		shop = frappe._dict(name=self.shop)
		with self.assertRaises(payme.PaymeError) as e:
			payme._order(shop, {"account": {"order_id": so.name}, "amount": 0})
		self.assertEqual(e.exception.code, -31050)
		with self.assertRaises(click.ClickError) as e:
			click._order(shop, frappe._dict(merchant_trans_id=so.name, amount=0))
		self.assertEqual(e.exception.code, -5)
		with patch("marketplace.seller_desk.notify_shop"), patch("marketplace.seller_desk.notify_couriers"):
			payments.mark_paid(so.name, "Payme", "x")
		self.assertEqual(
			frappe.db.get_value("Sales Order", so.name, ["payment_method", "payment_status"]), ("Coin", "Kutilmoqda")
		)

	def test_no_payment_receipt_for_coin_order(self):
		from marketplace import receipts

		_m, cust, b, _r = self._buy("+998900000423")
		with self.assertRaises(frappe.ValidationError):
			receipts.receipt_pdf(b.sales_order, frappe._dict(customer=cust))

	def test_other_shop_seller_cannot_see_coin_order(self):
		if not self.other_shop:
			self.skipTest("Ikkinchi do'kon yo'q")
		_m, _c, b, _r = self._buy("+998900000420")
		email = "coin.boshqa@example.com"
		frappe.get_doc({"doctype": "User", "email": email, "first_name": "Boshqa", "send_welcome_email": 0}).insert(ignore_permissions=True)
		frappe.get_doc(
			{"doctype": "Has Role", "parent": email, "parenttype": "User", "parentfield": "roles", "role": "Shop Seller"}
		).insert(ignore_permissions=True)
		frappe.get_doc(
			{"doctype": "Shop Member", "parent": self.other_shop, "parenttype": "Shop", "parentfield": "members", "user": email, "role": "Xodim"}
		).insert(ignore_permissions=True)
		frappe.clear_cache(user=email)
		frappe.set_user(email)
		self.assertFalse(frappe.has_permission("Sales Order", "read", b.sales_order))
		self.assertNotIn(b.sales_order, frappe.get_list("Sales Order", pluck="name", limit_page_length=0))

	# ---------- Desk va panellar ----------

	def test_panels_label_coin_orders(self):
		from marketplace import kuryer, upakovka
		from marketplace.sotuv import api as sotuv_api

		_m, _c, b, _r = self._buy("+998900000422", price=30)
		so = frappe.get_doc("Sales Order", b.sales_order)
		self.assertEqual(upakovka._row(so)["coin"], 30)
		self.assertEqual(kuryer._row(so, "Do'kon", {})["coin"], 30)
		self.assertEqual(sotuv_api._state(so), "Coin bilan olingan")
		# Menejer panelida «Yangi» bo'limiga tushadi: manzil va yetkazishni telefonda aniqlashtiradi
		names = [r.name for r in sotuv_api._view_rows("yangi", self.shop)]
		self.assertIn(b.sales_order, names)
		self.assertGreaterEqual(sotuv_api._view_count("yangi", self.shop), 1)
		frappe.db.set_value("Sales Order", b.sales_order, "mp_aloqa_natija", "Oladi")
		self.assertNotIn(b.sales_order, [r.name for r in sotuv_api._view_rows("yangi", self.shop)])

	def test_setup_has_coin_options_and_fields(self):
		from marketplace.setup import CUSTOM_FIELDS

		so = {f["fieldname"]: f for f in CUSTOM_FIELDS["Sales Order"]}
		self.assertIn("Coin", so["payment_method"]["options"].split("\n"))
		self.assertIn("Coin", so["order_source"]["options"].split("\n"))
		self.assertEqual((so["coin_buyurtma"]["fieldtype"], so["coin_buyurtma"]["options"], so["coin_buyurtma"]["read_only"]), ("Link", "Coin Buyurtma", 1))
		self.assertEqual((so["coin_miqdor"]["fieldtype"], so["coin_miqdor"]["label"], so["coin_miqdor"]["read_only"]), ("Int", "Coin", 1))
		cb = frappe.get_meta("Coin Buyurtma").get_field("sales_order")
		self.assertEqual((cb.fieldtype, cb.options, cb.read_only), ("Link", "Sales Order", 1))


class CoinOrderFixCase(UnitTestCase):
	"""Tuzatish (fix round 1): boshqa murojaatlarga tegmaslik, texnik tovar ko'rinmasligi, menejer tasdig'i,
	bitta xabar, qolgan himoyalar."""

	setUp = CoinOrderCase.setUp
	tearDown = CoinOrderCase.tearDown
	_buy = CoinOrderCase._buy
	_refunds = CoinOrderCase._refunds

	def _technical_item(self):
		"""Coin sovg'asining ombor tovari (har Coin Tovar'ga bittadan, coin_ombor.ensure_item)."""
		return frappe.db.get_value("Coin Tovar", make_coin_tovar(self.shop, coin=30), "item")

	# ---------- I1: mijozning boshqa murojaatlari ----------

	def test_coin_order_never_closes_other_leads(self):
		from marketplace.sotuv import murojaat

		phone = "+998900000431"
		lead = frappe.get_doc(
			{"doctype": "Murojaat", "shop": self.shop, "telefon": phone, "ism": "Instagram mijoz", "manba": "Instagram", "holat": "Yangi"}
		).insert(ignore_permissions=True)
		frappe.db.set_value("Murojaat", lead.name, "creation", add_days(now_datetime(), -1), update_modified=False)
		_m, _c, b, _r = self._buy(phone)
		murojaat._sync_orders(self.shop)
		self.assertEqual(frappe.db.get_value("Murojaat", lead.name, ["holat", "buyurtma"]), ("Yangi", None))
		# Coin xaridi murojaat yaratmaydi — ish «Buyurtmalar»da
		self.assertFalse(b.murojaat)
		self.assertEqual(frappe.db.count("Murojaat", {"telefon": lead.telefon}), 1)

	# ---------- I2: texnik tovar ombor va katalog ko'rinishlarida yo'q ----------

	def test_technical_item_hidden_from_stock_views(self):
		from marketplace import inventory, telegram_bot
		from marketplace.stock_page import shop_products

		code = self._technical_item()
		products = shop_products(self.shop)["products"]
		self.assertNotIn(code, [p["code"] for p in products])
		with patch("marketplace.telegram_bot.token", return_value="x"), patch("marketplace.telegram_bot.send_to_shop") as sent:
			inventory.check_low_stock(self.shop, [code])
			sent.assert_not_called()
			inventory.daily_low_stock_digest()
		gift_name = frappe.db.get_value("Item", code, "item_name")
		for call in sent.call_args_list:
			self.assertNotIn(gift_name, call.args[1])
		with patch("marketplace.telegram_bot.seller_shop_names", return_value={self.shop: "Do'kon"}), \
			patch("marketplace.telegram_bot.admin_ids", return_value=[]), patch("marketplace.telegram_bot._day_lines", return_value=[]):
			text = telegram_bot.seller_greeting("Ali", "1")
		self.assertIn(f"{len(products)} ta tovar", text)

	def test_technical_item_hidden_from_seller_panel_and_lists(self):
		from marketplace import panel
		from marketplace.sotuv import murojaat

		code = self._technical_item()
		self.assertNotIn(code, [p["code"] for p in panel.list_products(self.shop)])
		for call in (
			lambda: panel.get_product(code, self.shop),
			lambda: panel.set_published(code, 1, self.shop),
			lambda: panel.archive_product(code, self.shop),
			lambda: panel.save_product({"code": code, "name": "Coin sovg‘asi", "price": 1000, "group": frappe.db.get_value("Item", code, "item_group")}, self.shop),
		):
			with self.assertRaises(frappe.PermissionError):
				call()
		self.assertEqual(frappe.db.get_value("Item", code, ["is_published", "disabled"]), (0, 0))
		frappe.set_user(make_manager(self.shop))
		self.assertNotIn(code, [i.name for i in murojaat.lead_items()])
		self.assertNotIn(code, [i.name for i in murojaat.item_search("coin")])
		# Desk «Tovarlar» ro'yxati (do'kon egasi)
		frappe.set_user(make_user(self.shop, "t1.tovar.ega@example.com", "Shop Seller", "Ega"))
		listed = frappe.get_list("Item", pluck="name", limit_page_length=0)
		self.assertTrue(listed)
		self.assertNotIn(code, listed)

	def test_technical_item_has_no_tovar_id(self):
		from marketplace.sotuv import murojaat

		code = self._technical_item()
		self.assertEqual(frappe.db.get_value("Item", code, "mp_tovar_id"), 0)
		frappe.db.set_value("Item", code, "mp_tovar_id", 99, update_modified=False)
		murojaat.fill_tovar_ids()
		self.assertEqual(frappe.db.get_value("Item", code, "mp_tovar_id"), 0)

	# ---------- I3: kuryer va upakovkachi — menejer «Oladi»dan keyin ----------

	def _deliveries(self):
		from marketplace import kuryer

		return [r.name for r in kuryer._rows(self.shop, "active", ["name"])]

	def test_coin_order_waits_for_manager_before_courier_and_packer(self):
		from marketplace import upakovka
		from marketplace.permissions import courier_ready
		from marketplace.sotuv import api as sotuv_api

		_m, _c, b, _r = self._buy("+998900000432")
		frappe.db.set_value("Sales Order", b.sales_order, "delivery_address", "Chilonzor 7, 3-uy")
		so = frappe.get_doc("Sales Order", b.sales_order)
		self.assertFalse(courier_ready(so))
		self.assertFalse(upakovka._confirmed(so))
		self.assertNotIn(so.name, self._deliveries())
		courier = make_user(self.shop, "t1.kuryer@example.com", "Shop Courier", "Kuryer")
		frappe.set_user(courier)
		self.assertNotIn(so.name, frappe.get_list("Sales Order", pluck="name", limit_page_length=0))
		frappe.set_user(make_manager(self.shop))
		with patch("marketplace.seller_desk.notify_couriers") as couriers:
			sotuv_api.save_result(so.name, "Qo‘ng‘iroq", "Oladi")
		couriers.assert_called_once()
		frappe.set_user("Administrator")
		so.reload()
		self.assertTrue(courier_ready(so))
		self.assertTrue(upakovka._confirmed(so))
		self.assertIn(so.name, self._deliveries())
		frappe.set_user(courier)
		self.assertIn(so.name, frappe.get_list("Sales Order", pluck="name", limit_page_length=0))

	def test_oladi_needs_address_for_courier_coin_order(self):
		from marketplace.sotuv import api as sotuv_api

		_m, _c, b, _r = self._buy("+998900000433")
		self.assertFalse(frappe.db.get_value("Sales Order", b.sales_order, "delivery_address"))
		frappe.set_user(make_manager(self.shop))
		with patch("marketplace.seller_desk.notify_couriers") as couriers:
			with self.assertRaisesRegex(frappe.ValidationError, "manzil"):
				sotuv_api.save_result(b.sales_order, "Qo‘ng‘iroq", "Oladi")
			couriers.assert_not_called()
			self.assertFalse(frappe.db.get_value("Sales Order", b.sales_order, "mp_aloqa_natija"))
			# Menejer manzilni yozsa — o'tadi
			sotuv_api.save_result(b.sales_order, "Qo‘ng‘iroq", "Oladi", manzil="Yunusobod 2, 5-uy")
			couriers.assert_called_once()
		self.assertEqual(frappe.db.get_value("Sales Order", b.sales_order, "delivery_address"), "Yunusobod 2, 5-uy")

	def test_coin_pickup_order_goes_to_packers_after_oladi(self):
		from marketplace import upakovka
		from marketplace.sotuv import api as sotuv_api

		with patch("marketplace.orders._last_delivery", return_value=("O'zim olaman", None)):
			_m, _c, b, _r = self._buy("+998900000434")
		so = frappe.get_doc("Sales Order", b.sales_order)
		self.assertEqual(so.delivery_method, "O'zim olaman")
		self.assertFalse(upakovka._confirmed(so))
		frappe.set_user(make_manager(self.shop))
		with patch("marketplace.upakovka.notify_packers") as packers, patch("marketplace.seller_desk.notify_couriers") as couriers:
			sotuv_api.save_result(so.name, "Qo‘ng‘iroq", "Oladi")
		packers.assert_called_once()
		couriers.assert_not_called()
		so.reload()
		self.assertTrue(upakovka._confirmed(so))

	# ---------- I4: bitta xabar ----------

	def test_one_coin_notification_per_purchase(self):
		from marketplace.permissions import COURIER_MEMBERS, PACKER_MEMBERS

		for p in self.patches:
			p.stop()
		self.patches = []
		make_manager(self.shop)
		make_user(self.shop, "t1.upak@example.com", "Shop Packer", "Upakovkachi")
		make_user(self.shop, "t1.kuryer2@example.com", "Shop Courier", "Kuryer")
		with patch("frappe.enqueue") as enq:
			_m, _c, b, _r = self._buy("+998900000435", price=30, nomi="Termos")
		jobs = [c.args[0] if c.args else c.kwargs.get("method") for c in enq.call_args_list]
		self.assertEqual([j for j in jobs if str(j).startswith("marketplace.")], ["marketplace.telegram_bot.notify_coin_order"])
		logs = frappe.get_all(
			"Notification Log", filters={"document_name": b.sales_order}, fields=["for_user", "subject", "document_type"]
		)
		members = frappe.get_all("Shop Member", filters={"parent": self.shop, "parenttype": "Shop"}, fields=["user", "role"])
		quiet = set(COURIER_MEMBERS) | set(PACKER_MEMBERS)
		expected = sorted({m.user for m in members if m.role not in quiet} - {m.user for m in members if m.role in quiet})
		self.assertEqual(sorted(log.for_user for log in logs), expected)
		for log in logs:
			self.assertEqual(log.document_type, "Sales Order")
			self.assertTrue(log.subject.startswith("🪙 Coin bilan olingan: Termos (30 coin) · " + b.sales_order + " · "))
			self.assertIn("+998900000435", log.subject)
			self.assertNotIn("so‘m", log.subject)

	def test_coin_telegram_once_per_chat_and_labelled(self):
		from marketplace import telegram_bot

		_m, _c, b, _r = self._buy("+998900000436", price=30, nomi="Termos")
		frappe.db.set_value("Shop", self.shop, {"telegram_ids": "111\n222", "murojaat_telegram_ids": "222, 333"})
		sent = []
		with patch("marketplace.telegram_bot.token", return_value="x"), patch("marketplace.telegram_bot.admin_ids", return_value=["111", "444"]), \
			patch("marketplace.telegram_bot.send", side_effect=lambda chat, text, **kw: sent.append((chat, text))):
			telegram_bot.notify_coin_order(b.sales_order)
		self.assertEqual(sorted(chat for chat, _t in sent), ["111", "222", "333", "444"])
		for _chat, text in sent:
			self.assertIn("🪙 Coin bilan olingan", text)
			self.assertIn("Termos (30 coin)", text)
			self.assertIn(b.sales_order, text)
			self.assertNotIn("so‘m", text)
		so = frappe.get_doc("Sales Order", b.sales_order)
		text = telegram_bot.order_text(so, "Do'kon")
		self.assertIn("🪙", text)
		self.assertNotIn("so‘m", text)

	# ---------- Minor ----------

	def test_sync_ignores_forged_coin_link(self):
		"""M1: boshqa buyurtma (boshqa do'kon yoki Coin Buyurtma'ga bog'lanmagan) «Bekor» bo'lsa ham coin qaytmaydi."""
		from marketplace import storefront

		m, cust, b, _r = self._buy("+998900000437", price=30)
		forged = frappe.get_doc(
			{
				"doctype": "Sales Order", "company": frappe.defaults.get_global_default("company"), "customer": cust,
				"transaction_date": frappe.utils.today(), "delivery_date": add_days(frappe.utils.today(), 2),
				"shop": self.shop, "payment_status": "Bekor", "coin_buyurtma": b.name, "coin_miqdor": 30,
				"set_warehouse": frappe.db.get_value("Shop", self.shop, "warehouse"),
				"selling_price_list": storefront._selling_price_list(),
				"items": [{"item_code": frappe.db.get_value("Coin Tovar", b.coin_tovar, "item"), "qty": 1, "rate": 0, "delivery_date": add_days(frappe.utils.today(), 2)}],
			}
		)
		forged.flags.ignore_permissions = True
		forged.insert()
		self.assertEqual(frappe.db.get_value("Coin Buyurtma", b.name, "holat"), "Yangi")
		self.assertEqual(self._refunds(m), 0)
		self.assertEqual(frappe.db.get_value("Sales Order", b.sales_order, "docstatus"), 1)

	def test_cancel_coin_buyurtma_of_closed_order_explains(self):
		"""M2: yopilgan (Closed) buyurtma — tushunarli xabar, coin qaytmaydi, hech narsa o'zgarmaydi."""
		from erpnext.selling.doctype.sales_order.sales_order import update_status

		m, _c, b, _r = self._buy("+998900000438", price=30)
		update_status("Closed", b.sales_order)
		b.reload()
		b.holat = "Bekor"
		with self.assertRaisesRegex(frappe.ValidationError, "qayta oching"):
			b.save(ignore_permissions=True)
		self.assertEqual(self._refunds(m), 0)

	def test_last_delivery_ignores_abandoned_and_cancelled(self):
		"""M6: tashlab ketilgan savat (mp_placed=0) va bekor qilingan buyurtma «oxirgi buyurtma» emas."""
		m, cust = make_customer_member(self.shop, "+998900000439", coin=30)

		def past(days, **values):
			doc = frappe.get_doc(
				{
					"doctype": "Sales Order", "name": frappe.generate_hash(length=10), "shop": self.shop, "customer": cust,
					"docstatus": 1, "mp_placed": 1, "payment_status": "Kutilmoqda", "transaction_date": frappe.utils.today(),
					"creation": add_days(now_datetime(), -days), "modified": now_datetime(), "owner": "Administrator",
					"modified_by": "Administrator", **values,
				}
			)
			doc.db_insert()

		past(5, delivery_method="Kuryer", delivery_address="Sergeli 3, 9-uy")
		past(3, delivery_method="O'zim olaman", mp_placed=0)
		past(2, delivery_method="O'zim olaman", docstatus=2, payment_status="Bekor")
		past(1, delivery_method="O'zim olaman", payment_status="Bekor")
		shop = frappe.db.get_value("Shop", self.shop, ["name", "enable_pickup"], as_dict=True)
		shop.enable_pickup = 1
		self.assertEqual(orders._last_delivery(shop, cust), ("Kuryer", "Sergeli 3, 9-uy"))

	def test_after_delivery_only_admin_cancels(self):
		"""M7: topshirilgan coin buyurtmani do'kon xodimi bekor qila olmaydi (coin qaytmaydi) — faqat admin."""
		from marketplace import seller_desk

		m, _c, b, _r = self._buy("+998900000440", price=30)
		seller_desk.mark_delivered(b.sales_order)
		self.assertEqual(frappe.db.get_value("Coin Buyurtma", b.name, "holat"), "Bajarildi")
		seller = make_user(self.shop, "t1.ega@example.com", "Shop Seller", "Ega")
		frappe.set_user(seller)
		cb = frappe.get_doc("Coin Buyurtma", b.name)
		cb.holat = "Bekor"
		with self.assertRaises((frappe.PermissionError, frappe.ValidationError)):
			cb.save()
		self.assertEqual(self._refunds(m), 0)
		frappe.set_user("Administrator")
		cb = frappe.get_doc("Coin Buyurtma", b.name)
		cb.holat = "Bekor"
		cb.save()
		self.assertEqual(self._refunds(m), 1)

	def test_coin_orders_not_sales_in_kpis(self):
		"""M8: menejerning coin buyurtmadagi «Oladi»si sotuv emas; hisobotda coin buyurtmalar sotuv/son KPI'ga kirmaydi."""
		from marketplace import reports
		from marketplace.sotuv import api as sotuv_api
		from marketplace.sotuv import nazorat

		day = frappe.utils.getdate()
		before = reports._summary(self.shop, day, day)
		_m, _c, b, _r = self._buy("+998900000441", price=30)
		frappe.db.set_value("Sales Order", b.sales_order, "delivery_address", "Olmazor 1, 1-uy")
		manager = make_manager(self.shop)
		frappe.set_user(manager)
		with patch("marketplace.seller_desk.notify_couriers"):
			sotuv_api.save_result(b.sales_order, "Qo‘ng‘iroq", "Oladi")
		frappe.set_user("Administrator")
		row = next(r for r in nazorat._managers(self.shop, day, day) if r["user"] == manager)
		self.assertEqual((row["sales"], row["oladi"]), (0, 1))
		after = reports._summary(self.shop, day, day)
		self.assertEqual({k: after[k] for k in ("orders", "paid", "pending", "delivered")}, {k: before[k] for k in ("orders", "paid", "pending", "delivered")})
		methods = {r["method"]: r for r in reports._payment_methods(self.shop, day, day)}
		self.assertGreaterEqual(methods["Coin"]["orders"], 1)
		top = reports._top_products(self.shop, day, day)
		gift_item = frappe.db.get_value("Coin Tovar", b.coin_tovar, "item")
		self.assertNotIn(gift_item, [r["item_code"] for r in top["by_qty"] + top["by_amount"]])

	def test_labels_after_delivery_and_add_lines(self):
		"""M11: topshirilgan coin buyurtma panelda «topshirildi»; unga tovar qo'shib bo'lmaydi (coin haqida xabar)."""
		from marketplace import seller_desk
		from marketplace.sotuv import api as sotuv_api

		_m, _c, b, _r = self._buy("+998900000442", price=30)
		so = frappe.get_doc("Sales Order", b.sales_order)
		with self.assertRaisesRegex(frappe.ValidationError, "[Cc]oin"):
			orders.add_lines(so, [{"code": "x", "qty": 1}])
		seller_desk.mark_delivered(so.name)
		so.reload()
		self.assertEqual(sotuv_api._state(so), "Coin · topshirildi")
