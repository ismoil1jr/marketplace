# Coin + referal, tovar sharhlari, oferta, kompyuterda tovar sahifasi — dizayn

Sana: 2026-12-06 · Holat: foydalanuvchi chatda ma’qulladi («ha bro shunday bo‘lsin, boshlayver») · Branch: `feat/coin-sharh`

## Nega

Pandoo (Orange Team kitob do‘koni) va boshqa do‘konlar uchun marketing:
- **Referal + coin** — mijozlar do‘stlarini saytga olib kelsin (ro‘yxatdan o‘tishlar o‘ssin), buning evaziga coin yig‘ib,
  coin’ga kitob olsin.
- **Sharhlar (uzum.uz kabi)** — haqiqiy xaridorlarning bahosi yangi mijozga ishonch beradi; Google’da yulduzcha.
- **Kompyuterda tovar sahifasi** — tavsif uzun bo‘lsa «Savatga qo‘shish» pastga tushib ketyapti, bu sotuvga ta’sir qiladi.
- **Oferta** — mijoz ro‘yxatdan o‘tishda shartlarga rozilik bildiradi (bilmasdan to‘lasa olish majburiy; ayrim hollarda
  pul komissiya bilan qaytariladi).

## Umumiy qoidalar (loyihadan)

- Hamma narsa **har bir do‘kon uchun alohida** va hamma do‘konda standart (Pandoo’da yig‘ilgan coin faqat Pandoo’da).
  `shop` maydonli har bir yangi doctype’ga `permission_query_conditions` (shop_query) qo‘shiladi.
- Mijoz = `Sayt Mijozi` (do‘konga bog‘langan; `customer` → ERPNext Customer). Kirish faqat telefon + SMS
  (`phone_login.login` → `_remember(shop, customer, phone)`).
- Kuryer topshirdi = Sales Order `mp_delivered_at` to‘ldirilgan (`seller_desk.py`, `kassa.py`).
- Matnlar, izohlar o‘zbekcha. Mobil ko‘rinish hozir yaxshi — buzilmasin.

## 1. Kichik ishlar

**1a. Kompyuterda tovar sahifasi (≥1024px).** Narx, variantlar, stepper va «Savatga qo‘shish» bloki o‘ng ustunda
`position: sticky` bo‘lib doim ko‘rinadi. Uzun tavsif o‘ng ustundan chiqib, rasm galereyasi ostida alohida
«Tavsif» bo‘limida turadi. Mobil ko‘rinish o‘zgarmaydi.

**1b. Buyurtmalarim.** Tablar tartibi: avval **«Aktiv»** (sahifa ochilganda tanlangan), keyin «Barcha buyurtmalar».

**1c. Oferta.**
- Kirish oynasida (telefon kiritish qadami) majburiy belgi: «[ ] Ommaviy oferta shartlariga roziman» (havola →
  `/s/<shop>/oferta`). Belgilanmasa «Kod olish» tugmasi ishlamaydi; server ham tekshiradi.
- Rozilik vaqti `Sayt Mijozi.oferta_rozilik` ga yoziladi.
- Oferta matni do‘konga alohida: `Shop.oferta_matni` (Text Editor). Bo‘sh bo‘lsa — standart shablon (do‘kon yuridik
  nomi, STIR, call-center raqami, qaytarish komissiyasi `Shop.qaytarish_komissiya` % bilan to‘ldiriladi).
  Shablon matnini rahbar/yurist tasdiqlashi kerak (biz faqat shablon beramiz).
- Sayt pastida «Ommaviy oferta» havolasi (maxfiylik havolasi yonida).

## 2. Tovar sharhlari

**Doctype `Tovar Sharhi`:** shop, item (Item), sayt_mijozi, customer, sales_order, baho (1–5), matn, tahrir_soni,
holat (Chop etilgan / Yashirilgan), javob, javob_bergan, javob_vaqti.

- Faqat xaridor: shu do‘kondagi buyurtmasi `mp_delivered_at` bilan topshirilgan tovarga yozadi.
- **Bitta mijoz — bitta tovarga bitta sharh** (bir kitobni 2 marta olsa ham).
- Sharh darhol chop etiladi. Menejer spam/haqoratni «Yashirilgan» qila oladi.
- Mijoz sharhni **faqat 2 marta** tahrirlay oladi (`tahrir_soni` ≤ 2), keyin tahrirlash yopiladi.

