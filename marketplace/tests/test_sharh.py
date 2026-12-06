from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase

from frappe.utils import now_datetime

from marketplace import permissions, sharh, storefront


class SharhCase(UnitTestCase):
	"""Tovar sharhi: baho 1..5, do'kon javobi muallifi va vaqti, har do'konga alohida ko'rinish."""

	def setUp(self):
		shops = frappe.get_all("Shop", pluck="name", limit=2)
		if not shops:
			self.skipTest("Do'kon yo'q")
		self.shop = shops[0]
		self.item, self.item2, self.item3 = make_items(self.shop, 3)
		self.customer = make_customer("Sharh sinov mijozi")
		self.other_customer = make_customer("Sharh boshqa mijoz")
		self.third_customer = make_customer("Sharh uchinchi mijoz")

	def tearDown(self):
		frappe.db.rollback()

	def test_baho_must_be_1_to_5(self):
		for bad in (0, 6):
			with self.assertRaises(frappe.ValidationError):
				make_review(self.shop, self.customer, self.item, baho=bad)

	def test_javob_sets_author_and_time(self):
		doc = make_review(self.shop, self.customer, self.item, baho=5)
		doc.javob = "Rahmat!"
		doc.save(ignore_permissions=True)
		self.assertEqual(doc.javob_bergan, frappe.session.user)
		self.assertTrue(doc.javob_vaqti)

	def test_manager_cannot_change_customer_fields(self):
		doc = make_review(self.shop, self.customer, self.item, baho=4)
		with patch(
			"marketplace.marketplace.doctype.tovar_sharhi.tovar_sharhi.is_admin", return_value=False
		):
			doc.baho = 1
			with self.assertRaises(frappe.PermissionError):
				doc.save(ignore_permissions=True)
			doc.reload()
			doc.matn = "Boshqa matn"
			with self.assertRaises(frappe.PermissionError):
				doc.save(ignore_permissions=True)
			doc.reload()
			doc.javob = "Javob"
			doc.holat = "Yashirilgan"
			doc.save(ignore_permissions=True)
			self.assertEqual(doc.holat, "Yashirilgan")
			doc.reload()
			doc.flags.mijoz_tahriri = True
			doc.baho = 2
			doc.matn = "Yangi"
			doc.save(ignore_permissions=True)
			self.assertEqual((doc.baho, doc.matn), (2, "Yangi"))

	def test_matn_stripped_and_cut(self):
		doc = make_review(self.shop, self.customer, self.item, matn="  " + "a" * 2500 + "  ")
		self.assertEqual(len(doc.matn), 2000)
		self.assertEqual(doc.matn, "a" * 2000)

	def test_javob_vaqti_unchanged_when_javob_untouched(self):
		doc = make_review(self.shop, self.customer, self.item)
		doc.javob = "Rahmat"
		doc.save(ignore_permissions=True)
		vaqt = doc.javob_vaqti
		doc.holat = "Yashirilgan"
		doc.save(ignore_permissions=True)
		self.assertEqual(doc.javob_vaqti, vaqt)
		self.assertEqual(doc.javob_bergan, frappe.session.user)

	def test_has_permission_cross_shop(self):
		doc = make_review(self.shop, self.customer, self.item)
		with patch("marketplace.permissions.is_admin", return_value=False):
			with patch("marketplace.permissions.get_user_shop", return_value="boshqa-dokon"):
				self.assertFalse(permissions.shop_doc_has_permission(doc, "read", "x@y.uz"))
			with patch("marketplace.permissions.get_user_shop", return_value=self.shop):
				self.assertTrue(permissions.shop_doc_has_permission(doc, "read", "x@y.uz"))

	def test_permission_query_is_shop_scoped(self):
		with patch("marketplace.permissions.get_user_shop", return_value=self.shop), patch(
			"marketplace.permissions._no_shop_access", return_value=False
		):
			self.assertIn(frappe.db.escape(self.shop), permissions.tovar_sharhi_query("x@y.uz"))


	def test_baholanmagan_lists_delivered_items_only(self):
		delivered_order(self.shop, self.customer, self.item)
		delivered_order(self.shop, self.customer, self.item)  # ikkinchi marta
		delivered_order(self.shop, self.customer, self.item2, mp_delivered_at=None, per_delivered=0)
		delivered_order(self.shop, self.customer, self.item3, payment_status="Bekor")
		self.assertEqual([r["item"] for r in sharh.baholanmagan(self.customer, self.shop)], [self.item])
		sharh.yozish(self.customer, self.shop, self.item, 5, "Zo‘r")
		self.assertEqual(sharh.baholanmagan(self.customer, self.shop), [])

	def test_yozish_rejects_not_bought_item(self):
		with self.assertRaises(frappe.ValidationError):
			sharh.yozish(self.customer, self.shop, self.item2, 5, "x")

	def test_one_review_per_item(self):
		delivered_order(self.shop, self.customer, self.item)
		delivered_order(self.shop, self.customer, self.item)
		sharh.yozish(self.customer, self.shop, self.item, 5, "a")
		with self.assertRaises(frappe.ValidationError):
			sharh.yozish(self.customer, self.shop, self.item, 4, "b")

	def test_tahrirlash_two_times_then_blocked(self):
		delivered_order(self.shop, self.customer, self.item)
		name = sharh.yozish(self.customer, self.shop, self.item, 3, "a")
		self.assertEqual(sharh.tahrirlash(self.customer, self.shop, name, 4, "b"), 1)
		self.assertEqual(sharh.tahrirlash(self.customer, self.shop, name, 5, "c"), 0)
		with self.assertRaises(frappe.ValidationError):
			sharh.tahrirlash(self.customer, self.shop, name, 5, "d")
		self.assertEqual(frappe.db.get_value("Tovar Sharhi", name, ["baho", "matn"]), (5, "c"))

	def test_tahrirlash_foreign_review_forbidden(self):
		delivered_order(self.shop, self.customer, self.item)
		name = sharh.yozish(self.customer, self.shop, self.item, 3, "a")
		with self.assertRaises(frappe.PermissionError):
			sharh.tahrirlash(self.other_customer, self.shop, name, 1, "x")

	def test_tovar_sharhlari_average_and_hidden(self):
		make_review(self.shop, self.customer, self.item, baho=5)
		make_review(self.shop, self.other_customer, self.item, baho=4)
		make_review(self.shop, self.third_customer, self.item, baho=1, holat="Yashirilgan")
		r = sharh.tovar_sharhlari(self.shop, self.item)
		self.assertEqual((r["ortacha"], r["soni"], r["taqsimot"][5], r["taqsimot"][1]), (4.5, 2, 1, 0))
		self.assertEqual(sharh.reytinglar(self.shop)[self.item], (4.5, 2))

	def test_new_review_notifies_shop(self):
		delivered_order(self.shop, self.customer, self.item)
		with patch("frappe.enqueue") as enq:
			name = sharh.yozish(self.customer, self.shop, self.item, 4, "Yaxshi")
		self.assertEqual(enq.call_args.kwargs["name"], name)
		with patch("marketplace.telegram_bot.send_to_shop") as send:
			sharh.xabar(name)
		self.assertEqual(send.call_args.args[0], self.shop)
		self.assertIn("Yaxshi", send.call_args.args[1])

	def test_xabar_escapes_html(self):
		doc = make_review(self.shop, self.customer, self.item, matn="<3 <b>x</b>")
		with patch("marketplace.telegram_bot.send_to_shop") as send:
			sharh.xabar(doc.name)
		text = send.call_args.args[1]
		self.assertIn("&lt;3", text)
		self.assertNotIn("<b>", text)

	def test_yozish_rechecks_with_locking_read(self):
		import inspect

		self.assertRegex(inspect.getsource(sharh.yozish), r"tabTovar Sharhi.*for update")
		delivered_order(self.shop, self.customer, self.item)
		make_review(self.shop, self.customer, self.item)  # parallel so'rov commit qilgan sharh
		with self.assertRaises(frappe.ValidationError):
			sharh.yozish(self.customer, self.shop, self.item, 5, "x")

	def test_matn_returned_as_plain_text(self):
		make_review(self.shop, self.customer, self.item, matn="Zo‘r <3 & a")
		self.assertEqual(sharh.tovar_sharhlari(self.shop, self.item)["sharhlar"][0]["matn"], "Zo‘r <3 & a")
		self.assertEqual(sharh.mening_sharhlarim(self.customer, self.shop)[0]["matn"], "Zo‘r <3 & a")

	def test_qisqa_ism(self):
		self.assertEqual(
			[sharh.qisqa_ism(x) for x in ("Ismoil Erkinov", "Ismoil", "", None)],
			["Ismoil E.", "Ismoil", "Mijoz", "Mijoz"],
		)

	def test_baholash_route_registered(self):
		from marketplace import hooks

		self.assertIn(
			{"from_route": "/s/<shop>/baholash", "to_route": "storefront/baholash"}, hooks.website_route_rules
		)

	def test_baholash_guest_redirects_to_profil(self):
		import importlib

		page = importlib.import_module("marketplace.www.storefront.baholash")
		frappe.form_dict.shop = self.shop
		with patch("marketplace.customers.current_customer", return_value=None):
			with self.assertRaises(frappe.Redirect):
				page.get_context(frappe._dict())
		self.assertEqual(frappe.local.flags.redirect_location, f"/s/{self.shop}/profil")

	def test_baholash_macros_escape_html(self):
		from frappe.utils.jinja import get_jenv

		env = get_jenv()
		import re

		src = frappe.read_file(frappe.get_app_path("marketplace", "www", "storefront", "baholash.html"))
		macros = "".join(re.findall(r"\{% macro .*?\{% endmacro %\}", src, re.S))
		r = {
			"name": '"><x>', "item": '"><i>', "item_name": "<u>N</u>", "thumb": '"><img>', "baho": 4,
			"matn": "<script>x</script>", "javob": "<b>j</b>", "tahrir_qoldi": 1, "sana": "01.01.2026",
		}
		out = env.from_string(macros + "{{ rv_done(r, '/s/x', 2) }}{{ rv_new(r, '/s/x') }}").render(r=r)
		for raw in ("<script>x", "<b>j", "<u>N", "<i>", "<x>", "<img>"):
			self.assertNotIn(raw, out)
		self.assertIn("&lt;script&gt;x&lt;/script&gt;", out)
		self.assertIn("&lt;b&gt;j&lt;/b&gt;", out)

	def test_review_block_escapes_html(self):
		s = {"ortacha": 5.0, "soni": 1, "taqsimot": {5: 1, 4: 0, 3: 0, 2: 0, 1: 0},
			"sharhlar": [{"ism": "A", "sana": "01.01.2026", "baho": 5, "matn": "<script>x</script>", "javob": "<b>j</b>"}]}
		html = frappe.render_template(
			'{% from "marketplace/templates/storefront/macros.html" import review_block %}{{ review_block(s, "ITEM") }}', {"s": s}
		)
		self.assertIn('id="sharhlar"', html)
		self.assertNotIn("<script>", html)
		self.assertIn("&lt;script&gt;", html)
		self.assertNotIn("<b>j</b>", html)

	def test_review_block_empty_renders_nothing(self):
		s = {"ortacha": 0.0, "soni": 0, "taqsimot": {5: 0, 4: 0, 3: 0, 2: 0, 1: 0}, "sharhlar": []}
		html = frappe.render_template(
			'{% from "marketplace/templates/storefront/macros.html" import review_block %}{{ review_block(s, "ITEM") }}', {"s": s}
		)
		self.assertNotIn('id="sharhlar"', html)

	def test_catalog_cards_carry_rating(self):
		# katalogda haqiqiy (narxli) tovari bor do'kon kerak
		for shop_name in frappe.get_all("Shop", pluck="name"):
			shop = frappe.get_doc("Shop", shop_name)
			frappe.cache.delete_value(storefront._cache_key(shop_name))
			cards = storefront.get_catalog(shop)["items"]
			if len(cards) > 1:
				break
		else:
			self.skipTest("Katalogda tovari bor do'kon yo'q")
		try:
			for c in cards:
				self.assertEqual((c["rating"], c["reviews"]), (0.0, 0))
			item = cards[0]["code"]
			make_review(shop.name, self.customer, item, baho=4)
			frappe.cache.delete_value(storefront._cache_key(shop.name))
			by_code = {p["code"]: p for p in storefront.get_catalog(shop)["items"]}
			self.assertEqual((by_code[item]["rating"], by_code[item]["reviews"]), (4.0, 1))
			self.assertEqual((by_code[cards[1]["code"]]["rating"], by_code[cards[1]["code"]]["reviews"]), (0.0, 0))
		finally:
			frappe.cache.delete_value(storefront._cache_key(shop.name))


