# 2-qism: tovar sharhlari (uzum kabi) — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Customers rate delivered products (1–5 stars + text, editable at most 2 times) from a new Profil page; reviews show on the product page above «O‘xshash mahsulotlar» and as ★ on product cards; managers answer them from a Desk list «Izohlar».

**Architecture:** New doctype `Tovar Sharhi` (shop-scoped like `Sayt Mijozi`), business logic in a new `P/sharh.py`, thin guest-API wrappers in `P/api.py`, a new storefront page `/s/<shop>/baholash`, a Jinja macro for the reviews block on the product page, `aggregateRating` in `seo.product_schema`, rating keys added to the cached catalog cards.

**Tech Stack:** Frappe 16 / ERPNext 16, Jinja www pages, vanilla JS (`storefront.js` `api()` helper at :1095), CSS, Frappe `UnitTestCase`, Playwright (python).

**Spec:** `docs/superpowers/specs/2026-12-06-coin-referal-sharh-design.md` (section 2)

## Global Constraints

- Same as part 1 (`docs/superpowers/plans/2026-12-06-1-tovar-sahifa-oferta.md` → Global Constraints): branch `feat/coin-sharh`, no push/deploy, Uzbek text, `field_order` rule, mobile unchanged except new blocks, start/stop bench around tests, site `marketplace.local`.
- **Per-shop isolation:** every query filters by `shop`; `Tovar Sharhi` gets `permission_query_conditions` (`shop_query(user, "Tovar Sharhi")`) and `has_permission` (`shop_doc_has_permission`) in `P/hooks.py` (blocks :195-237).
- «Delivered» (topshirilgan) = Sales Order `docstatus = 1`, same `customer` and `shop`, `payment_status != "Bekor"`, and (`mp_delivered_at` is set **or** `per_delivered >= 100` **or** `status in ("Completed", "To Bill")`).
- One review per (shop, customer, item). Edit limit: `TAHRIR_LIMIT = 2`.
- Review text and manager answer are user input: always rendered escaped (`| e`), stored stripped, max 2000 characters.

## Review Focus

1. Review text containing `<script>` or HTML: shows as plain text on the product page and in Profil. Test in Task 4 (`test_review_block_escapes_html`).
2. Two quick «Yuborish» clicks (double submit): only one review is stored. Test in Task 2 (`test_one_review_per_item`) plus the button disabled while the request runs (Task 3).
3. A product bought in two delivered orders: shows once in «Baholanmagan», and after rating it disappears from there. Test in Task 2 (`test_baholanmagan_lists_delivered_items_only`).
4. Another shop's manager opening `/app/tovar-sharhi`: sees only their own shop's reviews. Test in Task 1 (`test_permission_query_is_shop_scoped`).
5. A customer with an empty name: the review shows «Mijoz», not an empty string. Test in Task 2 (`test_qisqa_ism`).

---

### Task 1: `Tovar Sharhi` doctype + manager list

**Files:**
- Create: `P/marketplace/doctype/tovar_sharhi/{__init__.py, tovar_sharhi.json, tovar_sharhi.py, tovar_sharhi.js, tovar_sharhi_list.js}`
- Modify: `P/permissions.py` (add `tovar_sharhi_query`), `P/hooks.py` (query + has_permission entries)
- Modify: `P/dokon/sidebar/dokon/dokon.json` (Sidebar Item «Izohlar», `link_type: "DocType"`, `link_to: "Tovar Sharhi"`, icon `message-square`, right after «Sayt mijozlari»; renumber following `idx`), `P/sotuv/sidebar/sotuv/sotuv.json` (same item after «Murojaatlar»)
- Test: `P/tests/test_sharh.py`

**Interfaces:**
- Produces: doctype `Tovar Sharhi`, autoname `format:SH-{#####}`, `title_field: item_name`, sort `creation desc`. Fields in order: `shop` (Link Shop, reqd, read_only), `item` (Link Item, reqd, read_only), `item_name` (Data, fetch_from `item.item_name`, read_only), `customer` (Link Customer, reqd, read_only), `sayt_mijozi` (Link Sayt Mijozi, read_only), `sales_order` (Link Sales Order, read_only), `mijoz_ismi` (Data, read_only), `column_break_1`, `baho` (Int, reqd, read_only), `holat` (Select `Chop etilgan\nYashirilgan`, default `Chop etilgan`, in_standard_filter), `tahrir_soni` (Int, default 0, read_only), `sb_matn` (Section Break), `matn` (Small Text, read_only), `javob` (Small Text, label «Do‘kon javobi»), `javob_bergan` (Link User, read_only), `javob_vaqti` (Datetime, read_only). Permissions: System Manager and Marketplace Manager read/write/delete/report/export; Shop Seller and Shop Sales Manager read/write/report (no create, no delete).
- Produces: `permissions.tovar_sharhi_query(user=None) -> str`.

