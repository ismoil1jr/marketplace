"""Katalog filtri (Uzum uslubida): tovarning ranglari/o'lchamlari va do'kon bo'yicha filtrlar (facets)."""
import frappe
from frappe.tests import IntegrationTestCase

from marketplace import storefront


def _r(template, variant, attribute, value):
	return {"variant_of": template, "parent": variant, "attribute": attribute, "attribute_value": value}


def _i(price, colors=None, sizes=None, discount=None, in_stock=True):
	return {"price": price, "colors": colors or [], "sizes": sizes or [], "discount": discount, "in_stock": in_stock}


ROWS = [
	_r("T", "T-1", "Rang", "Oq"), _r("T", "T-1", "O'lcham", "M"),
	_r("T", "T-2", "Rang", "Qora"), _r("T", "T-2", "O'lcham", "L"),
]


class TestVariantValues(IntegrationTestCase):
	def test_variant_values_prefers_in_stock(self):
		self.assertEqual(
			storefront._variant_values(ROWS, {"T-1": 3, "T-2": 0}), {"T": {"colors": ["Oq"], "sizes": ["M"], "skus": [["Oq", "M"]]}}
		)

	def test_variant_values_all_when_none_in_stock(self):
		self.assertEqual(
			storefront._variant_values(ROWS, {}),
			{"T": {"colors": ["Oq", "Qora"], "sizes": ["M", "L"], "skus": [["Oq", "M"], ["Qora", "L"]]}},
		)

	def test_variant_values_keeps_color_size_pairs(self):
		# Rubashka: Jigarrang faqat XL, XXL faqat Qora — «Jigarrang + XXL» juftligi yo'q
		rows = [
			_r("R", "R-1", "Rang", "Jigarrang"), _r("R", "R-1", "O'lcham", "XL"),
			_r("R", "R-2", "Rang", "Qora"), _r("R", "R-2", "O'lcham", "XXL"),
			_r("R", "R-3", "Rang", "Jigarrang"), _r("R", "R-3", "O'lcham", "L"),
			_r("R", "R-4", "Rang", "Oq"),  # o'lchamsiz variant
		]
		out = storefront._variant_values(rows, {"R-1": 5, "R-2": 2, "R-3": 0, "R-4": 1})["R"]
		self.assertEqual(out["skus"], [["Jigarrang", "XL"], ["Qora", "XXL"], ["Oq", ""]])
		self.assertNotIn(["Jigarrang", "XXL"], out["skus"])

	def test_variant_values_dedup_and_apostrophe(self):
		rows = [
			_r("T", "T-1", "Rang", "Ko‘k"), _r("T", "T-1", "O'lcham", "42.5"),
			_r("T", "T-2", "Rang", "Ko‘k"), _r("T", "T-2", "O'lcham", "43"),
		]
		self.assertEqual(
			storefront._variant_values(rows, {"T-1": 1, "T-2": 1}),
			{"T": {"colors": ["Ko‘k"], "sizes": ["42.5", "43"], "skus": [["Ko‘k", "42.5"], ["Ko‘k", "43"]]}},
		)


class TestCatalogFacets(IntegrationTestCase):
	def test_facets_basic(self):
		items = [
			_i(100, colors=["Qora"], sizes=["L"], discount=10, in_stock=True),
			_i(300, colors=["Oq"], sizes=["M"], in_stock=False),
			_i(0),  # «Tez kunda» narxsiz — chegarani buzmaydi
		]
		f = storefront._catalog_facets(items, ["Oq", "Qora"], {"Oq": "#fff"}, {"M": 0, "L": 1})
		self.assertEqual((f["price_min"], f["price_max"]), (100, 300))
		self.assertEqual(f["colors"], [{"value": "Oq", "hex": "#fff"}, {"value": "Qora", "hex": "#ccc"}])
		self.assertEqual(f["sizes"], ["M", "L"])
		self.assertTrue(f["sale"])
		self.assertTrue(f["stock"])

	def test_facets_unknown_colors_last_alphabetical(self):
		items = [_i(1, colors=["Yashil", "Bej"]), _i(2, colors=["Oq"])]
		f = storefront._catalog_facets(items, ["Oq"], {}, {})
		self.assertEqual([c["value"] for c in f["colors"]], ["Oq", "Bej", "Yashil"])

	def test_facets_single_values_hidden(self):
		f = storefront._catalog_facets([_i(100, colors=["Oq"], sizes=["M"]), _i(200, colors=["Oq"])], [], {}, {})
		self.assertEqual((f["colors"], f["sizes"], f["sale"], f["stock"]), ([], [], False, False))

	def test_facets_single_price_hides_price(self):
		f = storefront._catalog_facets([_i(100), _i(100)], [], {}, {})
		self.assertEqual(f["price_min"], f["price_max"])

	def test_facets_shown_only_when_something_to_filter(self):
		self.assertFalse(storefront._catalog_facets([_i(100), _i(100)], [], {}, {})["shown"])
		self.assertTrue(storefront._catalog_facets([_i(100), _i(200)], [], {}, {})["shown"])
		self.assertTrue(storefront._catalog_facets([_i(100), _i(100, in_stock=False)], [], {}, {})["shown"])

	def test_facets_all_zero_prices(self):
		f = storefront._catalog_facets([_i(0), _i(0)], [], {}, {})
		self.assertEqual((f["price_min"], f["price_max"]), (0, 0))


class TestSearchText(IntegrationTestCase):
	"""Qidiruv tavsif bo'yicha ham: kartaga tavsifning toza so'zlari (HTML'siz, takrorsiz) yoziladi."""

	def test_strips_html_entities_and_repeats(self):
		self.assertEqual(
			storefront._search_text("<p>Zo‘r <b>Ruchka</b> va ruchka&nbsp;bilan</p><p>ruchka</p>"), "zo‘r ruchka va bilan"
		)

	def test_empty(self):
		self.assertEqual(storefront._search_text(None), "")
		self.assertEqual(storefront._search_text("<p><br></p>"), "")

	def test_long_text_capped_on_word(self):
		text = storefront._search_text(" ".join(f"soz{n}" for n in range(1000)))
		self.assertLessEqual(len(text), storefront.SEARCH_TEXT_MAX)
		self.assertTrue(text.split()[-1].startswith("soz"))
		self.assertRegex(text.split()[-1], r"^soz\d+$")


class TestCatalogIntegration(IntegrationTestCase):
	def test_catalog_has_facets_and_variant_colors(self):
		shops = frappe.get_all(
			"Item", filters={"has_variants": 1, "is_published": 1, "disabled": 0, "shop": ["is", "set"]}, pluck="shop", distinct=True
		)
		if not shops:
			self.skipTest("Variantli tovari bor do'kon yo'q")
		shop = frappe.get_doc("Shop", shops[0])
		frappe.cache.delete_value(storefront._cache_key(shop.name))
		try:
			catalog = storefront.get_catalog(shop)
			self.assertIn("facets", catalog)
			variant_cards = [p for p in catalog["items"] if p["has_variants"]]
			self.assertTrue(variant_cards)
			self.assertTrue(any(p["colors"] or p["sizes"] for p in variant_cards))
			shown = {c["value"] for c in catalog["facets"]["colors"]}
			for p in catalog["items"]:
				self.assertIsInstance(p["skus"], list)
				self.assertIsInstance(p["colors"], list)
				self.assertIsInstance(p["sizes"], list)
				self.assertIsInstance(p["search"], str)
				if shown:
					self.assertTrue(set(p["colors"]) <= shown, (p["code"], p["colors"], shown))
		finally:
			frappe.cache.delete_value(storefront._cache_key(shop.name))
