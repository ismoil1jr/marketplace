// Saytga kirgan mijoz: ism, telefon va uning shu do'kondagi buyurtmalari
frappe.ui.form.on("Sayt Mijozi", {
	refresh(frm) {
		if (frm.doc.customer) {
			frm.add_custom_button(__("Buyurtmalari"), () =>
				frappe.set_route("List", "Sales Order", { customer: frm.doc.customer, shop: frm.doc.shop })
			);
		}
		frm.add_custom_button(__("Coin tarixi"), () =>
			frappe.set_route("List", "Coin Harakati", { sayt_mijozi: frm.doc.name })
		);
		if (frm.doc.doimiy_mijoz) {
			frm.add_custom_button(__("Doimiy mijoz anketasi"), () => frappe.set_route("Form", "Doimiy Mijoz", frm.doc.doimiy_mijoz));
		}
		const esc = frappe.utils.escape_html;
		const photo = frm.doc.photo
			? `<img src="${esc(frm.doc.photo)}" alt="" style="width:72px;height:72px;border-radius:50%;object-fit:cover">`
			: `<span class="avatar avatar-xl"><span class="avatar-frame standard-image">${esc(frappe.get_abbr(frm.doc.full_name || "?"))}</span></span>`;
		frm.set_intro(
			`<div style="display:flex;align-items:center;gap:14px">${photo}<div>
				<div style="font-size:var(--text-lg);font-weight:600">${esc(frm.doc.full_name || "")}</div>
				<div class="text-muted">${esc(frm.doc.phone || "")}</div>
			</div></div>`,
			"blue"
		);
	},
});
