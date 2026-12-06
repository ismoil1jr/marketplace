"""Referal kodi yo'q Sayt Mijozi qatorlariga kod beradi (yangilari kodni yaratilganda oladi)."""

import frappe

from marketplace import coin


def execute():
	for name in frappe.get_all("Sayt Mijozi", {"referal_kod": ["is", "not set"]}, pluck="name"):
		coin.ensure_kod(name)
