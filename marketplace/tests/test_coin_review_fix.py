"""Yakuniy ko'rik tuzatishlari (coin): I1 — coin tovarlari umumiy kategoriyada emas (har do'konning yashirin
«Coin sovg‘alari» kategoriyasi), I2 — bog'langan buyurtmada «Bajarildi» faqat yetkazishdan, va mayda tuzatishlar."""

from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase

from marketplace import coin_ombor, setup
from marketplace.tests.test_coin import make_coin_tovar


def make_group(name, shop=None):
	"""Umumiy (do'konsiz) oxirgi kategoriya; shop berilsa — keyin migratsiya biriktirgandek yoziladi."""
	if not frappe.db.exists("Item Group", name):
		root = frappe.db.get_value("Item Group", {"lft": 1}, "name")
		frappe.get_doc(
			{"doctype": "Item Group", "item_group_name": name, "parent_item_group": root, "is_group": 0}
		).insert(ignore_permissions=True)
	if shop:
		frappe.db.set_value("Item Group", name, "shop", shop, update_modified=False)
	return name


def make_item(code, group, shop, coin_sovga=0):
	return frappe.get_doc(
		{
			"doctype": "Item", "item_code": code, "item_name": code, "item_group": group, "shop": shop,
			"stock_uom": frappe.db.get_single_value("Stock Settings", "stock_uom") or "Nos", "is_stock_item": 0,
			"include_item_in_manufacturing": 0, "is_published": 0, "mp_coin_sovga": coin_sovga,
		}
	).insert(ignore_permissions=True).name


class CoinGuruhCase(UnitTestCase):
	"""I1: ikki do'kon — har birining coin tovarlari o'z yashirin kategoriyasida; umumiy kategoriya do'konga
	biriktirilmaydi, eskilari patch bilan tuzatiladi."""

	def setUp(self):
		shops = frappe.get_all("Shop", filters={"warehouse": ["is", "set"]}, pluck="name", order_by="creation", limit=2)
		if len(shops) < 2:
			self.skipTest("Ombori bor ikki do'kon kerak")
		self.a, self.b = shops

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_each_shop_gets_own_hidden_coin_group(self):
		ta = frappe.get_doc("Coin Tovar", make_coin_tovar(self.a, coin=5, soni=0))
		tb = frappe.get_doc("Coin Tovar", make_coin_tovar(self.b, coin=5, soni=0))
		ga, gb = (frappe.db.get_value("Item", t.item, "item_group") for t in (ta, tb))
		self.assertNotEqual(ga, gb)
		for group, shop in ((ga, self.a), (gb, self.b)):
			self.assertEqual(frappe.db.get_value("Item Group", group, ["shop", "mp_coin_guruh", "is_group"]), (shop, 1, 0))
		self.assertNotEqual(ga, "Services")

	def test_assign_item_groups_skips_coin_items(self):
		group = make_group("T4 I1 umumiy")
		make_item("t4-i1-eski-coin-a", group, self.a, coin_sovga=1)
		real_group = make_group("T4 I1 haqiqiy")
		make_item("t4-i1-haqiqiy-a", real_group, self.a)
		setup.assign_item_groups_to_shops()
		self.assertFalse(frappe.db.get_value("Item Group", group, "shop"))
		self.assertEqual(frappe.db.get_value("Item Group", real_group, "shop"), self.a)

	def test_patch_moves_coin_items_and_frees_global_group(self):
		from marketplace.patches import coin_guruh_tuzatish

		# Eski holat: umumiy kategoriyada ikki do'konning texnik coin tovari, kategoriya A'ga biriktirilib qolgan
		services = make_group("T4 I1 Services", shop=self.a)
		old_a = make_item("t4-i1-texnik-a", services, self.a, coin_sovga=1)
		old_b = make_item("t4-i1-texnik-b", services, self.b, coin_sovga=1)
		# Haqiqiy tovari bor kategoriya: coin tovari ko'chadi, kategoriya va haqiqiy tovar o'zgarmaydi
		mixed = make_group("T4 I1 aralash", shop=self.a)
		old_mixed = make_item("t4-i1-texnik-a2", mixed, self.a, coin_sovga=1)
		real = make_item("t4-i1-haqiqiy-a2", mixed, self.a)

		coin_guruh_tuzatish.execute()

		for code, shop in ((old_a, self.a), (old_b, self.b), (old_mixed, self.a)):
			self.assertEqual(frappe.db.get_value("Item", code, "item_group"), coin_ombor.coin_group(shop))
		self.assertFalse(frappe.db.get_value("Item Group", services, "shop"))
		self.assertEqual(frappe.db.get_value("Item Group", mixed, "shop"), self.a)
		self.assertEqual(frappe.db.get_value("Item", real, "item_group"), mixed)

		# Takror — hech narsa o'zgarmaydi
		before = frappe.get_all("Item", filters={"mp_coin_sovga": 1}, fields=["name", "item_group"], order_by="name")
		coin_guruh_tuzatish.execute()
		self.assertEqual(frappe.get_all("Item", filters={"mp_coin_sovga": 1}, fields=["name", "item_group"], order_by="name"), before)
		self.assertEqual(frappe.db.get_value("Item Group", mixed, "shop"), self.a)
		from pathlib import Path

		patches = (Path(__file__).resolve().parents[1] / "patches.txt").read_text()
		self.assertIn("marketplace.patches.coin_guruh_tuzatish", patches)

	def test_ordinary_item_cannot_use_coin_group(self):
		group = coin_ombor.coin_group(self.a)
		with self.assertRaisesRegex(frappe.ValidationError, "coin sovg‘alari uchun"):
			make_item("t4-i1-oddiy-coin-guruhda", group, self.a)


