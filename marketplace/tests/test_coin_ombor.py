"""Coin sovg'alarining ombori: har Coin Tovar — o'z ombor tovari (Item), kirim Coin Tovar formasidan (odatdagi kirim
mexanizmi — inventory.receive, Ombor sahifasidagi kirim tarixida ko'rinadi), xarid qoldiqni zaxiraga oladi, topshirish
ayiradi, bekor qilish bo'shatadi. Tugagan sovg'ani olib bo'lmaydi (oxirgi donani ikki mijoz bir vaqtda ololmaydi).
Coin xaridi Murojaat yaratmaydi; qo'lda kiritilgan buyurtmaga «Coin» to'lov turini tanlab bo'lmaydi."""

import json
import shutil
import subprocess
import threading
from pathlib import Path
from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase
from frappe.utils import add_days, flt, getdate, today

from marketplace import coin, coin_ombor, orders, storefront
from marketplace.tests.test_coin import make_coin_tovar, make_customer_member
from marketplace.tests.test_coin_order import make_manager, make_user

APP = Path(__file__).resolve().parents[1]


def bin_qty(item, warehouse):
	row = frappe.db.get_value("Bin", {"item_code": item, "warehouse": warehouse}, ["actual_qty", "reserved_qty"], as_dict=True)
	return (flt(row.actual_qty), flt(row.reserved_qty)) if row else (0.0, 0.0)


