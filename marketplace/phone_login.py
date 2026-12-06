"""Saytga telefon raqami bilan kirish (Uzum kabi): raqam → captcha → SMS kod → akkaunt. Parol yo'q.

Kod aynan bitta so'rovga bog'langan:
  * send_code brauzerga tasodifiy `rid` beradi, bazada faqat uning sha256 xeshi (OTP Request.token_hash);
  * verify kodni faqat shu rid + shu raqam + shu maqsad (kirish yoki raqamni o'zgartirish) bilan qabul qiladi;
  * yangi kod so'ralsa, shu raqamning eski kodlari darhol yaroqsiz bo'ladi.

SMS pullik, shuning uchun har bir SMS'dan oldin: Cloudflare Turnstile (captcha.py), raqamga 1 daqiqada 3 ta
(chiqib-kirib qayta so'raganlar ham), soatiga 5 ta, sutkasiga 8 ta, bitta IP'ga soatiga N ta va butun saytga kunlik chegara.
«Kodni qayta yuborish» tugmasi 60 soniya sanaydi.

Lokal sinov: site_config'da developer_mode=1 va mp_sms_test_code="4444" bo'lsa SMS ketmaydi, kod doim 4444 (local_test_code).
"""

import hashlib
import hmac
import re
import secrets

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, get_datetime, getdate, now_datetime, nowdate
from frappe.utils.password import get_decrypted_password

from marketplace import captcha as turnstile
from marketplace import coin, customers, otp, sms

LOGIN = "Kirish"
PHONE_CHANGE = "Raqamni o'zgartirish"
DEFAULT_TEXT = {
	LOGIN: "magazinlar.uz saytiga kirish kodingiz: {code}. Kodni hech kimga bermang.",
	PHONE_CHANGE: "magazinlar.uz yangi raqamni tasdiqlash kodingiz: {code}. Kodni hech kimga bermang.",
}
GENDERS = {"Erkak": "Male", "Ayol": "Female"}
# SMSFLY shabloni 4 xonali kod uchun tasdiqlangan. «Kodni qayta yuborish» tugmasi 60 soniya sanaydi;
# chiqib-kirib qayta so'raganlar uchun — bitta raqamga 1 daqiqada ko'pi bilan 3 ta SMS.
# Sozlamalardagi otp_length / otp_resend_after eski Telegram kodlari uchun, bu yerga ta'sir qilmaydi.
CODE_LENGTH = 4
RESEND_AFTER = 60
MAX_PER_MINUTE = 3
# 4 xonali kod: har kodga 5 urinish × sutkasiga 8 kod = 40 taxmin (10 000 dan) — tasodifan topib bo'lmaydi
MAX_PER_PHONE_DAY = 8
NAME_RE = re.compile(r"[^\W\d_]+(?:[ '’ʻʼ‘`-]+[^\W\d_]+)*")


def settings():
	return frappe.get_cached_doc("Marketplace Settings")


def secret(fieldname):
	return get_decrypted_password("Marketplace Settings", "Marketplace Settings", fieldname, raise_exception=False)


def enabled():
	"""SMS yuborish mumkinmi: SMSFLY va Cloudflare Turnstile kalitlari Sozlamalarga kiritilgan.
	Saytda boshqa kirish usuli yo'q — kalitlar bo'lmasa forma ko'rinadi, lekin kod yuborilmaydi.
	Lokal 4444 rejimida SMSFLY kaliti kerak emas (SMS ketmaydi), Turnstile esa baribir tekshiriladi."""
	cfg = settings()
	return bool(
		cfg.turnstile_site_key
		and secret("turnstile_secret_key")
		and (local_test_code() or secret("smsfly_api_key"))
	)