- [ ] **Step 1: Write the failing tests** (`P/tests/test_sharh.py`, `UnitTestCase`, rollback in tearDown, shops via `frappe.get_all("Shop", pluck="name", limit=2)`; skip when fewer than needed):
```python
def test_baho_must_be_1_to_5(self):
    for bad in (0, 6):
        with self.assertRaises(frappe.ValidationError):
            make_review(self.shop, self.customer, self.item, baho=bad)

def test_javob_sets_author_and_time(self):
    doc = make_review(self.shop, self.customer, self.item, baho=5)
    doc.javob = "Rahmat!"; doc.save(ignore_permissions=True)
    self.assertEqual(doc.javob_bergan, frappe.session.user)
    self.assertTrue(doc.javob_vaqti)

def test_permission_query_is_shop_scoped(self):
    with patch("marketplace.permissions.get_user_shop", return_value=self.shop), \
         patch("marketplace.permissions._no_shop_access", return_value=False):
        self.assertIn(frappe.db.escape(self.shop), permissions.tovar_sharhi_query("x@y.uz"))
```
`make_review(...)` is a module-level helper that inserts a `Tovar Sharhi` with `ignore_permissions=True`.
- [ ] **Step 2: Run** `--module marketplace.tests.test_sharh`, expect FAIL (doctype missing).
- [ ] **Step 3: Implement** the doctype files, then migrate. `TovarSharhi.validate`: `baho` int in 1..5 else `frappe.throw(_("Baho 1 dan 5 gacha bo‘lishi kerak"))`; strip `matn`/`javob` and cut to 2000; when `javob` changed and non-empty set `javob_bergan = frappe.session.user`, `javob_vaqti = now_datetime()`. On update and on trash: `storefront.clear_catalog_cache(shop)` (ratings live in the catalog cache, Task 4). List view: indicator «Javobsiz» (orange) when `holat == "Chop etilgan"` and no `javob`, «Javob berilgan» (green), «Yashirilgan» (gray); list fields `item_name, baho, mijoz_ismi`.
- [ ] **Step 4: Run tests, expect PASS.**
- [ ] **Step 5: Commit** `feat: Tovar Sharhi doctype va «Izohlar» ro‘yxati (har do‘konga alohida)`.

### Task 2: `sharh.py` logic + API

**Files:**
- Create: `P/sharh.py`
- Modify: `P/api.py` (three wrappers)
- Test: `P/tests/test_sharh.py`

**Interfaces:**
- Consumes: `Tovar Sharhi` (Task 1); `telegram_bot.send_to_shop(shop, text, with_admin=False)`; `storefront.get_catalog(shop)` card `thumb`.
- Produces:
  - `TAHRIR_LIMIT = 2`
  - `qisqa_ism(full_name: str | None) -> str` — `"Ismoil Erkinov"` → `"Ismoil E."`, `"Ismoil"` → `"Ismoil"`, empty → `"Mijoz"`.
  - `baholanmagan(customer: str, shop: str) -> list[dict]` — keys `item, item_name, thumb, sales_order, sana` (`dd.mm.yyyy` of the latest delivery), one row per item, newest first, only delivered items without a review.
  - `mening_sharhlarim(customer: str, shop: str) -> list[dict]` — keys `name, item, item_name, thumb, baho, matn, javob, tahrir_qoldi, sana`.
  - `yozish(customer: str, shop: str, item: str, baho: int, matn: str) -> str` — returns the new review name.
  - `tahrirlash(customer: str, shop: str, name: str, baho: int, matn: str) -> int` — returns edits left.
  - `tovar_sharhlari(shop: str, item: str, start: int = 0, limit: int = 10) -> dict` — `{"ortacha": float (1 decimal), "soni": int, "taqsimot": {5: n, 4: n, 3: n, 2: n, 1: n}, "sharhlar": [{"ism", "sana", "baho", "matn", "javob"}]}`; only `holat == "Chop etilgan"`; `sharhlar` newest first, sliced by start/limit; `ortacha`/`soni`/`taqsimot` over all published.
  - `reytinglar(shop: str) -> dict[str, tuple[float, int]]` — item → (ortacha, soni), published only, one grouped SQL query.
  - `xabar(name: str) -> None` — Telegram notice to the shop about a new review (background job).
  - API (in `P/api.py`, `@frappe.whitelist(allow_guest=True, methods=["POST"])`, customer from `_require_customer()`, shop via `storefront.get_shop(shop).name`): `sharh_yozish(shop, item, baho, matn)`, `sharh_tahrirlash(shop, name, baho, matn)`; and `@frappe.whitelist(allow_guest=True, methods=["GET"])` `sharhlar(shop, item, start=0)` → `tovar_sharhlari(...)`.

