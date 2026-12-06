"""Mijoz sahifalari chaqiradigan ochiq (guest) API.

URL: /api/method/marketplace.api.<funksiya>
"""

import json

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import cint

from marketplace import coin, customers, orders, phone_login, sharh, storefront, tg_login


@frappe.whitelist(allow_guest=True, methods=["GET", "POST"])
@rate_limit(limit=120, seconds=60)
def get_cart(shop, lines, pending=None):
	"""Savat: brauzer faqat {code, qty} yuboradi, narx va qoldiq serverdan olinadi.

	lines: '[{"code": "nafis-tekstil-00001", "qty": 2}, ...]'
	pending: shu brauzerda "To'lovga o'tish" bosilgan, hali savatdan olinmagan buyurtma — holati qaytadi
	"""
	if isinstance(lines, str):
		lines = json.loads(lines)
	shop_doc = storefront.get_shop(shop)
	customer = customers.current_customer()
	pend = orders.pending_state(shop_doc.name, pending, customer) if pending else None
	held = orders.held_by(pend["name"]) if pend and pend["state"] == "pending" else None
	cart = storefront.get_cart_lines(shop_doc, lines, held)
	return {
		"lines": cart,
		"total": sum(line["amount"] for line in cart),
		# Majburiy tovar (masalan, ruchka) olinmagan bo'lsa — savatda ogohlantirish va "Savatga qo'shish"
		"mandatory": orders.mandatory_status(shop_doc, customer, [line["code"] for line in cart]) if cart else {"required": False},
		"pending": pend,
	}


# ---------------- Rasmiylashtirish: mijoz, buyurtma ----------------
# Saytga faqat telefon raqami + SMS kod bilan kiriladi (pastda, phone_login.py). Telegram orqali kirish yo'q.
# Cookie (mp_sid) SameSite=Lax: boshqa saytdan yashirin POST yuborilganda brauzer uni qo'shmaydi.


@frappe.whitelist(allow_guest=True, methods=["GET"])
@rate_limit(limit=120, seconds=60)
def me():
	c = customers.current_customer()
	if not c:
		return None
	return phone_login.me(c.customer)  # {name, phone_masked, need_name}


# ---------------- Telefon raqami + SMS kod bilan kirish (phone_login.py) ----------------
# Har bir SMS'dan oldin Cloudflare Turnstile; IP/raqam/kunlik cheklovlar phone_login._check_limits'da.
# Bu yerdagi rate_limit — qo'shimcha to'siq (Settings'dagi chegaralardan kattaroq).


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=30, seconds=3600)
def sms_code(shop, phone, captcha, purpose="login", path="", oferta=0):
	"""SMS kod yuboradi. purpose: "login" — kirish, "phone" — profilda raqamni o'zgartirish (kirgan mijoz)."""
	storefront.get_shop(shop)
	if not phone_login.enabled():
		if not frappe.cache.get_value("mp_sms_keys_missing_logged"):  # Error Log'ni to'ldirmaslik uchun soatiga bir marta
			frappe.cache.set_value("mp_sms_keys_missing_logged", 1, expires_in_sec=3600)
			frappe.log_error("SMSFLY yoki Turnstile kalitlari kiritilmagan (Marketplace Settings)", "Marketplace SMS")
		frappe.throw(frappe._("Kirish vaqtincha ishlamayapti. Birozdan keyin qayta urinib ko‘ring."), title=frappe._("SMS"))
	phone_login.check_oferta("phone" if purpose == "phone" else "login", oferta)  # noma'lum purpose rozilikni chetlab o'tmasin
	if purpose == "phone":
		return phone_login.send_code(phone, captcha, phone_login.PHONE_CHANGE, customer=_require_customer().customer)
	return phone_login.send_code(phone, captcha, phone_login.LOGIN, return_path=path)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=40, seconds=600)
