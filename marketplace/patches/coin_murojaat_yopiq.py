"""Coin xaridi Murojaati — yozuv: buyurtmasi bor (coin.sotib_ol → Sales Order) bo'lsa «Buyurtma berdi». Ochiq («Yangi»)
qolsa menejer uni buyurtma bilan birga ikki joyda ko'rar, murojaatdan ikkinchi (pullik) buyurtma yaratib qo'yishi mumkin edi.
Buyurtmasiz eski coin murojaatlari (Sales Order paydo bo'lishidan oldingi) — tegilmaydi."""

import frappe


def execute():
	lead = frappe.qb.DocType("Murojaat")
	(
		frappe.qb.update(lead)
		.set(lead.holat, "Buyurtma berdi")
		.where(lead.manba == "Coin")
		.where(lead.holat == "Yangi")
		.where(lead.buyurtma.isnotnull() & (lead.buyurtma != ""))
	).run()
