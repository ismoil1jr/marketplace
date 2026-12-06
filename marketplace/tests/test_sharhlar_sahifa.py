"""Tovar sharhlari: Uzum kabi — tovar sahifasida karusel (Tavsifdan oldin) va filtr/saralashli «Barcha sharhlar» sahifasi."""

import importlib
import re
from datetime import timedelta
from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase
from frappe.utils import now_datetime

from marketplace import hooks, sharh
from marketplace.tests.test_sharh import make_customer, make_items, make_review

MACROS = '{% from "marketplace/templates/storefront/macros.html" import review_block, review_page_card %}'


def vaqt(review, minutes_ago):
	frappe.db.set_value("Tovar Sharhi", review.name, "creation", now_datetime() - timedelta(minutes=minutes_ago), update_modified=False)


class SharhRoyxatCase(UnitTestCase):
	def setUp(self):
		shops = frappe.get_all("Shop", pluck="name", limit=2)
		if not shops:
			self.skipTest("Do'kon yo'q")
		self.shops = shops
		self.shop = shops[0]
		self.item, self.item2 = make_items(self.shop, 2)
		self.customers = [make_customer(f"Sharh royxat mijoz {i}") for i in range(6)]

	def tearDown(self):
		frappe.db.rollback()

	def _seed(self):
		"""5 ta chop etilgan sharh (eng yangisi birinchi emas — tartib vaqt bo'yicha qo'yiladi) + 1 yashirin."""
		spec = [(5, 50, "besh-eski"), (3, 40, "uch"), (5, 30, "besh-yangi"), (1, 20, "bir"), (4, 10, "tort")]
		for c, (baho, ago, matn) in zip(self.customers, spec):
			vaqt(make_review(self.shop, c, self.item, baho=baho, matn=matn), ago)
		make_review(self.shop, self.customers[5], self.item, baho=1, matn="yashirin", holat="Yashirilgan")

	def matnlar(self, **kw):
		return [r["matn"] for r in sharh.tovar_sharhlari(self.shop, self.item, **kw)["sharhlar"]]

	def test_normallash_invalid_falls_back(self):
		n = sharh.normallash
		self.assertEqual(n("5", "yuqori"), (5, "yuqori"))
		self.assertEqual(n(3, "past"), (3, "past"))
		for bad in (None, "", "0", "6", "-1", "abc", "5; drop", [], {}):
			self.assertEqual(n(bad, None)[0], None, bad)
		for bad in (None, "", "x", "YUQORI ", 5, "yangi' or 1=1"):
			self.assertEqual(n(None, bad)[1], "yangi", bad)

	def test_default_sort_newest_first(self):
		self._seed()
		self.assertEqual(self.matnlar(), ["tort", "bir", "besh-yangi", "uch", "besh-eski"])

	def test_sort_highest_then_newest(self):
		self._seed()
		self.assertEqual(self.matnlar(tartib="yuqori"), ["besh-yangi", "besh-eski", "tort", "uch", "bir"])

	def test_sort_lowest_then_newest(self):
		self._seed()
		self.assertEqual(self.matnlar(tartib="past"), ["bir", "uch", "tort", "besh-yangi", "besh-eski"])

	def test_filter_by_baho_keeps_overall_counts(self):
		self._seed()
		r = sharh.tovar_sharhlari(self.shop, self.item, baho=5)
		self.assertEqual([x["matn"] for x in r["sharhlar"]], ["besh-yangi", "besh-eski"])
		self.assertEqual(r["royxat_soni"], 2)
		# umumiy son va taqsimot filtrdan mustaqil
		self.assertEqual((r["soni"], r["taqsimot"]), (5, {5: 2, 4: 1, 3: 1, 2: 0, 1: 1}))
		self.assertEqual(r["ortacha"], 3.6)
		self.assertEqual(sharh.tovar_sharhlari(self.shop, self.item, baho=2)["sharhlar"], [])

	def test_hidden_review_never_listed(self):
		self._seed()
		for b in (None, 1):
			self.assertNotIn("yashirin", self.matnlar(baho=b))

	def test_pagination_is_stable_and_complete(self):
		self._seed()
		p1 = self.matnlar(limit=2, tartib="yuqori")
		p2 = self.matnlar(start=2, limit=2, tartib="yuqori")
		p3 = self.matnlar(start=4, limit=2, tartib="yuqori")
		self.assertEqual(p1 + p2 + p3, ["besh-yangi", "besh-eski", "tort", "uch", "bir"])
		self.assertEqual(self.matnlar(start=99), [])

	def test_pagination_with_same_creation_does_not_duplicate(self):
		same = now_datetime() - timedelta(hours=1)
		for c in self.customers[:5]:
			r = make_review(self.shop, c, self.item, baho=5, matn=c[-1])
			frappe.db.set_value("Tovar Sharhi", r.name, "creation", same, update_modified=False)
		got = self.matnlar(limit=2) + self.matnlar(start=2, limit=2) + self.matnlar(start=4, limit=2)
		self.assertEqual(len(got), 5)
		self.assertEqual(len(set(got)), 5)

	def test_limit_clamped(self):
		self._seed()
		self.assertEqual(len(self.matnlar(limit=0)), 1)
		self.assertEqual(len(self.matnlar(limit=10**6)), 5)
		self.assertEqual(len(self.matnlar(start=-5)), 5)

	def test_keyed_by_item_and_shop(self):
		self._seed()
		make_review(self.shop, self.customers[0], self.item2, baho=2)
		self.assertEqual(sharh.tovar_sharhlari(self.shop, self.item2)["soni"], 1)
		if len(self.shops) > 1:
			# boshqa do'kon shu kod bilan so'rasa — hech narsa
			r = sharh.tovar_sharhlari(self.shops[1], self.item)
			self.assertEqual((r["soni"], r["sharhlar"], r["royxat_soni"]), (0, [], 0))

	def test_api_validates_and_scopes(self):
		from marketplace import api

		self._seed()
		out = api.sharhlar(self.shop, self.item, start=0, baho="5", tartib="yuqori")
		self.assertEqual([x["matn"] for x in out["sharhlar"]], ["besh-yangi", "besh-eski"])
		self.assertEqual(out["royxat_soni"], 2)
		# yaroqsiz qiymatlar xato bermaydi, standartga qaytadi
		out = api.sharhlar(self.shop, self.item, start="x", baho="99", tartib="'; --")
		self.assertEqual(len(out["sharhlar"]), 5)
		self.assertEqual(out["tartib"], "yangi")
		# sahifa hajmi API'da qat'iy
		for i in range(25):
			make_review(self.shop, make_customer(f"Ko'p {i}"), self.item, baho=4, matn=str(i))
		self.assertEqual(len(api.sharhlar(self.shop, self.item)["sharhlar"]), api.SHARH_SAHIFA)
		# boshqa do'konning/yo'q tovar
		with self.assertRaises(frappe.DoesNotExistError):
			api.sharhlar(self.shop, "YO-Q-TOVAR-XYZ")

	def test_huge_or_bad_start_never_reaches_sql(self):
		from marketplace import api

		self._seed()
		for bad in (10**30, "999999999999999999999", -5, "-1e9", "abc", None, 2**63, 2**64):
			self.assertEqual(self.matnlar(start=bad, limit=2)[:0], [], bad)
			out = api.sharhlar(self.shop, self.item, start=bad)
			self.assertEqual(out["soni"], 5, bad)
		self.assertEqual(self.matnlar(start=10**30), [])
		self.assertEqual(len(self.matnlar(start=-5)), 5)

	def test_api_rejects_other_shops_item(self):
		from marketplace import api

		others = [s for s in self.shops if s != self.shop]
		if not others:
			self.skipTest("Ikkinchi do'kon yo'q")
		make_review(self.shop, self.customers[0], self.item, baho=5)
		with self.assertRaises(frappe.DoesNotExistError):
			api.sharhlar(others[0], self.item)

	def test_review_index_covers_product_query(self):
		rows = frappe.db.sql("show index from `tabTovar Sharhi`", as_dict=True)
		by = {}
		for r in rows:
			by.setdefault(r["Key_name"], []).append(r["Column_name"])
		self.assertTrue(
			any(cols[:3] == ["item", "shop", "holat"] for cols in by.values()), by
		)

	def test_api_is_get_only_guest_and_plain_text(self):
		from marketplace import api

		self.assertIn(api.sharhlar, frappe.guest_methods)
		self.assertEqual(frappe.allowed_http_methods_for_whitelisted_func[api.sharhlar], ["GET"])
		make_review(self.shop, self.customers[0], self.item, baho=5, matn="<b>x</b> & y")
		out = api.sharhlar(self.shop, self.item)
		self.assertEqual(out["sharhlar"][0]["matn"], "<b>x</b> & y")  # oddiy matn: HTML emas, ko'rsatish qatlami ekranlaydi

	def test_route_registered(self):
		self.assertIn({"from_route": "/s/<shop>/sharhlar/<item>", "to_route": "storefront/sharhlar"}, hooks.website_route_rules)


