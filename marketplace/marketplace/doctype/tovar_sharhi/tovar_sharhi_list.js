// Izohlar ro'yxati: javobsizlari ajralib turadi. Indikator bosilsa shu bo'yicha filtr (Frappe: "maydon,shart,qiymat")
frappe.listview_settings["Tovar Sharhi"] = {
	add_fields: ["holat", "javob", "baho", "item_name", "mijoz_ismi"],
	get_indicator(doc) {
		if (doc.holat === "Yashirilgan") return [__("Yashirilgan"), "gray", "holat,=,Yashirilgan"];
		if (!doc.javob) return [__("Javobsiz"), "orange", "holat,=,Chop etilgan|javob,is,not set"];
		return [__("Javob berilgan"), "green", "holat,=,Chop etilgan|javob,is,set"];
	},
};
