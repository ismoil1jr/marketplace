"""Mijoz buyurtmasi: savat -> ERPNext Sales Order.

Qoidalar:
  * narx, ulgurji chegara va qoldiq faqat serverdan (storefront.get_cart_lines); brauzer
    yuborgan narxga hech qachon ishonilmaydi;
  * bitta buyurtma = bitta do'kon = bitta kassa;
  * Sales Order darhol submit qilinadi: summa qotadi (Payme aynan shu summani tekshiradi)
    va qoldiq zaxiralanadi (Bin.reserved_qty);
  * lekin u sotuvchi uchun hali "buyurtma" emas (mp_placed = 0): mijoz naqdni tanlaganda yoki
    Payme/Click to'lovi o'tganda confirm_order chaqiriladi — shundagina do'konga ko'rinadi va xabar boradi.
    To'lanmay qolgan buyurtmalar 24 soatdan keyin bekor qilinadi, zaxira bo'shaydi (cancel_abandoned).
  * coin bilan olingan sovg'a ham shu yerda buyurtma bo'ladi (create_coin_order): to'lov turi «Coin», summa 0,
    darhol to'langan va do'konga ko'rinadi; Coin Buyurtma bilan ikki tomonlama bog'langan (coin_order_sync).
"""

from contextlib import contextmanager

import frappe
from frappe import _
from frappe.utils import add_days, add_to_date, cint, flt, get_datetime, getdate, now_datetime, today

from marketplace import payments, storefront

DELIVERY_METHODS = ("Kuryer", "O'zim olaman")
# Coin bilan olingan sovg'a: Sales Order.payment_method va order_source shu qiymatda (setup.CUSTOM_FIELDS)
COIN = "Coin"


@contextmanager
def as_system():
	"""ERPNext ichki funksiyalari (get_item_details va b.) ruxsatni joriy foydalanuvchi uchun
	tekshiradi va ignore_permissions'ga qaramaydi. Mijoz esa Guest. Shuning uchun buyurtma
	tizim nomidan yaratiladi — faqat shu yerda, barcha tekshiruvlar biz tomonda bajarilgandan keyin."""
	user = frappe.session.user
	frappe.set_user("Administrator")
	try:
		yield
	finally:
		frappe.set_user(user)


def place_order(shop, lines, delivery_method, address, customer):
	if delivery_method not in DELIVERY_METHODS:
		frappe.throw(_("Yetkazib berish usulini tanlang"))
	if delivery_method == "O'zim olaman" and not cint(shop.get("enable_pickup", 1)):
		frappe.throw(_("Bu do'kon faqat kuryer orqali yetkazib beradi"))
	address = (address or "").strip()
	if delivery_method == "Kuryer" and len(address) < 5:
		frappe.throw(_("Yetkazib berish manzilini yozing"), title=_("Manzil"))
	_release_pending(shop.name, customer)

	cart = storefront.get_cart_lines(shop, lines)
	if not cart:
		frappe.throw(_("Savat bo‘sh yoki tovarlar tugagan"))

	requested = {line.get("code"): int(line.get("qty") or 0) for line in lines}
	short = [c["name"] for c in cart if c["qty"] < requested.get(c["code"], 0)]
	if short:
		frappe.throw(_("Yetarli qolmagan: {0}. Savatni yangilang.").format(", ".join(short)))

	need = mandatory_status(shop, customer, [c["code"] for c in cart])
	if need["required"]:
		frappe.throw(
			_("Buyurtma berish uchun avval «{0}» ni xarid qilishingiz kerak — uni savatga qo'shing").format(
				", ".join(i["name"] for i in need["items"])
			),
			title=_("Majburiy tovar"),
		)

	with as_system():
		return _create_sales_order(shop, cart, delivery_method, address, customer)


def add_lines(so, lines, who=None):
	"""Sotuv menejeri mijoz bilan gaplashib buyurtmaga tovar qo'shdi (sotuv paneli: Buyurtmalar va Murojaatlar).
	Alohida buyurtma emas — shu buyurtmaning o'ziga qator qo'shiladi (upakovkachi va kuryer bitta buyurtma ko'radi).
	Narx va qoldiq — serverdan (get_cart_lines); bir xil tovar bo'lsa, mavjud qator soni oshadi.
	ERPNext update_child_qty_rate — tasdiqlangan buyurtmada summalar va zaxira qayta hisoblanadi."""
	import json

	from erpnext.controllers.accounts_controller import update_child_qty_rate

	if so.docstatus != 1 or so.payment_status == "Bekor":
		frappe.throw(_("Bekor qilingan buyurtmaga tovar qo'shib bo'lmaydi"))
	if flt(so.per_delivered) >= 100:
		frappe.throw(_("Buyurtma allaqachon topshirilgan"))
	if so.get("payment_method") == COIN:
		frappe.throw(_("Coin bilan olingan sovg‘aga tovar qo‘shib bo‘lmaydi — mijoz alohida buyurtma bersin"))
	if so.payment_status == "To'langan" and so.payment_method != "Naqd":
		frappe.throw(_("Onlayn to'langan buyurtmaga tovar qo'shib bo'lmaydi — mijoz yangi buyurtma bersin"))
	shop = storefront.get_shop(so.shop)
	cart = storefront.get_cart_lines(shop, lines)
	if not cart:
		frappe.throw(_("Tanlangan tovar sotuvda yo'q yoki tugagan"))
	requested = {line.get("code"): int(line.get("qty") or 0) for line in lines}
	short = [c["name"] for c in cart if c["qty"] < requested.get(c["code"], 0)]
	if short:
		frappe.throw(_("Yetarli qolmagan: {0}").format(", ".join(short)))

	data = [
		{
			"docname": row.name, "item_code": row.item_code, "qty": flt(row.qty), "rate": flt(row.rate), "uom": row.uom,
			"conversion_factor": flt(row.conversion_factor) or 1, "delivery_date": str(row.delivery_date or so.delivery_date or ""),
			"description": row.description,
		}
		for row in so.items
	]
	by_code = {d["item_code"]: d for d in data}
	for c in cart:
		if c["code"] in by_code:
			by_code[c["code"]]["qty"] = min(99, by_code[c["code"]]["qty"] + c["qty"])
		else:
			data.append({"item_code": c["code"], "qty": c["qty"], "rate": c["price"], "warehouse": so.set_warehouse or shop.warehouse,
			             "delivery_date": str(so.delivery_date or add_days(today(), 2))})
	with as_system():
		update_child_qty_rate("Sales Order", json.dumps(data), so.name)
	so.reload()
	added = ", ".join(f"{c['name']}{' (' + c['variant'] + ')' if c.get('variant') else ''} × {c['qty']}" for c in cart)
	so.add_comment("Info", _("{0}: buyurtmaga qo'shildi — {1}").format(who or frappe.utils.get_fullname(), added))
	return cart