class SharhRenderCase(UnitTestCase):
	"""Ko'rsatish: ekranlash, joylashuv tartibi, bo'sh holat."""

	S = {"ortacha": 4.5, "soni": 2, "royxat_soni": 2, "taqsimot": {5: 1, 4: 1, 3: 0, 2: 0, 1: 0},
		"sharhlar": [{"ism": '<i>Ali</i>"', "sana": "01.01.2026", "baho": 5, "matn": "<script>x</script>", "javob": "<b>j</b>"},
			{"ism": "B", "sana": "02.01.2026", "baho": 4, "matn": "", "javob": ""}]}

	def render(self, expr, **ctx):
		return frappe.render_template(MACROS + expr, ctx)

	def test_carousel_escapes_and_has_controls(self):
		html = self.render('{{ review_block(s, "ITEM", "/s/x") }}', s=self.S)
		self.assertIn('id="sharhlar"', html)
		for raw in ("<script>x", "<b>j</b>", "<i>Ali"):
			self.assertNotIn(raw, html)
		self.assertIn("&lt;script&gt;x&lt;/script&gt;", html)
		self.assertIn("<strong>4,5</strong>", html)
		self.assertIn("2 ta sharh", html)
		for t in ("Oldingi sharhlar", "Keyingi sharhlar", "Barcha sharhlarni ko‘rish (2)", "Do‘kon javobi"):
			self.assertIn(t, html)
		self.assertIn('href="/s/x/sharhlar/ITEM"', html)
		# eski «Yana ko'rsatish» yuklagich endi tovar sahifasida yo'q
		self.assertNotIn("data-sr-more", html)

	def test_carousel_empty_is_one_compact_line(self):
		s = {"ortacha": 0.0, "soni": 0, "royxat_soni": 0, "taqsimot": {5: 0, 4: 0, 3: 0, 2: 0, 1: 0}, "sharhlar": []}
		html = self.render('{{ review_block(s, "ITEM", "/s/x") }}', s=s)
		self.assertIn("Hali sharh yo‘q — xarid qilib, birinchi bo‘lib baho bering", html)
		self.assertNotIn("Barcha sharhlarni", html)
		self.assertNotIn("sf-rcarousel", html)

	def test_page_card_escapes(self):
		html = self.render("{{ review_page_card(r) }}", r=self.S["sharhlar"][0])
		self.assertNotIn("<script>", html)
		self.assertNotIn("<b>j</b>", html)
		self.assertIn("&lt;b&gt;j&lt;/b&gt;", html)

	def test_sharhlar_template_markup(self):
		src = frappe.read_file(frappe.get_app_path("marketplace", "www", "storefront", "sharhlar.html"))
		for t in ("tartiblar", "chips", "data-sr-tpl", "Yana ko‘rsatish"):
			self.assertIn(t, src)
		self.assertNotIn("| safe", src)
		self.assertNotIn("innerHTML", src)


