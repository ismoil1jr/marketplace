"""Coin sovg'alarining tovarlari umumiy kategoriyada qolmasin (yakuniy ko'rik I1): eski texnik coin tovari umumiy
«Services» (yoki do'konsiz birinchi) kategoriyaga qo'yilgan edi, migratsiya (setup.assign_item_groups_to_shops) esa
uni bitta do'konga biriktirib qo'ygan. Endi har coin tovari (mp_coin_sovga) o'z do'konining yashirin «Coin sovg‘alari»
kategoriyasiga ko'chadi (coin_ombor.coin_group); ko'chirilgan joy — do'kon kategoriyasi emas (coin_guruh) va unda
do'konlarning haqiqiy tovari qolmagan bo'lsa — do'kondan bo'shatiladi (yana umumiy). Haqiqiy tovari bor kategoriyaga
tegilmaydi. Takror ishga tushsa hech narsa o'zgarmaydi."""

import frappe


def execute():
	from marketplace.coin_ombor import coin_group

	if not (frappe.db.has_column("Item", "mp_coin_sovga") and frappe.db.has_column("Item Group", "mp_coin_guruh")):
		return  # ustunlar hali yo'q — coin_tovar_ombor patchi (undan oldin) yaratadi
	sources = set()
	rows = frappe.get_all(
		"Item", filters={"mp_coin_sovga": 1, "shop": ["is", "set"]}, fields=["name", "shop", "item_group"], order_by="creation asc"
	)
	for row in rows:
		target = coin_group(row.shop)
		if row.item_group != target:
			sources.add(row.item_group)
			frappe.db.set_value("Item", row.name, "item_group", target, update_modified=False)
	for name in sources:
		group = frappe.db.get_value("Item Group", name, ["name", "shop", "lft", "rgt", "mp_coin_guruh"], as_dict=True)
		if not group or not group.shop or group.mp_coin_guruh:
			continue
		subtree = frappe.get_all("Item Group", filters={"lft": [">=", group.lft], "rgt": ["<=", group.rgt]}, pluck="name")
		real = frappe.db.exists(
			"Item", {"item_group": ["in", subtree], "shop": ["is", "set"], "mp_coin_sovga": 0}
		)
		if not real:
			frappe.db.set_value("Item Group", name, "shop", None, update_modified=False)