def _release_pending(shop_name, customer):
	"""Mijoz to'lov sahifasidan qaytib, savatni qayta rasmiylashtiryapti: oldingi yakunlanmagan buyurtmasi bekor
	qilinadi — zaxira bo'shaydi (aks holda oxirgi dona "yetarli qolmagan" bo'lib qoladi), do'konda ikkita
	to'lanmagan buyurtma turmaydi. Yangi buyurtma yaratilmasa (xato) — so'rov bilan birga orqaga qaytadi.
	Payme/Click'da to'lov jarayoni ochilgan buyurtmaga tegilmaydi (pul tushib qolishi mumkin) — uni
	24 soatdan keyin cancel_abandoned yopadi."""
	for name in frappe.get_all(
		"Sales Order",
		filters={"shop": shop_name, "customer": customer.customer, "docstatus": 1, "mp_placed": 0,
		         "payment_status": ["not in", ["To'langan", "Bekor"]]},
		pluck="name",
	):
		if _gateway_open(name):
			continue
		with as_system():
			so = frappe.get_doc("Sales Order", name)
			so.db_set("payment_status", "Bekor")
			so.cancel()
			so.add_comment("Info", _("Mijoz savatga qaytib, qayta rasmiylashtirdi — bu yakunlanmagan buyurtma bekor qilindi"))


def _gateway_open(name):
	# Payment Transaction holati: 1 — yaratilgan (to'lanmoqda), 2 — o'tgan (payme.py / click.py)
	return frappe.db.exists("Payment Transaction", {"sales_order": name, "state": ["in", [1, 2]]})


def held_by(name):
	"""To'lanmagan buyurtma zaxiralagan tovarlar {kod: soni} — qayta rasmiylashtirilsa bo'shaydi (_release_pending).
	To'lov jarayoni ochiq bo'lsa — bo'shamaydi, demak qaytarib hisoblanmaydi."""
	if _gateway_open(name):
		return {}
	held = {}
	for row in frappe.get_all("Sales Order Item", filters={"parent": name}, fields=["item_code", "qty"]):
		held[row.item_code] = held.get(row.item_code, 0) + flt(row.qty)
	return held


def pending_state(shop_name, name, customer):
	"""Savat sahifasi: shu brauzerda boshlangan buyurtma nima bo'ldi — done (yakunlangan: savatdan olinadi),
	pending (to'lanmagan: savat turadi), cancelled / gone."""
	so = customer and frappe.db.get_value(
		"Sales Order", {"name": name, "shop": shop_name, "customer": customer.customer},
		["name", "docstatus", "mp_placed", "payment_status"], as_dict=True,
	)
	if not so:
		return {"state": "gone"}
	if so.docstatus == 2 or so.payment_status == "Bekor":
		state = "cancelled"
	elif so.mp_placed or so.payment_status == "To'langan":
		state = "done"
	else:
		state = "pending"
	return {"name": so.name, "state": state, "url": f"/s/{shop_name}/buyurtma/{so.name}"}


# ---------------- Majburiy tovar ----------------
# Do'konda "Majburiy tovar" (Item.mp_majburiy) bo'lsa: har bir majburiy tovar alohida — mijoz uni bir marta
# bo'lsa ham olgan bo'lishi yoki savatida bo'lishi kerak, aks holda boshqa buyurtma bera olmaydi. Keyin yangi
# majburiy tovar qo'shilsa — eski mijoz ham uni oladi. "Olgan" — shu raqamdan bekor qilinmagan, yakunlangan
# buyurtmada bo'lgan, yoki call-center eski raqamni tekshirib aynan shu tovarga tasdiq bergan (Majburiy Tasdiq).


