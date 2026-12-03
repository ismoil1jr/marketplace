"""Cloudflare Turnstile: SMS yuborishdan oldin «robot emasman» tekshiruvi.

Brauzer vidjetdan token oladi, server uni Cloudflare'da tekshiradi. Token bir martalik va 5 daqiqa amal qiladi.
Hujjat: https://developers.cloudflare.com/turnstile/get-started/server-side-validation/
"""

import frappe
import requests
from frappe.utils.password import get_decrypted_password

VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


def verify(token):
	"""Token haqiqiy bo'lsa True. Cloudflare javob bermasa ham False — SMS faqat tekshiruvdan o'tganga ketadi."""
	if not token or len(token) > 2048:
		return False
	secret = get_decrypted_password("Marketplace Settings", "Marketplace Settings", "turnstile_secret_key", raise_exception=False)
	if not secret:
		frappe.log_error("Turnstile Secret Key kiritilmagan", "Marketplace SMS")
		return False
	try:
		data = requests.post(
			VERIFY_URL,
			data={"secret": secret, "response": token, "remoteip": frappe.local.request_ip or ""},
			timeout=8,
		).json()
	except Exception:
		frappe.log_error("Cloudflare Turnstile'ga ulanib bo'lmadi", "Marketplace SMS")
		return False
	return bool(data.get("success"))


def check_secret(secret):
	"""Secret Key to'g'rimi. Soxta token bilan so'raladi: kalit to'g'ri bo'lsa Cloudflare faqat tokenni rad etadi,
	noto'g'ri bo'lsa «invalid-input-secret» deydi. Ulanib bo'lmasa None — tekshirib bo'lmadi."""
	try:
		data = requests.post(VERIFY_URL, data={"secret": secret, "response": "kalit-tekshiruvi"}, timeout=8).json()
	except Exception:
		return None
	return not {"invalid-input-secret", "missing-input-secret"} & set(data.get("error-codes") or [])
