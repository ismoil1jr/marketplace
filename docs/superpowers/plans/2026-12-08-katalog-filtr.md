# Katalog filtri (Uzum uslubida) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Vitrina/Katalog/Story do'kon sahifalarida narx slayderi + avtomatik Rang, O'lcham, Chegirma, Sotuvda bor filtrlari; telefonda «Filtr» oynasi.

**Architecture:** Server katalog keshiga (`storefront._build_catalog`) har tovarning ranglari/o'lchamlarini va do'kon bo'yicha `facets` (narx chegarasi, ko'rinadigan filtrlar) qo'shadi. Bitta Jinja makro (`filter_panel`) uchala shablonda chiziladi; `storefront.js initCatalog` mavjud `state`/`apply()` ni kengaytiradi — filtrlash brauzerda, sahifa qayta yuklanmaydi.

**Tech Stack:** Frappe 16 (Python, Jinja), vanilla JS, CSS; sinov — `bench run-tests`, Playwright e2e skript.

**Spec:** `docs/superpowers/specs/2026-12-08-katalog-filtr-design.md`

## Global Constraints

- Matnlar o'zbekcha, aynan: «Narx, so‘m», «dan», «gacha», «Rang», «O‘lcham», «Chegirmadagilar», «Faqat sotuvda borlari», «Yana N ta», «Filtr», «N ta mahsulotni ko‘rsatish», «Filtrni tozalash».
- Har filtr faqat do'konda 2+ xil holat bo'lsa chiqadi; narx bloki faqat `price_min < price_max` bo'lsa.
- Bir filtr ichida «yoki», filtrlar orasida «va». Narx chegarasi butun do'kon bo'yicha; narxi 0 («Tez kunda») chegarani hisoblashda e'tiborsiz.
- Rang 6 tadan ko'p bo'lsa, qolgani «Yana N ta» ortida.
- Har do'kon o'z ranglari (`shop_hexes(shop)`) va o'lchamlari (`seller_desk.shop_sizes(shop)` tartibi, `_size_key`).

## Review Focus

- Apostrofli qiymatlar («Ko‘k», «Och ko'k», «42.5») — `data-colors` atributi va tanlash solishtiruvi to'g'ri ishlaydi (Task 2 e2e).
- «gacha» < «dan», bo'sh maydon yoki chegaradan tashqari raqam — qiymat chegaraga qisiladi, bo'sh maydon = chegara (Task 2 e2e).
- Bitta narxli / bitta tovarli do'kon — slayder chiqmaydi, JS xatosiz (Task 1 unit `test_facets_single_price_hides_price`, Task 2 e2e `pageerror` yo'q).
- Telefonda oyna ochilganda orqa sahifa aylanmaydi; ✕, Esc va «ko‘rsatish» yopadi; kompyuter kengligiga o'tsa qulf qolmaydi (Task 2 e2e).
- «Filtrni tozalash» slayder, rang, o'lcham, belgilashlarni qaytaradi; «Filtr» tugmasidagi raqam to'g'ri (Task 2 e2e).

---

### Task 1: Katalog ma'lumoti — ranglar, o'lchamlar, facets

**Files:**
- Modify: `marketplace/storefront.py` (`_build_catalog` ~155-220, yangi yordamchilar `_get_variant_stock` yonida)
- Test: `marketplace/tests/test_katalog_filtr.py` (yangi)

**Interfaces:**
- Produces: `_variant_values(rows: list[dict], stock: dict[str, float]) -> dict[str, dict]` — `rows` elementlari `{"variant_of", "parent", "attribute", "attribute_value"}`; natija `{shablon: {"colors": [..], "sizes": [..]}}` (tartib — birinchi uchragan).
- Produces: `_catalog_facets(items: list[dict], color_order: list[str], hexes: dict, size_rank: dict) -> dict` → `{"price_min": float, "price_max": float, "colors": [{"value", "hex"}], "sizes": [str], "sale": bool, "stock": bool}`.
- Produces: katalog elementida `"colors": list[str]`, `"sizes": list[str]`; `get_catalog(shop)["facets"]`.

- [ ] **Step 1: Yiqiladigan testlar**

```python
def test_variant_values_prefers_in_stock():
	rows = [_r("T", "T-1", "Rang", "Oq"), _r("T", "T-1", "O'lcham", "M"), _r("T", "T-2", "Rang", "Qora"), _r("T", "T-2", "O'lcham", "L")]
	self.assertEqual(storefront._variant_values(rows, {"T-1": 3, "T-2": 0}), {"T": {"colors": ["Oq"], "sizes": ["M"]}})

def test_variant_values_all_when_none_in_stock():
	self.assertEqual(storefront._variant_values(rows, {}), {"T": {"colors": ["Oq", "Qora"], "sizes": ["M", "L"]}})

def test_facets_basic():
	items = [_i(100, colors=["Qora"], sizes=["L"], discount=10, in_stock=True), _i(300, colors=["Oq"], sizes=["M"], in_stock=False), _i(0)]
	f = storefront._catalog_facets(items, ["Oq", "Qora"], {"Oq": "#fff"}, {"M": 0, "L": 1})
	self.assertEqual((f["price_min"], f["price_max"]), (100, 300))
	self.assertEqual(f["colors"], [{"value": "Oq", "hex": "#fff"}, {"value": "Qora", "hex": "#ccc"}])
	self.assertEqual(f["sizes"], ["M", "L"]); self.assertTrue(f["sale"]); self.assertTrue(f["stock"])

def test_facets_single_values_hidden():   # bitta rang, bitta o'lcham, hammasi chegirmasiz va sotuvda
	f = storefront._catalog_facets([_i(100, colors=["Oq"], sizes=["M"]), _i(200, colors=["Oq"])], [], {}, {})
	self.assertEqual((f["colors"], f["sizes"], f["sale"], f["stock"]), ([], [], False, False))

def test_facets_single_price_hides_price():
	f = storefront._catalog_facets([_i(100), _i(100)], [], {}, {})
	self.assertEqual(f["price_min"], f["price_max"])

def test_catalog_has_facets_and_variant_colors():  # mahalliy demo: variantli tovari bor do'kon (yo'q bo'lsa skip)
	# get_catalog(shop)["facets"] bor; variantli tovarning "colors" bo'sh emas va har biri facets'dagi rang yoki yagona rang
```

