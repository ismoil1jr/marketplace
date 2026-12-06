"""Tovar sharhlari: faqat yetkazib berilgan tovarga, har (do'kon, mijoz, tovar) uchun bitta, 2 marta tahrirlanadi."""

import html

import frappe
from frappe import _
from frappe.utils import cint, flt, get_datetime

TAHRIR_LIMIT = 2
CHOP = "Chop etilgan"


def qisqa_ism(full_name):
	"""«Ismoil Erkinov» -> «Ismoil E.» (ro'yxatda to'liq familiya ko'rsatilmaydi)."""
	parts = (full_name or "").split()
	if not parts:
		return "Mijoz"
	return f"{parts[0]} {parts[1][0].upper()}." if len(parts) > 1 else parts[0]


def _oddiy(text):
	"""Frappe matnni saqlashda ekranlaydi — o'qishda oddiy matn qaytadi; ekranlashni ko'rsatish qatlami bir marta qiladi."""
	return html.unescape(text or "")


def _sana(value):
	return get_datetime(value).strftime("%d.%m.%Y") if value else ""


def _thumbs(codes):
	"""Karta rasmi katalogdagi bilan bir xil (galereya thumbnail'i, bo'lmasa Item.image) — lekin katalog keshiga
	bog'lanmagan: sotuvdan olingan/narxsiz tovar ham baholanadi."""
	if not codes:
		return {}
	from marketplace import storefront

	out = storefront._get_thumbnails(codes)
	for item, image in frappe.get_all("Item", filters={"name": ["in", codes]}, fields=["name", "image"], as_list=True):
		out.setdefault(item, image)
	return out


def _yetkazilgan(customer, shop):
	"""Yetkazilgan buyurtmalardagi tovarlar: {item: (sales_order, vaqt, item_name)} — eng oxirgi yetkazilgani.
	Savatda faqat variantlar (rang/o'lcham) bor, sharh esa shablon ostida: kalit — shablon kodi (variant_of),
	nomi ham shablonniki. Bir shablonning ikki varianti — bitta qator."""
	rows = frappe.db.sql(
		"""
		select coalesce(i.variant_of, soi.item_code) as item_code,
			coalesce(t.item_name, soi.item_name) as item_name, so.name as sales_order,
			coalesce(so.mp_delivered_at, so.modified) as vaqt
		from `tabSales Order` so
		join `tabSales Order Item` soi on soi.parent = so.name and soi.parenttype = 'Sales Order'
		left join `tabItem` i on i.name = soi.item_code
		left join `tabItem` t on t.name = coalesce(i.variant_of, soi.item_code)
		where so.docstatus = 1 and so.customer = %(customer)s and so.shop = %(shop)s
			and ifnull(so.payment_status, '') != 'Bekor'
			and ifnull(so.payment_method, '') != 'Coin'
			and ifnull(i.mp_coin_sovga, 0) = 0 and ifnull(t.mp_coin_sovga, 0) = 0
			and (so.mp_delivered_at is not null or so.per_delivered >= 100 or so.status in ('Completed', 'To Bill'))
		order by vaqt desc, so.creation desc
		""",
		{"customer": customer, "shop": shop},
		as_dict=True,
	)
	out = {}
	for r in rows:
		out.setdefault(r.item_code, (r.sales_order, r.vaqt, r.item_name))
	return out


def _baholangan(customer, shop):
	return set(frappe.get_all("Tovar Sharhi", filters={"shop": shop, "customer": customer}, pluck="item"))


def baholanmagan(customer, shop):
	baholangan = _baholangan(customer, shop)
	rows = [(item, v) for item, v in _yetkazilgan(customer, shop).items() if item not in baholangan]
	thumbs = _thumbs([item for item, _v in rows])
	return [
		{
			"item": item,
			"item_name": nomi,
			"thumb": thumbs.get(item),
			"sales_order": so,
			"sana": _sana(vaqt),
		}
		for item, (so, vaqt, nomi) in rows
	]


def mening_sharhlarim(customer, shop):
	rows = frappe.get_all(
		"Tovar Sharhi",
		filters={"shop": shop, "customer": customer},
		fields=["name", "item", "item_name", "baho", "matn", "javob", "tahrir_soni", "creation"],
		order_by="creation desc",
	)
	thumbs = _thumbs([r.item for r in rows])
	return [
		{
			"name": r.name,
			"item": r.item,
			"item_name": r.item_name,
			"thumb": thumbs.get(r.item),
			"baho": r.baho,
			"matn": _oddiy(r.matn),
			"javob": _oddiy(r.javob),
			"tahrir_qoldi": max(TAHRIR_LIMIT - cint(r.tahrir_soni), 0),
			"sana": _sana(r.creation),
		}
		for r in rows
	]


