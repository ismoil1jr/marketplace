# Copyright (c) 2026, ismoil and contributors
# For license information, please see license.txt

"""Referal hisobot: har bir mijoz nechta do'st olib kelgani va coin hisobi (do'kon bo'yicha)."""

import frappe
from frappe import _
from frappe.utils import cint

from marketplace import permissions


def execute(filters=None):
	filters = frappe._dict(filters or {})
	return get_columns(), get_data(filters)


def get_columns():
	return [
		{"fieldname": "sayt_mijozi", "label": _("Mijoz"), "fieldtype": "Link", "options": "Sayt Mijozi", "width": 140},
		{"fieldname": "telefon", "label": _("Telefon"), "fieldtype": "Data", "width": 140},
		{"fieldname": "yangi", "label": _("Yangi do‘stlar (+5)"), "fieldtype": "Int", "width": 140},
		{"fieldname": "oldin_bor", "label": _("Oldin bor (+0)"), "fieldtype": "Int", "width": 120},
		{"fieldname": "olgan", "label": _("Olgan coin"), "fieldtype": "Int", "width": 110},
		{"fieldname": "sarflagan", "label": _("Sarflagan coin"), "fieldtype": "Int", "width": 120},
		{"fieldname": "qoldiq", "label": _("Qoldiq"), "fieldtype": "Int", "width": 100},
	]


def get_data(filters):
	user = frappe.session.user
	if permissions.is_admin(user):
		# Admin: tanlangan do'kon (filtr yoki «Do'kon paneliga kirish»); yo'q bo'lsa — barcha do'konlar
		shop = filters.shop or permissions.get_user_shop(user)
	else:
		# Do'kon xodimi: filtr e'tiborga olinmaydi; do'koni yo'q bo'lsa — hech narsa
		shop = permissions.get_user_shop(user)
		if not shop:
			return []

	conditions, values = "", {}
	if shop:
		conditions = "AND m.shop = %(shop)s"
		values["shop"] = shop

	rows = frappe.db.sql(
		f"""
		SELECT
			m.name AS sayt_mijozi,
			m.phone AS telefon,
			SUM(h.turi = 'Referal') AS yangi,
			SUM(h.turi = 'Referal: oldin bor') AS oldin_bor,
			SUM(CASE WHEN h.miqdor > 0 AND h.turi != 'Qaytarildi' THEN h.miqdor ELSE 0 END) AS olgan,
			-SUM(CASE WHEN h.miqdor < 0 OR h.turi = 'Qaytarildi' THEN h.miqdor ELSE 0 END) AS sarflagan,
			m.coin AS qoldiq
		FROM `tabCoin Harakati` h
		INNER JOIN `tabSayt Mijozi` m ON m.name = h.sayt_mijozi
		WHERE 1=1 {conditions}
		GROUP BY m.name, m.phone, m.coin
		ORDER BY yangi DESC, m.name ASC
		""",  # noqa: S608 — faqat qat'iy shart matni, qiymatlar parametr orqali
		values,
		as_dict=True,
	)
	for r in rows:
		for k in ("yangi", "oldin_bor", "olgan", "sarflagan", "qoldiq"):
			r[k] = cint(r[k])
	return rows
