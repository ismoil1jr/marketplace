import frappe
from frappe.utils import get_url

no_cache = 1

LANGS = ("uz", "ru")
COOKIE = "mh_til"

# Ishlab turgan namuna do'kon (bosh sahifadagi skrinshotlar — public/images/landing/pandoo-*.webp shu do'konniki).
# Faol bo'lmasa blok chiqmaydi; site_config «mp_namuna_dokon» bilan almashtirsa bo'ladi.
SHOWCASE = "Pandoo"

# Bosh sahifa matnlari: o'zbekcha va ruscha (faqat shu sahifa — do'kon saytlari o'zbekcha qoladi).
# B varianti (2026-12-08): do'kon egasining og'rig'idan boshlanadi — direktdagi «narxi qancha?» → tayyor buyurtma.
# Chat va buyurtma kartasidagi ism/raqamlar — namuna (ko'rgazma uchun).
T = {
	"uz": {
		"title": "magazinlar.uz — do‘koningiz uchun onlayn savdo",
		"description": "Instagramdagi savdoni onlayn do‘konga aylantiring: o‘z sayti, Payme va Click to‘lovi do‘kon kassasiga, Instagram murojaatlari, sotuv menejeri va kuryer — bitta panelda.",
		"call": "Qo‘ng‘iroq qilish",
		"h1": "«Narxi qancha?» degan savolga endi sayt javob beradi",
		"lead": "Narx, rasm, razmer va to‘lov — saytda. Sizga tayyor, to‘langan buyurtma keladi.",
		"see_shops": "Do‘konlarni ko‘rish",
		"see_live": "Ishlab turgan do‘kon",
		"now": "Hozir — direktda",
		"with_us": "magazinlar.uz bilan",
		"dm_user": "xaridor_77",
		"dm": [
			["Assalomu alaykum, narxi qancha?", "10:02"],
			["5 yoshga to‘g‘ri keladimi?", "10:03"],
			["Kartaga tashladim, chekni ko‘ring", "13:15"],
			["Javob bering iltimos 🙏", "15:40"],
		],
		"dm_wait": "Javob kutmoqda · 5 soat",
		"order_no": "Buyurtma №1043",
		"order_paid": "To‘landi · Click",
		"order_qty": "1 dona",
		"order_sum": "360 000 so‘m",
		"order_client": "Mijoz",
		"order_client_v": "Madina, +998 90 ••• •• 12",
		"order_ship": "Yetkazish",
		"order_ship_v": "Toshkent, Chilonzor",
		"track": ["Buyurtma", "To‘lov", "Qadoqlash", "Kuryer"],
		"order_btn": "Kuryerga berish",
		"changes": "Nima o‘zgaradi",
		"rows": [
			["Narxni direktda so‘rashadi", "Narx, rasm va razmer saytda"],
			["O‘tkazma chekini tekshirasiz", "Payme va Click — pul kassangizga"],
			["Murojaatlar chatda yo‘qoladi", "Har biri menejer panelida"],
			["Mijoz bir marta oladi-yu, unutadi", "Coin va do‘st taklifi — qaytib keladi"],
		],
		"live_title": "Pandoo shunday ishlayapti",
		"live_lead": "Bolalar kitoblari do‘koni — magazinlar.uz’da ochilgan.",
		"live_btn": "Pandoo’ni ochish",
		"shops": "Do‘konlar",
		"search": "Do‘kon nomi yoki shahar",
		"search_label": "Do‘konlarni qidirish",
		"not_found": "Bunday do‘kon topilmadi",
		"no_shops": "Do‘konlar tez orada qo‘shiladi",
		"soon": "Tez kunda",
		"shown": "{0} ta",
		"how": "Do‘kon qanday ochiladi",
		"steps": [
			"Qo‘ng‘iroq qilasiz yoki Telegramda yozasiz",
			"Do‘koningizni ochamiz: sayt, kassa va Instagramni ulaymiz",
			"Tovarlarni qo‘shasiz — buyurtmalar kela boshlaydi",
		],
		"cta": "Do‘koningizni ochaylik",
		"cta_lead": "Qo‘ng‘iroq qiling yoki Telegramda yozing.",
		"telegram": "Telegramda yozish",
		"company": "«ORANGE TEAM» MChJ",
	},
	"ru": {
		"title": "magazinlar.uz — онлайн-магазин для вашего бизнеса",
		"description": "Превратите продажи в Instagram в онлайн-магазин: свой сайт, оплата Payme и Click прямо в кассу магазина, заявки из Instagram, менеджер продаж и курьер — в одной панели.",
		"call": "Позвонить",
		"h1": "На вопрос «Сколько стоит?» теперь отвечает сайт",
		"lead": "Цена, фото, размер и оплата — на сайте. К вам приходит готовый, оплаченный заказ.",
		"see_shops": "Смотреть магазины",
		"see_live": "Работающий магазин",
		"now": "Сейчас — в директе",
		"with_us": "С magazinlar.uz",
		"dm_user": "xaridor_77",
		"dm": [
			["Здравствуйте, сколько стоит?", "10:02"],
			["Подойдёт на 5 лет?", "10:03"],
			["Перевела на карту, посмотрите чек", "13:15"],
			["Ответьте, пожалуйста 🙏", "15:40"],
		],
		"dm_wait": "Ждёт ответа · 5 часов",
		"order_no": "Заказ №1043",
		"order_paid": "Оплачен · Click",
		"order_qty": "1 шт.",
		"order_sum": "360 000 сум",
		"order_client": "Клиент",
		"order_client_v": "Мадина, +998 90 ••• •• 12",
		"order_ship": "Доставка",
		"order_ship_v": "Ташкент, Чиланзар",
		"track": ["Заказ", "Оплата", "Упаковка", "Курьер"],
		"order_btn": "Передать курьеру",
		"changes": "Что изменится",
		"rows": [
			["Спрашивают цену в директе", "Цена, фото и размер — на сайте"],
			["Проверяете чек перевода", "Payme и Click — деньги в вашу кассу"],
			["Заявки теряются в чате", "Каждая — в панели менеджера"],
			["Клиент купил раз и забыл", "Коины и приглашение друзей — возвращается"],
		],
		"live_title": "Так работает Pandoo",
		"live_lead": "Магазин детских книг — открыт на magazinlar.uz.",
		"live_btn": "Открыть Pandoo",
		"shops": "Магазины",
		"search": "Название магазина или город",
		"search_label": "Поиск магазинов",
		"not_found": "Такой магазин не найден",
		"no_shops": "Магазины скоро появятся",
		"soon": "Скоро",
		"shown": "{0}",
		"how": "Как открыть магазин",
		"steps": [
			"Вы звоните или пишете нам в Telegram",
			"Мы открываем магазин: подключаем сайт, кассу и Instagram",
			"Вы добавляете товары — начинают приходить заказы",
		],
		"cta": "Давайте откроем ваш магазин",
		"cta_lead": "Позвоните или напишите в Telegram.",
		"telegram": "Написать в Telegram",
		"company": "ООО «ORANGE TEAM»",
	},
}


