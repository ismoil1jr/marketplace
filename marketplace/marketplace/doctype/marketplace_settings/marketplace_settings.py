# Copyright (c) 2026, ismoil and contributors
# For license information, please see license.txt

import secrets

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_url


class MarketplaceSettings(Document):
	def validate(self):
		# Meta webhook obunasida Meta shu tokenni qaytaradi (sotuv/meta.webhook GET) — o'zi yaratiladi
		if not self.meta_verify_token:
			self.meta_verify_token = secrets.token_urlsafe(24)
		# SMSFLY callback'ida imzo yo'q: URL'dagi maxfiy kalit bilan begona so'rovlar ajratiladi (sms.delivery)
		if not self.sms_callback_secret:
			self.sms_callback_secret = secrets.token_urlsafe(24)
		self.sms_callback_url = get_url(f"/api/method/marketplace.sms.delivery?t={self.sms_callback_secret}")
		self.check_login_keys()

	def check_login_keys(self):
		"""Saytga kirish kalitlari kiritilganda shu zahoti tekshiriladi — noto'g'ri kalit saqlanmaydi.
		2026-12-04: SMSFLY kaliti «key: ...» so'zi bilan saqlanib qolgan, forma indamagan, saytda SMS ketmagan."""
		from marketplace import captcha, sms

		if self.turnstile_site_key:
			self.turnstile_site_key = self.turnstile_site_key.strip()

		key = self.smsfly_api_key
		if key and not self.is_dummy_password(key):
			self.smsfly_api_key = key = key.strip()
			ok = sms.check_key(key)
			if ok is False:
				frappe.throw(
					_("SMSFLY bu kalitni qabul qilmadi. Kabinetdagi API kalitini (36 belgi, masalan 1a2b3c4d-…) boshqa so‘z va bo‘sh joysiz kiriting."),
					title=_("SMSFLY API kaliti"),
				)
			if ok is None:
				frappe.msgprint(_("SMSFLY’ga ulanib bo‘lmadi — kalit tekshirilmadi. Keyinroq yana saqlab ko‘ring."), indicator="orange")

		secret = self.turnstile_secret_key
		if secret and not self.is_dummy_password(secret):
			self.turnstile_secret_key = secret = secret.strip()
			ok = captcha.check_secret(secret)
			if ok is False:
				frappe.throw(
					_("Cloudflare bu Secret Key’ni qabul qilmadi. dash.cloudflare.com → Turnstile → magazinlar.uz’dan «Secret Key»ni nusxalab qo‘ying (Site Key emas)."),
					title=_("Cloudflare Turnstile"),
				)
			if ok is None:
				frappe.msgprint(_("Cloudflare’ga ulanib bo‘lmadi — Secret Key tekshirilmadi."), indicator="orange")
