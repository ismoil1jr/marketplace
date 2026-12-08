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
# «Referal: kutilmoqda» — do'st havola orqali ro'yxatdan o'tdi (+0); «Referal» — u birinchi xaridini qildi (+5)
TURLAR = ("Referal", "Referal: oldin bor", "Referal: kutilmoqda", "Xarid", "Qaytarildi", "Admin")
REFERAL_TURLARI = ("Referal", "Referal: oldin bor", "Referal: kutilmoqda")
# Sales Order maydonlari (orders/payments bilan bir xil qiymatlar)
TOLANGAN, BEKOR, COIN_TOLOV, OLADI = "To'langan", "Bekor", "Coin", "Oladi"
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
	"""Do'st kod orqali kirdi (ro'yxatdan o'tdi). Coin bu yerda YOZILMAYDI (CEO, 2026-12-08: aks holda tanishlarni ro'yxatdan
	o'tkazib, coin yig'ib, do'kondan tekinga narsa olish mumkin edi): yangi do'st — «Referal: kutilmoqda» (+0) va
	taklif_qilgan bog'lanadi, +5 uning birinchi tasdiqlangan buyurtmasida (referal_xarid); bazada bor — «Referal: oldin bor» (+0).
	Ledger qator nomi yoki None. Do'stning o'zi hech narsa olmaydi; o'zini taklif qilish va boshqa do'kon kodi e'tiborsiz;
	(ega, do'st) juftiga bitta qator."""
	if not kod or not KOD_RE.match(kod):
		return None
	owner = frappe.db.get_value("Sayt Mijozi", {"referal_kod": kod}, ["name", "shop", "phone"], as_dict=True)
	if not owner or owner.shop != shop or _digits(owner.phone)[-9:] == _digits(phone)[-9:]:
		return None
	# Egasi qatorini qulflaymiz, keyin juftlikni tekshiramiz — bir vaqtdagi ikki kirish ikki marta yozmasin
	frappe.db.sql("select name from `tabSayt Mijozi` where name=%s for update", (owner.name,))
	if frappe.db.exists(
		"Coin Harakati", {"sayt_mijozi": owner.name, "dost_telefon": phone, "turi": ["in", list(REFERAL_TURLARI)]}
	):
		return None
	friend = frappe.db.get_value("Sayt Mijozi", {"shop": shop, "phone": phone})
	if not yangi:
		return harakat(owner.name, 0, "Referal: oldin bor", dost_telefon=phone, dost=friend)
	row = harakat(owner.name, 0, "Referal: kutilmoqda", dost_telefon=phone, dost=friend)
	if friend:
		frappe.db.set_value("Sayt Mijozi", friend, "taklif_qilgan", owner.name, update_modified=False)
	return row


def referal_xarid(doc, method=None):
	"""Sales Order on_change: taklif qilingan do'stning buyurtmasi tasdiqlandi — havola egasiga +5, do'st boshiga bir marta.
	Tasdiq: menejer «Oladi» dedi (sotuv/api.save_result, murojaatdan buyurtma) yoki do'st Click/Payme bilan to'ladi
	(payments.mark_paid — u ham «Oladi» qo'yadi; naqd «To'langan» ham hisoblanadi). Bekor qilingan, qoralama va coin bilan
	olingan buyurtma hisoblanmaydi; do'st boshqa do'konda xarid qilsa ham (Sayt Mijozi do'kon bo'yicha).
	on_change har db_set'da chaqiriladi — shartlar avval xotirada tekshiriladi, so'rov faqat tasdiqlangan buyurtmada.
	To'lov va menejer oqimini hech qachon buzmaydi: xato — savepoint'gacha qaytariladi va log'ga yoziladi."""
	if doc.get("docstatus") != 1 or doc.get("payment_method") == COIN_TOLOV or doc.get("payment_status") == BEKOR:
		return
	if doc.get("mp_aloqa_natija") != OLADI and doc.get("payment_status") != TOLANGAN:
		return
	if not doc.get("shop") or not doc.get("customer"):
		return
	dost = frappe.db.get_value(
		"Sayt Mijozi", {"shop": doc.get("shop"), "customer": doc.get("customer")}, ["name", "phone", "taklif_qilgan"], as_dict=True
	)
	if not dost or not dost.taklif_qilgan:
		return
	frappe.db.savepoint("referal_xarid")
	try:
		# Egasi qatorini qulflab, keyin tekshiramiz — bir vaqtdagi ikki tasdiq (to'lov + menejer) ikki marta yozmasin
		frappe.db.sql("select name from `tabSayt Mijozi` where name=%s for update", (dost.taklif_qilgan,))
		if not frappe.db.exists(
			"Coin Harakati", {"sayt_mijozi": dost.taklif_qilgan, "dost_telefon": dost.phone, "turi": "Referal"}
		):
			harakat(dost.taklif_qilgan, REFERAL_COIN, "Referal", dost_telefon=dost.phone, dost=dost.name, izoh=doc.get("name"))
	except Exception:
		frappe.db.rollback(save_point="referal_xarid")
		frappe.log_error(title="Referal xarid")


