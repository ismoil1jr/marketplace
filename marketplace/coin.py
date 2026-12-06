"""Do'kon coin'lari: mijozning hisobi (Sayt Mijozi.coin) va uning tarixi (Coin Harakati).
Hisob faqat harakat() orqali o'zgaradi (qator qulflanadi, tarixga yoziladi); admin qo'lda o'zgartirsa —
SaytMijozi.on_update «Admin» qatorini yozadi."""

import re
import secrets
from urllib.parse import quote

import frappe
from frappe import _
from frappe.utils import cint

REFERAL_COIN = 5
TURLAR = ("Referal", "Referal: oldin bor", "Xarid", "Qaytarildi", "Admin")
EXTRA_KEYS = ("dost_telefon", "dost", "coin_buyurtma", "izoh")
KOD_ALFAVIT = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
KOD_UZUNLIK = 8
KOD_RE = re.compile(r"^[ABCDEFGHJKLMNPQRSTUVWXYZ23456789]{8}$")
REF_COOKIE = "mp_ref"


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


# ---------------- Referal ----------------


def _digits(phone):
	return "".join(c for c in (phone or "") if c.isdigit())


def remember_ref():
	"""Havoladagi ?ref=KOD to'g'ri bo'lsa — 30 kunga cookie'ga yozadi (kirishda hisoblanadi)."""
	ref = frappe.form_dict.get("ref")
	if isinstance(ref, str) and KOD_RE.match(ref):
		frappe.local.cookie_manager.set_cookie(REF_COOKIE, ref, max_age=30 * 86400, httponly=True, samesite="Lax")


def yangi_mijozmi(shop, phone):
	"""Do'kon bu odamni hali tanimaydimi? Tanish: shu do'konda Sayt Mijozi bor yoki tasdiqlangan buyurtma bor
	(buyurtmadagi telefon yoki Customer.mp_phone bo'yicha; oxirgi 9 raqam). Sayt Mijozi yaratilishidan OLDIN chaqiriladi."""
	d9 = _digits(phone)[-9:]
	if not d9:
		return True
	# Sayt Mijozi.phone ilovada har doim +998XXXXXXXXX ko'rinishida saqlanadi — indeksli aniq qidiruv
	if frappe.db.exists("Sayt Mijozi", {"shop": shop, "phone": "+998" + d9}):
		return False
	known = frappe.db.sql(
		"""select 1 from `tabSales Order` so
		left join `tabCustomer` c on c.name = so.customer
		where so.shop=%s and so.docstatus=1
		and (right(regexp_replace(ifnull(so.customer_phone, ''), '[^0-9]', ''), 9)=%s
			or right(regexp_replace(ifnull(c.mp_phone, ''), '[^0-9]', ''), 9)=%s)
		limit 1""",
		(shop, d9, d9),
	)
	return not known


def kod_dokoni(kod):
	"""Kod egasining do'koni (kod yo'q/noto'g'ri bo'lsa — None)."""
	if not kod or not KOD_RE.match(kod):
		return None
	return frappe.db.get_value("Sayt Mijozi", {"referal_kod": kod}, "shop") or None


def referal(shop, phone, yangi, kod):
	"""Do'st kod orqali kirdi: yangi bo'lsa egasiga +5, bazada bor bo'lsa +0 qator. Ledger qator nomi yoki None.
	Ro'yxatdan o'tgan odam hech narsa olmaydi; o'zini taklif qilish va boshqa do'kon kodi e'tiborsiz; (ega, do'st) juftiga bitta qator."""
	if not kod or not KOD_RE.match(kod):
		return None
	owner = frappe.db.get_value("Sayt Mijozi", {"referal_kod": kod}, ["name", "shop", "phone"], as_dict=True)
	if not owner or owner.shop != shop or _digits(owner.phone)[-9:] == _digits(phone)[-9:]:
		return None
	# Egasi qatorini qulflaymiz, keyin juftlikni tekshiramiz — bir vaqtdagi ikki kirish ikki marta yozmasin
	frappe.db.sql("select name from `tabSayt Mijozi` where name=%s for update", (owner.name,))
	if frappe.db.exists(
		"Coin Harakati",
		{"sayt_mijozi": owner.name, "dost_telefon": phone, "turi": ["in", ["Referal", "Referal: oldin bor"]]},
	):
		return None
	friend = frappe.db.get_value("Sayt Mijozi", {"shop": shop, "phone": phone})
	if not yangi:
		return harakat(owner.name, 0, "Referal: oldin bor", dost_telefon=phone, dost=friend)
	row = harakat(owner.name, REFERAL_COIN, "Referal", dost_telefon=phone, dost=friend)
	if friend:
		frappe.db.set_value("Sayt Mijozi", friend, "taklif_qilgan", owner.name, update_modified=False)
	return row


def havola(sayt_mijozi):
	shop = frappe.db.get_value("Sayt Mijozi", sayt_mijozi, "shop")
	return f"{frappe.utils.get_url()}/s/{quote(shop)}?ref={ensure_kod(sayt_mijozi)}"
