# Copyright (c) 2026, ismoil and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class SaytMijozi(Document):
	"""Do'kon saytiga kirgan mijoz: telefon (SMS kod bilan tasdiqlangan), ism va qachon, necha marta, qaysi qurilmadan
	kirgani. Kirishda (phone_login._remember) va boshqa do'kondan buyurtmada (tg_login.remember_order) yoziladi,
	eskilari — tg_login.sync_registered. Avval «Telegram Mijoz» edi (patches/rename_telegram_mijoz). Qo'lda yaratilmaydi."""
