"""Payme to'lov sahifasi havolasi: test rejimida Payme'ning sinov sahifasi (test.paycom.uz), aks holda checkout.paycom.uz."""

import base64
from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase

from marketplace import payments


def _url(test_mode):
	so = frappe._dict(name="SAL-ORD-TEST-1", shop="Pandoo", grand_total=15000, payment_method=None)
	shop = frappe._dict(payme_merchant_id="kassa123", payme_test_mode=test_mode)
	with patch.object(payments, "gateway_status", return_value={"Payme": "live"}), patch.object(
		payments.frappe, "get_doc", return_value=shop
	):
		return payments.checkout_url(so, "Payme")


class TestPaymeCheckout(UnitTestCase):
	def test_test_mode_goes_to_payme_sandbox(self):
		self.assertTrue(_url(1).startswith("https://test.paycom.uz/"))

	def test_live_mode_goes_to_checkout(self):
		self.assertTrue(_url(0).startswith("https://checkout.paycom.uz/"))

	def test_payload_has_kassa_order_and_tiyin(self):
		payload = base64.b64decode(_url(0).rsplit("/", 1)[1]).decode()
		self.assertIn("m=kassa123;", payload)
		self.assertIn("ac.order_id=SAL-ORD-TEST-1;", payload)
		self.assertIn("a=1500000;", payload)
