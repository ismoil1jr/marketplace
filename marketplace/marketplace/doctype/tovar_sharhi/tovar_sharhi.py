# Copyright (c) 2026, ismoil and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, now_datetime

from marketplace.permissions import is_admin

MAX_LEN = 2000
# Mijoz yozgan maydonlar: do'kon menejeri o'zgartira olmaydi (faqat javob/holat)
MIJOZ_MAYDONLARI = (
	"shop", "item", "customer", "sayt_mijozi", "sales_order", "baho", "matn", "tahrir_soni", "mijoz_ismi",
)


class TovarSharhi(Document):
	"""Mijozning tovarga izohi va bahosi (1..5). Yaratish/tahrirlash — saytdan (API); do'kon faqat javob yozadi
	yoki izohni yashiradi. Reytinglar katalog keshida turadi — o'zgarganda do'kon keshi tozalanadi."""

	def validate(self):
		# doc.flags.mijoz_tahriri = True — faqat mijozning o'z izohini tahrirlash yo'li (sharh.py) o'rnatadi
		if not self.is_new() and not self.flags.mijoz_tahriri and not is_admin(frappe.session.user):
			if any(self.has_value_changed(f) for f in MIJOZ_MAYDONLARI):
				frappe.throw(
					_("Mijoz sharhini o‘zgartirib bo‘lmaydi — faqat javob yozish yoki yashirish mumkin"),
					frappe.PermissionError,
				)
		self.baho = cint(self.baho)
		if not 1 <= self.baho <= 5:
			frappe.throw(_("Baho 1 dan 5 gacha bo‘lishi kerak"))
		self.matn = (self.matn or "").strip()[:MAX_LEN]
		self.javob = (self.javob or "").strip()[:MAX_LEN]
		if self.javob and (self.is_new() or self.has_value_changed("javob")):
			self.javob_bergan = frappe.session.user
			self.javob_vaqti = now_datetime()

	def on_update(self):
		self._clear_cache()

	def on_trash(self):
		self._clear_cache()

	def _clear_cache(self):
		from marketplace import storefront

		storefront.clear_catalog_cache(self)


def on_doctype_update():
	# Tovar sahifasi va «Barcha sharhlar» so'rovlari (do'kon, tovar, holat bo'yicha) butun jadvalni aylanib chiqmasin
	frappe.db.add_index("Tovar Sharhi", ["item", "shop", "holat"], index_name="item_shop_holat")
