"""Sozlamalar saqlanganda kirish kalitlari o'sha zahoti tekshiriladi.

2026-12-04: prod'da SMSFLY kaliti «key: ...» so'zi bilan birga saqlanib qoldi — forma indamadi, saytda esa
«SMS yuborib bo'lmadi» chiqdi. Endi noto'g'ri kalit saqlanmaydi, sababi shu yerning o'zida aytiladi.
"""

from unittest.mock import MagicMock, patch

import frappe
import requests
from frappe.tests import UnitTestCase

SMSFLY_OK = {"success": True, "reason": "KEY_IS_CORRECT", "resultCode": 0}
SMSFLY_BAD = {"success": False, "reason": "ERROR_API_KEY", "resultCode": -1}
CF_SECRET_OK = {"success": False, "error-codes": ["invalid-input-response"]}  # kalit to'g'ri, soxta token rad etildi
CF_SECRET_BAD = {"success": False, "error-codes": ["invalid-input-secret"]}


def _resp(data):
	r = MagicMock()
	r.json.return_value = data
	return r


class SettingsKeysCase(UnitTestCase):
	def settings(self, **values):
		doc = frappe.get_doc("Marketplace Settings")
		doc.smsfly_api_key = "*" * 10  # o'zgartirilmagan parol maydoni shunday keladi
		doc.turnstile_secret_key = "*" * 10
		doc.update(values)
		return doc

	def fake_post(self, smsfly=SMSFLY_OK, cloudflare=CF_SECRET_OK):
		calls = []

		def post(url, **kwargs):
			calls.append((url, kwargs))
			if isinstance(smsfly, Exception) and "smsfly" in url:
				raise smsfly
			return _resp(smsfly if "smsfly" in url else cloudflare)

		return patch("requests.post", side_effect=post), calls


class TestSmsflyKeyOnSave(SettingsKeysCase):
	def test_key_with_extra_words_is_refused(self):
		fake, calls = self.fake_post(smsfly=SMSFLY_BAD)
		doc = self.settings(smsfly_api_key="key: 90a7cdf3-0000-4c53-8fd4-10428cc38cf7")
		with fake, self.assertRaises(frappe.ValidationError) as err:
			doc.validate()
		self.assertIn("SMSFLY bu kalitni qabul qilmadi", str(err.exception))
		self.assertTrue(calls[0][0].endswith("/check-key"))

	def test_spaces_and_newlines_are_trimmed_before_check(self):
		fake, calls = self.fake_post()
		doc = self.settings(smsfly_api_key="  90a7cdf3-0000-4c53-8fd4-10428cc38cf7\n")
		with fake:
			doc.validate()
		self.assertEqual(doc.smsfly_api_key, "90a7cdf3-0000-4c53-8fd4-10428cc38cf7")
		self.assertEqual(calls[0][1]["headers"]["X-API-Key"], "90a7cdf3-0000-4c53-8fd4-10428cc38cf7")

	def test_unchanged_key_is_not_checked_again(self):
		fake, calls = self.fake_post(smsfly=SMSFLY_BAD)
		with fake:
			self.settings().validate()
		self.assertEqual(calls, [])

	def test_smsfly_unreachable_still_saves_with_warning(self):
		fake, _calls = self.fake_post(smsfly=requests.ConnectionError("down"))
		doc = self.settings(smsfly_api_key="90a7cdf3-0000-4c53-8fd4-10428cc38cf7")
		with fake, patch("frappe.msgprint") as msg:
			doc.validate()
		self.assertIn("tekshirilmadi", str(msg.call_args))


class TestTurnstileSecretOnSave(SettingsKeysCase):
	def test_wrong_secret_is_refused(self):
		fake, _calls = self.fake_post(cloudflare=CF_SECRET_BAD)
		doc = self.settings(turnstile_secret_key="0x4AAAAAAA-wrong")
		with fake, self.assertRaises(frappe.ValidationError) as err:
			doc.validate()
		self.assertIn("Cloudflare bu Secret Key", str(err.exception))

	def test_right_secret_passes_and_is_trimmed(self):
		fake, calls = self.fake_post()
		doc = self.settings(turnstile_secret_key=" 0x4AAAAAAA-right ", turnstile_site_key=" 0x4AAAAAAA-site ")
		with fake:
			doc.validate()
		self.assertEqual(doc.turnstile_secret_key, "0x4AAAAAAA-right")
		self.assertEqual(doc.turnstile_site_key, "0x4AAAAAAA-site")
		self.assertEqual(calls[0][1]["data"]["secret"], "0x4AAAAAAA-right")
