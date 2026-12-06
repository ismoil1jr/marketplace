"""Do'kon coin'lari: mijozning hisobi (Sayt Mijozi.coin) va uning tarixi (Coin Harakati).
Hisob faqat harakat() orqali o'zgaradi (qator qulflanadi, tarixga yoziladi); admin qo'lda o'zgartirsa —
SaytMijozi.on_update «Admin» qatorini yozadi."""

import re
import secrets
from urllib.parse import quote

import frappe
from frappe import _
from frappe.utils import cint

from marketplace.sharh import _oddiy  # o'qishda unescape (Frappe matnni ekranlab saqlaydi)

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


def yangi_kod():
	"""Takrorlanmas referal kod (8 belgi)."""
	while True:
		kod = "".join(secrets.choice(KOD_ALFAVIT) for _i in range(KOD_UZUNLIK))
		if not frappe.db.exists("Sayt Mijozi", {"referal_kod": kod}):
			return kod


def ensure_kod(sayt_mijozi):
	"""Mijozning referal kodi: bor bo'lsa o'sha, yo'q bo'lsa yangisi (yozadi — GET'da chaqirilmaydi;
	kod odatda Sayt Mijozi yaratilganda beriladi, eskilariga — patches/referal_kod_toldirish)."""
	kod = frappe.db.get_value("Sayt Mijozi", sayt_mijozi, "referal_kod")
	if kod:
		return kod
	kod = yangi_kod()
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
	"""Faqat o'qiydi. Kod bo'lmasa (bo'lmasligi kerak) — None."""
	shop, kod = frappe.db.get_value("Sayt Mijozi", sayt_mijozi, ["shop", "referal_kod"])
	return f"{frappe.utils.get_url()}/s/{quote(shop)}?ref={kod}" if kod else None


# ---------------- Coin do'koni ----------------


def sotib_ol(customer, shop, coin_tovar):
	"""Mijoz coin bilan tovar oladi: coin darhol yechiladi, Coin Buyurtma, unga bog'langan buyurtma (Sales Order —
	Desk «Buyurtmalar»da va mijozning «Aktiv» tabida «Coin bilan olingan») va Murojaat yozuvi yaratiladi.
	Tekshiruvlar hech narsa yaratishdan OLDIN (qator qulflangan holda); buyurtma yaratilmasa — hech narsa yozilmaydi,
	coin yechilmaydi. {"buyurtma": nom, "qoldiq": int, "order": Sales Order, "url": buyurtma sahifasi}"""
	from marketplace import orders

	m = frappe.db.get_value("Sayt Mijozi", {"shop": shop, "customer": customer}, ["name", "phone", "full_name"], as_dict=True)
	if not m:
		frappe.throw(_("Avval saytga kiring"))
	# Mijoz qatorini qulflaymiz: bir vaqtdagi ikki so'rov bitta balansni ikki marta sarflamasin
	row = frappe.db.sql("select coin from `tabSayt Mijozi` where name=%s for update", (m.name,))
	balans = cint(row[0][0]) if row else 0
	tovar = frappe.db.get_value("Coin Tovar", coin_tovar, ["name", "shop", "nomi", "coin", "faol"], as_dict=True)
	if not tovar or not tovar.faol or tovar.shop != shop or cint(tovar.coin) <= 0:
		frappe.throw(_("Bu tovar coin bilan sotilmaydi"))
	tovar.nomi = _oddiy(tovar.nomi)  # saqlanganda qayta ekranlanmasin
	narx = cint(tovar.coin)
	if balans < narx:
		frappe.throw(_("Coin yetarli emas"))
	ism = m.full_name or frappe.db.get_value("Customer", customer, "customer_name") or m.phone
	# Hammasi birga yoziladi yoki hech biri: buyurtma (ERPNext) xato bersa — Coin Buyurtma ham, coin yechilishi ham yo'q
	frappe.db.savepoint("coin_sotib_ol")
	try:
		b = frappe.get_doc(
			{
				"doctype": "Coin Buyurtma", "shop": shop, "sayt_mijozi": m.name, "mijoz_ismi": ism, "telefon": m.phone,
				"coin_tovar": tovar.name, "tovar_nomi": tovar.nomi, "coin": narx, "holat": "Yangi",
			}
		).insert(ignore_permissions=True)
		so = orders.create_coin_order(shop, customer, m.phone, tovar.nomi, narx, b.name)
		frappe.db.set_value("Coin Buyurtma", b.name, "sales_order", so.name, update_modified=False)
		harakat(m.name, -narx, "Xarid", coin_buyurtma=b.name, izoh=tovar.nomi)
		# To'g'ridan-to'g'ri yaratamiz (save_lead emas): ochiq lid dedup'i bu so'rovni yutib yubormasin. Murojaat — yozuv
		# (CRM tarixi): u o'z buyurtmasi bilan yopiq («Buyurtma berdi»), menejer ishi buyurtmaning o'zida (Sotuv paneli
		# «Yangi»). Ochiq qolsa menejer ikki joyda ko'rar va murojaatdan ikkinchi (pullik) buyurtma yaratib qo'yishi mumkin edi
		lead = frappe.get_doc(
			{
				"doctype": "Murojaat", "shop": shop, "telefon": m.phone, "ism": ism, "manba": "Coin", "holat": "Buyurtma berdi",
				"tovar_nomi": tovar.nomi, "buyurtma": so.name,
				"izoh": f"Coin bilan: {tovar.nomi} ({narx} coin) · {b.name} · buyurtma {so.name}",
			}
		).insert(ignore_permissions=True)
		frappe.db.set_value("Coin Buyurtma", b.name, "murojaat", lead.name, update_modified=False)
	except Exception:
		frappe.db.rollback(save_point="coin_sotib_ol")
		raise
	# Bitta xarid — bitta xabar (buyurtma haqida, «🪙 Coin bilan olingan: …»); murojaat jim yoziladi
	orders._notify_coin_order(so)
	return {"buyurtma": b.name, "qoldiq": balans - narx, "order": so.name, "url": f"/s/{quote(shop)}/buyurtma/{so.name}"}