class UrunSahifaCase(UnitTestCase):
	"""Tovar sahifasi: haqiqiy chizilgan HTML tuzilishi."""

	def setUp(self):
		shops = frappe.get_all("Shop", filters={"status": "Active"}, pluck="name")
		for s in shops:
			codes = frappe.get_all("Item", filters={"shop": s, "is_published": 1, "disabled": 0, "variant_of": ["is", "not set"]}, pluck="name", limit=1)
			if codes:
				self.shop, self.item = s, codes[0]
				break
		else:
			self.skipTest("Faol do'kon/tovar yo'q")
		self.page = importlib.import_module("marketplace.www.storefront.product")
		frappe.form_dict.clear()
		self.addCleanup(frappe.form_dict.clear)
		self.addCleanup(frappe.db.rollback)

	def render(self):
		frappe.form_dict.update({"shop": self.shop, "item": self.item})
		c = frappe._dict()
		with patch("marketplace.customers.current_customer", return_value=None), patch("marketplace.coin.remember_ref"):
			self.page.get_context(c)
		return c, frappe.get_template("marketplace/www/storefront/product.html").render(c)

	def test_reviews_section_precedes_description_in_rendered_html(self):
		frappe.db.set_value("Item", self.item, "description", "Sinov tavsifi")
		_c, out = self.render()
		classes = re.findall(r'<section class="(sf-[a-z]+)', out)
		self.assertIn("sf-reviews", classes)
		self.assertIn("sf-about", classes)
		self.assertLess(classes.index("sf-reviews"), classes.index("sf-about"))
		self.assertLess(classes.index("sf-sheet"), classes.index("sf-reviews"))

	def test_carousel_capped_at_ten_cards(self):
		for i in range(12):
			make_review(self.shop, make_customer(f"Karusel {i}"), self.item, baho=4, matn=f"m{i}")
		c, out = self.render()
		self.assertEqual(len(c.sharh["sharhlar"]), 10)
		self.assertEqual(out.count("sf-rcard sf-rcard--clamp"), 10)
		self.assertIn(f"Barcha sharhlarni ko‘rish ({c.sharh['soni']})", out)


