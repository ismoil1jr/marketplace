"""Desk «Buyurtmalar» (Dokon yon paneli va sotuvchining Sales Order ro'yxati): avvalgidek to'lovi kutilayotgan
buyurtmalar + hali topshirilmagan coin buyurtmalar — boshqa hech narsa.

Frappe ro'yxati OR filtrni bilmaydi, shuning uchun saqlanadigan belgi (Sales Order.mp_buyurtmalarda). U har bir
yozish yo'lida yangilanadi: har yo'lga alohida sinov."""

import json
from pathlib import Path
from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase
from frappe.utils import add_days, add_to_date, now_datetime, today

from marketplace import coin, orders, payments, seller_desk, storefront
from marketplace.tests.test_coin import make_coin_tovar, make_customer_member
from marketplace.tests.test_coin_order import make_manager

APP = Path(__file__).resolve().parents[1]
FLAG = "mp_buyurtmalarda"


def flag(name):
	return frappe.db.get_value("Sales Order", name, FLAG)


def service_item(shop):
	"""Ombor tovari bo'lmagan oddiy sinov tovari (qoldiq kerak emas)."""
	code = f"{shop}-t1-sinov-xizmat"
	if frappe.db.exists("Item", code):
		return code
	group = frappe.db.get_value("Item Group", {"is_group": 0, "shop": shop, "mp_coin_guruh": 0}, "name") or frappe.db.get_value(
		"Item Group", {"is_group": 0, "shop": ["is", "not set"]}, "name"
	)
	item = frappe.get_doc(
		{
			"doctype": "Item", "item_code": code, "item_name": "T1 sinov xizmati", "item_group": group,
			"stock_uom": frappe.db.get_single_value("Stock Settings", "stock_uom") or "Nos", "is_stock_item": 0,
			"include_item_in_manufacturing": 0, "is_published": 0, "shop": shop,
		}
	)
	item.flags.ignore_permissions = True
	item.insert()
	return item.name


