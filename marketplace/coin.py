"""Do'kon coin'lari: mijozning hisobi (Sayt Mijozi.coin) va uning tarixi (Coin Harakati).
Hisob faqat harakat() orqali o'zgaradi (qator qulflanadi, tarixga yoziladi); admin qo'lda o'zgartirsa —
SaytMijozi.on_update «Admin» qatorini yozadi."""

import secrets

import frappe
from frappe import _
from frappe.utils import cint

REFERAL_COIN = 5
TURLAR = ("Referal", "Xarid", "Xaridni qaytarish", "Admin", "Bekor qilish")
EXTRA_KEYS = ("dost_telefon", "dost", "coin_buyurtma", "izoh")
KOD_ALFAVIT = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
KOD_UZUNLIK = 8


def harakat(sayt_mijozi, miqdor, turi, **extra):
	"""Hisobga miqdor (± butun son) qo'shadi va tarixga yozadi. Natija manfiy bo'lsa — xato. Tarix qatori nomini qaytaradi."""
	if turi not in TURLAR:
		frappe.throw(_("Noto‘g‘ri coin turi: {0}").format(turi))
	bad = set(extra) - set(EXTRA_KEYS)
	if bad:
		frappe.throw(_("Noto‘g‘ri maydon: {0}").format(", ".join(sorted(bad))))
	miqdor = cint(miqdor)
	row = frappe.db.sql(
		"select coin, shop from `tabSayt Mijozi` where name=%s for update", (sayt_mijozi,)
	)
	if not row:
		frappe.throw(_("Mijoz topilmadi"))
	qoldiq = cint(row[0][0]) + miqdor
	if qoldiq < 0:
		frappe.throw(_("Coin yetarli emas"))
	doc = frappe.get_doc(
		{
			"doctype": "Coin Harakati",
			"shop": row[0][1],
			"sayt_mijozi": sayt_mijozi,
			"miqdor": miqdor,
			"qoldiq": qoldiq,
			"turi": turi,
			**extra,
		}
	)
	doc.insert(ignore_permissions=True)
	frappe.db.set_value("Sayt Mijozi", sayt_mijozi, "coin", qoldiq, update_modified=False)
	return doc.name


def ensure_kod(sayt_mijozi):
	"""Mijozning referal kodi: bor bo'lsa o'sha, yo'q bo'lsa yangisi (8 belgi, takrorlanmas)."""
	kod = frappe.db.get_value("Sayt Mijozi", sayt_mijozi, "referal_kod")
	if kod:
		return kod
	while True:
		kod = "".join(secrets.choice(KOD_ALFAVIT) for _i in range(KOD_UZUNLIK))
		if not frappe.db.exists("Sayt Mijozi", {"referal_kod": kod}):
			break
	frappe.db.set_value("Sayt Mijozi", sayt_mijozi, "referal_kod", kod, update_modified=False)
	return kod


def mask_phone(phone):
	"""+998901234567 -> +998 90 *** ** 67"""
	d = "".join(c for c in (phone or "") if c.isdigit())
	if len(d) != 12:
		return phone or ""
	return f"+{d[:3]} {d[3:5]} *** ** {d[10:]}"
