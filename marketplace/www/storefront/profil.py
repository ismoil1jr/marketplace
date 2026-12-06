import frappe

from marketplace import coin, phone_login, seo, storefront

no_cache = 1


def get_context(context):
	"""Profil (Uzum kabi, parolsiz): kirmagan — telefon + SMS kod bilan kirish; kirgan — telefonda menyu
	(buyurtmalar, shaxsiy ma'lumotlar, maxfiylik, chiqish), noutbukda chapda menyu va o'ngda qisqa ko'rinish.
	Referal havola (?ref=KOD) shu yerga olib keladi: kod eslab qolinadi, kirgandan keyin do'st do'konga o'tadi."""
	coin.remember_ref()
	# Allaqachon kirgan odam referal havolani ochsa — do'konga (buyurtmalar/profilni yuklab o'tirmasdan)
	coin.ref_redirect(storefront.get_shop(frappe.form_dict.shop).name, "profil")
	shop, _customer = phone_login.page_context(context)  # me, initials, active, done, active_count
	# Havola Telegram/Instagram'da yuborilganda ko'rinadigan rasm — do'kon logotipi (katalogdagidek)
	context.og_image = seo.abs_url(shop.logo) if shop.logo else None
