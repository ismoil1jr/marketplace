from marketplace import phone_login

no_cache = 1


def get_context(context):
	"""Buyurtmalarim: faqat sessiyadagi mijozning va faqat shu do'kondagi buyurtmalari."""
	phone_login.page_context(context)  # me, initials, active, done, active_count
	# «Barcha buyurtmalar» tabi: jarayondagi, topshirilgan va bekor qilinganlar — yangilari birinchi
	context.all_orders = sorted(context.active + context.done, key=lambda o: o.creation, reverse=True)
