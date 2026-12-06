// Tovar sharhi: do'kon faqat javob yozadi yoki izohni yashiradi
frappe.ui.form.on("Tovar Sharhi", {
	refresh(frm) {
		frm.set_intro(
			__("Izohni mijoz saytdan yozadi. Siz «Do‘kon javobi»ni yozishingiz yoki izohni yashirishingiz mumkin."),
			"blue"
		);
	},
});
