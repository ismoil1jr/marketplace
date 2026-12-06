import frappe

from marketplace import coin, phone_login

no_cache = 1


def get_context(context):
	"""Profil → Coin: balans, referal havola, coin bilan olinadigan tovarlar va tarix. Kirmagan mijoz — Profil sahifasiga."""
	shop, customer = phone_login.page_context(context)
	if not customer:
		frappe.local.flags.redirect_location = f"/s/{shop.name}/profil"
		raise frappe.Redirect
	context.sahifa = coin.sahifa(customer.customer, shop.name)
	context.coin = context.sahifa["qoldiq"]
	context.referal_coin = coin.REFERAL_COIN
