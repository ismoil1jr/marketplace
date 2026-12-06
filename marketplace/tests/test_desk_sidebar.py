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
	"""Desk shu foydalanuvchi uchun oladigan boot (frappe.sessions.get oqimi: get_bootinfo + extend_bootinfo).

	get_workspaces() so'rov keshida turadi va set_user() uni tozalamaydi — har foydalanuvchidan oldin tozalaymiz,
	aks holda keyingi foydalanuvchi oldingisining (masalan adminning) workspace ro'yxatini oladi."""
	from frappe.boot import get_bootinfo

	frappe.set_user(user)
	frappe.local.request_cache.clear()
	frappe.clear_cache(user=user)
	frappe.local.session.data = frappe._dict(frappe.local.session.get("data") or {})
	bootinfo = get_bootinfo()
	extend_bootinfo(bootinfo)
	return bootinfo


def make_user(email, first_name):
	frappe.get_doc({"doctype": "User", "email": email, "first_name": first_name, "send_welcome_email": 0}).insert(
		ignore_permissions=True
	)
	return email


def labels(sidebar):
	return {i.get("label") for i in sidebar["items"]}


class DeskSidebarCase(UnitTestCase):
	def setUp(self):
		"""Sinov do'koni: Ega va Sotuv menejer (Shop formasi orqali — rol va User Permission o'zi beriladi)."""
		self.owner = make_user("desk.sidebar.ega@example.com", "Ega")
		self.sales = make_user("desk.sidebar.sotuv@example.com", "Sotuv")
		shop = frappe.get_doc(
			{
				"doctype": "Shop", "shop_name": "Desk Sidebar Sinov", "slug": "desk-sidebar-sinov",
				"members": [{"user": self.owner, "role": "Ega"}, {"user": self.sales, "role": "Sotuv menejer"}],
			}
		).insert(ignore_permissions=True)
		self.shop = shop.name

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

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

	def test_shop_owner_keeps_home_workspace_link(self):
		boot_for("Administrator")  # admin'ning boot'i keyingi foydalanuvchiga o'tib ketmasligi kerak
		bootinfo = boot_for(self.owner)
		items = bootinfo.module_sidebars["Dokon"]["items"]
		self.assertIn(("Workspace", "Dokonim"), {(i.get("link_type"), i.get("link_to")) for i in items})
		self.assertIn("Dokonim", {p.get("name") for p in bootinfo.workspaces.get("pages", [])})

	def test_administrator_sotuv_and_marketplace_sidebars(self):
		sidebars = boot_for("Administrator").module_sidebars
		self.assertTrue({"Coin buyurtmalari", "Murojaatlar"} <= labels(sidebars["Sotuv"]))
		self.assertTrue({"Do'konlar paneli", "Marketplace sozlamalari"} <= labels(sidebars["Marketplace"]))

	def test_shop_owner_dokon_sidebar_has_items(self):
		bootinfo = boot_for(self.owner)
		self.assertTrue(DOKON_LABELS <= labels(bootinfo.module_sidebars["Dokon"]))
		self.assert_shells_resolve(bootinfo, self.owner)

	def test_sales_manager_sidebars_not_empty(self):
		self.assert_shells_resolve(boot_for(self.sales), self.sales)