def mandatory_items(shop_name):
	"""Do'konning majburiy tovarlari (andozalar): saytda, sotuvda ("tez kunda" emas)."""
	return frappe.get_all(
		"Item",
		filters={"shop": shop_name, "mp_majburiy": 1, "disabled": 0, "is_published": 1, "variant_of": ["is", "not set"],
		         "mp_tez_kunda": 0},
		pluck="name",
		order_by="creation",
	)


def mandatory_bought(shop_name, phone, mandatory=None):
	"""Shu raqam (+998...) qaysi majburiy tovarlarni olgan: {andoza: asos} — buyurtma raqami yoki tasdiq raqami."""
	mandatory = mandatory_items(shop_name) if mandatory is None else mandatory
	if not mandatory or not phone:
		return {}
	template_of = {code: code for code in mandatory}
	template_of.update(
		frappe.get_all("Item", filters={"variant_of": ["in", mandatory]}, fields=["name", "variant_of"], as_list=True)
	)
	so = frappe.qb.DocType("Sales Order")
	soi = frappe.qb.DocType("Sales Order Item")
	rows = (
		frappe.qb.from_(so).join(soi).on(soi.parent == so.name)
		.select(soi.item_code, so.name)
		.where(so.shop == shop_name).where(so.customer_phone == phone).where(so.docstatus == 1)
		.where(so.mp_placed == 1).where(so.payment_status != "Bekor").where(soi.item_code.isin(list(template_of)))
		.orderby(so.creation).run()
	)
	out = {}
	for code, order in rows:
		out.setdefault(template_of[code], order)
	for t in frappe.get_all(
		"Majburiy Tasdiq", filters={"shop": shop_name, "telefon": phone, "tovar": ["in", mandatory]},
		fields=["tovar", "name"], order_by="creation",
	):
		out.setdefault(t.tovar, t.name)
	return out


def mandatory_status(shop, customer, codes):
	"""Savat uchun: {"required": bool, "items": [hali olinmagan majburiy tovarlar kartochkasi], "call_center": ...}.
	Har bir majburiy tovar: savatda bo'lsa yoki mijoz uni avval olgan bo'lsa — talab qilinmaydi.
	Omborda tugagan majburiy tovar talab qilinmaydi: uni olib bo'lmaydi, do'kon savdosi to'xtab qolmasin."""
	mandatory = mandatory_items(shop.name)
	if not mandatory:
		return {"required": False}
	template_of = dict(
		frappe.get_all("Item", filters={"name": ["in", list(codes) or [""]]}, fields=["name", "variant_of"], as_list=True)
	)
	in_cart = set(codes) | {v for v in template_of.values() if v}
	bought = mandatory_bought(shop.name, customer.phone, mandatory) if customer else {}
	catalog = {p["code"]: p for p in storefront.get_catalog(shop)["items"]}
	# Savatdagi qaysi qatorlar majburiy tovarni ta'minlayapti ({qator: andoza}): brauzer qatorni olib tashlash oynasida
	# (5 soniya) «To'lovga o'tish»ni darhol yopishi uchun
	must_codes = {
		c: (template_of.get(c) or c)
		for c in codes
		if (template_of.get(c) or c) in mandatory and (template_of.get(c) or c) not in bought and (template_of.get(c) or c) in catalog
	}
	todo = [c for c in mandatory if c not in in_cart and c not in bought and c in catalog]
	# Qoldiq jonli (katalog keshi 5 daqiqagacha eski bo'lishi mumkin): endigina tugagan tovarni so'rab, mijozni
	# qotirib qo'ymaymiz — savat ham qoldiqni jonli tekshiradi
	live = storefront._get_stock(todo, shop.warehouse) if todo else {}
	live.update(storefront._get_variant_stock([c for c in todo if catalog[c].get("has_variants")], shop.warehouse))
	items = [
		{k: catalog[c].get(k) for k in ("code", "name", "price", "old_price", "discount", "thumb", "has_variants")}
		| {"in_stock": True}
		for c in todo
		if catalog[c].get("stock_qty") is None or live.get(c, 0) > 0
	]
	return {"required": bool(items), "logged_in": bool(customer), "items": items, "call_center": shop.get("phone"), "must_codes": must_codes}


def _create_sales_order(shop, cart, delivery_method, address, customer):
	so = frappe.get_doc(
		{
			"doctype": "Sales Order",
			"company": frappe.defaults.get_global_default("company"),
			"customer": customer.customer,
			"transaction_date": today(),
			"delivery_date": add_days(today(), 2),
			"set_warehouse": shop.warehouse,
			"selling_price_list": storefront._selling_price_list(),
			"ignore_pricing_rule": 1,
			"shop": shop.name,
			"customer_phone": customer.phone,
			"order_source": "Web",
			"payment_status": "Kutilmoqda",
			"mp_placed": 0,
			"delivery_method": delivery_method,
			"delivery_address": address if delivery_method == "Kuryer" else None,
			"items": [
				{
					"item_code": c["code"],
					"qty": c["qty"],
					"rate": c["price"],
					"price_list_rate": c["retail_price"],
					"warehouse": shop.warehouse,
					"delivery_date": add_days(today(), 2),
				}
				for c in cart
			],
		}
	)
	so.flags.ignore_permissions = True
	so.insert()

	# ERPNext narxni o'zicha qayta hisoblab yubormaganini tekshiramiz
	expected = sum(c["amount"] for c in cart)
	if abs(flt(so.grand_total) - expected) > 0.5:
		frappe.throw(_("Narx hisobida xatolik. Iltimos, savatni yangilang."))

	so.submit()
	return so