class CoinOmborCase(UnitTestCase):
	def setUp(self):
		shops = frappe.get_all("Shop", filters={"warehouse": ["is", "set"]}, pluck="name", order_by="creation", limit=2)
		if len(shops) < 2:
			self.skipTest("Ombori bor ikki do'kon kerak")
		self.shop, self.other_shop = shops
		self.warehouse = frappe.db.get_value("Shop", self.shop, "warehouse")
		self.patches = [patch("marketplace.sotuv.murojaat._notify"), patch("marketplace.orders._notify_coin_order")]
		for p in self.patches:
			p.start()

	def tearDown(self):
		for p in self.patches:
			p.stop()
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def _tovar(self, soni=0, coin_narx=10, nomi=None):
		t = make_coin_tovar(self.shop, coin=coin_narx, soni=soni)
		if nomi:
			doc = frappe.get_doc("Coin Tovar", t)
			doc.nomi = nomi
			doc.save(ignore_permissions=True)
		return frappe.get_doc("Coin Tovar", t)

	def _owner(self, shop=None, email="t4.ega@example.com"):
		return make_user(shop or self.shop, email, "Shop Seller", "Ega")

	# ---------- Coin Tovar → o'z ombor tovari ----------

	def test_save_creates_linked_hidden_stock_item(self):
		t = self._tovar(nomi="Termos 0,5 l")
		self.assertTrue(t.item)
		item = frappe.db.get_value(
			"Item", t.item,
			["shop", "item_name", "is_stock_item", "is_published", "mp_coin_sovga", "mp_coin_tovar", "mp_majburiy", "disabled", "has_variants"],
			as_dict=True,
		)
		self.assertEqual(
			(item.shop, item.item_name, item.is_stock_item, item.is_published, item.mp_coin_sovga, item.mp_coin_tovar),
			(self.shop, "Termos 0,5 l", 1, 0, 1, t.name),
		)
		self.assertEqual((item.mp_majburiy, item.disabled, item.has_variants), (0, 0, 0))
		# read-only link Coin Tovar formasida
		df = frappe.get_meta("Coin Tovar").get_field("item")
		self.assertEqual((df.fieldtype, df.options, df.read_only), ("Link", "Item", 1))
		# saytda hech qayerda yo'q
		shop = storefront.get_shop(self.shop)
		self.assertNotIn(t.item, [i["code"] for i in storefront._build_catalog(shop)["items"]])
		self.assertNotIn(t.item, orders.mandatory_items(self.shop))
		self.assertEqual(storefront.get_cart_lines(shop, [{"code": t.item, "qty": 1}]), [])
		with self.assertRaises(Exception):
			storefront.get_product(shop, t.item)

	def test_item_one_per_tovar_and_save_is_idempotent(self):
		t = self._tovar()
		code = t.item
		t.coin = 12
		t.save(ignore_permissions=True)
		self.assertEqual(frappe.db.get_value("Coin Tovar", t.name, "item"), code)
		self.assertEqual(frappe.db.count("Item", {"mp_coin_tovar": t.name}), 1)
		other = self._tovar()
		self.assertNotEqual(other.item, code)

	def test_rename_syncs_item_name(self):
		t = self._tovar(nomi="Eski nom")
		t.nomi = "Yangi nom"
		t.save(ignore_permissions=True)
		self.assertEqual(frappe.db.get_value("Item", t.item, "item_name"), "Yangi nom")

	def test_gift_item_cannot_be_published_and_stays_stock_item(self):
		t = self._tovar()
		item = frappe.get_doc("Item", t.item)
		item.is_published = 1
		item.mp_majburiy = 1
		item.is_stock_item = 0
		item.save(ignore_permissions=True)
		self.assertEqual(frappe.db.get_value("Item", t.item, ["is_published", "mp_majburiy", "is_stock_item"]), (0, 0, 1))

	def test_ensure_item_survives_race(self):
		"""Ikki so'rov bir vaqtda tovar yaratmoqchi bo'lsa — ikkinchisi o'sha tovarni oladi, xato emas."""
		t = self._tovar()
		before = len(frappe.local.message_log)
		with patch("marketplace.coin_ombor._find_item", side_effect=[None, t.item]):
			self.assertEqual(coin_ombor.ensure_item(t), t.item)
		self.assertEqual(frappe.db.count("Item", {"mp_coin_tovar": t.name}), 1)
		self.assertEqual(len(frappe.local.message_log), before)

	def test_delete_tovar_without_history_deletes_item(self):
		t = self._tovar()
		frappe.delete_doc("Coin Tovar", t.name, ignore_permissions=True)
		self.assertFalse(frappe.db.exists("Item", t.item))

	def test_delete_tovar_with_stock_history_is_refused(self):
		t = self._tovar(soni=2)
		with self.assertRaisesRegex(frappe.ValidationError, "Faol"):
			frappe.delete_doc("Coin Tovar", t.name, ignore_permissions=True)
		self.assertTrue(frappe.db.exists("Coin Tovar", t.name))
		self.assertTrue(frappe.db.exists("Item", t.item))

	# ---------- Kirim (Coin Tovar formasidan) ----------

	def test_kirim_increases_stock_and_appears_in_ombor_history(self):
		from marketplace import stock_page

		t = self._tovar()
		frappe.set_user(self._owner())
		s = coin_ombor.kirim(t.name, 3, 15000, "Bayram uchun")
		self.assertEqual((s["omborda"], s["band"], s["mavjud"]), (3, 0, 3))
		self.assertEqual(bin_qty(t.item, self.warehouse), (3, 0))
		self.assertEqual(coin_ombor.holat(t.name)["omborda"], 3)
		# odatdagi kirim: Ombor sahifasidagi kirim tarixida, narxi va izohi bilan
		rows = [r for r in stock_page.get_movements() if any(x["item_code"] == t.item for x in r["rows"])]
		self.assertEqual(len(rows), 1)
		self.assertEqual((rows[0]["kind"], rows[0]["qty"]), ("kirim", 3))
		self.assertEqual(rows[0]["rows"][0]["rate"], 15000)
		self.assertIn("Bayram uchun", rows[0]["note"])
		self.assertEqual(rows[0]["user"], frappe.utils.get_fullname("t4.ega@example.com"))
		# narxsiz ham bo'ladi (sovg'a tekin kelgan) — chiqim (oylik xarajat) unga qo'shilmaydi, «eski narxsiz kirim» ham emas
		from marketplace import reports

		before = reports._purchases(self.shop, getdate(), getdate())
		coin_ombor.kirim(t.name, 2)
		after = reports._purchases(self.shop, getdate(), getdate())
		self.assertEqual(bin_qty(t.item, self.warehouse), (5, 0))
		self.assertEqual((after["qty"] - before["qty"], after["amount"], after["unpriced"]), (2, before["amount"], before["unpriced"]))

	def test_kirim_validates_count(self):
		t = self._tovar()
		for bad in (0, -1, 1.5, "abc"):
			with self.assertRaises(frappe.ValidationError, msg=str(bad)):
				coin_ombor.kirim(t.name, bad)
		with self.assertRaises(frappe.ValidationError):
			coin_ombor.kirim(t.name, 1, -5)
		self.assertEqual(bin_qty(t.item, self.warehouse), (0, 0))

	def test_kirim_rejects_nonfinite_negative_and_huge(self):
		t = self._tovar()
		for bad in ("nan", "inf", float("inf"), "-inf", -3, 0, "1e999", "abc", None, True, 10001, "10001"):
			with self.assertRaises(frappe.ValidationError, msg=repr(bad)):
				coin_ombor.kirim(t.name, bad)
		for bad in ("nan", "inf", -1, "abc"):
			with self.assertRaises(frappe.ValidationError, msg=repr(bad)):
				coin_ombor.kirim(t.name, 1, bad)
		self.assertEqual(bin_qty(t.item, self.warehouse), (0, 0))
		coin_ombor.kirim(t.name, 10000)
		self.assertEqual(bin_qty(t.item, self.warehouse), (10000, 0))

	def test_delivery_of_zero_rate_gift_shows_no_valuation_message(self):
		from marketplace import seller_desk

		t = self._tovar(soni=1, coin_narx=5)  # narxsiz kirim (tannarxi yo'q)
		_m, cust = make_customer_member(self.shop, "+998900000811", coin=30)
		r = coin.sotib_ol(cust, self.shop, t.name)
		frappe.local.message_log = []
		dn = seller_desk.mark_delivered(r["order"])
		self.assertEqual(frappe.db.get_value("Delivery Note Item", {"parent": dn}, "allow_zero_valuation_rate"), 1)
		self.assertFalse([m for m in frappe.local.message_log if "zero" in str(m).lower()], frappe.local.message_log)

	def test_refund_delivered_gift_then_cancel_dn_releases_reservation(self):
		from marketplace import seller_desk

		t = self._tovar(soni=2, coin_narx=5)
		_m, cust = make_customer_member(self.shop, "+998900000812", coin=30)
		r = coin.sotib_ol(cust, self.shop, t.name)
		dn = seller_desk.mark_delivered(r["order"])
		cb = frappe.get_doc("Coin Buyurtma", r["buyurtma"])
		cb.holat = "Bekor"
		cb.save(ignore_permissions=True)
		dn_doc = frappe.get_doc("Delivery Note", dn)
		dn_doc.cancel()
		self.assertEqual(frappe.db.get_value("Sales Order", r["order"], "docstatus"), 2)
		self.assertEqual(bin_qty(t.item, self.warehouse), (2, 0))
		self.assertEqual(coin_ombor.holat(t.name)["mavjud"], 2)

	def test_kirim_is_shop_scoped(self):
		t = self._tovar()
		entries = frappe.db.count("Stock Entry")
		frappe.set_user(self._owner(self.other_shop, "t4.boshqa.ega@example.com"))
		with self.assertRaises(frappe.PermissionError):
			coin_ombor.kirim(t.name, 5)
		with self.assertRaises(frappe.PermissionError):
			coin_ombor.holat(t.name)
		self.assertEqual(coin_ombor.holatlar(json.dumps([t.name])), {})
		frappe.set_user(make_manager(self.shop, "t4.menejer@example.com"))  # Coin Tovar huquqi yo'q
		with self.assertRaises(frappe.PermissionError):
			coin_ombor.kirim(t.name, 5)
		frappe.set_user("Administrator")
		self.assertEqual(frappe.db.count("Stock Entry"), entries)
		self.assertEqual(bin_qty(t.item, self.warehouse), (0, 0))
		# admin har qanday do'konnikiga kirim qila oladi
		coin_ombor.kirim(t.name, 1)
		self.assertEqual(bin_qty(t.item, self.warehouse), (1, 0))

	def test_holatlar_for_list(self):
		a, b = self._tovar(soni=4), self._tovar()
		frappe.set_user(self._owner())
		got = coin_ombor.holatlar(json.dumps([a.name, b.name]))
		self.assertEqual(got[a.name], {"omborda": 4, "band": 0, "mavjud": 4})
		self.assertEqual(got[b.name], {"omborda": 0, "band": 0, "mavjud": 0})

	def test_kirim_endpoint_is_post_only(self):
		self.assertEqual(frappe.allowed_http_methods_for_whitelisted_func[coin_ombor.kirim], ["POST"])
		self.assertNotIn(coin_ombor.kirim, frappe.guest_methods)

	# ---------- Xarid: qoldiq tekshiruvi va zaxira ----------

	def test_purchase_with_zero_stock_refused_and_writes_nothing(self):
		m, cust = make_customer_member(self.shop, "+998900000801", coin=30)
		t = self._tovar(soni=0, coin_narx=10)
		counts = lambda: (  # noqa: E731
			frappe.db.count("Sales Order", {"customer": cust}),
			frappe.db.count("Coin Buyurtma", {"sayt_mijozi": m}),
			frappe.db.count("Coin Harakati", {"sayt_mijozi": m}),
			frappe.db.count("Murojaat"),
		)
		before = counts()
		with self.assertRaisesRegex(frappe.ValidationError, "Bu sovg‘a tugagan"):
			coin.sotib_ol(cust, self.shop, t.name)
		self.assertEqual(counts(), before)
		self.assertEqual(frappe.db.get_value("Sayt Mijozi", m, "coin"), 30)

	def test_purchase_reserves_delivery_decrements_cancel_releases(self):
		from marketplace import seller_desk

		t = self._tovar(soni=2, coin_narx=10)
		_m, cust = make_customer_member(self.shop, "+998900000802", coin=30)
		r = coin.sotib_ol(cust, self.shop, t.name)
		so = frappe.get_doc("Sales Order", r["order"])
		self.assertEqual((so.items[0].item_code, so.items[0].warehouse, so.items[0].qty, so.items[0].rate), (t.item, self.warehouse, 1, 0))
		self.assertEqual(so.grand_total, 0)
		self.assertIn("(10 coin)", so.items[0].item_name)
		self.assertEqual(bin_qty(t.item, self.warehouse), (2, 1))
		self.assertEqual(coin_ombor.holat(t.name), {"omborda": 2, "band": 1, "mavjud": 1, "item": t.item})
		seller_desk.mark_delivered(so.name)
		self.assertEqual(bin_qty(t.item, self.warehouse), (1, 0))
		self.assertEqual(frappe.db.get_value("Coin Buyurtma", r["buyurtma"], "holat"), "Bajarildi")
		# ikkinchisi — oxirgi dona; bekor qilinsa zaxira bo'shaydi
		r2 = coin.sotib_ol(cust, self.shop, t.name)
		self.assertEqual(bin_qty(t.item, self.warehouse), (1, 1))
		seller_desk.cancel_order(r2["order"], "sinov")
		self.assertEqual(bin_qty(t.item, self.warehouse), (1, 0))
		self.assertEqual(frappe.db.get_value("Sayt Mijozi", _m, "coin"), 20)

	def test_last_unit_goes_to_one_customer_only(self):
		t = self._tovar(soni=1, coin_narx=5)
		_a, ca = make_customer_member(self.shop, "+998900000803", coin=5)
		b, cb = make_customer_member(self.shop, "+998900000804", coin=5)
		coin.sotib_ol(ca, self.shop, t.name)
		with self.assertRaisesRegex(frappe.ValidationError, "tugagan"):
			coin.sotib_ol(cb, self.shop, t.name)
		self.assertEqual(frappe.db.get_value("Sayt Mijozi", b, "coin"), 5)
		self.assertEqual(frappe.db.count("Coin Buyurtma", {"coin_tovar": t.name}), 1)

	def test_stock_check_is_a_locking_read_before_any_write(self):
		"""Qoldiq — Coin Tovar va Bin qatorlari qulflangan holda o'qiladi, hech narsa yozilishidan oldin."""
		t = self._tovar(soni=1, coin_narx=5)
		_a, ca = make_customer_member(self.shop, "+998900000805", coin=5)
		seen = []
		real = frappe.db.sql

		def spy(query, *args, **kwargs):
			seen.append(" ".join(str(query).split()).lower())
			return real(query, *args, **kwargs)

		with patch.object(frappe.db, "sql", side_effect=spy):
			coin.sotib_ol(ca, self.shop, t.name)
		first_write = next(i for i, q in enumerate(seen) if q.startswith(("insert", "update")))
		locks = [i for i, q in enumerate(seen) if q.endswith("for update")]
		tovar_lock = next(i for i in locks if "`tabcoin tovar`" in seen[i])
		bin_lock = next(i for i in locks if "`tabbin`" in seen[i])
		self.assertLess(tovar_lock, bin_lock)
		self.assertLess(bin_lock, first_write)

	# ---------- Murojaat yo'q ----------

	def test_purchase_creates_no_murojaat(self):
		t = self._tovar(soni=1, coin_narx=5)
		_m, cust = make_customer_member(self.shop, "+998900000806", coin=5)
		leads = frappe.db.count("Murojaat")
		with patch("marketplace.sotuv.murojaat._notify") as lead_n, patch("marketplace.orders._notify_coin_order") as order_n:
			r = coin.sotib_ol(cust, self.shop, t.name)
		self.assertEqual(frappe.db.count("Murojaat"), leads)
		self.assertFalse(frappe.db.get_value("Coin Buyurtma", r["buyurtma"], "murojaat"))
		self.assertEqual((order_n.call_count, lead_n.call_count), (1, 0))
		# eski yozuvlar uchun maydon qoladi (faqat o'qish, bo'sh bo'lsa ko'rinmaydi)
		df = frappe.get_meta("Coin Buyurtma").get_field("murojaat")
		self.assertEqual((df.read_only, df.depends_on), (1, "murojaat"))

	# ---------- «Coin» to'lov turi faqat coin xaridida ----------

	def _manual_so(self, **values):
		if not getattr(self, "_manual_cust", None):
			_m, self._manual_cust = make_customer_member(self.shop, "+998900000807")
		cust = self._manual_cust
		item = frappe.get_all("Item", filters={"shop": self.shop, "is_stock_item": 0, "mp_coin_sovga": 0, "disabled": 0}, pluck="name", limit=1)
		if not item:
			from marketplace.tests.test_buyurtmalar_royxati import service_item

			item = [service_item(self.shop)]
		so = frappe.get_doc(
			{
				"doctype": "Sales Order", "company": frappe.defaults.get_global_default("company"), "customer": cust,
				"transaction_date": today(), "delivery_date": add_days(today(), 2), "set_warehouse": self.warehouse,
				"selling_price_list": storefront._selling_price_list(), "shop": self.shop, "customer_phone": "+998900000807",
				"payment_status": "Kutilmoqda", "mp_placed": 1, "delivery_method": "O'zim olaman",
				"items": [{"item_code": item[0], "qty": 1, "rate": 1000, "warehouse": self.warehouse, "delivery_date": add_days(today(), 2)}],
				**values,
			}
		)
		so.flags.ignore_permissions = True
		return so

	def test_manual_order_cannot_use_coin_payment(self):
		for values in ({"payment_method": "Coin"}, {"order_source": "Coin"}, {"payment_method": "Coin", "order_source": "Coin"}):
			with self.assertRaisesRegex(frappe.ValidationError, "Coin to‘lov turi faqat coin sovg‘alari uchun"):
				self._manual_so(**values).insert()
		so = self._manual_so(payment_method="Naqd", order_source="Web")
		so.insert()
		so.payment_method = "Coin"
		with self.assertRaisesRegex(frappe.ValidationError, "Coin to‘lov turi faqat coin sovg‘alari uchun"):
			so.save()
		self.assertEqual(frappe.db.get_value("Sales Order", so.name, "payment_method"), "Naqd")

	def test_coin_flow_order_accepted_and_still_saves_and_cancels(self):
		t = self._tovar(soni=1, coin_narx=5)
		_m, cust = make_customer_member(self.shop, "+998900000808", coin=5)
		r = coin.sotib_ol(cust, self.shop, t.name)
		so = frappe.get_doc("Sales Order", r["order"])
		self.assertEqual((so.payment_method, so.order_source, so.docstatus), ("Coin", "Coin", 1))
		so.mp_aloqa_natija = "Oladi"
		so.flags.ignore_permissions = True
		so.save()  # tasdiqlangan buyurtmani yangilash (allow_on_submit maydoni) — coin buyurtma o'zi
		so.reload()
		so.cancel()
		self.assertEqual(frappe.db.get_value("Sales Order", so.name, "docstatus"), 2)
		self.assertEqual(frappe.db.get_value("Coin Buyurtma", r["buyurtma"], "holat"), "Bekor")

	def test_sales_order_form_hides_coin_option(self):
		node = shutil.which("node")
		if not node:
			self.skipTest("node yo'q")
		js = APP / "public/js/sales_order_seller.js"
		harness = """
const fs = require("fs");
const run = (doc) => {
  const props = {};
  let handlers;
  global.frappe = {
    ui: { form: { on: (dt, h) => { handlers = h; } } },
    boot: {},
    meta: { get_docfield: (dt, f) => ({ options: f === "payment_method" ? "\\nPayme\\nClick\\nNaqd\\nCoin" : "\\nInstagram\\nTelegram\\nWeb\\nCoin" }) },
  };
  global.flt = Number;
  global.setTimeout = () => 0;  // sarlavha va tugmalar keyinroq chiziladi — bu sinovga kerak emas
  eval(fs.readFileSync(process.argv[1], "utf8"));
  handlers.refresh({ doc, set_df_property: (f, k, v) => { props[f] = v; } });
  return props;
};
console.log(JSON.stringify({ manual: run({ docstatus: 0, payment_method: "Naqd", order_source: "Web" }),
  coin: run({ docstatus: 1, payment_method: "Coin", order_source: "Coin" }) }));
"""
		out = json.loads(subprocess.check_output([node, "-e", harness, str(js)]))
		self.assertEqual(out["manual"], {"payment_method": "\nPayme\nClick\nNaqd", "order_source": "\nInstagram\nTelegram\nWeb"})
		self.assertEqual(out["coin"], {})

	# ---------- Mijozning coin sahifasi ----------

	def test_coin_page_shows_availability_and_sorts_out_of_stock_last(self):
		from marketplace.tests.test_phone_login import make_customer

		cust = make_customer("+998900000809", "Qoldiq")
		out = self._tovar(soni=0, coin_narx=1, nomi="Bo‘sh sovg‘a")
		few = self._tovar(soni=3, coin_narx=2, nomi="Kam sovg‘a")
		many = self._tovar(soni=9, coin_narx=3, nomi="Ko‘p sovg‘a")
		tovarlar = [x for x in coin.sahifa(cust, self.shop)["tovarlar"] if x["name"] in (out.name, few.name, many.name)]
		self.assertEqual([x["name"] for x in tovarlar], [few.name, many.name, out.name])
		self.assertEqual([(x["qoldi"], x["tugagan"]) for x in tovarlar], [(3, False), (9, False), (0, True)])

		def card(t):
			return frappe.render_template(
				'{% from "marketplace/templates/storefront/macros.html" import coin_tovar_card %}{{ coin_tovar_card(t) }}', {"t": t}
			)

		html = {x["name"]: card(x) for x in tovarlar}
		self.assertIn("3 ta qoldi", html[few.name])
		self.assertNotIn("ta qoldi", html[many.name])
		self.assertIn("Tugagan", html[out.name])
		self.assertRegex(html[out.name], r"data-coin-buy[^>]*disabled")
		self.assertNotIn("Tugagan", html[few.name])
		self.assertEqual(html[out.name].count("Tugagan"), 1)  # yozuv va o'chirilgan tugma — bitta «Tugagan»
		self.assertIn('data-qoldi="3"', html[few.name])

	def test_storefront_js_respects_stock(self):
		js = (APP / "public/js/storefront.js").read_text(encoding="utf-8")
		start = js.index("const render = () => {", js.index("function initCoin()"))
		block = js[start : start + 1500]
		self.assertIn("qoldi", block)
		self.assertIn("Tugagan", block)

	# ---------- Migratsiya (patch) ----------

	def test_patch_backfills_items_and_is_idempotent(self):
		from marketplace.patches import coin_tovar_ombor

		t = self._tovar()
		old_item = t.item
		frappe.db.set_value("Coin Tovar", t.name, "item", None, update_modified=False)
		frappe.delete_doc("Item", old_item, force=1, ignore_permissions=True)
		coin_tovar_ombor.execute()
		code = frappe.db.get_value("Coin Tovar", t.name, "item")
		self.assertTrue(code and frappe.db.get_value("Item", code, "mp_coin_tovar") == t.name)
		items = frappe.db.count("Item", {"mp_coin_sovga": 1})
		coin_tovar_ombor.execute()
		self.assertEqual(frappe.db.get_value("Coin Tovar", t.name, "item"), code)
		self.assertEqual(frappe.db.count("Item", {"mp_coin_sovga": 1}), items)
		self.assertIn("marketplace.patches.coin_tovar_ombor", (APP / "patches.txt").read_text())


