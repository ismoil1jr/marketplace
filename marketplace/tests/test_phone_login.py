import hashlib
import re
from unittest.mock import MagicMock, patch

import frappe
from frappe.tests import UnitTestCase
from frappe.utils import add_days, add_to_date, now_datetime, today

from marketplace import phone_login, sms

PHONE = "+998770000101"
PHONE2 = "+998770000102"

CFG = frappe._dict(
	otp_length=4,
	otp_ttl=120,
	otp_resend_after=20,
	sms_text_login="magazinlar.uz saytiga kirish kodingiz: {code}. Kodni hech kimga bermang.",
	sms_text_phone="magazinlar.uz yangi raqamni tasdiqlash kodingiz: {code}. Kodni hech kimga bermang.",
	sms_daily_limit=300,
	sms_ip_per_hour=10,
	turnstile_site_key="site-key",
	session_days=30,
)


class PhoneLoginCase(UnitTestCase):
	"""SMS orqali kirish: captcha → SMS kod → kod aynan shu raqam va shu so'rov (rid) uchun."""

	def setUp(self):
		self.sent = []  # (telefon, matn) — SMSFLY'ga ketgan SMS'lar
		self.captcha_ok = True
		self._ip = getattr(frappe.local, "request_ip", None)
		frappe.local.request_ip = "10.9.8.7"
		self._cookies = getattr(frappe.local, "cookie_manager", None)
		frappe.local.cookie_manager = MagicMock()
		self.patches = [
			patch("marketplace.phone_login.settings", return_value=CFG),
			patch("marketplace.captcha.verify", side_effect=lambda token: self.captcha_ok and token == "ok"),
			patch("marketplace.sms.send", side_effect=self._fake_send),
			patch("frappe.db.commit"),  # urinishlar sonini saqlash uchun commit — testda rollback buzilmasin
			patch("frappe.get_request_header", return_value="Mozilla/5.0 (iPhone)"),  # testda HTTP so'rov yo'q
			patch.dict(frappe.conf, {"mp_sms_test_code": None}),  # lokal 4444 rejimi testlarga ta'sir qilmasin
		]
		for p in self.patches:
			p.start()

	def tearDown(self):
		for p in self.patches:
			p.stop()
		frappe.local.request_ip = self._ip
		frappe.local.cookie_manager = self._cookies
		frappe.db.rollback()

	def _fake_send(self, phone, text):
		self.sent.append((phone, text))
		return 1000 + len(self.sent)

	def last_code(self):
		return re.search(r"\b(\d{4})\b", self.sent[-1][1]).group(1)

	def age_requests(self, phone, seconds=30):
		"""Qayta yuborish kutishini o'tkazib yuborish: so'rovlarni eskiroq qilamiz."""
		frappe.db.sql(
			"update `tabOTP Request` set creation = %s where phone = %s",
			(add_to_date(now_datetime(), seconds=-seconds), phone),
		)