def get_order_for_customer(name, customer, include_cancelled=False):
	"""Faqat shu mijozning buyurtmasi. include_cancelled — chek/ko'rish sahifasi uchun (to'lov uchun emas)."""
	so = frappe.db.get_value(
		"Sales Order",
		{"name": name, "customer": customer.customer, "docstatus": ["in", [1, 2]] if include_cancelled else 1},
		[
			"name", "shop", "grand_total", "payment_method", "payment_status", "delivery_method", "delivery_address",
			"transaction_date", "creation", "docstatus", "status", "per_delivered", "mp_placed", "coin_miqdor",
			"coin_buyurtma", "mp_courier", "mp_aloqa_natija", "mp_packed",
		],
		as_dict=True,
	)
	if not so:
		raise frappe.DoesNotExistError(_("Buyurtma topilmadi"))
	so["items"] = frappe.get_all(
		"Sales Order Item", {"parent": name}, ["item_code", "item_name", "qty", "rate", "amount"], order_by="idx"
	)
	so["count"] = sum(int(i.qty) for i in so["items"])
	so["state"], so["state_label"] = order_state(so)
	so["created"] = get_datetime(so.creation).strftime("%d.%m.%Y %H:%M")
	return so


# ---------------- Mijozga ko'rinadigan holat ("Buyurtmalarim" va chek) ----------------
# Kalit CSS'da ham ishlatiladi: .sf-status--<kalit>
ACTIVE_STATES = ("waiting", "paid", "cod", "coin")


def order_state(so):
	"""(kalit, yorliq). Naqd buyurtma sotuvchi "Naqd pul olindi" bosmaguncha kutilmoqda turadi;
	Payme/Click to'lovi webhook bilan avtomatik "To'langan" bo'ladi. Coin bilan olingani — topshirilguncha «coin»."""
	if so.docstatus == 2 or so.payment_status == "Bekor":
		return "cancelled", "Bekor qilingan"
	if so.get("payment_method") == COIN:
		if flt(so.per_delivered) >= 100 or so.status in ("Completed", "To Bill"):
			return "delivered", "Topshirildi · coin bilan"
		if so.status == "Closed":
			return "closed", "Yopilgan"
		return "coin", "Coin bilan olingan"
	paid = so.payment_status == "To'langan"
	cash = so.payment_method == "Naqd"
	if cash and not paid:
		return "cod", "Naqd — to‘lov kutilmoqda"
	if flt(so.per_delivered) >= 100 or so.status in ("Completed", "To Bill"):
		return "delivered", "Topshirildi" + (" · naqd to‘langan" if cash else "")
	if so.status == "Closed":
		return "closed", "Yopilgan"
	if paid:
		return "paid", "Naqd — to‘langan" if cash else f"To‘langan ({so.payment_method})" if so.payment_method else "To‘langan"
	return "waiting", "To‘lov kutilmoqda"


def list_orders_for_customer(customer, shop):
	"""Mijozning shu do'kondagi buyurtmalari: (jarayonda, yakunlangan), yangilari birinchi.
	Filtr har doim sessiyadagi mijoz + do'kon — boshqa birovning buyurtmasi chiqmaydi."""
	rows = frappe.get_all(
		"Sales Order",
		filters={"customer": customer.customer, "shop": shop, "docstatus": ["in", [1, 2]]},
		fields=[
			"name", "grand_total", "payment_method", "payment_status", "creation", "docstatus", "status", "per_delivered",
			"coin_miqdor",
		],
		order_by="creation desc",
		limit_page_length=200,
	)
	counts = {}
	if rows:
		for i in frappe.get_all("Sales Order Item", {"parent": ["in", [r.name for r in rows]]}, ["parent", "qty"]):
			counts[i.parent] = counts.get(i.parent, 0) + int(i.qty)

	active, done = [], []
	for r in rows:
		r.state, r.state_label = order_state(r)
		r.count = counts.get(r.name, 0)
		r.date = get_datetime(r.creation).strftime("%d.%m.%Y")
		(active if r.state in ACTIVE_STATES else done).append(r)
	return active, done


def update_address(name, address, customer):
	"""To'lov sahifasida manzilni tuzatish: buyurtma hali do'konga bormagan (mp_placed = 0, to'lanmagan) bo'lsa.
	Do'konga borganidan keyin manzil faqat do'kon orqali o'zgaradi — kuryer eski manzilga yo'l olgan bo'lishi mumkin."""
	so = get_order_for_customer(name, customer)
	address = " ".join((address or "").split())
	if so.delivery_method != "Kuryer":
		frappe.throw(_("Bu buyurtma do‘kondan olib ketiladi — manzil kerak emas"))
	if len(address) < 5:
		frappe.throw(_("Yetkazib berish manzilini yozing"), title=_("Manzil"))
	if so.payment_method == COIN:
		return _update_coin_address(so, address)
	if so.payment_status == "To'langan" or frappe.db.get_value("Sales Order", name, "mp_placed"):
		frappe.throw(_("Buyurtma do‘konga yuborilgan. Manzilni o‘zgartirish uchun do‘kon bilan bog‘laning."))
	frappe.db.set_value("Sales Order", name, "delivery_address", address[:500])
	return {"address": address[:500]}