def yozish(customer, shop, item, baho, matn):
	# Bir vaqtda kelgan ikki so'rov ikkalasi ham tekshiruvdan o'tmasligi uchun mijoz qatori qulflanadi
	frappe.db.sql("select name from tabCustomer where name=%s for update", customer)
	# REPEATABLE READ: oddiy o'qish eski snapshot'ni ko'radi — takroriy tekshiruv qulflovchi o'qish ("for update")
	# bilan, ya'ni boshqa so'rov commit qilgan eng yangi qatorlarni ko'radi
	if frappe.db.sql(
		"select name from `tabTovar Sharhi` where shop=%s and customer=%s and item=%s for update",
		(shop, customer, item),
	):
		frappe.throw(_("Bu tovarni hali olmagansiz yoki allaqachon baholagansiz"))
	topilgan = next((r for r in baholanmagan(customer, shop) if r["item"] == item), None)
	if not topilgan:
		frappe.throw(_("Bu tovarni hali olmagansiz yoki allaqachon baholagansiz"))
	doc = frappe.get_doc(
		{
			"doctype": "Tovar Sharhi",
			"shop": shop,
			"item": item,
			"customer": customer,
			"sayt_mijozi": frappe.db.get_value("Sayt Mijozi", {"shop": shop, "customer": customer}, "name"),
			"sales_order": topilgan["sales_order"],
			"mijoz_ismi": qisqa_ism(frappe.db.get_value("Customer", customer, "customer_name")),
			"baho": baho,
			"matn": matn,
		}
	)
	doc.insert(ignore_permissions=True)
	frappe.enqueue("marketplace.sharh.xabar", name=doc.name, enqueue_after_commit=True)
	return doc.name


def tahrirlash(customer, shop, name, baho, matn):
	doc = frappe.get_doc("Tovar Sharhi", name) if frappe.db.exists("Tovar Sharhi", name) else None
	if not doc or doc.customer != customer or doc.shop != shop:
		frappe.throw(_("Bu sharh sizniki emas"), frappe.PermissionError)
	if cint(doc.tahrir_soni) >= TAHRIR_LIMIT:
		frappe.throw(_("Sharhni faqat 2 marta tahrirlash mumkin"))
	doc.baho = baho
	doc.matn = matn
	doc.tahrir_soni = cint(doc.tahrir_soni) + 1
	doc.flags.mijoz_tahriri = True
	doc.save(ignore_permissions=True)
	return TAHRIR_LIMIT - doc.tahrir_soni


TARTIB = {
	"yangi": "creation desc, name desc",
	"yuqori": "baho desc, creation desc, name desc",
	"past": "baho asc, creation desc, name desc",
}
SAHIFA_MAX = 50
START_MAX = 100000  # undan keyingi sahifalar bo'sh; juda katta qiymat SQL'ga yetib bormasin


def normallash(baho, tartib):
	"""So'rov parametrlari: yaroqsiz qiymat xato bermaydi — standartga (hammasi, eng yangi) qaytadi."""
	n = cint(baho) if isinstance(baho, (int, str)) and not isinstance(baho, bool) else 0
	return (n if 1 <= n <= 5 else None), (tartib if isinstance(tartib, str) and tartib in TARTIB else "yangi")


def tovar_sharhlari(shop, item, start=0, limit=10, baho=None, tartib="yangi"):
	"""Bir tovarning chop etilgan sharhlari. soni/ortacha/taqsimot doim butun tovar bo'yicha (filtrdan mustaqil),
	royxat_soni — filtrga mos sharhlar soni (sahifalash uchun)."""
	baho, tartib = normallash(baho, tartib)
	counts = dict(
		frappe.db.sql(
			"select baho, count(*) from `tabTovar Sharhi` where shop=%s and item=%s and holat=%s group by baho",
			(shop, item, CHOP),
		)
	)
	taqsimot = {b: cint(counts.get(b)) for b in (5, 4, 3, 2, 1)}
	soni = sum(taqsimot.values())
	ortacha = round(sum(b * n for b, n in taqsimot.items()) / soni, 1) if soni else 0.0
	rows = frappe.get_all(
		"Tovar Sharhi",
		filters={"shop": shop, "item": item, "holat": CHOP, **({"baho": baho} if baho else {})},
		fields=["mijoz_ismi", "creation", "baho", "matn", "javob"],
		order_by=TARTIB[tartib],
		offset=min(max(cint(start), 0), START_MAX),
		limit=max(min(cint(limit), SAHIFA_MAX), 1),
	)
	return {
		"ortacha": ortacha,
		"soni": soni,
		"royxat_soni": taqsimot[baho] if baho else soni,
		"baho": baho,
		"tartib": tartib,
		"taqsimot": taqsimot,
		"sharhlar": [
			{"ism": r.mijoz_ismi, "sana": _sana(r.creation), "baho": r.baho, "matn": _oddiy(r.matn), "javob": _oddiy(r.javob)}
			for r in rows
		],
	}


def reytinglar(shop):
	rows = frappe.db.sql(
		"select item, avg(baho), count(*) from `tabTovar Sharhi` where shop=%s and holat=%s group by item",
		(shop, CHOP),
	)
	return {item: (round(flt(avg), 1), cint(n)) for item, avg, n in rows}


def _e(text, limit=None):
	"""Telegram HTML uchun: oddiy matnni bir marta ekranlaydi."""
	text = _oddiy(text)
	return html.escape(text[:limit] if limit else text)


def xabar(name):
	"""Yangi sharh haqida do'konga Telegram xabari (fon ishi)."""
	try:
		from marketplace import telegram_bot

		doc = frappe.get_doc("Tovar Sharhi", name)
		text = (
			f"⭐ Yangi sharh: {_e(doc.item_name)} — {doc.baho}/5\n{_e(doc.matn, 200)}\n"
			f"{telegram_bot.site_url()}/desk/tovar-sharhi/{name}"
		)
		telegram_bot.send_to_shop(doc.shop, text, with_admin=False)
	except Exception:
		frappe.log_error(title="Sharh xabari")