def local_test_code():
	"""Faqat lokal sinov uchun: site_config'da developer_mode=1 VA mp_sms_test_code="4444" bo'lsa — SMS yuborilmaydi,
	kod doim shu. Prod'da developer_mode yo'q, shuning uchun u yerda hech qachon ishlamaydi."""
	code = str(frappe.conf.get("mp_sms_test_code") or "")
	if cint(frappe.conf.get("developer_mode")) and re.fullmatch(r"\d{%d}" % CODE_LENGTH, code):
		return code
	return None


def _token_hash(rid):
	return hashlib.sha256((rid or "").encode()).hexdigest()


def _fail(message):
	frappe.throw(message, title=_("Kod"))


# ---------------- Kod yuborish ----------------


def send_code(phone, captcha, purpose=LOGIN, customer=None, return_path=None):
	"""SMS kod yuboradi. Qaytaradi: {rid, masked, resend_after, ttl, length}. rid — faqat shu brauzerda turadi."""
	cfg = settings()
	phone = otp.normalize_phone(phone)
	if purpose == PHONE_CHANGE:
		if not customer:
			frappe.throw(_("Avval saytga kiring"), frappe.AuthenticationError)
		owner = frappe.db.get_value("Customer", {"mp_phone": phone})
		if owner == customer:
			frappe.throw(_("Bu sizning hozirgi raqamingiz"), title=_("Telefon"))
		if owner:
			frappe.throw(_("Bu raqam boshqa akkauntga ulangan"), title=_("Telefon"))

	_check_limits(cfg, phone)
	if not turnstile.verify(captcha):
		frappe.throw(_("«Robot emasman» tekshiruvidan o‘tilmadi. Qayta urinib ko‘ring."), title=_("Tekshiruv"))

	# Shu raqamning avvalgi kodlari endi o'tmaydi — faqat oxirgi SMS'dagi kod
	frappe.db.sql("update `tabOTP Request` set used = 1 where phone = %s and used = 0", phone)

	length = CODE_LENGTH
	ttl = cint(cfg.otp_ttl) or 300
	test_code = local_test_code()
	code = test_code or "".join(secrets.choice("0123456789") for _ in range(length))
	rid = secrets.token_urlsafe(24)
	req = frappe.get_doc(
		{
			"doctype": "OTP Request",
			"phone": phone,
			"channel": "SMS",
			"purpose": purpose,
			"customer": customer if purpose == PHONE_CHANGE else None,
			"token_hash": _token_hash(rid),
			"expires_at": add_to_date(now_datetime(), seconds=ttl),
			"ip": frappe.local.request_ip,
			"return_path": return_path if (return_path or "").startswith("/s/") else None,
		}
	).insert(ignore_permissions=True)
	req.db_set("code_hash", otp._hash(req.name, code))

	text = (cfg.sms_text_phone if purpose == PHONE_CHANGE else cfg.sms_text_login) or DEFAULT_TEXT[purpose]
	if test_code:
		log_id = "lokal-test"  # SMS ketmaydi: lokal sinov, kod — mp_sms_test_code
	else:
		try:
			log_id = sms.send(phone, text.replace("{code}", code))
		except sms.SmsError:
			frappe.throw(_("SMS yuborib bo‘lmadi. Birozdan keyin qayta urinib ko‘ring."), title=_("SMS"))
	req.db_set("provider_request_id", str(log_id or ""))
	return {
		"rid": rid,
		"masked": otp.mask_phone(phone),
		"resend_after": RESEND_AFTER,
		"ttl": ttl,
		"length": length,
	}