- [ ] **Step 1: Write the failing tests.** Add a module-level helper `delivered_order(shop, customer, item, **so)` that builds a Sales Order with `frappe.get_doc({...}).db_insert()` plus one `Sales Order Item` child via `db_insert()` (no ERPNext validation), defaults `docstatus=1, mp_delivered_at=now_datetime(), payment_status="To'langan"`, overridable by `**so`. Use an existing published Item of the shop (`Item {shop, is_published: 1}`) and a Customer created like `test_phone_login.make_customer`.
```python
def test_baholanmagan_lists_delivered_items_only(self):
    delivered_order(self.shop, self.customer, self.item)
    delivered_order(self.shop, self.customer, self.item)                       # ikkinchi marta
    delivered_order(self.shop, self.customer, self.item2, mp_delivered_at=None, per_delivered=0)
    delivered_order(self.shop, self.customer, self.item3, payment_status="Bekor")
    self.assertEqual([r["item"] for r in sharh.baholanmagan(self.customer, self.shop)], [self.item])
    sharh.yozish(self.customer, self.shop, self.item, 5, "Zo‘r")
    self.assertEqual(sharh.baholanmagan(self.customer, self.shop), [])

def test_yozish_rejects_not_bought_item(self):
    with self.assertRaises(frappe.ValidationError):
        sharh.yozish(self.customer, self.shop, self.item2, 5, "x")

def test_one_review_per_item(self):
    delivered_order(self.shop, self.customer, self.item); delivered_order(self.shop, self.customer, self.item)
    sharh.yozish(self.customer, self.shop, self.item, 5, "a")
    with self.assertRaises(frappe.ValidationError):
        sharh.yozish(self.customer, self.shop, self.item, 4, "b")

def test_tahrirlash_two_times_then_blocked(self):
    delivered_order(self.shop, self.customer, self.item)
    name = sharh.yozish(self.customer, self.shop, self.item, 3, "a")
    self.assertEqual(sharh.tahrirlash(self.customer, self.shop, name, 4, "b"), 1)
    self.assertEqual(sharh.tahrirlash(self.customer, self.shop, name, 5, "c"), 0)
    with self.assertRaises(frappe.ValidationError):
        sharh.tahrirlash(self.customer, self.shop, name, 5, "d")
    self.assertEqual(frappe.db.get_value("Tovar Sharhi", name, ["baho", "matn"]), (5, "c"))

def test_tahrirlash_foreign_review_forbidden(self):
    delivered_order(self.shop, self.customer, self.item)
    name = sharh.yozish(self.customer, self.shop, self.item, 3, "a")
    with self.assertRaises(frappe.PermissionError):
        sharh.tahrirlash(self.other_customer, self.shop, name, 1, "x")

def test_tovar_sharhlari_average_and_hidden(self):
    make_review(self.shop, self.customer, self.item, baho=5)
    make_review(self.shop, self.other_customer, self.item, baho=4)
    make_review(self.shop, self.third_customer, self.item, baho=1, holat="Yashirilgan")
    r = sharh.tovar_sharhlari(self.shop, self.item)
    self.assertEqual((r["ortacha"], r["soni"], r["taqsimot"][5], r["taqsimot"][1]), (4.5, 2, 1, 0))

def test_new_review_notifies_shop(self):
    delivered_order(self.shop, self.customer, self.item)
    with patch("frappe.enqueue") as enq:
        name = sharh.yozish(self.customer, self.shop, self.item, 4, "Yaxshi")
    self.assertEqual(enq.call_args.kwargs["name"], name)
    with patch("marketplace.telegram_bot.send_to_shop") as send:
        sharh.xabar(name)
    self.assertEqual(send.call_args.args[0], self.shop)
    self.assertIn("Yaxshi", send.call_args.args[1])

def test_qisqa_ism(self):
    self.assertEqual([sharh.qisqa_ism(x) for x in ("Ismoil Erkinov", "Ismoil", "", None)],
                     ["Ismoil E.", "Ismoil", "Mijoz", "Mijoz"])
```
- [ ] **Step 2: Run, expect FAIL** (`sharh` module missing).
- [ ] **Step 3: Implement.** `yozish`: item must be in `baholanmagan(...)` else `frappe.throw(_("Bu tovarni hali olmagansiz yoki allaqachon baholagansiz"))`; set `sales_order` (latest delivered), `sayt_mijozi` (`Sayt Mijozi {shop, customer}`), `mijoz_ismi = qisqa_ism(Customer.customer_name)`; insert with `ignore_permissions=True`. Uniqueness is re-checked inside `yozish` right before insert, under `frappe.db.sql("select name from tabCustomer where name=%s for update", customer)` so two parallel requests cannot both pass. Notify: `frappe.enqueue("marketplace.sharh.xabar", name=name, enqueue_after_commit=True)`; `xabar(name: str) -> None` calls `send_to_shop(shop, text, with_admin=False)` inside try/except + `frappe.log_error`; text: `⭐ Yangi sharh: {item_name} — {baho}/5\n{matn[:200]}\n{frappe.utils.get_url('/app/tovar-sharhi/' + name)}`. `tahrirlash`: own review only (`customer` match) else `frappe.PermissionError`; `tahrir_soni >= TAHRIR_LIMIT` → `frappe.throw(_("Sharhni faqat 2 marta tahrirlash mumkin"))`; else update baho/matn, `tahrir_soni += 1`.
- [ ] **Step 4: Run tests, expect PASS.**
- [ ] **Step 5: Commit** `feat: sharh yozish/tahrirlash (2 marta), baholanmagan tovarlar, Telegram xabar`.

