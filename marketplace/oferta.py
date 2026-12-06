"""Do'konning ommaviy oferta matni: sotuvchi o'zi yozgan bo'lsa shu, bo'lmasa standart shablon."""

import frappe
from frappe.utils import flt, strip_html


def oferta_html(shop):
	row = frappe.db.get_value("Shop", shop, ["shop_name", "legal_name", "stir", "phone", "oferta_matni", "qaytarish_komissiya"], as_dict=True)
	if row.oferta_matni and strip_html(row.oferta_matni).strip():
		return row.oferta_matni
	komissiya = flt(row.qaytarish_komissiya)
	ctx = {
		"seller": row.legal_name or row.shop_name,
		"stir": row.stir,
		"phone": row.phone,
		"komissiya": f"{komissiya:g}",
		"has_komissiya": komissiya > 0,
		"site": frappe.utils.get_url(),
		"base": f"/s/{shop}",
	}
	return frappe.render_template("marketplace/templates/storefront/oferta_default.html", ctx)
