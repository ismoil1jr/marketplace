"""Coin sovg'alarining ombori.

Har Coin Tovar — o'z ombor tovari (Item, ensure_item): saqlanganda o'zi yaratiladi, nomi va asosiy rasmi Coin Tovar'dan,
do'konning «Coin sovg‘alari» kategoriyasida (coin_group). Saytda hech qachon chiqmaydi (mp_coin_sovga — orders.coin_item_guard:
chop etilmaydi, majburiy/karusel/savatga tushmaydi), katalog, Ombor ro'yxati va sotuvchi panelida yo'q.

Qoldiq odatdagi tovar kabi: kirim — Coin Tovar formasidagi «Kirim qilish» (kirim → inventory.receive, Ombor sahifasining
kirim tarixida ko'rinadi), xarid (coin.sotib_ol) buyurtma orqali zaxiraga oladi, topshirish (Delivery Note) ayiradi,
bekor qilish bo'shatadi. Mijoz olishi mumkin bo'lgani = omborda − band (hali topshirilmagan coin buyurtmalar).
Kirim qilinmagan sovg'a — 0 ta: mijozlar uni ololmaydi."""

import json

import frappe
from frappe import _
from frappe.utils import cint, flt

from marketplace.inventory import receive, shop_warehouse, stock_of

GROUP_TITLE = "Coin sovg‘alari"


def item_code_for(coin_tovar, shop):
	"""Barqaror kod: bir vaqtdagi ikki saqlash bir xil tovarni yaratmoqchi bo'lsa — ikkinchisi «allaqachon bor» oladi."""
	return f"{shop}-coin-{coin_tovar.lower()}"


def _find_item(coin_tovar, for_update=False):
	return frappe.db.get_value("Item", {"mp_coin_tovar": coin_tovar}, "name", for_update=for_update)


def ensure_item(ct):
	"""Coin Tovar'ning ombor tovari (bor bo'lsa — nomi va rasmi sinxronlanadi). Coin Tovar.item'ga yoziladi. Kod qaytadi."""
	code = _find_item(ct.name)
	if not code:
		before = len(frappe.local.message_log)
		frappe.db.savepoint("coin_ombor_item")
		try:
			code = _create_item(ct)
		except (frappe.DuplicateEntryError, frappe.UniqueValidationError):
			frappe.db.rollback(save_point="coin_ombor_item")
			del frappe.local.message_log[before:]  # Frappe'ning «… already exists» xabari chiqmasin
			code = _find_item(ct.name, for_update=True)
			if not code:
				raise
	else:
		want = {"item_name": (ct.nomi or "")[:140], "image": ct.rasm or None}
		have = frappe.db.get_value("Item", code, list(want), as_dict=True) or {}
		changed = {k: v for k, v in want.items() if (have.get(k) or None) != (v or None)}
		if changed:
			frappe.db.set_value("Item", code, changed)
	if ct.get("item") != code:
		frappe.db.set_value("Coin Tovar", ct.name, "item", code, update_modified=False)
		ct.item = code
	return code


def _create_item(ct):
	item = frappe.get_doc(
		{
			"doctype": "Item",
			"item_code": item_code_for(ct.name, ct.shop),
			"item_name": (ct.nomi or ct.name)[:140],
			"item_group": coin_group(ct.shop),
			"stock_uom": frappe.db.get_single_value("Stock Settings", "stock_uom") or "Nos",
			"is_stock_item": 1,
			"include_item_in_manufacturing": 0,
			"is_published": 0,
			"shop": ct.shop,
			"image": ct.rasm or None,
			"mp_coin_sovga": 1,
			"mp_coin_tovar": ct.name,
			"description": _("Coin sovg‘asi ({0}). Saytda ko‘rinmaydi; kirim — Coin Tovar formasidagi «Kirim qilish».").format(ct.name),
		}
	)
	item.flags.ignore_permissions = True
	item.insert()
	return item.name


def coin_group(shop):
	"""Do'konning «Coin sovg‘alari» kategoriyasi: shu do'konniki, faqat coin sovg'alari uchun (boshqa do'kon tovari
	tushmaydi). Sotuvchining kategoriyalari va saytda ko'rinmaydi (permissions.item_group_query, panel), MXIK so'ralmaydi."""
	name = frappe.db.get_value("Item Group", {"shop": shop, "mp_coin_guruh": 1}, "name")
	if name:
		return name
	root = frappe.db.get_value("Item Group", {"lft": 1}, "name") or "All Item Groups"
	before = len(frappe.local.message_log)
	frappe.db.savepoint("coin_ombor_group")
	try:
		group = frappe.get_doc(
			{
				"doctype": "Item Group",
				"item_group_name": f"{GROUP_TITLE} ({shop})",
				"mp_title": GROUP_TITLE,
				"parent_item_group": root,
				"is_group": 0,
				"shop": shop,
				"mp_coin_guruh": 1,
			}
		)
		group.flags.ignore_permissions = True
		group.insert()
		return group.name
	except (frappe.DuplicateEntryError, frappe.UniqueValidationError):
		frappe.db.rollback(save_point="coin_ombor_group")
		del frappe.local.message_log[before:]
		name = frappe.db.get_value("Item Group", {"shop": shop, "mp_coin_guruh": 1}, "name", for_update=True)
		if not name:
			raise
		return name


