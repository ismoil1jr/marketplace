frappe.listview_settings["Coin Tovar"] = {
	add_fields: ["faol", "coin"],
	get_indicator(doc) {
		return doc.faol ? [__("Faol"), "green", "faol,=,1"] : [__("Nofaol"), "gray", "faol,=,0"];
	},
};
