"""Vitrina kategoriyalari: tovarning yo'li (Telefon › Xiaomi) — bosh kategoriya tanlansa ichidagilar ham chiqadi,
boshqa kategoriyadagi tovar chiqmaydi. Brauzer shu "groups" qatoridan filtrlaydi (storefront.js matchesGroup)."""

from types import SimpleNamespace as NS
from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase

from marketplace import storefront


def grp(name, parent, lft, shop="shop-a"):
	return frappe._dict(name=name, mp_title=name, item_group_name=name, lft=lft, rgt=lft + 1, shop=shop, parent_item_group=parent)


class TestCategoryTree(UnitTestCase):
	def run_tree(self, items):
		rows = [
			grp("All Item Groups", None, 1, shop=None),
			grp("Kiyimlar", "All Item Groups", 2), grp("Telefon", "All Item Groups", 4),
			grp("Xiaomi", "Telefon", 5), grp("Apple", "Telefon", 7),
		]
		with patch.object(frappe, "get_all", return_value=rows):
			return storefront._category_tree(NS(name="shop-a"), items)

	def test_nested_leaf_listed_under_parent_and_only_there(self):
		items = [{"group": "Xiaomi"}, {"group": "Apple"}, {"group": "Kiyimlar"}]
		tops, tree = self.run_tree(items)
		groups = [set(i["groups"].split("|")) for i in items]
		self.assertEqual(groups, [{"Telefon", "Xiaomi"}, {"Telefon", "Apple"}, {"Kiyimlar"}])
		self.assertEqual(tops, ["Kiyimlar", "Telefon"])
		self.assertEqual(tree, {"Telefon": ["Xiaomi", "Apple"]})
		# "Telefon" tanlansa: Xiaomi va Apple tovarlari bor, kiyim yo'q
		self.assertEqual([("Telefon" in g) for g in groups], [True, True, False])
		# "Xiaomi" tanlansa — faqat Xiaomi
		self.assertEqual([("Xiaomi" in g) for g in groups], [True, False, False])