### Task 3: Profil → «Buyurtmalarni baholash» page

**Files:**
- Create: `P/www/storefront/baholash.py`, `P/www/storefront/baholash.html`
- Modify: `P/hooks.py` route `{"from_route": "/s/<shop>/baholash", "to_route": "storefront/baholash"}`
- Modify: `P/www/storefront/profil.html` (new `pf-card` «Buyurtmalarni baholash» after «Aktiv buyurtmalar»: count of unrated, link «Baholash»), `P/templates/storefront/macros.html` `profile_side` (nav link «Baholash» with count badge), `P/phone_login.py` `page_context` (add `context.baholanmagan_soni` when logged in)
- Modify: `P/templates/storefront/icons.html` (add `<symbol id="i-star">` — a filled 24×24 star path), `P/public/js/storefront.js` (`initReviews()`), `P/public/css/storefront.css` (stars, review cards)
- Test: `P/tests/test_sharh.py` (route), Playwright throwaway `e2e_baholash.py` in the scratchpad

**Interfaces:**
- Consumes: `sharh.baholanmagan`, `sharh.mening_sharhlarim`, `sharh.TAHRIR_LIMIT`; API `sharh_yozish`, `sharh_tahrirlash` via `api(method, data)`.
- Produces: a generic tab switcher — refactor `initOrderTabs` into `initTabs(root)` working on any `[data-tabs]` container with `[data-tab]`/`[data-tab-panel]` (orders keep their `#barchasi` hash behaviour via `data-hash-all="barchasi"`; baholash uses `data-hash-all="izohlar"` for its second tab).

- [ ] **Step 1: Write the failing tests**: route present in `hooks.website_route_rules`; `baholash.get_context` for a guest raises `frappe.Redirect` to `/s/<shop>/profil` (patch `customers.current_customer` → None). Playwright: logged-in customer with one delivered order (create it with the Task 2 helper through `bench console`, commit) sees it under «Baholanmagan», clicks 4th star, types text, «Yuborish» → card moves to «Izoh qoldirganlar»; «Tahrirlash» twice works, then the button reads «Tahrirlash yopilgan» and is disabled.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.** Page layout like `orders.html` (shop_top, `pf-grid` with `profile_side`, `h1.pf-title` «Buyurtmalarni baholash»), tabs «Baholanmagan N» / «Izoh qoldirganlar N». Unrated card: thumb, item name (link to product), «{sana} da topshirildi», five star buttons (`role="radiogroup"`, each `aria-label="N yulduz"`), textarea (maxlength 2000, placeholder «Tovar haqida fikringiz»), «Yuborish» (disabled until a star is chosen and while the request runs). Reviewed card: stars, text, «Do‘kon javobi» if any, «Tahrirlash (yana N marta)» → the same inline form prefilled; at 0 → disabled «Tahrirlash yopilgan». After a successful call, update the cards in place (no reload) and the tab counters. Errors show in the card (`.gl-err` style).
- [ ] **Step 4: Run, expect PASS**; screenshots at 390px and 1440px.
- [ ] **Step 5: Commit** `feat: Profil — «Buyurtmalarni baholash» sahifasi`.

