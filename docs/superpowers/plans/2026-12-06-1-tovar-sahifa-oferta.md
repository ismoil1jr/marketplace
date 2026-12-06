# 1-qism: kompyuterda tovar sahifasi, «Aktiv» tab, oferta — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** On desktop the product buy box stays visible however long the description is; «Buyurtmalarim» opens on «Aktiv»; SMS login requires ticking «Ommaviy oferta» consent, and each shop has an oferta page.

**Architecture:** Template/CSS change in the existing vitrina product page (description moves into its own section; the right column becomes sticky). Oferta: two Shop fields + one Sayt Mijozi field, a small `marketplace/oferta.py` that returns the shop's text or a default Jinja template, a new `/s/<shop>/oferta` page, a checkbox in the shared `phone_flow` macro, and a server-side check in `api.sms_code`.

**Tech Stack:** Frappe 16 / ERPNext 16, Jinja www pages, vanilla JS (`public/js/storefront.js`), CSS (`public/css/storefront.css`), Frappe `UnitTestCase`, Playwright (python) for browser checks.

**Spec:** `docs/superpowers/specs/2026-12-06-coin-referal-sharh-design.md` (section 1)

## Global Constraints

- Repo: `/home/ismoil/marketplace-bench/apps/marketplace`, branch `feat/coin-sharh`. Commit locally only. **Never `git push`, never add/change remotes, never deploy.**
- `P` = `/home/ismoil/marketplace-bench/apps/marketplace/marketplace`. Site: `marketplace.local`, served on http://127.0.0.1:8001.
- All user-facing text, comments and docstrings in Uzbek (Latin). Templates use typographic `‘ ’` in o‘/g‘ like the surrounding code.
- Every doctype JSON: `field_order` must equal the order of `fields` (`P/tests/test_doctype_json.py` enforces it).
- Mobile layout (<640px) must look the same as before, apart from the consent checkbox.
- Do not touch `/home/ismoil/call_ai`.
- Tests: `cd /home/ismoil/marketplace-bench && bench --site marketplace.local run-tests --app marketplace --module <module>`. `bench run-tests` needs the bench redis: start `bench start` in the background before testing, and when the task is finished stop it with `PG=$(ps -o pgid= -p $(pgrep -f 'honcho start' | head -1)); kill -TERM -- -$PG`, then confirm with `ss -ltnp | grep 8001` (no output). Run `bench --site marketplace.local migrate` after doctype JSON changes.
- Local SMS login code is `4444` (`phone_login.local_test_code`).

## Review Focus

1. Mobile (390px): the description must stay fully readable above the fixed bottom buy bar after scrolling to the end. Test in Task 1 step 1 (Playwright).
2. Desktop with a very long description: the «Savatga qo‘shish» button must be inside the viewport when the page is scrolled to the end of the description. Test in Task 1 step 1.
3. Someone calls `/api/method/marketplace.api.sms_code` directly without the checkbox: no SMS is sent. Test in Task 3 (`test_login_needs_oferta`).
4. Phone change in Profil (`purpose="phone"`) must not ask for oferta again. Test in Task 3 (`test_phone_change_needs_no_oferta`).
5. A shop with no legal name or STIR filled: the oferta page must still render (falls back to `shop_name`, hides the empty STIR line). Test in Task 3 (`test_default_text_without_legal_info`).

---

### Task 1: Sticky buy box on desktop

**Files:**
- Modify: `P/www/storefront/product.html:56-112` (move `.sf-desc` out of `.sf-sheet`)
- Modify: `P/public/css/storefront.css` (mobile rules near :385-403, desktop block at :520, rules :559-584)
- Test: `/tmp/claude-1000/s/212996164051/scratchpad/e2e_product_layout.py` (Playwright, throwaway, not committed)

**Interfaces:**
- Produces: a `<section class="sf-about">` inside `.sf-product`, after `.sf-sheet`, containing `<h2 class="sf-h2 sf-about__title">Tavsif</h2>` (hidden below 640px) and the existing `<div class="sf-desc">`. Part 2 inserts its reviews section between `.sf-product` and `.sf-related`.

- [ ] **Step 1: Write the Playwright check**