def havola(sayt_mijozi):
	"""Faqat o'qiydi. Kod bo'lmasa (bo'lmasligi kerak) — None."""
	shop, kod = frappe.db.get_value("Sayt Mijozi", sayt_mijozi, ["shop", "referal_kod"])
	# Do'st darhol ro'yxatdan o'tish (telefon raqami) oynasiga tushadi — katalogda kirish joyini qidirmaydi
	return f"{frappe.utils.get_url()}/s/{quote(shop)}/profil?ref={kod}" if kod else None


def ref_yonaltirish(shop, sahifa):
	"""Referal havola (?ref=KOD) bilan kelganni kerakli joyga yuboradi. sahifa: "katalog" yoki "profil".
	Kirmagan odam katalogga (eski havola) kelsa — ro'yxatdan o'tish oynasiga; allaqachon kirgan odam ro'yxatdan
	o'tish oynasiga kelsa — do'konning o'ziga (qayta ro'yxatdan o'tmaydi). Yo'naltirish kerak bo'lmasa — None."""
	ref = frappe.form_dict.get("ref")
	if not (isinstance(ref, str) and KOD_RE.match(ref)):
		return None
	from marketplace import customers

	kirgan = bool(customers.current_customer())
	base = f"/s/{quote(shop)}"
	if sahifa == "katalog" and not kirgan:
		return f"{base}/profil?ref={ref}"
	if sahifa == "profil" and kirgan:
		return base
	return None


def ref_redirect(shop, sahifa):
	"""ref_yonaltirish kerak bo'lsa — o'sha yerga yuboradi. 302: javob kirish holatiga bog'liq, «doimiy» (301) emas."""
	if url := ref_yonaltirish(shop, sahifa):
		frappe.local.flags.redirect_location = url
		raise frappe.Redirect(302)


# ---------------- Coin do'koni ----------------


def sotib_ol(customer, shop, coin_tovar):
	"""Mijoz coin bilan sovg'a oladi: coin darhol yechiladi, Coin Buyurtma va unga bog'langan buyurtma (Sales Order — Desk
	«Buyurtmalar»da va mijozning «Aktiv» tabida «Coin bilan olingan») yaratiladi; buyurtma sovg'aning ombor tovarini
	zaxiraga oladi. Murojaat yaratilmaydi (ish — «Buyurtmalar»da).
	Tekshiruvlar hech narsa yozilishidan OLDIN, qatorlar qulflangan holda: mijoz (balans), Coin Tovar va ombor qoldig'i
	(Bin) — bir vaqtdagi ikki xarid bitta balansni ham, oxirgi donani ham ikki marta ololmaydi. Buyurtma yaratilmasa —
	hech narsa yozilmaydi, coin yechilmaydi. {"buyurtma": nom, "qoldiq": int, "order": Sales Order, "url": buyurtma sahifasi}"""
	from marketplace import coin_ombor, orders

	m = frappe.db.get_value("Sayt Mijozi", {"shop": shop, "customer": customer}, ["name", "phone", "full_name"], as_dict=True)
	if not m:
		frappe.throw(_("Avval saytga kiring"))
	# Mijoz qatorini qulflaymiz: bir vaqtdagi ikki so'rov bitta balansni ikki marta sarflamasin
	row = frappe.db.sql("select coin from `tabSayt Mijozi` where name=%s for update", (m.name,))
	balans = cint(row[0][0]) if row else 0
	# Sovg'a qatori ham qulflanadi: shu sovg'aning xaridlari navbat bilan (oxirgi dona bir kishiga)
	tovar = frappe.db.sql(
		"select name, shop, nomi, coin, faol, item from `tabCoin Tovar` where name=%s for update", (coin_tovar,), as_dict=True
	)
	tovar = tovar[0] if tovar else None
	if not tovar or not tovar.faol or tovar.shop != shop or cint(tovar.coin) <= 0:
		frappe.throw(_("Bu tovar coin bilan sotilmaydi"))
	warehouse = frappe.db.get_value("Shop", shop, "warehouse")
	if coin_ombor.mavjud_qulflab(tovar.item, warehouse) < 1:
		frappe.throw(_("Bu sovg‘a tugagan"), title=_("Tugagan"))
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
		so = orders.create_coin_order(shop, customer, m.phone, tovar.nomi, narx, b.name, tovar.item)
		frappe.db.set_value("Coin Buyurtma", b.name, "sales_order", so.name, update_modified=False)
		harakat(m.name, -narx, "Xarid", coin_buyurtma=b.name, izoh=tovar.nomi)
	except Exception:
		frappe.db.rollback(save_point="coin_sotib_ol")
		raise
	# Bitta xarid — bitta xabar (buyurtma haqida, «🪙 Coin bilan olingan: …»)
	orders._notify_coin_order(so)
	return {"buyurtma": b.name, "qoldiq": balans - narx, "order": so.name, "url": f"/s/{quote(shop)}/buyurtma/{so.name}"}