class TestSendCode(PhoneLoginCase):
	def test_no_sms_without_captcha(self):
		self.captcha_ok = False
		with self.assertRaises(frappe.ValidationError):
			phone_login.send_code(PHONE, captcha="ok")
		self.assertEqual(self.sent, [])
		self.assertFalse(frappe.db.exists("OTP Request", {"phone": PHONE}))

	def test_sms_uses_template_and_4_digit_code(self):
		out = phone_login.send_code("77 000 01 01", captcha="ok")
		self.assertEqual(len(self.sent), 1)
		phone, text = self.sent[0]
		self.assertEqual(phone, PHONE)
		self.assertRegex(text, r"^magazinlar\.uz saytiga kirish kodingiz: \d{4}\. Kodni hech kimga bermang\.$")
		self.assertEqual(out["length"], 4)
		self.assertEqual(out["masked"], "+998 77 *** 01 01")

	def test_request_is_bound_to_browser_token(self):
		out = phone_login.send_code(PHONE, captcha="ok")
		row = frappe.db.get_value(
			"OTP Request", {"phone": PHONE}, ["token_hash", "channel", "purpose", "provider_request_id", "code_hash"], as_dict=True
		)
		self.assertTrue(out["rid"])
		self.assertEqual(row.token_hash, hashlib.sha256(out["rid"].encode()).hexdigest())
		self.assertEqual(row.channel, "SMS")
		self.assertEqual(row.purpose, "Kirish")
		self.assertEqual(row.provider_request_id, "1001")
		self.assertNotIn(self.last_code(), row.code_hash)  # bazada kodning o'zi yo'q

	def test_fourth_sms_in_a_minute_refused(self):
		# Chiqib-kirib qayta so'raganlar: bitta raqamga 1 daqiqada ko'pi bilan 3 ta SMS
		for _ in range(3):
			phone_login.send_code(PHONE, captcha="ok")
		with self.assertRaisesRegex(frappe.ValidationError, "1 daqiqada"):
			phone_login.send_code(PHONE, captcha="ok")
		self.assertEqual(len(self.sent), 3)
		self.age_requests(PHONE, seconds=61)
		phone_login.send_code(PHONE, captcha="ok")  # daqiqa o'tdi — yana mumkin
		self.assertEqual(len(self.sent), 4)

	def test_new_code_cancels_old_one(self):
		first = phone_login.send_code(PHONE, captcha="ok")
		old_code = self.last_code()
		self.age_requests(PHONE)
		phone_login.send_code(PHONE, captcha="ok")
		with self.assertRaises(frappe.ValidationError):
			phone_login.verify(PHONE, old_code, first["rid"])

	def test_ip_hourly_limit(self):
		CFG.sms_ip_per_hour = 2
		try:
			phone_login.send_code(PHONE, captcha="ok")
			phone_login.send_code(PHONE2, captcha="ok")
			with self.assertRaises(frappe.ValidationError):
				phone_login.send_code("+998770000103", captcha="ok")
		finally:
			CFG.sms_ip_per_hour = 10
		self.assertEqual(len(self.sent), 2)

	def test_phone_daily_limit(self):
		# 4 xonali kodni taxmin qilib bo'lmasin: bitta raqamga sutkasiga cheklangan son kod
		for _ in range(phone_login.MAX_PER_PHONE_DAY):
			phone_login.send_code(PHONE, captcha="ok")
			frappe.db.sql(  # soatlik va qayta yuborish chegaralarini o'tkazib, sutkalikni tekshiramiz
				"update `tabOTP Request` set creation = %s where phone = %s",
				(add_to_date(now_datetime(), hours=-2), PHONE),
			)
		with self.assertRaises(frappe.ValidationError):
			phone_login.send_code(PHONE, captcha="ok")
		self.assertEqual(len(self.sent), phone_login.MAX_PER_PHONE_DAY)

	def test_daily_limit(self):
		# Bugun bazada allaqachon SMS so'rovlari bo'lishi mumkin — chegara «yana bitta»
		CFG.sms_daily_limit = frappe.db.count("OTP Request", {"channel": "SMS", "creation": [">=", today()]}) + 1
		try:
			phone_login.send_code(PHONE, captcha="ok")
			frappe.local.request_ip = "10.9.8.8"
			with self.assertRaises(frappe.ValidationError):
				phone_login.send_code(PHONE2, captcha="ok")
		finally:
			CFG.sms_daily_limit = 300
		self.assertEqual(len(self.sent), 1)

	def test_4_digits_and_60s_resend_timer_whatever_old_settings(self):
		# Eski Telegram sozlamalari (otp_length, otp_resend_after) SMS kirishga ta'sir qilmaydi:
		# kod doim 4 xonali, «Kodni qayta yuborish» tugmasi 60 soniya sanaydi
		CFG.otp_length, CFG.otp_resend_after = 6, 20
		try:
			out = phone_login.send_code(PHONE, captcha="ok")
		finally:
			CFG.otp_length, CFG.otp_resend_after = 4, 20
		self.assertEqual(out["length"], 4)
		self.assertEqual(out["resend_after"], 60)
		self.assertRegex(self.sent[-1][1], r"kodingiz: \d{4}\.")

	def test_sms_failure_shows_message_and_no_valid_code(self):
		with patch("marketplace.sms.send", side_effect=sms.SmsError("SEND_FAILED")):
			with self.assertRaises(frappe.ValidationError):
				phone_login.send_code(PHONE, captcha="ok")