The script logs nothing in. It picks any published product with a description (query `bench --site marketplace.local console` or the catalog JSON). If none has a long description, it pads `.sf-desc` in the page via JS to 4000 characters before measuring. Checks:
```python
# 1440x900
page.set_viewport_size({"width": 1440, "height": 900})
page.goto(f"{BASE}/s/{shop}/p/{item}")
assert page.locator(".sf-sheet .sf-desc").count() == 0          # tavsif o'ng ustunda emas
assert page.locator(".sf-about .sf-desc").count() == 1
page.locator(".sf-about").evaluate("e => e.scrollIntoView({block: 'end'})")
box = page.locator(".sf-buy").bounding_box()
assert 0 <= box["y"] and box["y"] + box["height"] <= 900        # tugma ko'rinib turibdi
# 390x844
page.set_viewport_size({"width": 390, "height": 844})
page.reload()
page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
desc = page.locator(".sf-desc").bounding_box(); buy = page.locator(".sf-buy").bounding_box()
assert desc["y"] + desc["height"] <= buy["y"] + 1                # tavsif buy bar ortida qolmaydi
assert not page.locator(".sf-about__title").is_visible()        # mobilda sarlavha yo'q
```
Save screenshots at both widths next to the script.

- [ ] **Step 2: Run it, expect FAIL** on the first assert (`.sf-sheet .sf-desc` count is 1). Start the bench first (see Global Constraints).

- [ ] **Step 3: Change the template and CSS**

- Template: remove line 84 from the sheet. After `</section>` of `.sf-sheet` (still inside `.sf-product`), add `{% if product.description %}<section class="sf-about">…</section>{% endif %}`. `.sf-delivery` stays in the sheet.
- CSS, mobile: `.sf-about` continues the white sheet (`background: var(--surface)`, horizontal padding `var(--gutter)`); move the buy-bar bottom padding `calc(var(--buy-h,150px) + 24px)` from `.sf-sheet` to `.sf-about` when it exists (`.sf-sheet:has(+ .sf-about) { padding-bottom: 0 }`). Hide `.sf-about__title` below 640px.
- CSS, ≥640 (block at :520): `.sf-product` gets `grid-template-areas: "gallery sheet" "about sheet"`; `.sf-gallery` → `grid-area: gallery`, drop its `position: sticky`; `.sf-sheet` → `grid-area: sheet; align-self: start; position: sticky; top: 104px`; `.sf-about` → `grid-area: about`, no background, show the title.

- [ ] **Step 4: Run the Playwright check, expect PASS**, and look at both screenshots yourself (gallery not overlapping the description, nothing clipped).

- [ ] **Step 5: Commit**
```bash
git add marketplace/www/storefront/product.html marketplace/public/css/storefront.css
git commit -m "feat: kompyuterda tovar sahifasi — narx va «Savatga qo‘shish» doim ko‘rinadi, tavsif alohida bo‘limda"
```

### Task 2: «Aktiv» tab first

**Files:**
- Modify: `P/www/storefront/orders.html:19-45`
- Modify: `P/public/js/storefront.js:1539-1561` (`initOrderTabs`)
- Modify: `P/www/storefront/profil.html:24` (link)
- Test: `/tmp/claude-1000/s/212996164051/scratchpad/e2e_orders_tab.py` (Playwright, throwaway)

- [ ] **Step 1: Write the Playwright check**: log in by SMS (`+998 90 000 00 01`, code `4444`; tick the oferta box if Task 3 is already done), open `/s/<shop>/buyurtmalarim`, assert the first `[role=tab]` text starts with `Aktiv`, it has `aria-selected="true"`, and `#panel-active` is visible. Open `/s/<shop>/buyurtmalarim#barchasi`, assert `#panel-all` is visible.
- [ ] **Step 2: Run it, expect FAIL** (first tab is «Barcha buyurtmalar»).
- [ ] **Step 3: Implement**: swap the two tab buttons and the two panels; «Aktiv» gets `aria-selected="true"`, its panel loses `hidden`, the «all» panel gets `hidden`. In `initOrderTabs`: default `pick(location.hash === "#barchasi" ? "all" : "active")`; `replaceState` writes `#barchasi` for «all» and no hash for «active». Profil link «Barcha buyurtmalar» → `{{ base }}/buyurtmalarim#barchasi`. Update the template comment at orders.html:18.
- [ ] **Step 4: Run it, expect PASS.**
- [ ] **Step 5: Commit** `feat: Buyurtmalarim — avval «Aktiv» tab`.