def sms_login(shop, phone, code, rid, oferta=0):
	"""Kod to'g'ri — sessiya ochiladi (cookie shu javob bilan ketadi). need_name — yangi mijoz ismini yozadi."""
	phone_login.check_oferta("login", oferta)  # har bir saytga kirishda rozilik vaqti yoziladi
	return phone_login.login(phone, code, rid, shop=storefront.get_shop(shop).name, oferta=cint(oferta))


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=30, seconds=600)
def save_profile(first_name, last_name, birth_date=None, gender=None):
	return phone_login.save_profile(_require_customer().customer, first_name, last_name, birth_date, gender)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=30, seconds=600)
def change_phone(phone, code, rid):
	return phone_login.change_phone(_require_customer().customer, phone, code, rid)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=30, seconds=60)
def logout():
	customers.end_session()


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=20, seconds=600)
def place_order(shop, lines, delivery_method, address=""):
	customer = _require_customer()
	if isinstance(lines, str):
		lines = json.loads(lines)
	so = orders.place_order(storefront.get_shop(shop), lines, delivery_method, address, customer)
	try:
		tg_login.remember_order(so.shop, customer)  # boshqa do'konda kirgan mijoz — shu do'kon ro'yxatiga ham
	except Exception:
		frappe.log_error(f"Mijoz do'kon ro'yxatiga yozilmadi: {so.name}", "Marketplace Telegram mijozlar")
	return {"order": so.name, "total": so.grand_total, "url": f"/s/{shop}/buyurtma/{so.name}"}


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=20, seconds=600)
def update_address(order, address):
	return orders.update_address(order, address, _require_customer())


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=30, seconds=600)
def choose_payment(order, method):
	return orders.choose_payment(order, method, _require_customer())


@frappe.whitelist(allow_guest=True, methods=["GET"])
@rate_limit(limit=30, seconds=600)
def receipt_pdf(order):
	"""To'langan buyurtma cheki — PDF fayl bo'lib yuklanadi."""
	from marketplace.receipts import receipt_pdf as build

	filename, content = build(order, _require_customer())
	frappe.local.response.filename = filename
	frappe.local.response.filecontent = content
	frappe.local.response.type = "download"


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=20, seconds=600)
def coin_ol(shop, tovar):
	"""Coin bilan sovg'a olish. Bir vaqtdagi xaridlar to'qnashsa — qayta tekshiriladi (coin.sotib_ol_sorov)."""
	return coin.sotib_ol_sorov(_require_customer().customer, storefront.get_shop(shop).name, tovar)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=20, seconds=600)
def coin_qoshil(shop):
	"""Coin sahifasi: boshqa do'konda kirgan mijoz bu do'konda referal havolasini oladi."""
	return phone_login.qoshil(storefront.get_shop(shop).name, _require_customer())


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=20, seconds=600)
def sharh_yozish(shop, item, baho, matn=""):
	return sharh.yozish(_require_customer().customer, storefront.get_shop(shop).name, item, baho, matn)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=20, seconds=600)
def sharh_tahrirlash(shop, name, baho, matn=""):
	return sharh.tahrirlash(_require_customer().customer, storefront.get_shop(shop).name, name, baho, matn)


SHARH_SAHIFA = 20


@frappe.whitelist(allow_guest=True, methods=["GET"])
@rate_limit(limit=120, seconds=60)
def sharhlar(shop, item, start=0, baho=None, tartib=None):
	"""«Barcha sharhlar» sahifasida «Yana ko'rsatish»: faqat o'qiydi, do'kon bilan cheklangan, matn oddiy (HTML emas)."""
	shop = storefront.get_shop(shop).name
	if not frappe.db.exists("Item", {"name": item, "shop": shop, "is_published": 1, "disabled": 0}):
		frappe.throw(_("Mahsulot topilmadi"), frappe.DoesNotExistError)
	return sharh.tovar_sharhlari(shop, item, cint(start), SHARH_SAHIFA, baho, tartib)


def _require_customer():
	customer = customers.current_customer()
	if not customer:
		frappe.throw(frappe._("Avval telefon raqamingizni tasdiqlang"), frappe.AuthenticationError)
	return customer