class BuyurtmalarRoyxatiCase(UnitTestCase):
	def setUp(self):
		shops = frappe.get_all("Shop", filters={"warehouse": ["is", "set"]}, pluck="name", order_by="creation", limit=1)
		if not shops:
			self.skipTest("Ombori bor do'kon yo'q")
		self.shop = shops[0]
		self.patches = [
			patch("marketplace.sotuv.murojaat._notify"),
			patch("marketplace.orders._notify_coin_order"),
			patch("marketplace.seller_desk.notify_shop"),
			patch("marketplace.seller_desk.notify_new_order"),
			patch("marketplace.seller_desk.notify_couriers"),
			patch("marketplace.telegram_bot.enqueue_order_notification"),
		]
		for p in self.patches:
			p.start()

	def tearDown(self):
		for p in self.patches:
			p.stop()
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def _order(self, phone, method=None, status="Kutilmoqda", delivery="Kuryer", placed=1, submit=True):
		_m, cust = make_customer_member(self.shop, phone)
		warehouse = frappe.db.get_value("Shop", self.shop, "warehouse")
		so = frappe.get_doc(
			{
				"doctype": "Sales Order", "company": frappe.defaults.get_global_default("company"), "customer": cust,
				"transaction_date": today(), "delivery_date": add_days(today(), 2), "set_warehouse": warehouse,
				"selling_price_list": storefront._selling_price_list(),
				"shop": self.shop, "customer_phone": phone, "order_source": "Web", "payment_method": method,
				"payment_status": status, "mp_placed": placed, "delivery_method": delivery,
				"delivery_address": "Chilonzor 1, 1-uy" if delivery == "Kuryer" else None,
				"items": [{"item_code": service_item(self.shop), "qty": 1, "rate": 50000, "warehouse": warehouse,
				           "delivery_date": add_days(today(), 2)}],
			}
		)
		so.flags.ignore_permissions = True
		so.insert()
		if submit:
			so.submit()
		return so

	def _coin(self, phone):
		_m, cust = make_customer_member(self.shop, phone, coin=30)
		r = coin.sotib_ol(cust, self.shop, make_coin_tovar(self.shop, coin=30))
		return frappe.get_doc("Coin Buyurtma", r["buyurtma"])

	# ---------- Yon panel va ro'yxat ----------

	def test_sidebar_and_seller_list_use_the_flag(self):
		sidebar = json.loads((APP / "dokon/sidebar/dokon/dokon.json").read_text(encoding="utf-8"))
		link = next(i for i in sidebar["items"] if i.get("label") == "Buyurtmalar")
		self.assertEqual(json.loads(link["filters"]), [["Sales Order", FLAG, "=", 1]])
		js = (APP / "public/js/sales_order_list.js").read_text(encoding="utf-8")
		self.assertIn(f'settings.filters = [["{FLAG}", "=", 1]];', js)
		meta = frappe.get_meta("Sales Order").get_field(FLAG)
		self.assertEqual((meta.fieldtype, meta.read_only, meta.no_copy), ("Check", 1, 1))

	def test_list_is_old_list_plus_active_coin(self):
		unpaid = self._order("+998900000801")
		paid = self._order("+998900000802", method="Payme", status="To'langan")
		draft = self._order("+998900000803", submit=False)
		cb = self._coin("+998900000804")
		names = set(frappe.get_all("Sales Order", filters={FLAG: 1, "shop": self.shop}, pluck="name", limit_page_length=0))
		self.assertTrue({unpaid.name, draft.name, cb.sales_order} <= names)
		self.assertNotIn(paid.name, names)
		# Avvalgi «Buyurtmalar» (to'lov kutilmoqda) bilan farq — faqat coin buyurtmalar
		old = set(frappe.get_all("Sales Order", filters={"payment_status": "Kutilmoqda", "shop": self.shop}, pluck="name", limit_page_length=0))
		self.assertEqual(old ^ names, set(frappe.get_all(
			"Sales Order", filters={"shop": self.shop, "payment_method": "Coin", FLAG: 1}, pluck="name", limit_page_length=0
		)))

	# ---------- Har bir yozish yo'li ----------

	def test_new_unpaid_order_in(self):
		self.assertEqual(flag(self._order("+998900000811").name), 1)
		self.assertEqual(flag(self._order("+998900000812", submit=False).name), 1)

	def test_online_payment_out(self):
		so = self._order("+998900000813", placed=0)
		payments.mark_paid(so.name, "Payme", "(sinov)")
		self.assertEqual(flag(so.name), 0)

	def test_refund_out(self):
		so = self._order("+998900000814", method="Click", status="To'langan")
		self.assertEqual(flag(so.name), 0)
		payments.mark_refunded(so.name, "Click", "(sinov)")
		self.assertEqual(flag(so.name), 0)

	def test_cash_delivered_before_cash_recorded_stays(self):
		so = self._order("+998900000815", method="Naqd")
		seller_desk.mark_delivered(so.name)
		self.assertEqual(frappe.db.get_value("Sales Order", so.name, "per_delivered"), 100)
		self.assertEqual(flag(so.name), 1)
		seller_desk.mark_cash_received(so.name)
		self.assertEqual(flag(so.name), 0)

	def test_courier_cash_delivery_out(self):
		so = self._order("+998900000816", method="Naqd")
		seller_desk.courier_delivered(so.name)
		self.assertEqual(flag(so.name), 0)

	def test_shop_cash_delivery_out(self):
		from marketplace import kassa

		so = self._order("+998900000817", method="Naqd")
		kassa.deliver_cash(so.name, "shop")
		self.assertEqual(flag(so.name), 0)

	def test_seller_cancel_out(self):
		so = self._order("+998900000818", method="Naqd")
		seller_desk.cancel_order(so.name, "sinov")
		self.assertEqual(flag(so.name), 0)

	def test_desk_cancel_keeps_old_meaning(self):
		"""Desk «Cancel» to'lov holatini o'zgartirmaydi — avvalgi filtr ham uni ko'rsatar edi."""
		so = self._order("+998900000819", method="Naqd")
		so.cancel()
		self.assertEqual((frappe.db.get_value("Sales Order", so.name, "payment_status"), flag(so.name)), ("Kutilmoqda", 1))

	def test_abandoned_cleanup_out(self):
		so = self._order("+998900000820", placed=0)
		frappe.db.set_value("Sales Order", so.name, "creation", add_to_date(now_datetime(), hours=-30), update_modified=False)
		with patch("frappe.db.commit"), patch("frappe.db.rollback"):
			orders.cancel_abandoned()
		self.assertEqual(frappe.db.get_value("Sales Order", so.name, "payment_status"), "Bekor")
		self.assertEqual(flag(so.name), 0)

	def test_manager_olmaydi_cancel_out(self):
		from marketplace.sotuv import api as sotuv_api

		so = self._order("+998900000821", method="Naqd")
		frappe.set_user(make_manager(self.shop))
		sotuv_api.save_result(so.name, "Qo‘ng‘iroq", "Olmaydi", bekor=1)
		frappe.set_user("Administrator")
		self.assertEqual(flag(so.name), 0)

	def test_coin_order_in_until_delivered(self):
		from marketplace.sotuv import api as sotuv_api

		cb = self._coin("+998900000822")
		self.assertEqual(flag(cb.sales_order), 1)
		frappe.db.set_value("Sales Order", cb.sales_order, "delivery_address", "Yakkasaroy 2, 4-uy")
		frappe.set_user(make_manager(self.shop))
		sotuv_api.save_result(cb.sales_order, "Qo‘ng‘iroq", "Oladi")
		frappe.set_user("Administrator")
		self.assertEqual(flag(cb.sales_order), 1)
		dn = seller_desk.mark_delivered(cb.sales_order)
		self.assertEqual(flag(cb.sales_order), 0)
		# Yetkazish bekor qilinsa (Delivery Note cancel) — yana ro'yxatda
		frappe.get_doc("Delivery Note", dn).cancel()
		self.assertEqual(flag(cb.sales_order), 1)

	def test_coin_order_cancel_paths_out(self):
		cb = self._coin("+998900000823")
		seller_desk.cancel_order(cb.sales_order, "sinov")
		self.assertEqual(flag(cb.sales_order), 0)
		cb = self._coin("+998900000824")
		cb.holat = "Bekor"
		cb.save(ignore_permissions=True)
		self.assertEqual(flag(cb.sales_order), 0)
		cb = self._coin("+998900000825")
		so = frappe.get_doc("Sales Order", cb.sales_order)
		so.flags.ignore_permissions = True
		so.cancel()  # Desk «Cancel»: to'lov holati coin_order_sync'da (frappe.db.set_value) «Bekor» bo'ladi
		self.assertEqual(flag(cb.sales_order), 0)

	def test_reconcile_fixes_drift(self):
		so = self._order("+998900000826")
		frappe.db.set_value("Sales Order", so.name, FLAG, 0, update_modified=False)
		orders.sync_buyurtmalar_flags()
		self.assertEqual(flag(so.name), 1)