def _lang():
	"""?til=ru|uz (eslab qolinadi), keyin cookie, aks holda o'zbekcha."""
	asked = (frappe.form_dict.get("til") or "").lower()
	if asked in LANGS:
		if getattr(frappe.local, "cookie_manager", None):
			frappe.local.cookie_manager.set_cookie(COOKIE, asked, max_age=365 * 86400)
		return asked
	saved = frappe.request.cookies.get(COOKIE) if getattr(frappe, "request", None) else None
	return saved if saved in LANGS else "uz"


def _count(n, lang):
	if lang == "uz":
		return f"{n} ta tovar"
	form = "товар" if n % 10 == 1 and n % 100 != 11 else "товара" if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else "товаров"
	return f"{n} {form}"


def get_context(context):
	"""magazinlar.uz bosh sahifasi (hooks.home_page): do'kon egalariga platforma va faol do'konlar ro'yxati.
	Admin panel — /admin (sahifada unga havola yo'q). UZ/RU — faqat shu sahifa."""
	from marketplace import storefront

	lang = _lang()
	t = frappe._dict(T[lang])
	shops = frappe.get_all(
		"Shop", filters={"status": "Active"}, fields=["name", "shop_name", "tagline", "city", "logo", "brand_color"],
		order_by="shop_name asc",
	)
	counts = {}
	if shops:
		counts = dict(
			frappe.db.sql(
				"""select shop, count(*) from `tabItem` where is_published = 1 and disabled = 0
				and ifnull(variant_of, '') = '' and shop in %(shops)s group by shop""",
				{"shops": [s.name for s in shops]},
			)
		)
	for s in shops:
		s.initials = "".join(w[0] for w in (s.shop_name or "?").split()[:2]).upper()
		s.item_count = counts.get(s.name, 0)
		s.count_label = _count(s.item_count, lang) if s.item_count else t.soon
	context.shops = shops
	# Namuna do'kon (faol bo'lsa) — skrinshotli blok; ro'yxat faqat undan boshqa do'kon ham bo'lsa (bitta kartali ro'yxat
	# bo'sh ko'rinadi). Google uchun ItemList (pastda) baribir barcha faol do'konlarni sanaydi.
	namuna = frappe.conf.get("mp_namuna_dokon") or SHOWCASE
	context.showcase = next((s for s in shops if s.name == namuna), None)
	context.show_list = bool(shops) and (len(shops) > 1 or not context.showcase)
	context.lang = lang
	context.t = t
	# Sozlamalar hali saqlanmagan bo'lsa — maydonning standart qiymati (Single'da default bazaga yozilmaydi)
	context.phone = frappe.db.get_single_value("Marketplace Settings", "aloqa_telefon") or (
		frappe.get_meta("Marketplace Settings").get_field("aloqa_telefon").default or ""
	)
	context.phone_href = "".join(ch for ch in context.phone if ch.isdigit() or ch == "+")
	context.asset_version = storefront.asset_version()
	context.og_image = get_url(f"/assets/marketplace/images/og.png?v={context.asset_version}")
	context.year = frappe.utils.getdate().year
	# Google: o'zbekcha — asosiy manzil, ruscha — ?til=ru; sayt nomi «Magazinlar» (WebSite + Organization)
	from marketplace import seo

	context.url_uz = get_url("/")
	context.url_ru = get_url("/?til=ru")
	context.canonical_url = context.url_ru if lang == "ru" else context.url_uz
	context.ld_json = seo.jsonld(
		*seo.site_schema(phone=context.phone, logo=get_url("/assets/marketplace/images/logo.png")),
		{
			"@type": "ItemList",
			"name": t.shops,
			"itemListElement": [
				{"@type": "ListItem", "position": i, "name": s.shop_name, "url": seo.shop_url(s.name)}
				for i, s in enumerate(shops, start=1)
			],
		}
		if shops
		else None,
	)
