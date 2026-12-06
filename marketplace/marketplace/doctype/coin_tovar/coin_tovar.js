// Do'kon: sotuvchida avtomatik (set_shop) va o'zgarmaydi; platforma admini yangi tovarda do'konni o'zi tanlaydi.
// (Admin «Do'kon paneliga kirish» bilan bitta do'konda bo'lsa — u do'kon avtomatik, tanlab bo'lmaydi.)
frappe.ui.form.on("Coin Tovar", {
	refresh(frm) {
		const is_admin = frappe.user.has_role("System Manager") || frappe.user.has_role("Marketplace Manager");
		const pick = is_admin && !frappe.boot.marketplace_shop && frm.is_new();
		frm.set_df_property("shop", "read_only", pick ? 0 : 1);
		frm.set_df_property("shop", "reqd", pick ? 1 : 0);
	},
});