class CoinOmborRaceCase(UnitTestCase):
	"""Oxirgi donani ikki mijoz bir vaqtda oladi (alohida ulanishlar, haqiqiy qulflar): faqat bittasi oladi.
	Sinov ma'lumotlari commit qilinadi (boshqa ulanishlar ko'rishi uchun) va oxirida o'chiriladi."""

	def test_two_concurrent_purchases_of_last_unit(self):
		shops = frappe.get_all("Shop", filters={"warehouse": ["is", "set"]}, pluck="name", order_by="creation", limit=1)
		if not shops:
			self.skipTest("Ombori bor do'kon yo'q")
		shop = shops[0]
		warehouse = frappe.db.get_value("Shop", shop, "warehouse")
		phones = ("+998900000851", "+998900000852")
		made = {"ct": None, "item": None, "members": [], "customers": []}
		results = []
		site, sites_path = frappe.local.site, frappe.local.sites_path
		patches = [patch("marketplace.orders._notify_coin_order"), patch("marketplace.sotuv.murojaat._notify")]
		for p in patches:
			p.start()
		try:
			frappe.set_user("Administrator")
			ct = frappe.get_doc(
				{"doctype": "Coin Tovar", "shop": shop, "nomi": "T4 poyga sovg‘asi", "rasm": "/files/test.png", "coin": 5, "faol": 1}
			).insert(ignore_permissions=True)
			made["ct"], made["item"] = ct.name, ct.item
			# Qoldiq: 1 dona (Bin to'g'ridan-to'g'ri — kirim hujjatisiz, tozalash oson bo'lsin)
			frappe.get_doc({"doctype": "Bin", "item_code": ct.item, "warehouse": warehouse, "actual_qty": 1}).db_insert()
			for phone in phones:
				m, cust = make_customer_member(shop, phone, coin=5)
				made["members"].append(m)
				made["customers"].append(cust)
			frappe.db.commit()  # nosemgrep

			barrier = threading.Barrier(2)

			def buy(customer):
				frappe.init(site, sites_path=sites_path)
				frappe.connect()
				try:
					frappe.set_user("Administrator")
					barrier.wait(timeout=30)
					coin.sotib_ol_sorov(customer, shop, ct.name)
					frappe.db.commit()  # nosemgrep
					results.append("ok")
				except frappe.ValidationError as e:
					frappe.db.rollback()
					results.append(str(e))
				except Exception as e:
					frappe.db.rollback()
					results.append(f"XATO {type(e).__name__}: {e}")
				finally:
					frappe.destroy()

			threads = [threading.Thread(target=buy, args=(c,)) for c in made["customers"]]
			for th in threads:
				th.start()
			for th in threads:
				th.join(timeout=120)
			frappe.db.rollback()  # yangi o'qish ko'rinishi
			self.assertEqual(sorted(results, key=lambda x: x != "ok")[0], "ok", results)
			self.assertEqual(results.count("ok"), 1, results)
			self.assertTrue(any("tugagan" in r for r in results), results)
			self.assertEqual(frappe.db.count("Coin Buyurtma", {"coin_tovar": ct.name}), 1)
			self.assertEqual(bin_qty(ct.item, warehouse), (1, 1))
			self.assertEqual(sorted(frappe.db.get_value("Sayt Mijozi", m, "coin") for m in made["members"]), [0, 5])
		finally:
			for p in patches:
				p.stop()
			frappe.db.rollback()
			_cleanup_race(made, warehouse)


