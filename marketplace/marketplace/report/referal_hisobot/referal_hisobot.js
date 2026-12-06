// Copyright (c) 2026, ismoil and contributors
// For license information, please see license.txt

frappe.query_reports["Referal Hisobot"] = {
	filters: [
		// Faqat adminlar uchun: do'kon xodimi har doim o'z do'konini ko'radi
		{ fieldname: "shop", label: __("Do'kon"), fieldtype: "Link", options: "Shop" },
	],
};