class TestVerify(PhoneLoginCase):
	def test_right_code_right_token(self):
		out = phone_login.send_code(PHONE, captcha="ok")
		phone_login.verify(PHONE, self.last_code(), out["rid"])
		self.assertEqual(frappe.db.get_value("OTP Request", {"phone": PHONE}, "used"), 1)

	def test_code_works_once(self):
		out = phone_login.send_code(PHONE, captcha="ok")
		code = self.last_code()
		phone_login.verify(PHONE, code, out["rid"])
		with self.assertRaises(frappe.ValidationError):
			phone_login.verify(PHONE, code, out["rid"])

	def test_right_code_other_token_fails(self):
		phone_login.send_code(PHONE, captcha="ok")
		with self.assertRaises(frappe.ValidationError):
			phone_login.verify(PHONE, self.last_code(), "boshqa-brauzer")

	def test_token_of_other_phone_fails(self):
		out = phone_login.send_code(PHONE, captcha="ok")
		with self.assertRaises(frappe.ValidationError):
			phone_login.verify(PHONE2, self.last_code(), out["rid"])

	def test_wrong_code_limited_attempts(self):
		out = phone_login.send_code(PHONE, captcha="ok")
		right = self.last_code()
		wrong = "0000" if right != "0000" else "1111"
		for _ in range(5):
			with self.assertRaises(frappe.ValidationError):
				phone_login.verify(PHONE, wrong, out["rid"])
		with self.assertRaises(frappe.ValidationError):  # 5 ta xatodan keyin to'g'ri kod ham o'tmaydi
			phone_login.verify(PHONE, right, out["rid"])

	def test_old_code_after_resend_says_wrong_or_expired(self):
		phone_login.send_code(PHONE, captcha="ok")
		old_code = self.last_code()
		self.age_requests(PHONE)
		new = phone_login.send_code(PHONE, captcha="ok")
		if self.last_code() == old_code:
			self.skipTest("tasodifan bir xil kod chiqdi")
		with self.assertRaisesRegex(frappe.ValidationError, "noto‘g‘ri yoki muddati o‘tgan"):
			phone_login.verify(PHONE, old_code, new["rid"])

	def test_expired_code_fails(self):
		out = phone_login.send_code(PHONE, captcha="ok")
		frappe.db.set_value("OTP Request", {"phone": PHONE}, "expires_at", add_to_date(now_datetime(), seconds=-1))
		with self.assertRaises(frappe.ValidationError):
			phone_login.verify(PHONE, self.last_code(), out["rid"])

	def test_phone_change_code_not_for_login(self):
		customer = make_customer(PHONE, "Ali Valiyev")
		out = phone_login.send_code(PHONE2, captcha="ok", purpose=phone_login.PHONE_CHANGE, customer=customer)
		with self.assertRaises(frappe.ValidationError):
			phone_login.login(PHONE2, self.last_code(), out["rid"])


class TestLogin(PhoneLoginCase):
	def test_new_customer_must_give_name(self):
		out = phone_login.send_code(PHONE, captcha="ok")
		me = phone_login.login(PHONE, self.last_code(), out["rid"], shop=None)
		self.assertTrue(me["need_name"])
		self.assertEqual(frappe.db.get_value("Customer", {"mp_phone": PHONE}, "customer_name"), PHONE)
		self.assertTrue(frappe.db.exists("Customer Session", {"phone": PHONE}))
		frappe.local.cookie_manager.set_cookie.assert_called_once()

	def test_existing_customer_keeps_name_and_orders(self):
		customer = make_customer(PHONE, "Ali Valiyev")
		out = phone_login.send_code(PHONE, captcha="ok")
		me = phone_login.login(PHONE, self.last_code(), out["rid"], shop=None)
		self.assertFalse(me["need_name"])
		self.assertEqual(me["name"], "Ali Valiyev")
		self.assertEqual(frappe.db.count("Customer", {"mp_phone": PHONE}), 1)
		self.assertEqual(frappe.db.get_value("Customer Session", {"phone": PHONE}, "customer"), customer)

	def test_login_is_listed_in_shop_site_customers(self):
		# Admin/sotuvchi panelidagi «Sayt mijozlari» (avval «Telegram mijozlar»): SMS bilan kirganlar shu yerda
		shop = frappe.get_all("Shop", pluck="name", limit=1)
		if not shop:
			self.skipTest("bazada do'kon yo'q")
		out = phone_login.send_code(PHONE, captcha="ok")
		phone_login.login(PHONE, self.last_code(), out["rid"], shop=shop[0])
		row = frappe.db.get_value("Sayt Mijozi", {"shop": shop[0], "phone": PHONE}, ["login_count", "customer", "device"], as_dict=True)
		self.assertEqual(row.login_count, 1)
		self.assertEqual(row.customer, frappe.db.get_value("Customer", {"mp_phone": PHONE}))
		self.assertTrue(row.device)