### Task 3: Oferta consent + oferta page

**Files:**
- Modify: `P/marketplace/doctype/shop/shop.json` — after `stir`: `sb_oferta` (Section Break, label «Ommaviy oferta», collapsible 1), `oferta_matni` (Text Editor, label «Oferta matni», description «Bo‘sh bo‘lsa — standart shablon (do‘kon nomi, STIR, call-center raqami bilan). Matnni rahbar yoki yurist tasdiqlashi kerak.»), `qaytarish_komissiya` (Percent, label «Pulni qaytarish komissiyasi, %», default 0). Same permlevel as `legal_name`.
- Modify: `P/marketplace/doctype/sayt_mijozi/sayt_mijozi.json` — `oferta_rozilik` (Datetime, read_only, label «Ofertaga rozilik») after `device`.
- Create: `P/oferta.py`, `P/templates/storefront/oferta_default.html`
- Create: `P/www/storefront/oferta.py`, `P/www/storefront/oferta.html` (copy the structure of privacy.py / privacy.html)
- Modify: `P/hooks.py:132-143` — add `{"from_route": "/s/<shop>/oferta", "to_route": "storefront/oferta"}`
- Modify: `P/api.py:59` (`sms_code`), `P/api.py:74` (`sms_login`), `P/phone_login.py:219` (`login`), `:324` (`_remember`)
- Modify: `P/templates/storefront/macros.html:174-177` (checkbox), `:262` area (profile menu link «Ommaviy oferta»)
- Modify: `P/public/js/storefront.js:1168-1173, 1207-1210, 1285` (enable rule + payloads)
- Modify: `P/www/storefront/catalog.html:26` (footer link)
- Modify: `P/public/css/storefront.css` (checkbox style next to `.gl-fine--rule` at :1199)
- Test: `P/tests/test_oferta.py`

**Interfaces:**
- Produces: `oferta.oferta_html(shop: str) -> str`; `phone_login.check_oferta(purpose: str, oferta) -> None`; `phone_login.login(phone, code, rid, shop=None, oferta=False)`; `api.sms_code(..., oferta=0)`, `api.sms_login(..., oferta=0)`. JS sends `oferta: 1` with `sms_code` and `sms_login` when the box is ticked.

