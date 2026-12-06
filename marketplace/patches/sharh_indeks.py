import frappe


def execute():
	"""Tovar sharhlari so'rovlari uchun (tovar, do'kon, holat) indeksi."""
	frappe.reload_doc("marketplace", "doctype", "tovar_sharhi")
	frappe.db.add_index("Tovar Sharhi", ["item", "shop", "holat"], index_name="item_shop_holat")