# ---------------- Mijoz sahifasi ----------------


def sahifa(customer, shop):
	"""/s/<shop>/coin uchun ma'lumot. Mijozning shu do'kondagi Sayt Mijozi yo'q bo'lsa — qoldiq 0, ro'yxatlar bo'sh, havola None
	(sahifa bo'sh holat bilan chiqadi; GET so'rovi hech narsa yaratmaydi)."""
	m = frappe.db.get_value("Sayt Mijozi", {"shop": shop, "customer": customer}, ["name", "coin"], as_dict=True)
	qoldiq = cint(m.coin) if m else 0
	tovarlar = []
	for t in frappe.get_all(
		"Coin Tovar",
		{"shop": shop, "faol": 1},
		["name", "nomi", "rasm", "rasm_2", "rasm_3", "rasm_4", "rasm_5", "tavsif", "coin"],
		order_by="coin asc, creation asc",
	):
		narx = cint(t.coin)
		rasmlar = list(dict.fromkeys(u for u in (t.rasm, t.rasm_2, t.rasm_3, t.rasm_4, t.rasm_5) if u))
		tovarlar.append(
			{
				"name": t.name, "nomi": _oddiy(t.nomi), "rasm": rasmlar[0] if rasmlar else "", "rasmlar": rasmlar, "tavsif": _oddiy(t.tavsif), "coin": narx,
				"yetadi": qoldiq >= narx, "kerak": max(narx - qoldiq, 0),
			}
		)
	tarix, taklif, yangi, referal_coin = [], 0, 0, 0
	if m:
		for r in frappe.get_all(
			"Coin Harakati",
			{"sayt_mijozi": m.name},
			["miqdor", "turi", "dost_telefon", "izoh", "creation"],
			order_by="creation desc, name desc",
		):
			if r.turi in ("Referal", "Referal: oldin bor"):
				taklif += 1
				yangi += r.turi == "Referal"
				if r.turi == "Referal" and cint(r.miqdor) > 0:
					referal_coin += cint(r.miqdor)
			tarix.append(
				{
					"miqdor": cint(r.miqdor), "turi": r.turi, "telefon": mask_phone(r.dost_telefon) if r.dost_telefon else "",
					"sana": r.creation.strftime("%d.%m.%Y"), "izoh": r.izoh or "",
				}
			)
	return {
		"qoldiq": qoldiq, "havola": havola(m.name) if m else None, "tovarlar": tovarlar, "tarix": tarix,
		"taklif_soni": taklif, "yangi_soni": yangi, "referal_coin": referal_coin,
	}
