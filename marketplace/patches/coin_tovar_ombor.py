"""Har Coin Tovar — o'z ombor tovari (coin_ombor.ensure_item): oldin yaratilgan Coin Tovar'larga tovar yaratiladi va
bog'lanadi (qoldig'i 0 — mijozlar olishi uchun do'kon avval «Kirim qilish» qiladi). Takror ishga tushsa hech narsa
o'zgarmaydi. Eski coin buyurtmalari (do'konning bitta texnik tovari bilan) — tegilmaydi."""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def execute():
	from marketplace.coin_ombor import ensure_item
	from marketplace.setup import CUSTOM_FIELDS

	# Ustunlar after_migrate'dan oldin kerak (Item.mp_coin_tovar, Item Group.mp_coin_guruh)
	create_custom_fields({dt: CUSTOM_FIELDS[dt] for dt in ("Item", "Item Group")}, update=True)
	frappe.reload_doc("marketplace", "doctype", "coin_tovar")
	for name in frappe.get_all("Coin Tovar", pluck="name", order_by="creation asc"):
		ensure_item(frappe.get_doc("Coin Tovar", name))
