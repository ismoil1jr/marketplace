"""SMSFLY (https://api.smsfly.uz, REST API v1.4): SMS yuborish va yetkazilgani haqida xabar (callback).

  yuborish: POST /send  {phone: "998XXXXXXXXX", message}  sarlavhada X-API-Key
            javob: {success, reason, resultCode: 0, smsLogId}
  holat:    SMSFLY kabinetida bitta callback URL qo'yiladi — operator hisobotini o'zi POST qiladi.
            Callback'da imzo yo'q, shuning uchun URL'da maxfiy kalit (?t=...) bor: begona so'rov holatni o'zgartirmaydi.
"""

import hmac

import frappe
import requests
from frappe.utils.password import get_decrypted_password

DEFAULT_URL = "https://api.smsfly.uz"


class SmsError(Exception):
	pass


def api_key():
	return get_decrypted_password("Marketplace Settings", "Marketplace Settings", "smsfly_api_key", raise_exception=False)


def base_url():
	# Faqat lokal sinov uchun site_config'da almashtirsa bo'ladi (soxta SMSFLY serveri); saytda doim haqiqiy manzil
	return (frappe.conf.get("smsfly_base_url") or DEFAULT_URL).rstrip("/")


def send(phone, text):
	"""phone: +998XXXXXXXXX. Qaytaradi: smsLogId. Yuborilmasa SmsError (sababi Error Log'da)."""
	key = api_key()
	if not key:
		frappe.log_error("SMSFLY API kaliti kiritilmagan", "Marketplace SMS")
		raise SmsError("NO_KEY")
	try:
		data = requests.post(
			f"{base_url()}/send",
			headers={"X-API-Key": key, "Accept": "application/json"},
			json={"phone": phone.lstrip("+"), "message": text},
			timeout=10,
		).json()
	except Exception:
		frappe.log_error("SMSFLY'ga ulanib bo'lmadi", "Marketplace SMS")
		raise SmsError("NETWORK")
	if not data.get("success") or data.get("resultCode") != 0:
		reason = data.get("reason") or "UNKNOWN"
		frappe.log_error(f"SMSFLY xatosi: {reason} (resultCode {data.get('resultCode')})", "Marketplace SMS")
		raise SmsError(reason)
	return data.get("smsLogId")


def check_key(key):
	"""SMSFLY shu kalitni qabul qiladimi (POST /check-key, SMS ketmaydi). Ulanib bo'lmasa None — tekshirib bo'lmadi."""
	try:
		data = requests.post(
			f"{base_url()}/check-key",
			headers={"X-API-Key": key, "Accept": "application/json"},
			json={"key": key},
			timeout=10,
		).json()
	except Exception:
		return None
	return bool(data.get("success")) and data.get("resultCode") == 0


def callback_secret():
	return frappe.db.get_single_value("Marketplace Settings", "sms_callback_secret")


def apply_delivery(token, body):
	"""Operator hisobotini OTP so'roviga yozadi. Kalit noto'g'ri bo'lsa False."""
	secret = callback_secret()
	if not secret or not hmac.compare_digest(str(token or ""), secret):
		return False
	log_id = body.get("smsLogId")
	status = body.get("fallbackDeliveryStatus") or body.get("deliveryStatus") or body.get("status")
	if log_id is not None and status:
		frappe.db.set_value(
			"OTP Request", {"provider_request_id": str(log_id)}, "delivery_status", str(status)[:20], update_modified=False
		)
	return True


@frappe.whitelist(allow_guest=True, methods=["POST"])
def delivery(t=None):
	"""SMSFLY callback: /api/method/marketplace.sms.delivery?t=<kalit>. Javob 200 bo'lishi kifoya."""
	body = frappe.request.get_json(silent=True) or {}
	if not apply_delivery(t, body):
		frappe.local.response.http_status_code = 403
		return "forbidden"
	return "ok"
