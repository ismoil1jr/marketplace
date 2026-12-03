// Saytga SMS kod bilan kirgan mijozlar. Birinchi ustun (Ism) — Frappe uni oddiy matn qilib chizadi,
// shuning uchun unga formatter qo'yilmaydi (HTML qaytarsa ro'yxat qulaydi). Telefon — o'qiladigan ko'rinishda.
frappe.listview_settings["Sayt Mijozi"] = {
	formatters: {
		// +998998011026 -> +998 99 801 10 26
		phone(value) {
			const d = (value || "").replace(/\D/g, "");
			if (d.length !== 12) return frappe.utils.escape_html(value || "");
			return `+${d.slice(0, 3)} ${d.slice(3, 5)} ${d.slice(5, 8)} ${d.slice(8, 10)} ${d.slice(10, 12)}`;
		},
	},
};