def on_trash(ct):
	"""Coin Tovar o'chirilsa — tarixi yo'q ombor tovari ham. Kirim yoki buyurtma bo'lgan bo'lsa — o'chirilmaydi
	(ombor va buyurtmalar tarixi buzilmasin): saytdan olish uchun «Faol» belgisini olish kifoya."""
	code = ct.get("item") or _find_item(ct.name)
	if not code or not frappe.db.exists("Item", code):
		return
	before = len(frappe.local.message_log)
	frappe.db.savepoint("coin_ombor_trash")
	try:
		frappe.db.set_value("Coin Tovar", ct.name, "item", None, update_modified=False)
		frappe.delete_doc("Item", code, ignore_permissions=True)
	except frappe.LinkExistsError:
		frappe.db.rollback(save_point="coin_ombor_trash")
		del frappe.local.message_log[before:]  # ERPNext'ning «… bilan bog'langan» xabari o'rniga — tushunarlisi
		frappe.throw(
			_("«{0}» omborda hisobga olingan (kirim yoki buyurtma bor) — o‘chirib bo‘lmaydi. Mijozlarga ko‘rsatmaslik uchun "
			  "«Faol» belgisini olib qo‘ying.").format(ct.nomi or ct.name),
			title=_("O‘chirib bo‘lmaydi"),
		)


# ---------------- Qoldiq ----------------


def qoldiqlar(rows):
	"""rows: [{name, shop, item}] → {name: {omborda, band, mavjud}} (do'kon omborida; tovari yo'q — hammasi 0)."""
	out = {r.name: {"omborda": 0, "band": 0, "mavjud": 0} for r in rows}
	by_shop = {}
	for r in rows:
		if r.item:
			by_shop.setdefault(r.shop, []).append(r)
	for shop, items in by_shop.items():
		warehouse = frappe.db.get_value("Shop", shop, "warehouse")
		if not warehouse:
			continue
		stock = stock_of([r.item for r in items], warehouse)
		for r in items:
			actual, reserved = stock.get(r.item, (0, 0))
			out[r.name] = {"omborda": cint(actual), "band": cint(reserved), "mavjud": max(cint(actual - reserved), 0)}
	return out


def mavjud_qulflab(item, warehouse):
	"""Xarid uchun: mijoz olishi mumkin bo'lgan soni, Bin qatori qulflangan holda (oxirgi bazadagi holat — boshqa xarid
	shu orada zaxiraga olgan bo'lsa, u ko'rinadi yoki MariaDB snapshot to'qnashuvi beradi: coin.sotib_ol_sorov qayta urinadi)."""
	if not (item and warehouse):
		return 0
	row = frappe.db.sql(
		"select actual_qty, reserved_qty from `tabBin` where item_code=%s and warehouse=%s for update", (item, warehouse)
	)
	return max(cint(flt(row[0][0]) - flt(row[0][1])), 0) if row else 0


@frappe.whitelist()
def holat(coin_tovar: str):
	"""Coin Tovar formasi: omborda, band (topshirilmagan coin buyurtmalar), mijozlar olishi mumkin."""
	ct = frappe.get_doc("Coin Tovar", coin_tovar)
	ct.check_permission("read")
	return {**qoldiqlar([frappe._dict(name=ct.name, shop=ct.shop, item=ct.item)])[ct.name], "item": ct.item}


@frappe.whitelist()
def holatlar(names: str | list):
	"""Coin Tovar ro'yxati: ko'rinib turgan qatorlar qoldig'i. Faqat ruxsat bor yozuvlar (do'kon a'zosi — o'z do'koniniki)."""
	if isinstance(names, str):
		names = json.loads(names or "[]")
	names = [n for n in names or [] if isinstance(n, str)][:500]
	if not names:
		return {}
	rows = frappe.get_list("Coin Tovar", filters={"name": ["in", names]}, fields=["name", "shop", "item"], limit_page_length=0)
	return qoldiqlar(rows)


KIRIM_MAX = 10000  # bir kirim hujjatida eng ko'pi bilan


@frappe.whitelist(methods=["POST"])
def kirim(coin_tovar: str, soni, tannarxi=None, izoh: str | None = None):
	"""«Kirim qilish» (Coin Tovar formasi): nechta keldi, ixtiyoriy 1 donasining narxi va izoh. Faqat shu Coin Tovar'ni
	tahrirlay oladigan foydalanuvchi (do'kon a'zosi — o'z do'koniniki, admin — hammasi). Yangi holatni qaytaradi."""
	ct = frappe.get_doc("Coin Tovar", coin_tovar)
	ct.check_permission("write")
	kirim_qil(ct, soni, tannarxi, izoh)
	return holat(ct.name)


def kirim_qil(ct, soni, tannarxi=None, izoh=None):
	"""Ruxsat chaqiruvchida tekshirilgan. Odatdagi kirim hujjati (Material Receipt, inventory.receive)."""
	import math

	def _son(v):
		if isinstance(v, bool) or v is None:
			return None
		try:
			x = float(v)
		except (TypeError, ValueError, OverflowError):
			return None
		return x if math.isfinite(x) else None

	qty = _son(soni)
	if qty is None or qty <= 0 or qty != int(qty) or qty > KIRIM_MAX:
		frappe.throw(
			_("Nechta kelganini yozing: 0 dan katta butun son (bir kirimda {0} tagacha)").format(KIRIM_MAX), title=_("Kirim")
		)
	rate = 0.0
	if tannarxi not in (None, ""):
		rate = _son(tannarxi)
		if rate is None or rate < 0:
			frappe.throw(_("1 donasining narxi manfiy bo‘lishi mumkin emas, son bo‘lishi kerak"), title=_("Kirim"))
	code = ensure_item(ct)
	note = _("Coin sovg‘asi kirimi: {0}").format(ct.nomi or ct.name)
	izoh = (izoh or "").strip()
	if izoh:
		note += f": {izoh[:300]}"
	receive(shop_warehouse(ct.shop), [(code, int(qty), rate)], None, remarks=note, coin_sovga=True)