def _check_limits(cfg, phone):
	now = now_datetime()
	minute = frappe.get_all(
		"OTP Request",
		filters={"phone": phone, "creation": [">", add_to_date(now, seconds=-60)]},
		pluck="creation",
		order_by="creation asc",
	)
	if len(minute) >= MAX_PER_MINUTE:
		wait = max(60 - int((now - get_datetime(minute[0])).total_seconds()), 1)
		frappe.throw(
			_("Bu raqamga 1 daqiqada 3 tadan ko‘p kod yuborib bo‘lmaydi. {0} soniyadan keyin urinib ko‘ring.").format(wait),
			title=_("Biroz kuting"),
		)

	hour_ago = add_to_date(now, hours=-1)
	if frappe.db.count("OTP Request", {"phone": phone, "creation": [">", hour_ago]}) >= otp.MAX_PER_HOUR:
		frappe.throw(_("Bu raqamga juda ko‘p kod yuborildi. 1 soatdan keyin urinib ko‘ring."), title=_("Cheklov"))
	if frappe.db.count("OTP Request", {"phone": phone, "creation": [">", add_to_date(now, days=-1)]}) >= MAX_PER_PHONE_DAY:
		frappe.throw(_("Bu raqamga bugun juda ko‘p kod yuborildi. Ertaga urinib ko‘ring."), title=_("Cheklov"))

	ip = frappe.local.request_ip
	if ip and frappe.db.count("OTP Request", {"channel": "SMS", "ip": ip, "creation": [">", hour_ago]}) >= (
		cint(cfg.sms_ip_per_hour) or 10
	):
		frappe.throw(_("Juda ko‘p urinish. 1 soatdan keyin qayta urinib ko‘ring."), title=_("Cheklov"))

	if frappe.db.count("OTP Request", {"channel": "SMS", "creation": [">=", nowdate()]}) >= (cint(cfg.sms_daily_limit) or 300):
		if not frappe.cache.get_value("mp_sms_daily_limit_logged"):
			frappe.cache.set_value("mp_sms_daily_limit_logged", 1, expires_in_sec=3600)
			frappe.log_error("Kunlik SMS chegarasi tugadi (Marketplace Settings → Kunlik SMS chegarasi)", "Marketplace SMS")
		frappe.throw(_("Hozir SMS yuborib bo‘lmadi. Birozdan keyin qayta urinib ko‘ring."), title=_("SMS"))


# ---------------- Kodni tekshirish ----------------


def verify(phone, code, rid, purpose=LOGIN, customer=None):
	"""Kod to'g'ri bo'lsa so'rov ishlatilgan deb belgilanadi. Noto'g'ri bo'lsa xato (qolgan urinishlar soni bilan)."""
	phone = otp.normalize_phone(phone)
	req = frappe.db.get_value(
		"OTP Request",
		{"token_hash": _token_hash(rid)},
		["name", "phone", "purpose", "customer", "code_hash", "expires_at", "attempts", "used"],
		as_dict=True,
		for_update=True,  # bir vaqtda ikki so'rov bitta kodni ikki marta ishlatmasin
	)
	if (
		not rid
		or not req
		or req.phone != phone
		or (req.purpose or LOGIN) != purpose
		or (purpose == PHONE_CHANGE and req.customer != customer)
	):
		_fail(_("Kod noto‘g‘ri yoki eskirgan. Yangi kod so‘rang."))
	if req.used:
		_fail(_("Bu kod endi o‘tmaydi. Oxirgi SMS’dagi kodni yozing yoki yangi kod so‘rang."))
	if get_datetime(req.expires_at) < now_datetime():
		_fail(_("Kod muddati tugadi. Yangi kod so‘rang."))
	if cint(req.attempts) >= otp.MAX_ATTEMPTS:
		_fail(_("Urinishlar tugadi. Yangi kod so‘rang."))

	code = re.sub(r"\D", "", code or "")
	if not hmac.compare_digest(req.code_hash or "", otp._hash(req.name, code)):
		frappe.db.set_value("OTP Request", req.name, "attempts", cint(req.attempts) + 1, update_modified=False)
		frappe.db.commit()  # xato qaytsa ham urinish soni saqlansin
		left = otp.MAX_ATTEMPTS - cint(req.attempts) - 1
		_fail(_("Kod noto‘g‘ri yoki muddati o‘tgan. Yana {0} ta urinish qoldi.").format(left) if left else _("Urinishlar tugadi. Yangi kod so‘rang."))
	frappe.db.set_value("OTP Request", req.name, "used", 1, update_modified=False)
	return req.name


