import frappe
from frappe.utils import nowdate

from marketplace import phone_login

no_cache = 1


def get_context(context):
	"""Profil → Shaxsiy ma'lumotlar: ism, familiya, telefon (SMS bilan almashtiriladi), tug'ilgan kun, jins."""
	shop, customer = phone_login.page_context(context)
	if not customer:
		# Kirmagan mijoz — Profil sahifasidagi kirish formasiga
		frappe.local.flags.redirect_location = f"/s/{shop.name}/profil"
		raise frappe.Redirect
	context.today = nowdate()