`colors` tartibi: `color_order` dagi tartib, unda yo'qlari oxirida alifbo bo'yicha; hex topilmasa `"#ccc"`. `sizes` — `_size_key(s, size_rank)` bo'yicha.

- [ ] **Step 2:** `bench --site marketplace.local run-tests --module marketplace.tests.test_katalog_filtr` → FAIL (`_variant_values` yo'q).
- [ ] **Step 3:** Yordamchilarni yozish; `_build_catalog` da variantli shablonlar uchun `Item Variant Attribute` (faqat `disabled=0` variantlar) + `_get_stock` dan `_variant_values`, har elementga `colors`/`sizes`; oxirida `facets` (color_order — `Item Attribute Value` `parent=COLOR_ATTR` `idx` tartibi, `hexes=shop_hexes(shop.name)`, `size_rank` — `shop_sizes(shop.name)` indekslari). Bo'sh katalog: `{"items": [], "groups": [], "facets": {}}`.
- [ ] **Step 4:** Shu modul + `test_sharh`, `test_coin_sahifa` → PASS.
- [ ] **Step 5:** Commit.

### Task 2: Filtr paneli — makro, uch shablon, CSS, JS, e2e

**Files:**
- Modify: `marketplace/templates/storefront/macros.html` (yangi `filter_panel(facets)`; `product_card`, `story_card` ga `data-colors`, `data-sizes`, `data-sale`, `data-instock`)
- Modify: `catalog_vitrina.html` (aside: kategoriyalar + `filter_panel`; toolbar'da telefon uchun `[data-filter-open]` tugma), `catalog_katalog.html` (`.kt-filters` ichidagi `.sf-range` va `data-instock` o'rniga `filter_panel`; `kt-row` ga data atributlar), `catalog_story.html` (`st-cover__bar` ga `[data-filter-open]`, sahifa oxirida oyna)
- Modify: `marketplace/public/css/storefront.css`, `marketplace/public/js/storefront.js` (`initCatalog`)
- Create: `marketplace/tests/e2e/catalog_filter.py`; README jadvaliga qator

**Interfaces:**
- Consumes: `catalog.facets`, element `colors`/`sizes` (Task 1).
- Markup kalitlari (JS shularga tayanadi): `[data-price-range]` (ichida `input[type=range][data-range-min]`, `[data-range-max]`, raqam maydonlari mavjud `[data-min]`, `[data-max]`, `min`/`max` atributlari = facets chegarasi), `input[data-facet="colors"][value]`, `button[data-facet="sizes"][data-value]` (`aria-pressed`), `[data-sale-only]`, mavjud `[data-instock]`, `[data-more-colors]`, `[data-filter-sheet]`, `[data-filter-open]`, `[data-filter-close]`, `[data-filter-apply]` (matni «N ta mahsulotni ko‘rsatish»).
- Kartada ro'yxatlar `|` bilan: `data-colors="Oq|Ko‘k"`; JS `split("|")` qiladi; Jinja autoescape apostrofni o'zi qochiradi.

- [ ] **Step 1: e2e skript (yiqiladigan)** `catalog_filter.py` — `nafis-tekstil` (variantli vitrina) va `bunyod-mebel` (katalog), 1440 va 390 kenglikda: slayder maydonlari do'kon min/max bilan to'lgan; «gacha» ga min-1 yozilsa qisiladi; bitta rang tanlansa ko'rinadigan har kartaning `data-colors` ida shu rang; o'lcham + rang birga = kesishma; «Chegirmadagilar» — faqat `data-sale`; 390 da `[data-filter-open]` oynani ochadi, `document.body` aylanmaydi, Esc yopadi, «ko‘rsatish» tugmasidagi son = ko'rinadigan kartalar; «Filtrni tozalash» → hamma karta, badge yashirin; `pageerror` yo'q; skrinshotlar.
- [ ] **Step 2:** Ishga tushirish → FAIL (`[data-price-range]` yo'q).
- [ ] **Step 3:** Makro + shablonlar + CSS (kompyuter: chap ustun; < 1024px: `.sf-filters` pastdan oyna `position: fixed`, `max-height: 85vh`, ichki aylanish, kategoriyalar oynada yashirin — chiplar bor). Slayder: ikki `range` ustma-ust, tanlangan oraliq `--brand` rangida.
- [ ] **Step 4:** JS: `state` ga `colors: Set`, `sizes: Set`, `sale: false`; `apply()` shartlari; filtr soni = narx(1) + rang(1) + o'lcham(1) + chegirma + sotuvda; slayder↔maydon sinxron (yozishda `change`da qisish, `input`da filtr); oyna ochish/yopish, `body` qulfi, Esc, `matchMedia('(min-width: 1024px)')` o'zgarsa yopish; reset hammasini qaytaradi.
- [ ] **Step 5:** e2e → PASS; `catalog_category.py`, `side_cart.py`, `cart_must.py` → PASS; to'liq `bench run-tests --app marketplace` → OK.
- [ ] **Step 6:** Commit, push.