- [ ] **Step 1: Write the failing tests** in `P/tests/test_oferta.py` (`UnitTestCase`, `frappe.db.rollback()` in tearDown, reuse an existing shop like `test_phone_login.py:247`, skip if none):
```python
def test_login_needs_oferta(self):
    with self.assertRaises(frappe.ValidationError):
        phone_login.check_oferta("login", 0)
    phone_login.check_oferta("login", 1)          # xato yo'q

def test_phone_change_needs_no_oferta(self):
    phone_login.check_oferta("phone", 0)

def test_login_records_oferta_time(self):
    # test_phone_login.py setUp patch'lari kabi: verify, sms, captcha, commit
    phone_login.login(PHONE, "4444", rid, shop=self.shop, oferta=True)
    self.assertTrue(frappe.db.get_value("Sayt Mijozi", {"shop": self.shop, "phone": PHONE}, "oferta_rozilik"))

def test_default_text_uses_shop_details(self):
    frappe.db.set_value("Shop", self.shop, {"oferta_matni": "", "legal_name": "TEST MCHJ", "stir": "123456789", "qaytarish_komissiya": 10})
    html = oferta.oferta_html(self.shop)
    for s in ("TEST MCHJ", "123456789", "10%"):
        self.assertIn(s, html)

def test_custom_text_wins(self):
    frappe.db.set_value("Shop", self.shop, "oferta_matni", "<p>Bizning shartlar</p>")
    self.assertEqual(oferta.oferta_html(self.shop), "<p>Bizning shartlar</p>")

def test_default_text_without_legal_info(self):
    frappe.db.set_value("Shop", self.shop, {"oferta_matni": "", "legal_name": "", "stir": ""})
    html = oferta.oferta_html(self.shop)
    self.assertIn(frappe.db.get_value("Shop", self.shop, "shop_name"), html)
    self.assertNotIn("STIR:", html)

def test_route(self):
    from marketplace import hooks
    self.assertIn({"from_route": "/s/<shop>/oferta", "to_route": "storefront/oferta"}, hooks.website_route_rules)
```
- [ ] **Step 2: Run** `--module marketplace.tests.test_oferta`, expect FAIL (`check_oferta` / `oferta` module missing).
- [ ] **Step 3: Implement**
  - Doctype fields above, then `bench --site marketplace.local migrate`.
  - `phone_login.check_oferta(purpose, oferta)`: when `purpose == "login"` and not `cint(oferta)` → `frappe.throw(_("Ommaviy oferta shartlariga rozilik bildiring"))`. `api.sms_code` calls it before `send_code`.
  - `login(..., oferta=False)` passes it on to `_remember(shop, customer, phone, oferta=False)`, which sets `oferta_rozilik = now_datetime()` when `oferta` is truthy (latest consent wins). `api.sms_login` gains `oferta=0` and passes `cint(oferta)`.
  - `oferta.oferta_html(shop)`: returns `Shop.oferta_matni` when it has text (strip HTML to check emptiness), else `frappe.render_template("marketplace/templates/storefront/oferta_default.html", ctx)`. ctx: `seller` (legal_name or shop_name), `stir`, `phone` (Shop.phone), `komissiya` (`flt(qaytarish_komissiya)` formatted without trailing `.0`), `site` (`frappe.utils.get_url()`), `base` (`/s/<shop>`).
  - `oferta_default.html` sections (h2 + paragraphs), in this order: 1. Umumiy qoidalar (bu ommaviy oferta; saytda ro‘yxatdan o‘tish yoki buyurtma berish = shartlarga rozilik); 2. Buyurtma va to‘lov (narxlar saytda; to‘lov Click/Payme yoki naqd); 3. Yetkazib berish (shartlar tovar sahifasida va call-center orqali); 4. Qaytarish: «To‘langan buyurtmani mijoz qabul qilishi shart. Sotuvchi mijoz murojaatini ko‘rib chiqib, ayrim hollarda pulni qaytarishi mumkin; bunda to‘langan summadan {{ komissiya }}% xizmat haqi ushlab qolinadi.» (omit the commission clause when komissiya is 0); 5. Shaxsiy ma’lumotlar (link to `{{ base }}/maxfiylik`); 6. Sotuvchi: seller, `STIR: …` only if set, call-center phone only if set.
  - `www/storefront/oferta.py` + `.html`: like privacy (no login), `canonical_url = seo.shop_url(shop.name, "oferta")`, renders `{{ oferta_html }}` inside `.sf-narrow` with back button and h1 «Ommaviy oferta».
  - Checkbox (login purpose only), replacing the passive line 177 and placed above the send button: `<label class="gl-check"><input type="checkbox" data-oferta> <span><a href="{{ base }}/oferta" target="_blank" rel="noopener">Ommaviy oferta</a> shartlariga va <a href="{{ base }}/maxfiylik" target="_blank" rel="noopener">shaxsiy ma’lumotlar</a>ni qayta ishlashga roziman</span></label>`.
  - JS: the send button is enabled only when 9 digits are typed **and** (`[data-oferta]` is absent or checked); re-evaluate on checkbox `change`. Add `oferta: 1` to the `sms_code` and `sms_login` payloads when the box exists and is checked.
  - Footer (catalog.html:26): ` · <a href="/s/{{ shop.name | urlencode }}/oferta">Ommaviy oferta</a>`; profile menu: an «Ommaviy oferta» link next to the privacy link.
- [ ] **Step 4: Run the module tests, expect PASS**, then the whole app suite `--app marketplace` (report any failure by name, including ones you did not cause).
- [ ] **Step 5: Browser check** (Playwright, throwaway script in the scratchpad): on `/s/<shop>/profil` the «Kirish» button stays disabled with 9 digits until the box is ticked; login with `4444` works; `/s/<shop>/oferta` renders the default text with the shop name. Screenshot at 390px.
- [ ] **Step 6: Commit** `feat: kirishda ommaviy ofertaga rozilik, do‘kon oferta sahifasi`. Stop the bench.