**Mijoz tomoni (Profil):**
- Profilda hamma mijozda «Buyurtmalarni baholash» bo‘limi → sahifa `/s/<shop>/baholash`, 2 tab:
  - **Baholanmagan** — topshirilgan, sharh yozilmagan tovarlar; shu yerning o‘zida yulduz + fikr.
  - **Izoh qoldirganlar** — bosilsa sharh ochiladi, tahrirlanadi («Yana N marta tahrirlash mumkin»).

**Tovar sahifasi:**
- Nom ostida «★ 4.8 · 12 sharh» (bosilsa sharhlarga tushadi). Tovar kartalarida ham ★ reyting (uzum kabi).
- «O‘xshash mahsulotlar» **tepasida** «Sharhlar» bo‘limi: o‘rtacha baho, yulduzlar taqsimoti, oxirgi sharhlar
  (ism + familiya bosh harfi, sana, yulduz, matn, «Do‘kon javobi»), «Yana ko‘rsatish».
- JSON-LD `aggregateRating` + `review` (Google’da yulduzcha).

**Menejer tomoni:**
- Do‘kon panelida «Izohlar» — `Tovar Sharhi` ro‘yxati (filtr: javobsiz / javob berilgan / yashirilgan). Formada
  menejer «Javob» yozadi → tovar sahifasida sharh ostida chiqadi.
- Yangi sharh tushganda do‘kon Telegram guruhiga xabar (`telegram_bot.send_to_shop`).

## 3. Coin + referal + coin do‘koni

**Ma’lumot:**
- `Sayt Mijozi`: `coin` (Int, joriy qoldiq), `referal_kod` (noyob, tasodifiy), `taklif_qilgan` (Link Sayt Mijozi),
  `oferta_rozilik`.
- **`Coin Harakati`** (tarix, faqat qo‘shiladi): shop, sayt_mijozi, miqdor (+5 / 0 / −N / admin farqi),
  turi (Referal / Referal: oldin bor / Xarid / Qaytarildi / Admin), do‘st telefoni, do‘st (Sayt Mijozi),
  coin_buyurtma, izoh.
- **`Coin Tovar`**: shop, nomi, rasm, tavsif, coin (narxi), faol.
- **`Coin Buyurtma`**: shop, sayt_mijozi, coin_tovar, coin, holat (Yangi / Bajarildi / Bekor), murojaat.

**Referal oqimi:**
1. Har mijozning havolasi: `https://magazinlar.uz/s/<shop>?ref=<referal_kod>`.
2. `?ref=` bilan kirilsa kod do‘kon bo‘yicha cookie’ga yoziladi (30 kun, oxirgi havola yutadi).
3. SMS bilan kirishda cookie’da kod bo‘lsa:
   - kirgan odam shu do‘kon uchun **yangi** bo‘lsa (shu do‘konda `Sayt Mijozi` yo‘q **va** shu do‘konda shu telefon
     bilan topshirilgan/tasdiqlangan buyurtma yo‘q) → `taklif_qilgan` yoziladi, egasining tarixiga **+0
     «Referal: kutilmoqda»** («Buyurtma kutilmoqda»). **2026-12-08 (CEO):** coin ro‘yxatdan o‘tishda emas — do‘stning
     birinchi tasdiqlangan buyurtmasida: menejer «Oladi» desa yoki do‘st Click/Payme bilan to‘lasa → egasiga **+5**
     («Referal», izohda buyurtma raqami), do‘st boshiga bir marta (`coin.referal_xarid`, Sales Order on_change).
     Bekor qilingan va coin bilan olingan buyurtma hisoblanmaydi. Sabab: aks holda tanishlarni ro‘yxatdan o‘tkazib,
     coin yig‘ib, do‘kondan tekinga narsa olish mumkin edi;
   - aks holda (bazada bor) → tarixga **+0** qatori («oldin ro‘yxatdan o‘tgan»);
   - o‘zini o‘zi taklif qilish — hisobga olinmaydi; bitta (egasi, telefon) jufti uchun faqat bitta qator.
   - Kirgan odamning o‘ziga coin berilmaydi.
4. Cookie ishlatilgach o‘chiriladi.