class CoinHolatCase(UnitTestCase):
	"""I2: buyurtma bog'langan Coin Buyurtma'da «Bajarildi» faqat buyurtma yetkazilganda (orders.coin_order_sync) —
	qo'lda emas; yetkazish (Delivery Note) bekor qilinsa — yana «Yangi»; «topshirilgan»mi — buyurtmaning o'zidan."""

	def setUp(self):
		shops = frappe.get_all("Shop", filters={"warehouse": ["is", "set"]}, pluck="name", order_by="creation", limit=1)
		if not shops:
			self.skipTest("Ombori bor do'kon yo'q")
		self.shop = shops[0]
		self.patches = [patch("marketplace.sotuv.murojaat._notify"), patch("marketplace.orders._notify_coin_order")]
		for p in self.patches:
			p.start()

	def tearDown(self):
		for p in self.patches:
			p.stop()
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def _buy(self, phone):
		from marketplace import coin
		from marketplace.tests.test_coin import make_customer_member

		m, cust = make_customer_member(self.shop, phone, coin=30)
		r = coin.sotib_ol(cust, self.shop, make_coin_tovar(self.shop, coin=30))
		return m, r["buyurtma"], r["order"]

	def _seller(self):
		from marketplace.tests.test_coin_order import make_user

		email = "t4.i2.ega@example.com"
		if frappe.db.exists("Shop Member", {"parent": self.shop, "user": email}):
			return email
		return make_user(self.shop, email, "Shop Seller", "Ega")

	def _refunds(self, m):
		return frappe.db.count("Coin Harakati", {"sayt_mijozi": m, "turi": "Qaytarildi"})

	def _set_holat(self, cb, holat):
		doc = frappe.get_doc("Coin Buyurtma", cb)
		doc.holat = holat
		doc.save()

	def test_shop_user_cannot_set_bajarildi_by_hand(self):
		from marketplace import seller_desk

		_m, cb, so = self._buy("+998900000861")
		frappe.set_user(self._seller())
		with self.assertRaisesRegex(frappe.ValidationError, "Holat buyurtma yetkazilganda avtomatik o‘zgaradi"):
			self._set_holat(cb, "Bajarildi")
		frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value("Coin Buyurtma", cb, "holat"), "Yangi")
		# Yetkazilgandan keyin — «Bajarildi» o'zi; qo'lda «Yangi»ga ham qaytarilmaydi
		seller_desk.mark_delivered(so)
		self.assertEqual(frappe.db.get_value("Coin Buyurtma", cb, "holat"), "Bajarildi")
		frappe.set_user(self._seller())
		with self.assertRaisesRegex(frappe.ValidationError, "Holat buyurtma yetkazilganda avtomatik o‘zgaradi"):
			self._set_holat(cb, "Yangi")

	def test_shop_user_can_cancel_undelivered_order_marked_bajarildi_earlier(self):
		"""Eski yozuv: «Bajarildi» qo'lda qo'yilgan, buyurtma esa yetkazilmagan — do'kon xodimi bekor qila oladi."""
		m, cb, so = self._buy("+998900000862")
		frappe.db.set_value("Coin Buyurtma", cb, "holat", "Bajarildi", update_modified=False)
		frappe.set_user(self._seller())
		self._set_holat(cb, "Bekor")
		frappe.set_user("Administrator")
		self.assertEqual(self._refunds(m), 1)
		self.assertEqual(frappe.db.get_value("Sales Order", so, "docstatus"), 2)

	def test_cancelled_delivery_returns_coin_buyurtma_to_yangi(self):
		from marketplace import seller_desk

		m, cb, so = self._buy("+998900000863")
		dn = seller_desk.mark_delivered(so)
		self.assertEqual(frappe.db.get_value("Coin Buyurtma", cb, "holat"), "Bajarildi")
		frappe.get_doc("Delivery Note", dn).cancel()
		self.assertEqual(frappe.db.get_value("Coin Buyurtma", cb, "holat"), "Yangi")
		# Endi topshirilmagan — do'kon xodimi bekor qila oladi
		frappe.set_user(self._seller())
		self._set_holat(cb, "Bekor")
		frappe.set_user("Administrator")
		self.assertEqual(self._refunds(m), 1)

	def test_delivered_order_still_admin_only_cancel(self):
		from marketplace import seller_desk

		m, cb, so = self._buy("+998900000864")
		seller_desk.mark_delivered(so)
		frappe.set_user(self._seller())
		with self.assertRaises(frappe.PermissionError):
			self._set_holat(cb, "Bekor")
		frappe.set_user("Administrator")
		self.assertEqual(self._refunds(m), 0)
		self._set_holat(cb, "Bekor")
		self.assertEqual(self._refunds(m), 1)