# ---------------- Kirish va profil ----------------


def check_oferta(purpose, oferta):
	"""Kirish uchun ommaviy ofertaga rozilik majburiy (raqamni almashtirishda — yo'q, mijoz allaqachon rozi bo'lgan)."""
	if purpose == "login" and not cint(oferta):
		frappe.throw(_("Ommaviy oferta shartlariga rozilik bildiring"))


def login(phone, code, rid, shop=None, oferta=False):
	"""Kod to'g'ri — sessiya ochiladi. Raqam avval ro'yxatdan o'tgan bo'lsa o'sha akkaunt (ismi va buyurtmalari bilan)."""
	phone = otp.normalize_phone(phone)
	verify(phone, code, rid, LOGIN)
	customer = frappe.db.get_value("Customer", {"mp_phone": phone})
	if not customer:
		# Do'kon «Doimiy mijoz» anketasida ismini yozgan bo'lsa — o'sha ism, bo'lmasa keyin o'zi yozadi
		customer = customers.get_or_create_customer(phone, "", "", shop=shop)
	customers.start_session(customer, phone)
	_royxatga_yoz(shop, customer, phone, oferta=oferta)
	return me(customer)


def _royxatga_yoz(shop, customer, phone, oferta=False):
	"""Do'kon mijozlar ro'yxatiga yozadi (Sayt Mijozi + referal kodi) va cookie'dagi referal kodni hisoblaydi.
	Kirishda (login) ham, coin sahifasidagi «Havolamni olish»da (qoshil) ham shu yo'l."""
	kod = _ref_kod(shop)
	yangi = None
	if kod:  # tanishlikni tekshirish og'ir so'rov — faqat referal cookie'si bo'lsa
		try:
			yangi = coin.yangi_mijozmi(shop, phone)
		except Exception:
			frappe.log_error(title="Referal")
	_remember(shop, customer, phone, oferta=oferta)
	# Referal qismidagi DB xatosi (masalan deadlock) InnoDB'da butun tranzaksiyani qaytaradi — sessiya qatori va
	# Sayt Mijozi ham yo'qolib, kirish «o'tgan», lekin cookie o'lik bo'lib qolardi. Shuning uchun avval saqlaymiz.
	frappe.db.commit()
	_settle_referal(shop, phone, yangi, kod)


def qoshil(shop, customer):
	"""Boshqa do'konda kirgan mijoz bu do'konga a'zo bo'ladi (coin sahifasi: «Havolamni olish»): Sayt Mijozi va referal
	kodi yaratiladi, shu do'kon cookie'sidagi referal kod hisoblanadi. Qayta chaqirilsa — hech narsa qilmaydi.
	customer — customers.current_customer() natijasi."""
	row = frappe.db.get_value("Sayt Mijozi", {"shop": shop, "phone": customer.phone}, ["name", "customer"], as_dict=True)
	if not row:
		_royxatga_yoz(shop, customer.customer, customer.phone)
		if not frappe.db.exists("Sayt Mijozi", {"shop": shop, "phone": customer.phone}):
			frappe.throw(_("Hozir bo‘lmadi. Birozdan keyin qayta urinib ko‘ring."))
	elif not row.customer:
		frappe.db.set_value("Sayt Mijozi", row.name, "customer", customer.customer, update_modified=False)
	return {"ok": True}


def _ref_kod(shop):
	"""Cookie'dagi sintaksis jihatdan to'g'ri referal kod (yo'q bo'lsa — None)."""
	if not shop:
		return None
	try:
		kod = frappe.request.cookies.get(coin.REF_COOKIE) if frappe.request else None
	except Exception:
		return None
	return kod if kod and coin.KOD_RE.match(kod) else None


