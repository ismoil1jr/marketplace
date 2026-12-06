import frappe
from frappe import _
from frappe.model.document import Document

from marketplace.permissions import is_admin


class CoinBuyurtma(Document):
	"""Mijozning coin bilan olgan tovari. Yaratish — faqat coin.sotib_ol(); menejer faqat holatni o'zgartiradi.
	Bekor qilinsa coin bir marta qaytadi (Bajarildi'dan keyin ham)."""

	def validate(self):
		before = self.get_doc_before_save()
		if self.is_new() or not before:
			return
		# Menejer faqat holatni o'zgartiradi: aks holda coin'ni oshirib, bekor qilib, ko'p coin olish mumkin edi
		if not is_admin(frappe.session.user):
			for df in self.meta.fields:
				if df.fieldname != "holat" and df.fieldtype not in frappe.model.no_value_fields and self.has_value_changed(df.fieldname):
					frappe.throw(_("Coin buyurtmada faqat holatni o‘zgartirish mumkin"), frappe.PermissionError)
		if before.holat == "Bekor" and self.holat != "Bekor":
			frappe.throw(_("Bekor qilingan buyurtmani qayta ochib bo‘lmaydi"))

	def on_update(self):
		before = self.get_doc_before_save()
		if before and before.holat != "Bekor" and self.holat == "Bekor":
			from marketplace import coin

			coin.harakat(self.sayt_mijozi, self.coin, "Qaytarildi", coin_buyurtma=self.name, izoh=self.tovar_nomi)
