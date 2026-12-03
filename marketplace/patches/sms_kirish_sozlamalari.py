"""SMS orqali kirish: Sozlamalardagi yangi maydonlarga boshlang'ich qiymatlar (Single doctype'da default o'zi tushmaydi)
va SMSFLY callback manzili. SMSFLY va Turnstile kalitlarini admin Sozlamalarga o'zi kiritadi."""

import frappe

from marketplace.phone_login import DEFAULT_TEXT, LOGIN, PHONE_CHANGE


def execute():
	doc = frappe.get_doc("Marketplace Settings")
	doc.sms_text_login = doc.sms_text_login or DEFAULT_TEXT[LOGIN]
	doc.sms_text_phone = doc.sms_text_phone or DEFAULT_TEXT[PHONE_CHANGE]
	doc.sms_daily_limit = doc.sms_daily_limit or 300
	doc.sms_ip_per_hour = doc.sms_ip_per_hour or 10
	doc.flags.ignore_permissions = True
	doc.save()  # validate: callback maxfiy kaliti va URL