def _settle_referal(shop, phone, yangi, kod):
	"""Cookie'dagi referal kodni hisoblaydi. Kirishni hech qachon buzmaydi. Cookie faqat kod yaroqsiz yoki
	egasi shu do'konniki bo'lsa o'chadi — boshqa do'kon kodi ishlatilmay turaveradi."""
	try:
		raw = frappe.request.cookies.get(coin.REF_COOKIE) if shop and frappe.request else None
		if not raw:
			return
		egasi_dokoni = coin.kod_dokoni(kod)
		if egasi_dokoni == shop:
			if yangi is None:  # tanishlikni aniqlab bo'lmadi — kod keyingi kirishga qoladi
				return
			coin.referal(shop, phone, yangi, kod)
		if egasi_dokoni is None or egasi_dokoni == shop:
			frappe.local.cookie_manager.delete_cookie(coin.REF_COOKIE)
	except Exception:
		frappe.log_error(title="Referal")


def me(customer):
	c = frappe.db.get_value("Customer", customer, ["customer_name", "mp_phone"], as_dict=True)
	return {"name": c.customer_name, "phone_masked": otp.mask_phone(c.mp_phone), "need_name": need_name(customer)}


def need_name(customer):
	"""Yangi mijoz hali ismini yozmagan (akkaunt nomi — telefon raqami)."""
	c = frappe.db.get_value("Customer", customer, ["customer_name", "mp_first_name", "mp_phone"], as_dict=True)
	if not c or c.mp_first_name:
		return False
	name = (c.customer_name or "").strip()
	return not name or name == c.mp_phone or bool(re.fullmatch(r"\+?[\d\s()-]+", name))


def profile(customer):
	c = frappe.db.get_value(
		"Customer",
		customer,
		["customer_name", "mp_first_name", "mp_last_name", "mp_birth_date", "gender", "mp_phone"],
		as_dict=True,
	)
	first, last = c.mp_first_name or "", c.mp_last_name or ""
	if not first and not need_name(customer):
		# Telegram orqali kirganlar: ism va familiya bitta qatorda saqlangan
		parts = (c.customer_name or "").split(None, 1)
		first, last = parts[0], (parts[1] if len(parts) > 1 else "")
	phone = c.mp_phone or ""
	return {
		"name": c.customer_name if not need_name(customer) else "",
		"first_name": first,
		"last_name": last,
		"phone": phone,
		"phone_pretty": f"{phone[:4]} {phone[4:6]} {phone[6:9]} {phone[9:11]} {phone[11:13]}" if len(phone) == 13 else phone,
		"phone_masked": otp.mask_phone(phone) if len(phone) == 13 else phone,
		"birth_date": str(c.mp_birth_date) if c.mp_birth_date else "",
		"gender": {v: k for k, v in GENDERS.items()}.get(c.gender, ""),
	}


def _clean_name(value, label):
	value = re.sub(r"\s+", " ", (value or "").strip())
	if not value:
		frappe.throw(_("{0}ni yozing").format(label), title=_("Ma’lumot"))
	if len(value) > 40 or not NAME_RE.fullmatch(value):
		frappe.throw(_("{0} faqat harflardan iborat bo‘lsin").format(label), title=_("Ma’lumot"))
	return value


def save_profile(customer, first_name, last_name, birth_date=None, gender=None):
	first = _clean_name(first_name, _("Ism"))
	last = _clean_name(last_name, _("Familiya"))
	birth = None
	if birth_date:
		try:
			birth = getdate(birth_date)
		except Exception:
			birth = None
		if not birth or birth > getdate() or birth.year < 1900:
			frappe.throw(_("Tug‘ilgan kun noto‘g‘ri"), title=_("Ma’lumot"))
	if gender and gender not in GENDERS:
		frappe.throw(_("Jinsni tanlang"), title=_("Ma’lumot"))

	full = f"{first} {last}"
	frappe.db.set_value(
		"Customer",
		customer,
		{
			"customer_name": full,
			"mp_first_name": first,
			"mp_last_name": last,
			"mp_birth_date": birth,
			"gender": GENDERS.get(gender) if gender else None,
		},
	)
	# Do'kon xodimlari ro'yxatida ham yangi ism ko'rinsin
	frappe.db.set_value("Sayt Mijozi", {"customer": customer}, "full_name", full, update_modified=False)
	return profile(customer)


