# Copyright (c) 2026, ismoil and contributors
# For license information, please see license.txt

import secrets

from frappe.model.document import Document
from frappe.utils import get_url


class MarketplaceSettings(Document):
	def validate(self):
		# Meta webhook obunasida Meta shu tokenni qaytaradi (sotuv/meta.webhook GET) — o'zi yaratiladi
		if not self.meta_verify_token:
			self.meta_verify_token = secrets.token_urlsafe(24)
		# SMSFLY callback'ida imzo yo'q: URL'dagi maxfiy kalit bilan begona so'rovlar ajratiladi (sms.delivery)
		if not self.sms_callback_secret:
			self.sms_callback_secret = secrets.token_urlsafe(24)
		self.sms_callback_url = get_url(f"/api/method/marketplace.sms.delivery?t={self.sms_callback_secret}")
