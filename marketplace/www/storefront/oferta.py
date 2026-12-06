import frappe

from marketplace import oferta, seo, storefront

no_cache = 1


def get_context(context):
	"""Do'konning ommaviy oferta sahifasi: /s/<do'kon>/oferta. Kirishda mijoz shu shartlarga rozilik bildiradi."""
	shop = storefront.get_shop(frappe.form_dict.shop)
	context.shop = shop
	context.base = f"/s/{shop.name}"
	context.catalog_json = {}
	context.asset_version = storefront.asset_version()
	context.canonical_url = seo.shop_url(shop.name, "oferta")
	context.csrf_token = frappe.session.data.csrf_token or ""
	context.oferta_html = oferta.oferta_html(shop.name)
