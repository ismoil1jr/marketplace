import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint


class CoinTovar(Document):
	"""Do'konning coin bilan olinadigan tovari. Nomi/tavsifi oddiy matn sifatida saqlanadi (saytda escape qilib ko'rsatiladi).
	Har biri — o'z ombor tovari (coin_ombor.ensure_item): qoldiq va «Kirim qilish» formaning «Ombor» bo'limida."""

	def validate(self):
		if not self.shop:
			frappe.throw(_("Do‘konni tanlang"))
		self.coin = cint(self.coin)
		if self.coin <= 0:
			frappe.throw(_("Narxi 0 dan katta bo‘lishi kerak"))

	def on_update(self):
		from marketplace.coin_ombor import ensure_item

		ensure_item(self)

	def on_trash(self):
		from marketplace.coin_ombor import on_trash

		on_trash(self)