def coin_address_editable(so):
	"""Coin buyurtmaning manzilini mijoz o'zi yozib/tuzatib qo'ya oladimi: buyurtma hali kuryerga berilmagan —
	menejer mijoz bilan gaplashib «Oladi» demagan (shundan keyin kuryer va upakovkachi ko'radi, permissions.courier_ready),
	upakovka qilinmagan, topshirilmagan. so — get_order_for_customer natijasi."""
	return bool(
		so.get("payment_method") == COIN and so.state == "coin" and so.delivery_method == "Kuryer"
		and so.get("mp_aloqa_natija") != "Oladi" and not so.get("mp_packed") and not so.get("mp_courier")
	)


def _update_coin_address(so, address):
	"""Coin buyurtma do'konga darhol tushadi, manzil esa ko'pincha bo'sh (oldingi buyurtma yo'q) — mijoz uni buyurtma
	kuryerga berilguncha yozib/tuzatib qo'ya oladi (coin_address_editable). Keyin — faqat do'kon orqali."""
	if so.state != "coin":
		frappe.throw(_("Buyurtma topshirilgan yoki yopilgan — manzilni o‘zgartirib bo‘lmaydi"))
	if not coin_address_editable(so):
		frappe.throw(_("Buyurtma kuryerga berilgan. Manzilni o‘zgartirish uchun do‘kon bilan bog‘laning."))
	frappe.db.set_value("Sales Order", so.name, "delivery_address", address[:500])
	frappe.get_doc("Sales Order", so.name).add_comment("Info", _("Mijoz yetkazish manzilini yozdi: {0}").format(address[:500]))
	return {"address": address[:500]}


def choose_payment(name, method, customer):
	so = get_order_for_customer(name, customer)
	if so.payment_method == COIN:
		frappe.throw(_("Bu buyurtma coin bilan olingan — to‘lov kerak emas"))
	shop = storefront.get_shop(so.shop)
	if method not in ("Payme", "Click", "Naqd"):
		frappe.throw(_("Bu to‘lov usuli mavjud emas"))
	if method == "Naqd" and not shop.enable_cod:
		frappe.throw(_("Bu to‘lov usuli mavjud emas"))
	if so.payment_status == "To'langan":
		frappe.throw(_("Buyurtma allaqachon to‘langan"))

	frappe.db.set_value("Sales Order", name, "payment_method", method)
	if method == "Naqd":
		confirm_order(name)
		return {"status": "confirmed"}
	# Payme / Click: mijoz to'lov sahifasiga (telefonda ilovaga) yuboriladi
	return {"status": "pending_gateway", "redirect": payments.checkout_url(so, method)}


# ---------------- Buyurtma do'konga qachon boradi ----------------


def confirm_order(name):
	"""Mijoz buyurtmani yakunladi (naqd tanladi yoki to'ladi): endi do'kon ko'radi va xabar oladi.
	Qaytaradi: True — hozir tasdiqlandi, False — avval tasdiqlangan edi."""
	from marketplace.inventory import enqueue_low_stock_check

	if frappe.db.get_value("Sales Order", name, "mp_placed"):
		return False
	frappe.db.set_value("Sales Order", name, "mp_placed", 1)
	so = frappe.get_doc("Sales Order", name)
	_notify(so)
	enqueue_low_stock_check(so)
	return True


def sales_order_on_submit(doc, method=None):
	"""Qo'lda kiritilgan (Desk) buyurtma darhol "berilgan": xabar shu yerda. Saytdagisi — confirm_order'da."""
	if doc.get("mp_placed"):
		_notify(doc)


def _notify(so):
	from marketplace.seller_desk import notify_new_order
	from marketplace.telegram_bot import enqueue_order_notification

	notify_new_order(so)
	enqueue_order_notification(so)
	# O'zi olib ketadigan buyurtma menejer tasdig'isiz tayyorlanadi; kuryerniki — "Oladi"dan yoki onlayn to'lovdan
	# keyin (notify_couriers: sotuv/api.save_result, payments.mark_paid)
	if so.get("delivery_method") != "Kuryer":
		from marketplace.upakovka import notify_packers

		notify_packers(so)


def abandoned_orders():
	"""24 soatdan beri yakunlanmagan sayt buyurtmalari. Coin bilan olingani hech qachon (u to'lovni kutmaydi)."""
	rows = frappe.get_all(
		"Sales Order",
		filters={
			"docstatus": 1,
			"mp_placed": 0,
			"payment_status": ["!=", "To'langan"],
			"creation": ["<", add_to_date(now_datetime(), hours=-24)],
		},
		fields=["name", "payment_method"],
	)
	return [r.name for r in rows if r.payment_method != COIN]


def cancel_abandoned():
	"""Har soat: 24 soat ichida to'lov usuli tanlanmagan / to'lanmagan sayt buyurtmalari bekor qilinadi
	(do'kon ularni umuman ko'rmagan) — omborda zaxira qilingan tovar yana sotuvga chiqadi."""
	for name in abandoned_orders():
		try:
			so = frappe.get_doc("Sales Order", name)
			if so.get("payment_method") == COIN:
				continue
			# Sotuv menejeri mijoz bilan gaplashib, qayta qo'ng'iroq sanasini qo'ygan — u kungacha kutamiz
			if so.get("mp_keyingi_qongiroq") and getdate(so.mp_keyingi_qongiroq) >= getdate():
				continue
			so.flags.ignore_permissions = True
			so.db_set("payment_status", "Bekor")
			so.cancel()
			so.add_comment("Info", _("Mijoz 24 soat ichida buyurtmani yakunlamadi — avtomatik bekor qilindi"))
			frappe.db.commit()
		except Exception:
			frappe.db.rollback()
			frappe.log_error(title=f"Tashlab ketilgan buyurtma bekor qilinmadi: {name}")


