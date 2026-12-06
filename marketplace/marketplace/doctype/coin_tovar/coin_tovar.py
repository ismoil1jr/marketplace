import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint


class CoinTovar(Document):
	"""Do'konning coin bilan olinadigan tovari. Nomi/tavsifi oddiy matn sifatida saqlanadi (saytda escape qilib ko'rsatiladi)."""

	def validate(self):
		if not self.shop:
			frappe.throw(_("Do‘kon tanlanmagan"))
		self.coin = cint(self.coin)
		if self.coin <= 0:
			frappe.throw(_("Narxi 0 dan katta bo‘lishi kerak"))
