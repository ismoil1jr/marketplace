# Copyright (c) 2026, ismoil and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint

from marketplace.permissions import is_admin

# Do'kon sotuvchisi faqat coin'ni o'zgartira oladi (formada boshqa maydonlar read_only, bu — server tomoni)
SOTUVCHI_YOZADIGAN = ("coin",)


class SaytMijozi(Document):
	"""Do'kon saytiga kirgan mijoz: telefon (SMS kod bilan tasdiqlangan), ism va qachon, necha marta, qaysi qurilmadan
	kirgani. Kirishda (phone_login._remember) va boshqa do'kondan buyurtmada (tg_login.remember_order) yoziladi,
	eskilari — tg_login.sync_registered. Avval «Telegram Mijoz» edi (patches/rename_telegram_mijoz). Qo'lda yaratilmaydi.

	Coin: ichki saqlash (flags.coin_ichki) hisobga tegmaydi — bazadagi joriy qiymat qaytariladi. Aks holda coin'ning
	o'zgarishi qo'lda tahrir: manfiy bo'lmasin, tarixga «Admin» qatori yoziladi."""

	def before_insert(self):
		if not self.referal_kod:
			from marketplace import coin

			self.referal_kod = coin.yangi_kod()

	def validate(self):
		self._coin_admin_old = None
		if self.is_new():
			return
		if self.flags.coin_ichki:
			# Eskirgan nusxa bilan saqlashda parallel referal/xarid coin'i o'chib ketmasin
			self.coin = cint(frappe.db.get_value("Sayt Mijozi", self.name, "coin", for_update=True))
		else:
			self._check_fields()
			old = cint(frappe.db.get_value("Sayt Mijozi", self.name, "coin", for_update=True))
			self.coin = cint(self.coin)
			if self.coin != old:
				if self.coin < 0:
					frappe.throw(_("Coin manfiy bo‘lishi mumkin emas"))
				self._coin_admin_old = old

	def _check_fields(self):
		if self.flags.ignore_permissions or is_admin(frappe.session.user):
			return
		before = self.get_doc_before_save()
		if not before:
			return
		for df in self.meta.fields:
			if df.fieldname in SOTUVCHI_YOZADIGAN or df.fieldtype in frappe.model.no_value_fields:
				continue
			# Desk formasi hujjatni JSON'dan quradi: sana/vaqt satr bo'lib keladi, bazadagisi datetime — xom taqqoslash
			# har safar «o'zgardi» deydi. has_value_changed turini keltirib (datetime/int/float, None == "") taqqoslaydi
			if self.has_value_changed(df.fieldname):
				frappe.throw(_("Faqat coin'ni o‘zgartirish mumkin"), frappe.PermissionError)

	def on_update(self):
		old = self._coin_admin_old
		if old is None:
			return
		self._coin_admin_old = None
		frappe.get_doc(
			{
				"doctype": "Coin Harakati",
				"shop": self.shop,
				"sayt_mijozi": self.name,
				"miqdor": self.coin - old,
				"qoldiq": self.coin,
				"turi": "Admin",
				"izoh": f"Admin: {frappe.session.user}",
			}
		).insert(ignore_permissions=True)
