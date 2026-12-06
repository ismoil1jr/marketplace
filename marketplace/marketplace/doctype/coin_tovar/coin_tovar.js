// Do'kon: sotuvchida avtomatik (set_shop) va o'zgarmaydi; platforma admini yangi tovarda do'konni o'zi tanlaydi.
// (Admin «Do'kon paneliga kirish» bilan bitta do'konda bo'lsa — u do'kon avtomatik, tanlab bo'lmaydi.)
// «Ombor» bo'limi: omborda nechta, nechtasi band (topshirilmagan coin buyurtmalar), mijozlar olishi mumkin — va «Kirim qilish»
// (coin_ombor.holat / coin_ombor.kirim). Ma'lumot DOM'ga faqat textContent bilan yoziladi.
frappe.ui.form.on("Coin Tovar", {
	refresh(frm) {
		const is_admin = frappe.user.has_role("System Manager") || frappe.user.has_role("Marketplace Manager");
		const pick = is_admin && !frappe.boot.marketplace_shop && frm.is_new();
		frm.set_df_property("shop", "read_only", pick ? 0 : 1);
		frm.set_df_property("shop", "reqd", pick ? 1 : 0);
		if (frm.fields_dict?.ombor_html) coin_ombor(frm);
	},
});

function coin_ombor(frm) {
	const box = frm.fields_dict.ombor_html.$wrapper.get(0);
	const el = (tag, cls, text) => {
		const node = document.createElement(tag);
		if (cls) node.className = cls;
		if (text !== undefined) node.textContent = text;
		return node;
	};
	inject_style();
	box.replaceChildren();
	if (frm.is_new()) {
		box.append(el("p", "ct-ombor__warn", __("Saqlangandan keyin omborga kirim qilish mumkin. Mijozlar olishi uchun avval kirim qiling.")));
		return;
	}
	if (frm.perm?.[0]?.write) {
		frm.add_custom_button(__("Kirim qilish"), () => kirim_dialog(frm));
		frm.change_custom_button_type(__("Kirim qilish"), null, "primary");
	}
	box.append(el("p", "ct-ombor__hint", __("Yuklanmoqda…")));
	frappe.xcall("marketplace.coin_ombor.holat", { coin_tovar: frm.doc.name }).then((s) => {
		box.replaceChildren();
		const nums = el("div", "ct-ombor__nums");
		const stat = (label, value, cls) => {
			const card = el("div", `ct-ombor__stat ${cls || ""}`);
			card.append(el("span", "", label), el("b", "", `${format_number(value, null, 0)} ta`));
			return card;
		};
		nums.append(
			stat(__("Omborda"), s.omborda),
			stat(__("Band"), s.band),
			stat(__("Mijozlar olishi mumkin"), s.mavjud, s.mavjud > 0 ? "is-ok" : "is-out")
		);
		box.append(nums);
		if (s.mavjud <= 0) box.append(el("p", "ct-ombor__warn", __("Mijozlar olishi uchun avval kirim qiling")));
		box.append(
			el(
				"p", "ct-ombor__hint",
				__("Band — hali topshirilmagan coin buyurtmalar: topshirilganda ombordan o‘zi ayriladi, bekor qilinsa — bo‘shaydi. Kirimlar tarixi — Ombor sahifasida («Kirim tarixi»).")
			)
		);
	});
}

function kirim_dialog(frm) {
	const d = new frappe.ui.Dialog({
		title: __("Coin sovg‘asi kirimi"),
		fields: [
			{ fieldname: "soni", fieldtype: "Int", label: __("Nechta keldi"), reqd: 1, non_negative: 1 },
			{
				fieldname: "tannarxi", fieldtype: "Currency", label: __("1 donasi necha puldan olindi (ixtiyoriy)"), non_negative: 1,
				description: __("Sovg‘a tekin kelgan bo‘lsa — bo‘sh qoldiring. Yozilsa, oylik chiqimga qo‘shiladi"),
			},
			{ fieldname: "izoh", fieldtype: "Small Text", label: __("Izoh (ixtiyoriy)") },
		],
		primary_action_label: __("Kirim qilish"),
		primary_action(values) {
			if (!(cint(values.soni) > 0)) {
				frappe.msgprint(__("Nechta kelganini yozing: 0 dan katta butun son"));
				return;
			}
			d.disable_primary_action();
			frappe
				.xcall("marketplace.coin_ombor.kirim", {
					coin_tovar: frm.doc.name, soni: cint(values.soni), tannarxi: values.tannarxi || null, izoh: values.izoh || null,
				})
				.then(() => {
					d.hide();
					frappe.show_alert({ message: __("Omborga qo‘shildi: +{0} ta", [cint(values.soni)]), indicator: "green" });
					frm.reload_doc();
				})
				.finally(() => d.enable_primary_action());
		},
	});
	d.show();
}

function inject_style() {
	if (document.getElementById("ct-ombor-style")) return;
	const style = document.createElement("style");
	style.id = "ct-ombor-style";
	style.textContent = `
		.ct-ombor__nums { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 8px; }
		.ct-ombor__stat { min-width: 140px; padding: 10px 14px; border: 1px solid var(--border-color); border-radius: 10px; }
		.ct-ombor__stat span { display: block; color: var(--text-muted); font-size: var(--text-sm); }
		.ct-ombor__stat b { font-size: var(--text-xl); color: var(--heading-color); }
		.ct-ombor__stat.is-ok b { color: var(--green-600, #16a34a); }
		.ct-ombor__stat.is-out b { color: var(--red-500, #ef4444); }
		.ct-ombor__warn { margin: 4px 0; padding: 8px 12px; border-radius: 8px; background: var(--bg-orange, #fff7ed); color: var(--text-color); font-weight: 600; }
		.ct-ombor__hint { margin: 6px 0 0; color: var(--text-muted); font-size: var(--text-sm); }
	`;
	document.head.append(style);
}