def _cleanup_race(made, warehouse):
	frappe.set_user("Administrator")
	cbs = frappe.get_all("Coin Buyurtma", {"coin_tovar": made["ct"]}, pluck="name") if made["ct"] else []
	sos = frappe.get_all("Sales Order", {"coin_buyurtma": ["in", cbs or [""]]}, pluck="name")
	if sos:
		for df in frappe.get_meta("Sales Order").get_table_fields():
			frappe.db.delete(df.options, {"parent": ["in", sos], "parenttype": "Sales Order"})
		for dt, field in (("Version", "docname"), ("Comment", "reference_name"), ("Notification Log", "document_name")):
			frappe.db.delete(dt, {field: ["in", sos]})
		frappe.db.delete("Sales Order", {"name": ["in", sos]})
	if cbs:
		frappe.db.delete("Coin Buyurtma", {"name": ["in", cbs]})
	if made["members"]:
		frappe.db.delete("Coin Harakati", {"sayt_mijozi": ["in", made["members"]]})
		frappe.db.delete("Sayt Mijozi", {"name": ["in", made["members"]]})
	if made["customers"]:
		frappe.db.delete("Customer", {"name": ["in", made["customers"]]})
	if made["item"]:
		frappe.db.delete("Bin", {"item_code": made["item"]})
	if made["ct"]:
		frappe.delete_doc("Coin Tovar", made["ct"], force=1, ignore_permissions=True)
	if made["item"] and frappe.db.exists("Item", made["item"]):
		frappe.delete_doc("Item", made["item"], force=1, ignore_permissions=True)
	frappe.db.commit()  # nosemgrep