class SharhlarSahifaCase(UnitTestCase):
	"""www/storefront/sharhlar.py konteksti."""

	def setUp(self):
		shops = frappe.get_all("Shop", filters={"status": "Active"}, pluck="name")
		for s in shops:
			codes = frappe.get_all("Item", filters={"shop": s, "is_published": 1, "disabled": 0, "variant_of": ["is", "not set"]}, pluck="name", limit=1)
			if codes:
				self.shop, self.item = s, codes[0]
				break
		else:
			self.skipTest("Faol do'kon/tovar yo'q")
		self.page = importlib.import_module("marketplace.www.storefront.sharhlar")
		frappe.form_dict.clear()
		self.addCleanup(frappe.form_dict.clear)
		self.addCleanup(frappe.db.rollback)

	def ctx(self, **form):
		frappe.form_dict.update({"shop": self.shop, "item": self.item, **form})
		c = frappe._dict()
		with patch("marketplace.customers.current_customer", return_value=None), patch("marketplace.coin.remember_ref"):
			self.page.get_context(c)
		return c

	def test_default_is_indexable_and_canonical_without_query(self):
		c = self.ctx()
		self.assertFalse(c.get("noindex"))
		self.assertTrue(c.canonical_url.endswith(f"/s/{self.shop}/sharhlar/{self.item}"))
		self.assertEqual((c.baho, c.tartib), (None, "yangi"))
		self.assertIn("sharhlar", c.title_text)

	def test_filtered_or_sorted_is_noindex_follow(self):
		self.assertTrue(self.ctx(baho="5").noindex)
		self.assertTrue(self.ctx(tartib="past").noindex)
		self.assertTrue(self.ctx(baho="5").canonical_url.endswith(f"/sharhlar/{self.item}"))
		self.assertNotIn("?", self.ctx(baho="5").canonical_url)

	def test_invalid_params_fall_back_and_index(self):
		c = self.ctx(baho="99", tartib="zzz")
		self.assertEqual((c.baho, c.tartib), (None, "yangi"))
		self.assertFalse(c.get("noindex"))

	def test_hrefs_urlencode_product_code(self):
		code = "Sinov kod/#?x"
		with patch("marketplace.storefront.get_product", return_value=frappe._dict(
			code=code, name="N", images=[], thumb=None, price=0, no_price=True, price_from=False)):
			c = self.ctx(item=code)
		enc = "Sinov%20kod%2F%23%3Fx"
		self.assertTrue(c.canonical_url.endswith("/sharhlar/" + enc), c.canonical_url)
		self.assertTrue(all(ch["href"].startswith(f"{c.base}/sharhlar/{enc}") for ch in c.chips))
		self.assertTrue(all(h.startswith(f"{c.base}/sharhlar/{enc}") for h in c.bar_href.values()))

	def test_unknown_product_404(self):
		with self.assertRaises(frappe.PageDoesNotExistError):
			self.ctx(item="YO-Q-TOVAR-XYZ")

	def test_other_shops_product_404(self):
		others = [s for s in frappe.get_all("Shop", filters={"status": "Active"}, pluck="name") if s != self.shop]
		if not others:
			self.skipTest("Ikkinchi do'kon yo'q")
		with self.assertRaises(frappe.PageDoesNotExistError):
			self.ctx(shop=others[0])
