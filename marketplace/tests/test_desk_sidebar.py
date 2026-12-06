"""Desk yon paneli: «Dokon» (va Sotuv/Marketplace) paneli hech bir foydalanuvchida bo'sh qolmasin.

Sabab (tuzatilgan xato): admin uchun extend_bootinfo module_sidebars'dan «Dokon»ni o'chirgan, lekin canonical_shell /
entity_module / home_shell hamon «Dokon»ga ishora qilgan — Coin Tovar, Tovarlar va h.k. ochilganda yon panel
«Dokon» sarlavhasi va «No Sidebar Items» bilan bo'sh chiqqan.
"""

import frappe
from frappe.tests import UnitTestCase

from marketplace.seller_desk import extend_bootinfo

DOKON_LABELS = {
	"Tovarlar", "Ombor", "Buyurtmalar", "Coin tovarlari", "Coin buyurtmalari", "Coin tarixi", "Referal hisobot",
	"Kategoriyalar", "Do'kon sozlamalari",
}


def boot_for(user):
	"""Desk shu foydalanuvchi uchun oladigan boot (frappe.sessions.get oqimi: get_bootinfo + extend_bootinfo)."""
	from frappe.boot import get_bootinfo

	frappe.set_user(user)
	frappe.local.session.data = frappe._dict(frappe.local.session.get("data") or {})
	bootinfo = get_bootinfo()
	extend_bootinfo(bootinfo)
	return bootinfo


def labels(sidebar):
	return {i.get("label") for i in sidebar["items"]}


class DeskSidebarCase(UnitTestCase):
	def tearDown(self):
		frappe.set_user("Administrator")

	def assert_shells_resolve(self, bootinfo, user):
		"""Boot ishora qilgan har bir shell module_sidebars'da bo'lishi va elementlari bo'lishi shart."""
		sidebars = bootinfo.module_sidebars
		targets = {bootinfo.home_shell}
		for by_name in (bootinfo.canonical_shell or {}).values():
			targets.update(by_name.values())
		targets.update((bootinfo.entity_module or {}).values())
		targets.discard(None)
		for shell in targets:
			self.assertIn(shell, sidebars, f"{user}: boot «{shell}» yon panelga ishora qiladi, lekin u module_sidebars'da yo'q")
			self.assertTrue(sidebars[shell]["items"], f"{user}: «{shell}» yon paneli bo'sh")

	def test_administrator_dokon_sidebar_has_items(self):
		bootinfo = boot_for("Administrator")
		self.assertIn("Dokon", bootinfo.module_sidebars)
		self.assertTrue(DOKON_LABELS <= labels(bootinfo.module_sidebars["Dokon"]))
		self.assert_shells_resolve(bootinfo, "Administrator")

	def test_administrator_has_no_link_to_hidden_workspace(self):
		items = boot_for("Administrator").module_sidebars["Dokon"]["items"]
		self.assertFalse([i for i in items if i.get("link_type") == "Workspace" and i.get("link_to") in ("Dokonim", "Kuryer")])
		self.assertIn("Tovarlar", labels({"items": items}))

	def test_administrator_sotuv_and_marketplace_sidebars(self):
		sidebars = boot_for("Administrator").module_sidebars
		self.assertTrue({"Coin buyurtmalari", "Murojaatlar"} <= labels(sidebars["Sotuv"]))
		self.assertTrue({"Do'konlar paneli", "Marketplace sozlamalari"} <= labels(sidebars["Marketplace"]))

	def test_shop_owner_dokon_sidebar_has_items(self):
		bootinfo = boot_for("nafis@test.uz")
		self.assertTrue(DOKON_LABELS <= labels(bootinfo.module_sidebars["Dokon"]))
		self.assert_shells_resolve(bootinfo, "nafis@test.uz")

	def test_sales_manager_sidebars_not_empty(self):
		self.assert_shells_resolve(boot_for("sotuv-manager@gmail.com"), "sotuv-manager@gmail.com")
