# Brauzer (Playwright) regressiya sinovlari — vitrina

Unit-sinov yuguruvchisi (`bench run-tests`) bularni ishga tushirmaydi. Ishlayotgan bench (default `http://127.0.0.1:8001`) va
Playwright (`pip install playwright && playwright install chromium`) kerak; har skript alohida: `python cart_must.py`.
Sozlama: `SF_BASE_URL`, `SF_SHOP`, `SF_SITE`, `SF_BENCH`, `SF_SHOTS` (qarang `_helpers.py`). Sessiya bazaga yoziladi — parol/SMS kodi kerak emas.
Skriptlar o'z test mijozini yaratadi va oxirida tozalaydi. Demo ma'lumot: `cart_must.py` — do'konda 2 ta majburiy tovar
(variantli «Rubashka» va oddiy «TT Elektronik ruchka»), `catalog_category.py` — «Telefon» kategoriyasida Xiaomi/Apple.

| Skript | Nimani tekshiradi |
|---|---|
| `cart_must.py` | majburiy tovar qo'shilsa «To'lovga o'tish» sahifasiz yoqiladi, olib tashlansa (5 soniyalik «Qaytarish» oynasida ham) darhol yopiladi, qaytarilsa ochiladi; server buyurtmani rad etadi |
| `catalog_filter.py` | narx slayderi (maydon↔slayder, chegaraga qisish, raqam kesilmaydi), rang+o'lcham kesishmasi, chegirma, sotuvda bor, tozalash; telefonda pastdan oyna (qulf, Esc, «N ta mahsulotni ko'rsatish», badge, kompyuterga o'tsa qulf qolmaydi); vitrina, katalog, story |
| `catalog_category.py` | kategoriya tanlanganda to'r buzilmaydi (1440/1280/390), yangilanganda bir xil, `?q=` eskirib qolmaydi |
| `review_thanks.py` | sharhdan keyin «Rahmat» kartasi ko'rinadi (oxirgi karta, 390px ham) va fokus oladi |
| `side_cart.py` | yon savatda «Savat bo'sh» + soni birga chiqmaydi (variant boshqa oynada qo'shilsa, `?cart=` havola) |
| `coin_gallery.py` | coin tovar galereyasi: har rasmga alt, «2/3» hisoblagich, tez bosish rasm o'tkazmaydi, klaviatura, o'lcham o'zgarishi |
| `reviews_page.py` | tovar sahifasida sharhlar karuseli Tavsifdan oldin (strelkalar/surish), «Barcha sharhlar» sahifasi: filtr, tartib, URL, orqaga, «Yana ko'rsatish»; 4 o'lchamda |
| `coin_page.py` | coin sahifasi telefonda (360/390/430/1024/1440): referal statistikasi, birinchi sovg'a birinchi ekranda, «Qanday ishlaydi?», yopishqoq tablar, nusxalash/ulashish, tarix yorliqlari, gorizontal aylanish yo'q, «Havolamni olish» holati |