def make_items(shop, n):
	# Variant emas: sharh shablon kodi ostida yoziladi (sharh._yetkazilgan), variantli tovarlar test_final_fix'da
	codes = frappe.get_all(
		"Item", filters={"shop": shop, "is_published": 1, "variant_of": ["is", "not set"], "has_variants": 0}, pluck="name", limit=n
	)
	for i in range(len(codes), n):
		doc = frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": f"SHARH-SINOV-{i}",
				"item_name": f"Sharh sinov tovari {i}",
				"item_group": frappe.db.get_value("Item Group", {"is_group": 0}, "name"),
				"stock_uom": frappe.db.get_value("UOM", {}, "name"),
				"shop": shop,
				"is_published": 1,
			}
		)
		doc.db_insert()
		codes.append(doc.name)
	return codes


def delivered_order(shop, customer, item, **so):
	"""Yetkazilgan buyurtma — ERPNext tekshiruvisiz (db_insert); tearDown'da rollback."""
	vals = {
		"doctype": "Sales Order",
		"name": frappe.generate_hash(length=10),
		"customer": customer,
		"shop": shop,
		"docstatus": 1,
		"mp_delivered_at": now_datetime(),
		"payment_status": "To'langan",
		"transaction_date": frappe.utils.today(),
		"creation": now_datetime(),
		"modified": now_datetime(),
		"owner": "Administrator",
		"modified_by": "Administrator",
	}
	vals.update(so)
	order = frappe.get_doc(vals)
	order.db_insert()
	frappe.get_doc(
		{
			"doctype": "Sales Order Item",
			"name": frappe.generate_hash(length=10),
			"parent": order.name,
			"parenttype": "Sales Order",
			"parentfield": "items",
			"idx": 1,
			"item_code": item,
			"item_name": frappe.db.get_value("Item", item, "item_name"),
			"creation": now_datetime(),
			"modified": now_datetime(),
			"owner": "Administrator",
			"modified_by": "Administrator",
		}
	).db_insert()
	return order.name


def make_review(shop, customer, item, baho=5, matn="Yaxshi tovar", holat="Chop etilgan"):
	return frappe.get_doc(
		{
			"holat": holat,
			"doctype": "Tovar Sharhi",
			"shop": shop,
			"item": item,
			"customer": customer,
			"mijoz_ismi": "Sinov",
			"baho": baho,
			"matn": matn,
		}
	).insert(ignore_permissions=True)


def make_customer(name):
	return (
		frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": name,
				"customer_type": "Individual",
				"customer_group": frappe.db.get_single_value("Selling Settings", "customer_group") or "Individual",
				"territory": frappe.db.get_single_value("Selling Settings", "territory") or "Uzbekistan",
			}
		)
		.insert(ignore_permissions=True)
		.name
	)