def sotib_ol_sorov(customer, shop, coin_tovar, urinish=3):
	"""HTTP so'rovi uchun (api.coin_ol). Bir vaqtdagi xaridlar to'qnashsa — MariaDB snapshot izolyatsiyasi («Record has
	changed since last read») yoki deadlock, frappe.QueryDeadlockError — tranzaksiya to'liq qaytariladi va xarid yangi
	holat bilan qayta tekshiriladi: oxirgi dona boshqa mijozga ketgan bo'lsa — «Bu sovg‘a tugagan»."""
	for i in range(urinish):
		try:
			return sotib_ol(customer, shop, coin_tovar)
		except frappe.QueryDeadlockError:
			frappe.db.rollback()
			if i == urinish - 1:
				raise


# ---------------- Mijoz sahifasi ----------------


def sahifa(customer, shop):
	"""/s/<shop>/coin uchun ma'lumot. Mijozning shu do'kondagi Sayt Mijozi yo'q bo'lsa — qoldiq 0, ro'yxatlar bo'sh, havola None
	(sahifa bo'sh holat bilan chiqadi; GET so'rovi hech narsa yaratmaydi)."""
	m = frappe.db.get_value("Sayt Mijozi", {"shop": shop, "customer": customer}, ["name", "coin"], as_dict=True)
	from marketplace.coin_ombor import qoldiqlar

	qoldiq = cint(m.coin) if m else 0
	tovarlar = []
	rows = frappe.get_all(
		"Coin Tovar",
		{"shop": shop, "faol": 1},
		["name", "shop", "item", "nomi", "rasm", "rasm_2", "rasm_3", "rasm_4", "rasm_5", "tavsif", "coin"],
		order_by="coin asc, creation asc",
	)
	ombor = qoldiqlar(rows)
	for t in rows:
		narx = cint(t.coin)
		rasmlar = list(dict.fromkeys(u for u in (t.rasm, t.rasm_2, t.rasm_3, t.rasm_4, t.rasm_5) if u))
		qoldi = ombor[t.name]["mavjud"]  # mijozlar olishi mumkin: omborda − band (kirim qilinmagan — 0)
		tovarlar.append(
			{
				"name": t.name, "nomi": _oddiy(t.nomi), "rasm": rasmlar[0] if rasmlar else "", "rasmlar": rasmlar, "tavsif": _oddiy(t.tavsif), "coin": narx,
				"yetadi": qoldiq >= narx, "kerak": max(narx - qoldiq, 0), "qoldi": qoldi, "tugagan": qoldi <= 0,
			}
		)
	tovarlar.sort(key=lambda t: t["tugagan"])  # tugaganlari oxirida (qolgani — narx bo'yicha, avvalgidek)
	# taklif — havola orqali kelgan do'stlar (bitta do'st: «kutilmoqda» + keyin «Referal» — bitta), xarid — xarid qilganlar (+5)
	tarix, dostlar, xarid, referal_coin = [], set(), 0, 0
	if m:
		rows = frappe.get_all(
			"Coin Harakati",
			{"sayt_mijozi": m.name},
			["miqdor", "turi", "dost_telefon", "izoh", "creation"],
			order_by="creation desc, name desc",
		)
		xarid_qilgan = {r.dost_telefon for r in rows if r.turi == "Referal" and r.dost_telefon}
		for i, r in enumerate(rows):
			if r.turi in REFERAL_TURLARI:
				dostlar.add(r.dost_telefon or f"#{i}")
				if r.turi == "Referal":
					xarid += 1
					referal_coin += max(cint(r.miqdor), 0)
			tarix.append(
				{
					"miqdor": cint(r.miqdor), "turi": r.turi, "telefon": mask_phone(r.dost_telefon) if r.dost_telefon else "",
					"sana": r.creation.strftime("%d.%m.%Y"), "izoh": r.izoh or "",
					# Ro'yxatdan o'tgan, hali xarid qilmagan do'st — «Buyurtma kutilmoqda»
					"kutilmoqda": r.turi == "Referal: kutilmoqda" and r.dost_telefon not in xarid_qilgan,
				}
			)
	return {
		"qoldiq": qoldiq, "havola": havola(m.name) if m else None, "tovarlar": tovarlar, "tarix": tarix,
		"taklif_soni": len(dostlar), "xarid_soni": xarid, "referal_coin": referal_coin,
	}
