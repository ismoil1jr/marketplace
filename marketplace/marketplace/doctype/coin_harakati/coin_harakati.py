# Copyright (c) 2026, ismoil and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class CoinHarakati(Document):
	"""Coin hisobining tarixi: faqat qo'shiladi (marketplace.coin.harakat yoki admin o'zgartirishi). Mavjud qator o'zgarmaydi."""

	def validate(self):
		if not self.is_new():
			frappe.throw(_("Coin tarixi yozuvini o‘zgartirib bo‘lmaydi"), frappe.PermissionError)
