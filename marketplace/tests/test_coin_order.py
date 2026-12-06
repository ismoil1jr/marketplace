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
		self.assertEqual(
			(item.shop, item.is_stock_item, item.is_published, item.mp_majburiy, item.mp_coin_sovga, item.disabled),
			(self.shop, 0, 0, 0, 1, 0),
		)
		# Murojaat ham qoladi — izohida buyurtma raqami, buyurtmaga bog'langan
		lead = frappe.get_doc("Murojaat", b.murojaat)
		self.assertIn(so.name, lead.izoh)
		self.assertEqual(lead.buyurtma, so.name)
		self.assertEqual(frappe.db.get_value("Sayt Mijozi", m, "coin"), 0)

	def test_technical_item_is_one_per_shop_and_never_public(self):
		_m, _c, b1, _r = self._buy("+998900000402")
		_m, _c, b2, _r = self._buy("+998900000403")
		code1 = frappe.db.get_value("Sales Order Item", {"parent": b1.sales_order}, "item_code")
		code2 = frappe.db.get_value("Sales Order Item", {"parent": b2.sales_order}, "item_code")
		self.assertEqual(code1, code2)
		self.assertEqual(frappe.db.count("Item", {"shop": self.shop, "mp_coin_sovga": 1}), 1)
		from marketplace import storefront

		shop = storefront.get_shop(self.shop)
		catalog = storefront._build_catalog(shop)
		self.assertNotIn(code1, [i["code"] for i in catalog["items"]])
		self.assertNotIn(code1, orders.mandatory_items(self.shop))
		self.assertEqual(storefront.get_cart_lines(shop, [{"code": code1, "qty": 1}]), [])
		with self.assertRaises(Exception):
			storefront.get_product(shop, code1)

	def test_technical_item_cannot_be_published(self):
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
				"docstatus": 1, "delivery_method": "Kuryer", "delivery_address": "Chilonzor 5, 12-uy",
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
		items = frappe.db.count("Item", {"mp_coin_sovga": 1})
		orders_before = frappe.db.count("Sales Order", {"customer": cust})
		with self.assertRaises(frappe.ValidationError):
			coin.sotib_ol(cust, self.shop, make_coin_tovar(self.shop, coin=30))
		self.assertEqual(frappe.db.count("Sales Order", {"customer": cust}), orders_before)
		self.assertEqual(frappe.db.count("Item", {"mp_coin_sovga": 1}), items)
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
		for method in ("Payme", "Click", "Naqd"):
			with self.assertRaises(frappe.ValidationError):
				orders.choose_payment(b.sales_order, method, frappe._dict(customer=cust))
		self.assertEqual(frappe.db.get_value("Sales Order", b.sales_order, "payment_method"), "Coin")

	def test_customer_can_set_address_until_delivered(self):
		_m, cust, b, _r = self._buy("+998900000411")
		who = frappe._dict(customer=cust)
		r = orders.update_address(b.sales_order, "  Yunusobod 4,   7-uy ", who)
		self.assertEqual(r["address"], "Yunusobod 4, 7-uy")
		self.assertEqual(frappe.db.get_value("Sales Order", b.sales_order, "delivery_address"), "Yunusobod 4, 7-uy")
		frappe.db.set_value("Sales Order", b.sales_order, "per_delivered", 100)
		with self.assertRaises(frappe.ValidationError):
			orders.update_address(b.sales_order, "Boshqa manzil 1", who)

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
		so = frappe.get_doc("Sales Order", b.sales_order)
		with self.assertRaises(frappe.ValidationError):
			payments.checkout_url(so, "Payme")
		shop = frappe._dict(name=self.shop)
		with self.assertRaises(payme.PaymeError):
			payme._order(shop, {"account": {"order_id": so.name}, "amount": 0})
		with self.assertRaises(click.ClickError):
			click._order(shop, frappe._dict(merchant_trans_id=so.name, amount=0))
		payments.mark_paid(so.name, "Payme", "x")
		self.assertEqual(frappe.db.get_value("Sales Order", so.name, "payment_method"), "Coin")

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

	def test_dokon_buyurtmalar_link_shows_coin_order(self):
		"""Dokon yon paneli «Buyurtmalar» filtri coin buyurtmani ham, to'lov kutilayotganini ham ko'rsatadi."""
		_m, _c, b, _r = self._buy("+998900000421")
		sidebar = json.loads((APP / "dokon/sidebar/dokon/dokon.json").read_text(encoding="utf-8"))
		link = next(i for i in sidebar["items"] if i.get("label") == "Buyurtmalar")
		filters = [f[1:] for f in json.loads(link["filters"])]
		found = frappe.get_all("Sales Order", filters=filters + [["name", "=", b.sales_order]], pluck="name")
		self.assertEqual(found, [b.sales_order])
		self.assertIn(["payment_status", "!=", "Bekor"], filters)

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
