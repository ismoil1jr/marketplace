import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from marketplace.permissions import is_admin


class CoinBuyurtma(Document):
	"""Mijozning coin bilan olgan tovari. Yaratish — faqat coin.sotib_ol(); menejer faqat holatni o'zgartiradi.
	Har biriga buyurtma (Sales Order, «Coin bilan olingan») bog'langan: biri bekor bo'lsa ikkinchisi ham bekor bo'ladi,
	buyurtma topshirilsa bu «Bajarildi» bo'ladi, yetkazish bekor qilinsa — yana «Yangi» (orders.coin_order_sync); buyurtma
	bog'langan bo'lsa, «Bajarildi» qo'lda qo'yilmaydi va olib tashlanmaydi (admin bundan mustasno). Coin bir marta qaytadi.
	Topshirilgan sovg'ani (buyurtma yetkazilgan) bekor qilish — faqat admin."""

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
		# «Bajarildi» — buyurtmaning yetkazilishi (Delivery Note) natijasi: qo'lda qo'yilsa, buyurtma yetkazilmagan bo'lib
		# qolar (ombor va kuryer ro'yxati), keyin esa do'kon xodimi uni bekor qila olmas edi
		if (
			self.sales_order
			and "Bajarildi" in (before.holat, self.holat)
			and before.holat != self.holat
			and self.holat != "Bekor"
			and not self.flags.from_sales_order
			and not is_admin(frappe.session.user)
		):
			frappe.throw(
				_("Holat buyurtma yetkazilganda avtomatik o‘zgaradi: buyurtmani ({0}) «Mijozga topshirildi» qiling").format(
					self.sales_order
				),
				title=_("Holat"),
			)
		if before.holat != "Bekor" and self.holat == "Bekor":
			self._validate_cancel(before)

	def _validate_cancel(self, before):
		so = (
			frappe.db.get_value("Sales Order", self.sales_order, ["name", "docstatus", "status", "per_delivered"], as_dict=True)
			if self.sales_order
			else None
		)
		# Topshirilganmi — bog'langan buyurtmaning o'zidan (yetkazish foizi); buyurtmasiz eski yozuvda — holatdan
		delivered = bool(so.docstatus == 1 and flt(so.per_delivered) >= 100) if so else before.holat == "Bajarildi"
		# Sovg'a mijozga berilgan — coin'ni qaytarish (bekor qilish) faqat platforma admini qarori
		if delivered and not is_admin(frappe.session.user):
			frappe.throw(
				_("Sovg‘a mijozga topshirilgan — uni bekor qilib, coin’ni qaytarishni faqat administrator qila oladi"),
				frappe.PermissionError,
			)
		# ERPNext yopilgan (Closed) buyurtmani bekor qildirmaydi: avval uni qayta ochish kerak
		if so and so.docstatus == 1 and so.status == "Closed" and not flt(so.per_delivered):
			frappe.throw(
				_("Buyurtma {0} yopilgan (Closed). Coin buyurtmani bekor qilish uchun avval buyurtmani qayta oching "
				  "(buyurtma formasida «Status» → «Re-open»).").format(so.name),
				title=_("Buyurtma yopilgan"),
			)

	def on_update(self):
		before = self.get_doc_before_save()
		if before and before.holat != "Bekor" and self.holat == "Bekor":
			from marketplace import coin

			# Qaysi tomondan bekor qilinmasin (shu forma, buyurtma, to'lov qaytarilishi) — coin faqat bir marta qaytadi
			if not frappe.db.exists("Coin Harakati", {"coin_buyurtma": self.name, "turi": "Qaytarildi"}):
				coin.harakat(self.sayt_mijozi, self.coin, "Qaytarildi", coin_buyurtma=self.name, izoh=self.tovar_nomi)
			if not self.flags.from_sales_order:
				self._cancel_sales_order()

	def _cancel_sales_order(self):
		"""Desk'da Coin Buyurtma bekor qilindi — buyurtma ham bekor. Topshirilgan bo'lsa ERPNext bekor qildirmaydi:
		to'lov holati «Bekor» bo'ladi (upakovka va kuryer ro'yxatidan chiqadi)."""
		if not self.sales_order:
			return
		so = frappe.get_doc("Sales Order", self.sales_order)
		if so.docstatus != 1:
			return
		from marketplace.orders import as_system

		so.flags.from_coin_buyurtma = True  # orders.coin_order_sync bu yerga qaytib kelmasin
		if so.payment_status != "Bekor":
			so.db_set("payment_status", "Bekor")
		so.add_comment("Info", _("Coin buyurtma {0} bekor qilindi — buyurtma ham bekor, coin mijozga qaytdi").format(self.name))
		if not flt(so.per_delivered):
			with as_system():
				so.flags.ignore_permissions = True
				so.cancel()