def change_phone(customer, new_phone, code, rid):
	"""Yangi raqamga kelgan kod to'g'ri bo'lsa — akkaunt yangi raqamga o'tadi (buyurtmalar o'sha akkauntda qoladi)."""
	phone = otp.normalize_phone(new_phone)
	verify(phone, code, rid, PHONE_CHANGE, customer)
	owner = frappe.db.get_value("Customer", {"mp_phone": phone})
	if owner and owner != customer:
		frappe.throw(_("Bu raqam boshqa akkauntga ulangan"), title=_("Telefon"))
	frappe.db.set_value("Customer", customer, {"mp_phone": phone, "mobile_no": phone})
	frappe.db.set_value("Customer Session", {"customer": customer}, "phone", phone, update_modified=False)
	frappe.db.set_value("Sayt Mijozi", {"customer": customer}, "phone", phone, update_modified=False)
	return profile(customer)


def _remember(shop, customer, phone, oferta=False):
	"""Do'konning mijozlar ro'yxati (Sayt Mijozi doctype'i): kim, qachon, necha marta kirgan."""
	if not shop:
		return
	from marketplace import tg_login

	try:
		doc = tg_login._listed(shop, phone)
		doc.update(
			{
				"full_name": frappe.db.get_value("Customer", customer, "customer_name") or phone,
				"customer": customer,
				"device": tg_login.device_label(frappe.get_request_header("User-Agent") or ""),
				"last_login": now_datetime(),
				"login_count": cint(doc.login_count) + 1,
			}
		)
		if oferta:
			doc.oferta_rozilik = now_datetime()  # oxirgi rozilik vaqti
		tg_login._save_listed(doc)
	except Exception:
		frappe.log_error(f"Mijoz do'kon ro'yxatiga yozilmadi: {phone}", "Marketplace SMS")


def auth_context(context):
	"""Kirish formasi bor sahifalar uchun Turnstile site key. Saytga faqat telefon raqami + SMS kod bilan kiriladi."""
	context.sms_auth = {"site_key": settings().turnstile_site_key or ""}
	return context.sms_auth


def page_context(context):
	"""Profil sahifalari uchun umumiy: do'kon, sessiyadagi mijoz va uning profili. Qaytaradi: (shop, customer)."""
	from marketplace import storefront

	shop = storefront.get_shop(frappe.form_dict.shop)
	context.shop = shop
	context.base = f"/s/{shop.name}"
	context.catalog_json = {}
	context.asset_version = storefront.asset_version()
	context.noindex = 1  # shaxsiy sahifa — Google'da chiqmaydi
	context.csrf_token = frappe.session.data.csrf_token or ""
	auth_context(context)
	customer = customers.current_customer()
	context.customer = customer
	context.me = profile(customer.customer) if customer else None
	context.active, context.done = [], []
	context.baholanmagan_soni = 0
	context.coin = 0
	if customer:
		from marketplace import orders

		me = context.me
		context.initials = "".join(x[0] for x in (me["first_name"], me["last_name"]) if x).upper()
		context.birth_pretty = getdate(me["birth_date"]).strftime("%d.%m.%Y") if me["birth_date"] else ""
		# Faqat shu do'kondagi buyurtmalar (har do'kon alohida), akkaunt esa hamma do'konga bitta
		context.active, context.done = orders.list_orders_for_customer(customer, shop.name)
		from marketplace import sharh

		context.baholanmagan_soni = len(sharh.baholanmagan(customer.customer, shop.name))
		context.coin = cint(frappe.db.get_value("Sayt Mijozi", {"shop": shop.name, "customer": customer.customer}, "coin"))
	context.active_count = len(context.active)
	return shop, customer
