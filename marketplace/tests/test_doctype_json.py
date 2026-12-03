"""Doctype JSON'lari: formadagi maydonlar tartibi «field_order»dan olinadi.

Yangi maydon «fields»ga qo'shilib, «field_order»ga yozilmasa, Frappe uni ro'yxat oxiriga — boshqa bo'limga
qo'yib yuboradi. 2026-12-04: «SMSFLY API kaliti» shu sabab yopiq «Hamkorlik shartnomasi» bo'limiga tushib qoldi,
kalitni topib bo'lmadi va saytga kirish ishlamadi.
"""

import json
from pathlib import Path

from frappe.tests import UnitTestCase

APP = Path(__file__).resolve().parents[1]


class TestDoctypeJson(UnitTestCase):
	def test_field_order_matches_fields(self):
		wrong = []
		for path in sorted(APP.glob("**/doctype/*/*.json")):
			doc = json.loads(path.read_text(encoding="utf-8"))
			if doc.get("doctype") != "DocType" or "field_order" not in doc:
				continue
			fields = [f["fieldname"] for f in doc.get("fields", [])]
			if doc["field_order"] != fields:
				missing = [f for f in fields if f not in doc["field_order"]]
				wrong.append(f"{doc['name']}: field_order'da yo'q yoki tartibi boshqa — {missing or 'tartib'}")
		self.assertEqual(wrong, [])