class CoinMinorCase(UnitTestCase):
	"""Mayda tuzatishlar: yopilgan coin buyurtma, «Buyurtmani ko‘rish» havolasi, kirish kartasi yopilganda fokus,
	upakovkachi/kuryerda sovg'a rasmi, soatlik «Buyurtmalar» belgisi butun jadvalni ko'rmaydi, kuryer ro'yxati chegarasi."""

	setUp = CoinHolatCase.setUp
	tearDown = CoinHolatCase.tearDown
	_buy = CoinHolatCase._buy

	def _flag(self, so):
		return frappe.db.get_value("Sales Order", so, "mp_buyurtmalarda")

	# ---------- Yopilgan (Closed) coin buyurtma ----------

	def test_closed_coin_order_leaves_buyurtmalar_and_has_customer_state(self):
		from erpnext.selling.doctype.sales_order.sales_order import update_status

		from marketplace import orders

		_m, _cb, so = self._buy("+998900000871")
		self.assertEqual(self._flag(so), 1)
		update_status("Closed", so)
		self.assertEqual(self._flag(so), 0)
		orders.sync_buyurtmalar_flags(full=True)
		self.assertEqual(self._flag(so), 0)
		state = orders.order_state(frappe.get_doc("Sales Order", so))
		self.assertEqual(state, ("closed", "Yopilgan"))
		self.assertNotIn("closed", orders.ACTIVE_STATES)
		# Qayta ochilsa — yana «Buyurtmalar»da
		update_status("Draft", so)
		self.assertEqual(self._flag(so), 1)

	def test_closed_state_has_pill_style_and_no_contact_promise(self):
		from pathlib import Path

		app = Path(__file__).resolve().parents[1]
		css = (app / "public/css/storefront.css").read_text(encoding="utf-8")
		self.assertIn(".sf-status--closed", css)
		page = (app / "www/storefront/order.html").read_text(encoding="utf-8")
		self.assertIn('order.state not in ("delivered", "closed")', page)

	# ---------- Muvaffaqiyat xabari: «Buyurtmani ko‘rish» ----------

	def test_coin_success_links_to_order_page(self):
		from pathlib import Path

		html = frappe.render_template(
			'{% from "marketplace/templates/storefront/macros.html" import coin_tovar_card %}{{ coin_tovar_card(t) }}',
			{"t": {"name": "CT-X", "nomi": "Sovg‘a", "coin": 5, "qoldi": 3, "yetadi": True, "kerak": 0}},
		)
		self.assertRegex(html, r'<a [^>]*data-coin-order[^>]*hidden[^>]*>Buyurtmani ko‘rish</a>')
		js = (Path(__file__).resolve().parents[1] / "public/js/storefront.js").read_text(encoding="utf-8")
		block = js[js.index("function initCoin()") : js.index("function initReviewCarousel()")]
		self.assertIn("[data-coin-order]", block)
		self.assertIn('startsWith("/s/")', block)

	# ---------- Kirish kartasi yopilganda fokus sarlavhaga ----------

	def test_intro_close_moves_focus_to_hero_heading(self):
		from pathlib import Path

		app = Path(__file__).resolve().parents[1]
		page = (app / "www/storefront/coin.html").read_text(encoding="utf-8")
		self.assertRegex(page, r'<h2 class="cn-hero__title" tabindex="-1">')
		js = (app / "public/js/storefront.js").read_text(encoding="utf-8")
		start = js.index("[data-coin-intro-close]")
		block = js[start : start + 900]
		self.assertIn(".cn-hero__title", block)
		self.assertIn(".focus(", block)

	# ---------- Upakovkachi va kuryer: sovg'a rasmi ----------

	def test_packer_and_courier_see_gift_image(self):
		from marketplace import kuryer

		t = frappe.get_doc("Coin Tovar", make_coin_tovar(self.shop, coin=5, soni=0))
		self.assertEqual(kuryer._line_images([t.item])[t.item][0]["src"], "/files/test.png")
		t.rasm = "/files/yangi-rasm.png"
		t.save(ignore_permissions=True)
		self.assertEqual(kuryer._line_images([t.item])[t.item][0]["src"], "/files/yangi-rasm.png")

	# ---------- Soatlik «Buyurtmalar» belgisi ----------

	def test_hourly_flag_sync_uses_indexed_predicates_and_pk_updates(self):
		from frappe.utils import add_days, now_datetime

		from marketplace import orders

		_m, _cb, fresh = self._buy("+998900000872")
		_m, _cb, old = self._buy("+998900000873")
		_m, _cb, stale = self._buy("+998900000874")
		frappe.db.set_value("Sales Order", old, "creation", add_days(now_datetime(), -90), update_modified=False)
		frappe.db.set_value("Sales Order", stale, "creation", add_days(now_datetime(), -90), update_modified=False)
		# Siljish: yangisi va eskisi belgisiz qolgan, «stale» — bekor bo'lgan, lekin belgisi qolgan
		frappe.db.set_value("Sales Order", fresh, "mp_buyurtmalarda", 0, update_modified=False)
		frappe.db.set_value("Sales Order", old, "mp_buyurtmalarda", 0, update_modified=False)
		frappe.db.set_value("Sales Order", stale, {"payment_status": "Bekor", "mp_buyurtmalarda": 1}, update_modified=False)

		real_sql = frappe.db.sql
		seen = []

		def spy(query, *args, **kwargs):
			seen.append(" ".join(str(query).split()).lower())
			return real_sql(query, *args, **kwargs)

		with patch.object(frappe.db, "sql", side_effect=spy):
			orders.sync_buyurtmalar_flags()
		self.assertEqual((self._flag(fresh), self._flag(stale)), (1, 0))
		self.assertEqual(self._flag(old), 0)  # eski va belgisiz — soatlikda ko'rilmaydi (to'liq — migrate'da)
		so_queries = [q for q in seen if "`tabsales order`" in q]
		self.assertTrue(so_queries)
		for q in so_queries:
			self.assertNotIn("for update", q)
			if q.startswith("update"):
				self.assertRegex(q, r"where name in (%s|\()")
			else:
				self.assertRegex(q, r"mp_buyurtmalarda = 1|creation >=")
		orders.sync_buyurtmalar_flags(full=True)
		self.assertEqual(self._flag(old), 1)

	def test_after_migrate_runs_full_flag_sync(self):
		import inspect

		src = inspect.getsource(setup.after_migrate)
		self.assertIn("sync_buyurtmalar_flags(full=True)", src)

	# ---------- Kuryer ro'yxati chegarasi ----------

	def test_courier_queries_are_capped(self):
		from marketplace import kuryer

		real = frappe.get_list
		limits = []

		def spy(doctype, *args, **kwargs):
			if doctype == "Sales Order":
				limits.append((kwargs.get("limit_page_length"), kwargs.get("fields")))
			return real(doctype, *args, **kwargs)

		with patch("frappe.get_list", side_effect=spy):
			for tab in ("active", "done"):
				kuryer._rows(self.shop, tab, ["name"])
				kuryer._count(self.shop, tab)
		self.assertTrue(limits)
		for limit, fields in limits:
			aggregate = any(isinstance(f, dict) for f in fields or [])
			self.assertTrue(aggregate or (limit and 0 < limit <= kuryer.ROW_CAP), (limit, fields))
		self.assertLessEqual(kuryer.ROW_CAP, 500)