# ---------------- Coin bilan olingan sovg'a ----------------
# coin.sotib_ol -> create_coin_order: haqiqiy buyurtma (menejer, upakovkachi, kuryer odatdagidek bajaradi) — summasi 0,
# to'lov turi va manbasi «Coin», darhol to'langan va do'konga ko'rinadi. Qatorda — sovg'aning o'z ombor tovari
# (Coin Tovar.item, coin_ombor.ensure_item), nomi «Termos (30 coin)»: qoldiq odatdagi tovar kabi zaxiraga olinadi,
# topshirilganda ayriladi, bekor qilinsa bo'shaydi. Eski coin buyurtmalarida — do'konning bitta texnik tovari (ombor tovari
# emas, mp_coin_tovar bo'sh): u yozuvlar o'zgartirilmaydi.


def coin_item_guard(doc, method=None):
	"""Item validate: coin sovg'asi tovari saytga, karuselga, savatga chiqmaydi, majburiy bo'lmaydi va o'chirilmaydi.
	Coin Tovar'ning tovari — doim ombor tovari (qoldig'i bor); eski texnik tovar — hech qachon (uning buyurtmalarini
	topshirish — Delivery Note — qoldiq so'ramasin)."""
	if doc.get("mp_coin_sovga"):
		for field in ("is_published", "mp_majburiy", "mp_tez_kunda", "mp_savatda", "in_carousel", "disabled", "has_variants"):
			if doc.get(field):
				doc.set(field, 0)
		doc.is_stock_item = 1 if doc.get("mp_coin_tovar") else 0
		doc.is_sales_item = 1


def coin_payment_guard(doc, method=None):
	"""Sales Order validate: «Coin» to'lov turi va manbasi faqat coin xaridida (create_coin_order — flags.mp_coin_flow) yoki
	avvaldan coin bo'lgan buyurtmada (keyingi saqlash, topshirish, bekor qilish o'zgarmaydi). Qo'lda tanlansa, nusxa yoki
	amend qilinsa — rad etiladi: bunday buyurtma tushum va KPI'dan tushib qolar, kuryerga «Oladi»siz chiqmas edi."""
	fields = [f for f in ("payment_method", "order_source") if doc.get(f) == COIN]
	if not fields or doc.flags.get("mp_coin_flow"):
		return
	if not doc.is_new():
		saved = frappe.db.get_value("Sales Order", doc.name, fields, as_dict=True)
		if saved and all(saved.get(f) == COIN for f in fields):
			return
	frappe.throw(_("Coin to‘lov turi faqat coin sovg‘alari uchun"), title=_("To‘lov turi"))


def _last_delivery(shop, customer):
	"""Mijozning shu do'kondagi oxirgi haqiqiy buyurtmasidagi yetkazish usuli va manzili (tashlab ketilgan savat —
	mp_placed=0 — va bekor qilingan buyurtma hisobga olinmaydi). Kuryer bo'lsa — eng oxirgi yozilgan manzil.
	Bo'lmasa — kuryer, manzilsiz (menejer telefonda aniqlashtiradi, mijoz buyurtma sahifasida yozib qo'yadi)."""
	rows = frappe.get_all(
		"Sales Order",
		filters={
			"shop": shop.name, "customer": customer, "docstatus": 1, "mp_placed": 1, "payment_status": ["!=", "Bekor"],
			"delivery_method": ["in", list(DELIVERY_METHODS)],
		},
		fields=["delivery_method", "delivery_address"],
		order_by="creation desc",
		limit_page_length=20,
	)
	address = next((r.delivery_address.strip() for r in rows if r.delivery_method == "Kuryer" and (r.delivery_address or "").strip()), None)
	if rows and rows[0].delivery_method != "Kuryer" and cint(shop.enable_pickup):
		return "O'zim olaman", None
	return "Kuryer", address