class TestProfile(PhoneLoginCase):
	def test_save_profile(self):
		customer = make_customer(PHONE, PHONE)
		phone_login.save_profile(customer, " Ali ", "Valiyev", "1995-04-12", "Erkak")
		c = frappe.db.get_value(
			"Customer", customer, ["customer_name", "mp_first_name", "mp_last_name", "mp_birth_date", "gender"], as_dict=True
		)
		self.assertEqual(c.customer_name, "Ali Valiyev")
		self.assertEqual((c.mp_first_name, c.mp_last_name), ("Ali", "Valiyev"))
		self.assertEqual(str(c.mp_birth_date), "1995-04-12")
		self.assertEqual(c.gender, "Male")
		self.assertFalse(phone_login.need_name(customer))
		p = phone_login.profile(customer)
		self.assertEqual(p["gender"], "Erkak")

	def test_name_required(self):
		customer = make_customer(PHONE, PHONE)
		with self.assertRaises(frappe.ValidationError):
			phone_login.save_profile(customer, "  ", "Valiyev")
		with self.assertRaises(frappe.ValidationError):
			phone_login.save_profile(customer, "Ali", "")

	def test_birth_date_not_in_future(self):
		customer = make_customer(PHONE, PHONE)
		with self.assertRaises(frappe.ValidationError):
			phone_login.save_profile(customer, "Ali", "Valiyev", add_days(today(), 1))

	def test_profile_splits_old_telegram_name(self):
		customer = make_customer(PHONE, "Ali Valiyev Akbarovich")
		p = phone_login.profile(customer)
		self.assertEqual((p["first_name"], p["last_name"]), ("Ali", "Valiyev Akbarovich"))


class TestChangePhone(PhoneLoginCase):
	def test_change_phone_with_code(self):
		customer = make_customer(PHONE, "Ali Valiyev")
		make_session(customer, PHONE)
		out = phone_login.send_code(PHONE2, captcha="ok", purpose=phone_login.PHONE_CHANGE, customer=customer)
		self.assertIn("yangi raqamni tasdiqlash", self.sent[-1][1])
		phone_login.change_phone(customer, PHONE2, self.last_code(), out["rid"])
		self.assertEqual(frappe.db.get_value("Customer", customer, "mp_phone"), PHONE2)
		self.assertEqual(frappe.db.get_value("Customer Session", {"customer": customer}, "phone"), PHONE2)

	def test_number_of_other_account_refused(self):
		customer = make_customer(PHONE, "Ali Valiyev")
		make_customer(PHONE2, "Vali Aliyev")
		with self.assertRaises(frappe.ValidationError):
			phone_login.send_code(PHONE2, captcha="ok", purpose=phone_login.PHONE_CHANGE, customer=customer)
		self.assertEqual(self.sent, [])

	def test_code_of_other_customer_fails(self):
		customer = make_customer(PHONE, "Ali Valiyev")
		other = make_customer("+998770000109", "Vali Aliyev")
		out = phone_login.send_code(PHONE2, captcha="ok", purpose=phone_login.PHONE_CHANGE, customer=customer)
		with self.assertRaises(frappe.ValidationError):
			phone_login.change_phone(other, PHONE2, self.last_code(), out["rid"])


class TestLocalTestCode(PhoneLoginCase):
	"""Lokal sinov: developer_mode=1 va mp_sms_test_code=4444 (site_config) — SMS ketmaydi, kod doim 4444."""

	def test_local_code_4444_and_no_sms(self):
		with patch.dict(frappe.conf, {"developer_mode": 1, "mp_sms_test_code": "4444"}):
			out = phone_login.send_code(PHONE, captcha="ok")
			self.assertEqual(self.sent, [])
			phone_login.verify(PHONE, "4444", out["rid"])

	def test_local_code_still_needs_captcha(self):
		self.captcha_ok = False
		with patch.dict(frappe.conf, {"developer_mode": 1, "mp_sms_test_code": "4444"}):
			with self.assertRaises(frappe.ValidationError):
				phone_login.send_code(PHONE, captcha="ok")

	def test_ignored_without_developer_mode(self):
		# Prod'da developer_mode yo'q — site_config'ga 4444 yozilsa ham haqiqiy SMS va tasodifiy kod
		with patch.dict(frappe.conf, {"developer_mode": 0, "mp_sms_test_code": "4444"}):
			phone_login.send_code(PHONE, captcha="ok")
		self.assertEqual(len(self.sent), 1)

	def test_enabled_without_smsfly_key_locally(self):
		cfg = frappe._dict(turnstile_site_key="site")
		with patch("marketplace.phone_login.settings", return_value=cfg), \
			patch("marketplace.phone_login.secret", side_effect=lambda f: "" if f == "smsfly_api_key" else "x"), \
			patch.dict(frappe.conf, {"developer_mode": 1, "mp_sms_test_code": "4444"}):
			self.assertTrue(phone_login.enabled())


