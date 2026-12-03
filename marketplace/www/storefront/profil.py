from marketplace import phone_login

no_cache = 1


def get_context(context):
	"""Profil (Uzum kabi, parolsiz): kirmagan — telefon + SMS kod bilan kirish; kirgan — telefonda menyu
	(buyurtmalar, shaxsiy ma'lumotlar, maxfiylik, chiqish), noutbukda chapda menyu va o'ngda qisqa ko'rinish."""
	phone_login.page_context(context)  # me, initials, active, done, active_count