def create_coin_order(shop, customer, phone, tovar_nomi, narx, coin_buyurtma, item_code):
	"""Coin sovg'asi uchun buyurtma: yaratiladi, submit qilinadi va darhol do'konga «berilgan» (mp_placed = 1).
	Qator — sovg'aning ombor tovari (item_code, 1 dona, 0 so'm, do'kon ombori): submit qoldiqni zaxiraga oladi.
	mp_placed submit'dan keyin qo'yiladi: on_submit'dagi «Yangi buyurtma … 0 so'm» xabari va ombor «kam qoldi»
	tekshiruvi (Telegram'da odatdagi tovar kabi) bu buyurtmaga kerak emas; xabarni _notify_coin_order beradi
	(coin.sotib_ol hammasi yozilgach chaqiradi). Qoldiq coin.sotib_ol'da qulf ostida tekshirilgan. Qaytaradi: Sales Order."""
	shop = frappe.db.get_value("Shop", shop, ["name", "warehouse", "enable_pickup"], as_dict=True)
	label = f"{tovar_nomi} ({cint(narx)} coin)"
	with as_system():
		method, address = _last_delivery(shop, customer)
		so = frappe.get_doc(
			{
				"doctype": "Sales Order",
				"company": frappe.defaults.get_global_default("company"),
				"customer": customer,
				"transaction_date": today(),
				"delivery_date": add_days(today(), 2),
				"set_warehouse": shop.warehouse,
				"selling_price_list": storefront._selling_price_list(),
				"ignore_pricing_rule": 1,
				"shop": shop.name,
				"customer_phone": phone,
				"order_source": COIN,
				"payment_method": COIN,
				"payment_status": "To'langan",
				"mp_placed": 0,
				"coin_miqdor": cint(narx),
				"coin_buyurtma": coin_buyurtma,
				"delivery_method": method,
				"delivery_address": address,
				"items": [
					{
						"item_code": item_code,
						"item_name": label[:140],
						"description": label,
						"qty": 1,
						"rate": 0,
						"price_list_rate": 0,
						"warehouse": shop.warehouse,
						"delivery_date": add_days(today(), 2),
					}
				],
			}
		)
		so.flags.ignore_permissions = True
		so.flags.mp_coin_flow = True  # coin_payment_guard: «Coin» to'lov turi faqat shu yerda
		so.insert()
		if flt(so.grand_total):
			frappe.throw(_("Coin buyurtma summasi 0 bo‘lishi kerak"))
		so.submit()
		so.db_set("mp_placed", 1, update_modified=False)
	return so


def coin_order_subject(so):
	"""«🪙 Coin bilan olingan: Termos (30 coin) · SAL-ORD-… · Ali, +998 90 …» — Desk va Telegram xabari (summa yo'q)."""
	nomi = frappe.db.get_value("Coin Buyurtma", so.get("coin_buyurtma"), "tovar_nomi") if so.get("coin_buyurtma") else None
	tovar = f"{nomi} ({cint(so.get('coin_miqdor'))} coin)" if nomi else (so.items[0].item_name if so.get("items") else "")
	mijoz = ", ".join(x for x in (so.get("customer_name"), so.get("customer_phone")) if x)
	return " · ".join(x for x in (f"🪙 {_('Coin bilan olingan')}: {tovar}", so.name, mijoz) if x)


def _notify_coin_order(so):
	"""Coin xarididan keyin do'konga BITTA xabar: Desk'da (qo'ng'iroqcha va ovoz) egasi, menejerlari va nazoratchisiga,
	Telegram'da — buyurtma va murojaat chatlariga (har chatga bir marta, telegram_bot.notify_coin_order). Murojaat
	yozuvi jim (coin.sotib_ol). Kuryer va upakovkachi menejer «Oladi» degandan keyin oladi (sotuv/api.save_result)."""
	from marketplace.permissions import COURIER_MEMBERS, PACKER_MEMBERS
	from marketplace.seller_desk import _notify_users

	_notify_users(so, coin_order_subject(so), {"role": ["not in", (*COURIER_MEMBERS, *PACKER_MEMBERS)]})
	frappe.enqueue(
		"marketplace.telegram_bot.notify_coin_order", order=so.name, queue="short", enqueue_after_commit=True,
		job_id=f"tg-coin-{so.name}", deduplicate=True,
	)


def coin_order_sync(doc, method=None):
	"""Sales Order on_change (db_set ham, bekor qilish ham, yetkazish ham shu yerdan o'tadi): coin buyurtmasi
	bekor bo'lsa (docstatus 2 yoki to'lov holati «Bekor») — Coin Buyurtma «Bekor» (coin o'sha yerda bir marta
	qaytadi), topshirilsa — «Bajarildi», yetkazish (Delivery Note) bekor qilinsa — yana «Yangi». Coin Buyurtma
	tomonidan bekor qilinayotgan bo'lsa — qaytib kelmaydi."""
	name = doc.get("coin_buyurtma")
	if not name or doc.flags.get("from_coin_buyurtma"):
		return
	if doc.docstatus == 2 or doc.get("payment_status") == "Bekor":
		holat = "Bekor"
	elif doc.docstatus == 1 and (flt(doc.get("per_delivered")) >= 100 or doc.get("status") == "Completed"):
		holat = "Bajarildi"
	elif doc.docstatus == 1 and frappe.db.get_value("Coin Buyurtma", name, "holat") == "Bajarildi":
		holat = "Yangi"  # yetkazilmagan (Delivery Note bekor qilingan) — qulfsiz tekshiruv: odatda bu yerga kelinmaydi
	else:
		return
	row = frappe.db.sql("select holat, sales_order, shop from `tabCoin Buyurtma` where name=%s for update", (name,), as_dict=True)
	# Faqat o'zaro bog'langan juftlik: Coin Buyurtma aynan shu buyurtmaga ishora qiladi va do'koni bir xil
	# (boshqa buyurtmaga qo'lda yozilgan coin_buyurtma birovning coin'ini qaytarib yubormasin)
	if not row or row[0].sales_order != doc.name or row[0].shop != doc.get("shop"):
		return
	if doc.docstatus == 2 and doc.get("payment_status") != "Bekor":
		# Desk'dagi «Cancel»: to'lov holati ham «Bekor» — «Sotuvlar» (to'langan) ro'yxatida qolib ketmasin.
		# db.set_value: on_change qayta chaqirilmaydi («Buyurtmalar» belgisi keyingi hook'da — sync_buyurtmalar_flag)
		frappe.db.set_value("Sales Order", doc.name, "payment_status", "Bekor", update_modified=False)
		doc.payment_status = "Bekor"
	if row[0].holat in ("Bekor", holat):
		return
	cb = frappe.get_doc("Coin Buyurtma", name)
	cb.holat = holat
	cb.flags.from_sales_order = True
	cb.flags.ignore_permissions = True
	cb.save()


