# Copyright (c) 2026, ismoil and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, now_datetime

MAX_LEN = 2000


class TovarSharhi(Document):
	"""Mijozning tovarga izohi va bahosi (1..5). Yaratish/tahrirlash — saytdan (API); do'kon faqat javob yozadi
	yoki izohni yashiradi. Reytinglar katalog keshida turadi — o'zgarganda do'kon keshi tozalanadi."""

	def validate(self):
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