### Task 4: Reviews on the product page, ★ on cards, Google rating

**Files:**
- Modify: `P/www/storefront/product.py` (context `sharh = sharh.tovar_sharhlari(shop.name, product.code)`; pass it to `seo.product_schema`)
- Modify: `P/seo.py:87` `product_schema(shop, product, url, sharh=None)`
- Modify: `P/www/storefront/product.html` (rating line under h1; reviews section between `.sf-product` and `.sf-related`)
- Modify: `P/templates/storefront/macros.html` (new `review_block(sharh, item)` macro; ★ line in `product_card` when `p.rating`)
- Modify: `P/storefront.py` `_build_catalog` (:155-214) — add `rating` (float) and `reviews` (int) to each card from `sharh.reytinglar(shop)`
- Modify: `P/public/js/storefront.js` («Yana ko‘rsatish» → `GET sharhlar` with `start`), `P/public/css/storefront.css`
- Test: `P/tests/test_sharh.py`, `P/tests/test_seo.py`

**Interfaces:**
- Consumes: `sharh.tovar_sharhlari`, `sharh.reytinglar`, API `sharhlar`.

- [ ] **Step 1: Write the failing tests**
```python
# test_seo.py
def test_product_schema_has_aggregate_rating(self):
    s = {"ortacha": 4.5, "soni": 2, "sharhlar": [{"ism": "Ali V.", "sana": "05.12.2026", "baho": 5, "matn": "Zo‘r", "javob": ""}]}
    ld = seo.product_schema(shop, product, "https://x/p/1", sharh=s)
    self.assertEqual(ld["aggregateRating"], {"@type": "AggregateRating", "ratingValue": 4.5, "reviewCount": 2, "bestRating": 5, "worstRating": 1})
    self.assertEqual(ld["review"][0]["reviewRating"]["ratingValue"], 5)

def test_product_schema_without_reviews_has_no_rating(self):
    self.assertNotIn("aggregateRating", seo.product_schema(shop, product, "https://x/p/1", sharh={"soni": 0}))

# test_sharh.py
def test_review_block_escapes_html(self):
    s = {"ortacha": 5.0, "soni": 1, "taqsimot": {5: 1, 4: 0, 3: 0, 2: 0, 1: 0},
         "sharhlar": [{"ism": "A", "sana": "01.01.2026", "baho": 5, "matn": "<script>x</script>", "javob": "<b>j</b>"}]}
    html = frappe.render_template('{% from "marketplace/templates/storefront/macros.html" import review_block %}{{ review_block(s, "ITEM") }}', {"s": s})
    self.assertNotIn("<script>", html); self.assertIn("&lt;script&gt;", html); self.assertNotIn("<b>j</b>", html)

def test_catalog_cards_carry_rating(self):
    make_review(self.shop, self.customer, self.item, baho=4)
    storefront.clear_catalog_cache(self.shop)
    card = next(p for p in storefront.get_catalog(self.shop)["products"] if p["code"] == self.item)
    self.assertEqual((card["rating"], card["reviews"]), (4.0, 1))
```
(Adjust `get_catalog(...)["products"]` to the real return shape of `get_catalog`.)
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.**
  - Under h1 (only when `sharh.soni`): `<a class="sf-rating" href="#sharhlar">★ {{ sharh.ortacha }} · {{ sharh.soni }} ta sharh</a>`.
  - `review_block`: `<section class="sf-reviews" id="sharhlar">` with h2 «Sharhlar», summary (big average, stars, «N ta sharh»), 5→1 distribution bars, review cards (stars, `ism | e`, `sana`, `matn | e`, and if `javob`: «Do‘kon javobi» box with `javob | e`), «Yana ko‘rsatish» button when `soni > len(sharhlar)`. With no reviews the section is not rendered.
  - Card: under the price `<span class="sf-card__rating">★ {{ p.rating }} ({{ p.reviews }})</span>` only when `p.reviews`.
  - `product_schema`: when `sharh and sharh.get("soni")` add `aggregateRating` exactly as in the test and up to 5 `review` objects (`author` `{"@type": "Person", "name": ism}`, `reviewBody`, `reviewRating` with `ratingValue`, `bestRating: 5`).
- [ ] **Step 4: Run tests, expect PASS**; then the whole app suite. Playwright: product with a review shows the block above «O‘xshash mahsulotlar» at 390px and 1440px; screenshots.
- [ ] **Step 5: Commit** `feat: tovar sahifasida sharhlar, kartalarda reyting, Google uchun aggregateRating`. Stop the bench.
