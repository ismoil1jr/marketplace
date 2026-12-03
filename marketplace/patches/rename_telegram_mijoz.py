import frappe


def execute():
	"""«Telegram Mijoz» -> «Sayt Mijozi»: saytga endi faqat telefon + SMS kod bilan kiriladi, ro'yxat ham shunday nomlansin.
	Yozuvlar, ruxsatlar, ilova fayllar Frappe rename_doc bilan ko'chadi. pre_model_sync: sinxronlashdan OLDIN,
	aks holda bo'sh yangi jadval ochilardi (rename_aloqa_yozuvi kabi)."""
	if frappe.db.exists("DocType", "Telegram Mijoz") and not frappe.db.exists("DocType", "Sayt Mijozi"):
		frappe.rename_doc("DocType", "Telegram Mijoz", "Sayt Mijozi", force=True, show_alert=False)
		frappe.db.commit()
