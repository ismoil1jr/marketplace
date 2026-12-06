from urllib.parse import quote

import frappe

from marketplace import coin, customers, seo, sharh, storefront

no_cache = 1

SAHIFA = 20
TARTIB_NOMI = (("yangi", "Eng yangi"), ("yuqori", "Eng yuqori baho"), ("past", "Eng past baho"))


def get_context(context):
	"""Bir tovarning barcha sharhlari: /s/<do'kon>/sharhlar/<tovar>?baho=5&tartib=yuqori|past|yangi.
	Filtr va tartib havolada — qayta yuklash, orqaga va ulashish ishlaydi. Yaroqsiz qiymat — standart."""
	coin.remember_ref()
	shop = storefront.get_shop(frappe.form_dict.shop)
	product = storefront.get_product(shop, frappe.form_dict.item)  # boshqa do'kon/yo'q tovar — 404
	baho, tartib = sharh.normallash(frappe.form_dict.get("baho"), frappe.form_dict.get("tartib"))
	data = sharh.tovar_sharhlari(shop.name, product.code, 0, SAHIFA, baho, tartib)

	base = f"/s/{shop.name}"
	code_q = quote(product.code, safe="")
	page = f"{base}/sharhlar/{code_q}"

	def href(b, t):
		q = "&".join(x for x in ((f"baho={b}" if b else ""), (f"tartib={t}" if t != "yangi" else "")) if x)
		return f"{page}?{q}" if q else page

	context.shop = shop
	context.base = base
	context.product = product
	context.code_q = code_q
	context.sharh = data
	context.baho = baho
	context.tartib = tartib
	context.sahifa_hajmi = SAHIFA
	context.customer = customers.current_customer()
	context.catalog_json = {}
	context.chips = [
		{"label": "Hammasi", "baho": None, "soni": data["soni"], "href": href(None, tartib), "active": baho is None}
	] + [
		{"label": f"{n} ★", "baho": n, "soni": data["taqsimot"][n], "href": href(n, tartib), "active": baho == n}
		for n in (5, 4, 3, 2, 1)
	]
	context.bar_href = {n: href(n, tartib) for n in (5, 4, 3, 2, 1)}
	context.tartiblar = [{"value": v, "label": label} for v, label in TARTIB_NOMI]
	context.clear_href = href(None, tartib)

	# Google: asl sahifa — so'rovsiz; filtr/tartib variantlari noindex,follow
	url = seo.shop_url(shop.name, "sharhlar", code_q)
	context.canonical_url = url
	context.noindex = 1 if (baho or tartib != "yangi") else 0
	context.title_text = f"{product.name} — sharhlar"
	context.meta_description = seo.meta_text(
		f"{product.name} haqida mijozlar sharhlari" + (f": {data['ortacha']} / 5, {data['soni']} ta sharh" if data["soni"] else ""),
		f"{shop.shop_name} do‘koni",
	)
	context.og_image = seo.abs_url(product.images[0] if product.images else (product.thumb or shop.logo))
	context.ld_json = seo.jsonld(
		seo.breadcrumbs(
			("magazinlar.uz", seo.abs_url("/")),
			(shop.shop_name, seo.shop_url(shop.name)),
			(product.name, seo.shop_url(shop.name, "p", quote(product.code, safe=""))),
			("Sharhlar", url),
		)
	)
	context.asset_version = storefront.asset_version()
	context.csrf_token = frappe.session.data.csrf_token or ""
