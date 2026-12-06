frappe.listview_settings["Coin Buyurtma"] = {
	add_fields: ["holat"],
	get_indicator(doc) {
		const color = { Yangi: "orange", Bajarildi: "green", Bekor: "gray" }[doc.holat] || "gray";
		return [__(doc.holat), color, "holat,=," + doc.holat];
	},
};
