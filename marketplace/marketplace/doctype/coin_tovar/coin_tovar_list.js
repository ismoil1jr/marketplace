// Coin Tovar ro'yxati: holat ustunida ombor — «Omborda: 5 ta · band 1», «Tugagan» (mijozlar ololmaydi) yoki «Nofaol».
// Qoldiq ko'rinib turgan qatorlar uchun bitta so'rov bilan olinadi (coin_ombor.holatlar — faqat ruxsat bor yozuvlar).
(() => {
	const stock = {};
	frappe.listview_settings["Coin Tovar"] = {
		add_fields: ["faol", "coin", "item"],
		get_indicator(doc) {
			if (!doc.faol) return [__("Nofaol"), "gray", "faol,=,0"];
			const s = stock[doc.name];
			if (!s) return [__("Faol"), "green", "faol,=,1"];
			if (s.mavjud <= 0) return [__("Tugagan · omborda {0}", [s.omborda]), "red", "faol,=,1"];
			const band = s.band ? ` · ${__("band")} ${s.band}` : "";
			return [`${__("Omborda")}: ${s.omborda} ta${band}`, s.mavjud <= 5 ? "orange" : "green", "faol,=,1"];
		},
		refresh(listview) {
			const names = (listview.data || []).map((d) => d.name);
			if (!names.length) return;
			frappe.xcall("marketplace.coin_ombor.holatlar", { names }).then((r) => {
				Object.assign(stock, r || {});
				listview.render_list();
			});
		},
	};
})();