class TestEnabled(UnitTestCase):
	def setUp(self):
		# Lokal site_config'dagi 4444 rejimi bu testlarga ta'sir qilmasin
		self._conf = patch.dict(frappe.conf, {"mp_sms_test_code": None})
		self._conf.start()
		self.addCleanup(self._conf.stop)

	def test_needs_all_keys_not_provider(self):
		# OTP provayderi tanlovi endi kerak emas: SMSFLY + Turnstile kalitlari kiritilsa — SMS ishlaydi
		cfg = frappe._dict(otp_provider="Telegram Bot", turnstile_site_key="site")
		with patch("marketplace.phone_login.settings", return_value=cfg), \
			patch("marketplace.phone_login.secret", side_effect=lambda f: "x"):
			self.assertTrue(phone_login.enabled())
		with patch("marketplace.phone_login.settings", return_value=cfg), \
			patch("marketplace.phone_login.secret", side_effect=lambda f: "" if f == "smsfly_api_key" else "x"):
			self.assertFalse(phone_login.enabled())
		with patch("marketplace.phone_login.settings", return_value=frappe._dict(cfg, turnstile_site_key="")), \
			patch("marketplace.phone_login.secret", side_effect=lambda f: "x"):
			self.assertFalse(phone_login.enabled())

	def test_login_form_is_always_phone_sms(self):
		# Kalitlar hali kiritilmagan bo'lsa ham saytda faqat telefon + SMS formasi (Telegram yo'q)
		cfg = frappe._dict(turnstile_site_key="")
		with patch("marketplace.phone_login.settings", return_value=cfg), \
			patch("marketplace.phone_login.secret", side_effect=lambda f: ""):
			ctx = frappe._dict()
			phone_login.auth_context(ctx)
		self.assertEqual(ctx.sms_auth, {"site_key": ""})

	def test_no_telegram_login_endpoint(self):
		from marketplace import api

		self.assertFalse(hasattr(api, "telegram_login"))
		self.assertFalse(hasattr(api, "telegram_login_status"))


class TestSmsfly(UnitTestCase):
	def _resp(self, body):
		r = MagicMock()
		r.json.return_value = body
		return r

	def test_send_ok(self):
		with patch("marketplace.sms.api_key", return_value="KEY"), \
			patch("requests.post", return_value=self._resp({"success": True, "reason": "MESSAGE_SENT", "resultCode": 0, "smsLogId": 77})) as post:
			self.assertEqual(sms.send("+998770000101", "matn"), 77)
		kwargs = post.call_args.kwargs
		self.assertEqual(kwargs["headers"]["X-API-Key"], "KEY")
		self.assertEqual(kwargs["json"], {"phone": "998770000101", "message": "matn"})

	def test_send_error_raises(self):
		with patch("marketplace.sms.api_key", return_value="KEY"), \
			patch("requests.post", return_value=self._resp({"success": False, "reason": "TEMPLATE_MISMATCH", "resultCode": -2})), \
			patch("frappe.log_error"):
			with self.assertRaises(sms.SmsError):
				sms.send("+998770000101", "matn")

	def test_delivery_callback_needs_secret(self):
		frappe.get_doc({"doctype": "OTP Request", "phone": PHONE, "channel": "SMS", "provider_request_id": "4242",
		                "expires_at": now_datetime()}).insert(ignore_permissions=True)
		try:
			with patch("marketplace.sms.callback_secret", return_value="S3CRET"):
				self.assertFalse(sms.apply_delivery("wrong", {"smsLogId": 4242, "fallbackDeliveryStatus": "DELIVRD"}))
				self.assertTrue(sms.apply_delivery("S3CRET", {"smsLogId": 4242, "fallbackDeliveryStatus": "DELIVRD"}))
			self.assertEqual(frappe.db.get_value("OTP Request", {"provider_request_id": "4242"}, "delivery_status"), "DELIVRD")
		finally:
			frappe.db.rollback()


def make_customer(phone, name):
	doc = frappe.get_doc(
		{
			"doctype": "Customer",
			"customer_name": name,
			"customer_type": "Individual",
			"customer_group": frappe.db.get_single_value("Selling Settings", "customer_group") or "Individual",
			"territory": frappe.db.get_single_value("Selling Settings", "territory") or "Uzbekistan",
			"mp_phone": phone,
		}
	).insert(ignore_permissions=True)
	return doc.name


def make_session(customer, phone):
	frappe.get_doc(
		{
			"doctype": "Customer Session",
			"customer": customer,
			"phone": phone,
			"token_hash": hashlib.sha256(phone.encode()).hexdigest(),
			"expires_at": add_days(now_datetime(), 1),
		}
	).insert(ignore_permissions=True)
