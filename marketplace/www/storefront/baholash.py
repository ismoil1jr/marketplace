import frappe

from marketplace import phone_login, sharh

no_cache = 1


def get_context(context):
	"""Profil → Buyurtmalarni baholash: yetkazilgan, hali baholanmagan tovarlar va mijozning o'z izohlari."""
	shop, customer = phone_login.page_context(context)
	if not customer:
		frappe.local.flags.redirect_location = f"/s/{shop.name}/profil"
		raise frappe.Redirect
	context.baholanmagan = sharh.baholanmagan(customer.customer, shop.name)
	context.sharhlarim = sharh.mening_sharhlarim(customer.customer, shop.name)
	context.tahrir_limit = sharh.TAHRIR_LIMIT