def coin_delivery_cancelled(doc, method=None):
	"""Delivery Note on_cancel (ERPNext'ning o'z on_cancel'idan keyin): qaytarilgan (Coin Buyurtma «Bekor») coin buyurtmasi
	yetkazilgan edi, endi yetkazish bekor — sovg'a javonga qaytdi. Buyurtma yetkazilmagan bo'lib qoldi: bekor qilamiz,
	aks holda zaxira abadiy «Band» bo'lib qoladi."""
	for so_name in {r.against_sales_order for r in doc.items if r.get("against_sales_order")}:
		cb = frappe.db.get_value("Sales Order", so_name, "coin_buyurtma")
		if not cb or frappe.db.get_value("Coin Buyurtma", cb, "holat") != "Bekor":
			continue
		so = frappe.get_doc("Sales Order", so_name)
		if so.docstatus == 1 and flt(so.per_delivered) < 100 and so.status != "Closed":
			with as_system():
				so.cancel()


# ---------------- Desk «Buyurtmalar» ro'yxati ----------------
# Dokon yon panelidagi «Buyurtmalar» va sotuvchining Sales Order ro'yxati: to'lovi kutilayotgan buyurtmalar
# (avvalgidek) + hali topshirilmagan coin buyurtmalar (ular «To'langan» — coin bilan). Frappe ro'yxati va yon panel
# filtrlari OR'ni bilmaydi, shuning uchun saqlanadigan belgi: mp_buyurtmalarda. Uning qoidasi — bitta SQL ifoda;
# Sales Order on_change'da (saqlash, submit, bekor qilish, db_set — to'lov holati, ERPNext yetkazish foizi, «Close»)
# va har soat (sync_buyurtmalar_flags — faqat indeksli shartlar bilan) qayta hisoblanadi. Yopilgan (Closed) coin
# buyurtma — ish tugagan: ro'yxatdan chiqadi (qayta ochilsa — qaytadi).
BUYURTMALAR_SQL = """(case when ifnull(payment_method, '') = 'Coin'
	then (docstatus = 1 and ifnull(payment_status, '') != 'Bekor' and ifnull(per_delivered, 0) < 100
		and ifnull(status, '') != 'Closed')
	else ifnull(payment_status, '') = 'Kutilmoqda' end)"""
# Soatlik tekshiruv: belgisiz qolgan buyurtma faqat shu kunlar ichida yaratilganlardan qidiriladi (creation indeksi)
FLAG_SYNC_DAYS = 30
FLAG_SYNC_BATCH = 500


def sync_buyurtmalar_flag(doc, method=None):
	"""Sales Order on_change: shu buyurtmaning «Buyurtmalar» belgisi (bazadagi joriy qiymatlardan)."""
	frappe.db.sql(
		f"update `tabSales Order` set mp_buyurtmalarda = {BUYURTMALAR_SQL} where name = %s and mp_buyurtmalarda != {BUYURTMALAR_SQL}",
		(doc.name,),
	)


def sync_buyurtmalar_flags(full=False):
	"""Biror yo'l on_change'ni chetlab o'tgan bo'lsa ham belgi to'g'rilanadi. full — butun jadval (migrate'dan keyin:
	yangi maydon yoki qoida o'zgargan). Soatlik (full=False) butun jadvalni ko'rmaydi va qulflamaydi: qulfsiz o'qish
	faqat indeksli shartlar bilan — belgisi borlari (oz: ochiq buyurtmalar) va oxirgi FLAG_SYNC_DAYS kundagilar,
	yozish — faqat topilgan qatorlarga, birlamchi kalit bo'yicha (qiymat yozish paytidagi holatdan qayta hisoblanadi)."""
	if full:
		frappe.db.sql(f"update `tabSales Order` set mp_buyurtmalarda = {BUYURTMALAR_SQL} where mp_buyurtmalarda != {BUYURTMALAR_SQL}")
		return
	since = add_days(now_datetime(), -FLAG_SYNC_DAYS)
	names = frappe.db.sql_list(f"select name from `tabSales Order` where mp_buyurtmalarda = 1 and not {BUYURTMALAR_SQL}")
	names += frappe.db.sql_list(
		f"select name from `tabSales Order` where creation >= %s and ifnull(mp_buyurtmalarda, 0) = 0 and {BUYURTMALAR_SQL}",
		(since,),
	)
	for i in range(0, len(names), FLAG_SYNC_BATCH):
		frappe.db.sql(
			f"update `tabSales Order` set mp_buyurtmalarda = {BUYURTMALAR_SQL} where name in %s and mp_buyurtmalarda != {BUYURTMALAR_SQL}",
			(tuple(names[i : i + FLAG_SYNC_BATCH]),),
		)