**Mijoz tomoni:**
- Profilda «🪙 N coin» kartasi → `/s/<shop>/coin` sahifasi:
  - tepada qoldiq + referal havola («Nusxalash», «Ulashish»);
  - **Coin bilan olish** — faol `Coin Tovar`lar (rasm, nom, tavsif, coin); coin yetsa «Coin bilan olish» faol,
    yetmasa «Yana N coin kerak»;
  - **Tarix** — +5 / +0 / −N qatorlari; do‘st telefoni o‘rtasi yashirilgan (`+998 90 *** ** 67`); tepada
    «Taklif qilganlaringiz: X (yangi Y)».
- «Coin bilan olish» bosilganda: coin darhol yechiladi (qatorni `FOR UPDATE` bilan qulflab, ikki marta
  yechilmasin), `Coin Buyurtma` + `Coin Harakati (−N)` + menejerga **Murojaat** (manba «Coin», izohda tovar va coin)
  yaratiladi, sahifada «✓ Sotib oldingiz, menejerimiz siz bilan bog‘lanadi». Yetkazish shartlarini menejer
  telefonda hal qiladi, buyurtmani odatdagidek rasmiylashtiradi.
- Menejer `Coin Buyurtma`ni **Bekor** qilsa → coin qaytadi (`Qaytarildi` qatori).

**Admin/menejer tomoni:**
- Do‘kon panelida: «Coin tovarlari», «Coin buyurtmalari», «Coin tarixi».
- `Sayt Mijozi` formasida `coin` ko‘rinadi va o‘zgartiriladi; saqlanganda farq `Coin Harakati (Admin)` bo‘lib
  yoziladi (kim o‘zgartirgani bilan).
- **«Referal hisobot»** (Script Report, do‘kon bo‘yicha): mijoz, telefon, yangi do‘stlar (+5) soni, oldin bor (+0)
  soni, olgan coin, sarflagan coin, qoldiq.

## Yondashuvlar

1. **Tanlangan:** yangi doctype’lar (`Coin Harakati`, `Coin Tovar`, `Coin Buyurtma`, `Tovar Sharhi`) + `Sayt Mijozi`
   maydonlari; sahifalar mavjud vitrina/Profil uslubida (Jinja + storefront.js/css); menejer qismi Desk ro‘yxat va
   formalari (do‘kon paneli sidebar’i). Mavjud loyiha shunday qurilgan, har do‘kon izolyatsiyasi tayyor naqsh bilan.
2. Coin’ni faqat `Sayt Mijozi.coin` raqami sifatida saqlash (tarixsiz) — rad etildi: mijoz tarixni ko‘rishi kerak,
   admin o‘zgartirishlari izsiz qoladi.
3. Coin xaridini to‘g‘ridan-to‘g‘ri 0 so‘mli Sales Order qilish (qadoqlovchiga) — foydalanuvchi rad etdi: menejer
   bog‘lanadi.

## Mening qarorlarim (foydalanuvchi o‘zgartirishi mumkin)

- Telefon o‘rtasi yashiriladi; «bazada bor» = shu do‘kon saytida ro‘yxatdan o‘tgan yoki shu do‘kondan buyurtma bergan.
- Bitta tovarga bitta sharh; sharh darhol chop etiladi, menejer yashira oladi.
- Oferta matni do‘kon bo‘yicha, standart shablon bilan; komissiya foizi do‘kon sozlamasida.
- Tartib: 1 (kichik ishlar) → 2 (sharhlar) → 3 (coin).

## Qilinmaydi

- Coin’ni pulga almashtirish, coin’ni boshqa do‘konga o‘tkazish, taklif qilingan odamga bonus.
- Sharhga rasm yuklash (keyinroq bo‘lishi mumkin).
- Prod’ga deploy va GitHub’ga push — foydalanuvchi ko‘rib ma’qullagach, alohida.

## Tekshiruv

- Har bir qism uchun Frappe testlari (`bench --site marketplace.local run-tests --app marketplace --module …`).
- Kamida 2 do‘kon a’zosi sifatida izolyatsiya tekshiruvi (boshqa do‘kon coin/sharhlari ko‘rinmaydi).
- Brauzerda: kompyuter (1440px) va mobil (390px) ko‘rinish skrinshotlari.
- Lokal bench faqat test paytida ishlaydi, keyin to‘xtatiladi.
