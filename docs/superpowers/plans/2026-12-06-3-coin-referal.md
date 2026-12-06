# 3-qism: coin + referal + coin do‘koni — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every site customer has a per-shop coin balance and a personal referral link; a friend who registers through it gives the owner +5 (or +0 if already known to the shop); customers spend coins on admin-defined «Coin tovarlari», which creates a lead for the manager; admins see and edit balances and a referral report.

**Architecture:** Balance cached in `Sayt Mijozi.coin`; every change is a row in the append-only `Coin Harakati` ledger, written only through `coin.harakat()` which locks the `Sayt Mijozi` row (`FOR UPDATE`). Referral code is captured from `?ref=` into an `mp_ref` cookie and settled inside `phone_login.login`. Coin shop = `Coin Tovar` + `Coin Buyurtma` doctypes, a new `/s/<shop>/coin` page, and a Murojaat with `manba = "Coin"`. Report = Script Report «Referal Hisobot».

**Tech Stack:** Frappe 16 / ERPNext 16, Jinja www pages, vanilla JS, CSS, Frappe `UnitTestCase`, Playwright (python).

**Spec:** `docs/superpowers/specs/2026-12-06-coin-referal-sharh-design.md` (section 3)

## Global Constraints

- Same as part 1 (`docs/superpowers/plans/2026-12-06-1-tovar-sahifa-oferta.md` → Global Constraints): branch `feat/coin-sharh`, no push/deploy, Uzbek text, `field_order` rule, start/stop bench around tests, site `marketplace.local`.
- **Per shop:** coins earned in shop A never count in shop B. Every new doctype with `shop` gets `permission_query_conditions` (`shop_query`) and `has_permission` (`shop_doc_has_permission`) in `P/hooks.py`.
- `REFERAL_COIN = 5`. Ledger types exactly: `Referal`, `Referal: oldin bor`, `Xarid`, `Qaytarildi`, `Admin`.
- «Known to the shop» (gives +0) = a `Sayt Mijozi` with this shop + phone already exists before this login, **or** a submitted Sales Order (`docstatus = 1`) in this shop whose `customer_phone` (last 9 digits) or whose Customer’s `mp_phone` matches.
- The person who registers gets nothing. Self-referral ignored. One ledger row per (owner, friend phone).
- Coin and referral code must never break SMS login: all referral work in `login()` is wrapped in try/except + `frappe.log_error`.
- Phone shown to customers masked: `+998 90 *** ** 67`.
- Balance never negative.

## Review Focus

1. Double click / two tabs on «Coin bilan olish» with balance for only one item: exactly one purchase, balance 0, never negative. Test in Task 3 (`test_sotib_ol_twice_balance_for_one`).
2. A referral link from shop A used to log in at shop B: no coins anywhere. Test in Task 2 (`test_code_from_other_shop_ignored`).
3. An exception inside referral settling: login still succeeds. Test in Task 2 (`test_login_survives_referral_error`).
4. Manager cancels a coin order twice (or reopens a cancelled one): coins refunded exactly once; reopening refused. Test in Task 3 (`test_bekor_refunds_once`).
5. A tampered `?ref=` value (`<script>`, 200 chars): no cookie is set. Test in Task 2 (`test_ref_cookie_only_for_valid_code`).

---

### Task 1: Ledger, balance, admin edit

**Files:**
- Modify: `P/marketplace/doctype/sayt_mijozi/sayt_mijozi.json` — new section `sb_coin` (label «Coin va referal») after `oferta_rozilik`/`device` block: `coin` (Int, label «Coin», default 0, **not** read_only), `referal_kod` (Data, unique, read_only, label «Referal kod»), `taklif_qilgan` (Link Sayt Mijozi, read_only, label «Kim taklif qilgan»). Give **Shop Seller** `write` permission (all other fields are already read_only).
- Modify: `P/marketplace/doctype/sayt_mijozi/sayt_mijozi.py` (admin-edit hook), `sayt_mijozi.js` (button «Coin tarixi» → Coin Harakati list filtered by this customer)
- Create: `P/marketplace/doctype/coin_harakati/{__init__.py, coin_harakati.json, coin_harakati.py}`
- Create: `P/coin.py`
- Modify: `P/permissions.py`, `P/hooks.py`
- Test: `P/tests/test_coin.py`

**Interfaces:**
- Produces doctype `Coin Harakati`: autoname `format:CH-{######}`, sort `creation desc`, `in_create: 1`, every field read_only: `shop` (Link Shop, reqd), `sayt_mijozi` (Link Sayt Mijozi, reqd), `miqdor` (Int), `qoldiq` (Int, balance after), `turi` (Select, the five types), `dost_telefon` (Data), `dost` (Link Sayt Mijozi), `coin_buyurtma` (Link Coin Buyurtma — create it in Task 3; until then use Data and switch the fieldtype in Task 3), `izoh` (Data). Permissions: System Manager/Marketplace Manager read/report/export; Shop Seller and Shop Sales Manager read/report.
- Produces in `P/coin.py`:
  - `REFERAL_COIN = 5`
  - `harakat(sayt_mijozi: str, miqdor: int, turi: str, **extra) -> str` — locks the row, refuses a negative result (`frappe.throw(_("Coin yetarli emas"))`), inserts the ledger row (with `qoldiq`), writes `Sayt Mijozi.coin` with `frappe.db.set_value(..., update_modified=False)`, returns the ledger name. `extra` keys: `dost_telefon, dost, coin_buyurtma, izoh`.
  - `ensure_kod(sayt_mijozi: str) -> str` — returns the existing `referal_kod` or creates one: 8 chars from `ABCDEFGHJKLMNPQRSTUVWXYZ23456789`, retried until unique.
  - `mask_phone(phone: str) -> str`
- Produces: `permissions.coin_harakati_query(user=None) -> str`.

- [ ] **Step 1: Write the failing tests** (`UnitTestCase`, rollback in tearDown, `make_sayt_mijozi(shop, phone)` helper inserting with `ignore_permissions`):
```python
def test_harakat_updates_balance_and_ledger(self):
    m = make_sayt_mijozi(self.shop, "+998900000101")
    coin.harakat(m, 5, "Referal", dost_telefon="+998900000102")
    coin.harakat(m, -3, "Xarid")
    self.assertEqual(frappe.db.get_value("Sayt Mijozi", m, "coin"), 2)
    rows = frappe.get_all("Coin Harakati", {"sayt_mijozi": m}, ["miqdor", "qoldiq"], order_by="creation asc")
    self.assertEqual([(r.miqdor, r.qoldiq) for r in rows], [(5, 5), (-3, 2)])

def test_harakat_never_negative(self):
    m = make_sayt_mijozi(self.shop, "+998900000103")
    with self.assertRaises(frappe.ValidationError):
        coin.harakat(m, -1, "Xarid")
    self.assertEqual(frappe.db.get_value("Sayt Mijozi", m, "coin"), 0)

def test_admin_edit_writes_ledger(self):
    m = make_sayt_mijozi(self.shop, "+998900000104")
    doc = frappe.get_doc("Sayt Mijozi", m); doc.coin = 12; doc.save(ignore_permissions=True)
    row = frappe.get_all("Coin Harakati", {"sayt_mijozi": m}, ["miqdor", "turi", "izoh"])[0]
    self.assertEqual((row.miqdor, row.turi), (12, "Admin"))
    self.assertIn(frappe.session.user, row.izoh)

def test_admin_cannot_set_negative(self):
    doc = frappe.get_doc("Sayt Mijozi", make_sayt_mijozi(self.shop, "+998900000105")); doc.coin = -1
    with self.assertRaises(frappe.ValidationError):
        doc.save(ignore_permissions=True)

def test_ensure_kod_is_stable_and_valid(self):
    m = make_sayt_mijozi(self.shop, "+998900000106")
    k = coin.ensure_kod(m)
    self.assertRegex(k, r"^[ABCDEFGHJKLMNPQRSTUVWXYZ23456789]{8}$")
    self.assertEqual(coin.ensure_kod(m), k)

def test_mask_phone(self):
    self.assertEqual(coin.mask_phone("+998901234567"), "+998 90 *** ** 67")
```
- [ ] **Step 2: Run** `--module marketplace.tests.test_coin`, expect FAIL.
- [ ] **Step 3: Implement**, migrate. `SaytMijozi.validate`: if not new and `coin` changed and not `self.flags.coin_ichki`: `coin < 0` → throw; else, after save (`on_update`), insert the ledger row `Admin` with `miqdor = new − old`, `qoldiq = new`, `izoh = f"Admin: {frappe.session.user}"` (insert the row directly — the balance is already saved, do not call `harakat()`). `harakat()` writes the balance with `db.set_value`, so it never triggers this hook.
- [ ] **Step 4: Run tests, expect PASS.**
- [ ] **Step 5: Commit** `feat: coin hisobi va Coin Harakati tarixi, admin o‘zgartirishi tarixga yoziladi`.

### Task 2: Referral link, cookie, settling at login

**Files:**
- Modify: `P/coin.py`, `P/phone_login.py:219` (`login`), `P/www/storefront/catalog.py`, `P/www/storefront/product.py`
- Test: `P/tests/test_coin.py`

**Interfaces:**
- Consumes: `harakat`, `REFERAL_COIN` (Task 1); `tg_login._listed`.
- Produces in `P/coin.py`:
  - `KOD_RE = re.compile(r"^[ABCDEFGHJKLMNPQRSTUVWXYZ23456789]{8}$")`
  - `remember_ref() -> None` — if `frappe.form_dict.ref` matches `KOD_RE`, `frappe.local.cookie_manager.set_cookie("mp_ref", ref, max_age=30*86400, httponly=True, samesite="Lax")`. Called at the top of `get_context` in catalog.py and product.py.
  - `yangi_mijozmi(shop: str, phone: str) -> bool` — the «known to the shop» rule, evaluated **before** `_remember` creates the row.
  - `referal(shop: str, phone: str, yangi: bool, kod: str | None) -> str | None` — returns the ledger name or None.
  - `havola(sayt_mijozi: str) -> str` — `f"{frappe.utils.get_url()}/s/{quote(shop)}?ref={ensure_kod(...)}"`.
- `login()` change: before `_remember`: `yangi = coin.yangi_mijozmi(shop, phone)` (in try); after `_remember`: `coin.referal(shop, phone, yangi, frappe.request.cookies.get("mp_ref") if frappe.request else None)` then `frappe.local.cookie_manager.delete_cookie("mp_ref")`; the whole block in try/except → `frappe.log_error(title="Referal")`.

- [ ] **Step 1: Write the failing tests**
```python
def test_new_friend_gives_5(self):
    owner = make_sayt_mijozi(self.shop, "+998900000201"); kod = coin.ensure_kod(owner)
    self.assertTrue(coin.yangi_mijozmi(self.shop, "+998900000202"))
    friend = make_sayt_mijozi(self.shop, "+998900000202")       # login _remember o'rniga
    coin.referal(self.shop, "+998900000202", True, kod)
    self.assertEqual(frappe.db.get_value("Sayt Mijozi", owner, "coin"), 5)
    self.assertEqual(frappe.db.get_value("Sayt Mijozi", friend, "taklif_qilgan"), owner)
    self.assertEqual(frappe.db.get_value("Sayt Mijozi", friend, "coin"), 0)

def test_known_friend_gives_0_row(self):
    owner = make_sayt_mijozi(self.shop, "+998900000203"); kod = coin.ensure_kod(owner)
    make_sayt_mijozi(self.shop, "+998900000204")
    self.assertFalse(coin.yangi_mijozmi(self.shop, "+998900000204"))
    coin.referal(self.shop, "+998900000204", False, kod)
    rows = frappe.get_all("Coin Harakati", {"sayt_mijozi": owner}, ["miqdor", "turi"])
    self.assertEqual([(r.miqdor, r.turi) for r in rows], [(0, "Referal: oldin bor")])

def test_friend_with_past_order_is_known(self):
    # test_sharh.delivered_order bilan shu do'konda customer_phone="+998 90 000 02 05" buyurtma
    self.assertFalse(coin.yangi_mijozmi(self.shop, "+998900000205"))

def test_member_of_other_shop_is_new_here(self):
    make_sayt_mijozi(self.other_shop, "+998900000206")
    self.assertTrue(coin.yangi_mijozmi(self.shop, "+998900000206"))

def test_self_referral_ignored(self):
    owner = make_sayt_mijozi(self.shop, "+998900000207")
    self.assertIsNone(coin.referal(self.shop, "+998900000207", False, coin.ensure_kod(owner)))

def test_code_from_other_shop_ignored(self):
    owner = make_sayt_mijozi(self.other_shop, "+998900000208")
    self.assertIsNone(coin.referal(self.shop, "+998900000209", True, coin.ensure_kod(owner)))
    self.assertEqual(frappe.db.get_value("Sayt Mijozi", owner, "coin"), 0)

def test_once_per_pair(self):
    owner = make_sayt_mijozi(self.shop, "+998900000210"); kod = coin.ensure_kod(owner)
    make_sayt_mijozi(self.shop, "+998900000211")
    coin.referal(self.shop, "+998900000211", True, kod)
    self.assertIsNone(coin.referal(self.shop, "+998900000211", True, kod))
    self.assertEqual(frappe.db.get_value("Sayt Mijozi", owner, "coin"), 5)

def test_ref_cookie_only_for_valid_code(self):
    frappe.local.cookie_manager = MagicMock()
    for bad in ("<script>", "A" * 200, "abcdefgh", ""):
        frappe.form_dict.ref = bad; coin.remember_ref()
    frappe.local.cookie_manager.set_cookie.assert_not_called()
    frappe.form_dict.ref = "ABCD2345"; coin.remember_ref()
    self.assertEqual(frappe.local.cookie_manager.set_cookie.call_args.args[:2], ("mp_ref", "ABCD2345"))

def test_login_credits_owner_from_cookie(self):
    # test_phone_login.py setUp patch'lari; frappe.request = MagicMock(cookies={"mp_ref": kod})
    phone_login.login("+998900000213", "4444", rid, shop=self.shop, oferta=True)
    self.assertEqual(frappe.db.get_value("Sayt Mijozi", owner, "coin"), 5)
    frappe.local.cookie_manager.delete_cookie.assert_any_call("mp_ref")

def test_login_survives_referral_error(self):
    with patch("marketplace.coin.referal", side_effect=Exception("boom")):
        self.assertIn("phone_masked", phone_login.login("+998900000214", "4444", rid, shop=self.shop, oferta=True))
```
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.** `yangi_mijozmi`: compare digits only (`right(regexp_replace(customer_phone, '[^0-9]', ''), 9)`) for the Sales Order check; Customer check via `mp_phone`. `referal`: owner = `Sayt Mijozi {referal_kod: kod}`; ignore when missing, other shop, same phone, or a ledger row with (owner, `dost_telefon`, turi in the two referral types) exists; friend = `Sayt Mijozi {shop, phone}`; `yangi` → `harakat(owner, REFERAL_COIN, "Referal", dost_telefon=phone, dost=friend)` and set friend `taklif_qilgan` (`db.set_value`); else `harakat(owner, 0, "Referal: oldin bor", ...)`.
- [ ] **Step 4: Run tests, expect PASS**, then `--module marketplace.tests.test_phone_login` (must stay green).
- [ ] **Step 5: Commit** `feat: referal havola — yangi do‘st +5, bazada bor +0, kirishda hisoblanadi`.

### Task 3: Coin shop — products, purchase, cancel

**Files:**
- Create: `P/marketplace/doctype/coin_tovar/…`, `P/marketplace/doctype/coin_buyurtma/…` (json, py, list js)
- Modify: `P/marketplace/doctype/coin_harakati/coin_harakati.json` (`coin_buyurtma` → Link Coin Buyurtma)
- Modify: `P/sotuv/doctype/murojaat/murojaat.json` (`manba` options: add `Coin` before `Boshqa`)
- Modify: `P/coin.py`, `P/api.py`, `P/permissions.py`, `P/hooks.py` (queries, has_permission, `Coin Tovar` `before_validate: marketplace.permissions.set_shop`)
- Test: `P/tests/test_coin.py`

**Interfaces:**
- Produces doctype `Coin Tovar`: autoname `format:CT-{####}`, title `nomi`; fields `shop` (Link Shop, read_only, set by `set_shop`), `nomi` (Data, reqd), `rasm` (Attach Image, reqd), `tavsif` (Small Text), `coin` (Int, reqd, must be > 0), `faol` (Check, default 1). Permissions: Shop Seller create/read/write/delete; Marketplace Manager, System Manager all.
- Produces doctype `Coin Buyurtma`: autoname `format:CB-{#####}`; fields `shop`, `sayt_mijozi`, `mijoz_ismi`, `telefon`, `coin_tovar` (Link Coin Tovar), `tovar_nomi`, `coin` (Int) — all read_only — plus `holat` (Select `Yangi\nBajarildi\nBekor`, default `Yangi`), `murojaat` (Link Murojaat, read_only). Shop Seller and Shop Sales Manager read/write (no create/delete). List indicators: Yangi orange, Bajarildi green, Bekor gray.
- Produces in `P/coin.py`: `sotib_ol(customer: str, shop: str, coin_tovar: str) -> dict` → `{"buyurtma": name, "qoldiq": int}`.
- Produces API: `@frappe.whitelist(allow_guest=True, methods=["POST"]) api.coin_ol(shop, tovar)` → `sotib_ol(_require_customer().customer, storefront.get_shop(shop).name, tovar)`.

- [ ] **Step 1: Write the failing tests.** New module-level helpers in `test_coin.py`: `make_customer_member(shop, phone, coin=0) -> (sayt_mijozi, customer)` (Customer like `test_phone_login.make_customer` + `Sayt Mijozi {shop, phone, customer}`, balance set through `coin.harakat(..., "Admin")` when `coin`), `make_coin_tovar(shop, coin, faol=1) -> str` (insert with `ignore_permissions`, `rasm="/files/test.png"`, explicit `shop`).
```python
def test_sotib_ol_deducts_and_creates_lead(self):
    m, cust = make_customer_member(self.shop, "+998900000301", coin=30)   # Customer + Sayt Mijozi
    t = make_coin_tovar(self.shop, coin=30)
    with patch("marketplace.sotuv.murojaat._notify"):
        r = coin.sotib_ol(cust, self.shop, t)
    self.assertEqual(r["qoldiq"], 0)
    b = frappe.get_doc("Coin Buyurtma", r["buyurtma"])
    self.assertEqual((b.holat, b.coin), ("Yangi", 30))
    lead = frappe.get_doc("Murojaat", b.murojaat)
    self.assertEqual((lead.manba, lead.holat, lead.shop), ("Coin", "Yangi", self.shop))
    self.assertIn("30 coin", lead.izoh)

def test_sotib_ol_not_enough(self):
    m, cust = make_customer_member(self.shop, "+998900000302", coin=10)
    with self.assertRaises(frappe.ValidationError):
        coin.sotib_ol(cust, self.shop, make_coin_tovar(self.shop, coin=30))
    self.assertEqual(frappe.db.count("Coin Buyurtma", {"sayt_mijozi": m}), 0)

def test_sotib_ol_rejects_inactive_and_foreign(self):
    m, cust = make_customer_member(self.shop, "+998900000303", coin=100)
    for t in (make_coin_tovar(self.shop, coin=5, faol=0), make_coin_tovar(self.other_shop, coin=5)):
        with self.assertRaises(frappe.ValidationError):
            coin.sotib_ol(cust, self.shop, t)

def test_sotib_ol_twice_balance_for_one(self):
    m, cust = make_customer_member(self.shop, "+998900000304", coin=30)
    t = make_coin_tovar(self.shop, coin=30)
    with patch("marketplace.sotuv.murojaat._notify"):
        coin.sotib_ol(cust, self.shop, t)
        with self.assertRaises(frappe.ValidationError):
            coin.sotib_ol(cust, self.shop, t)
    self.assertEqual(frappe.db.get_value("Sayt Mijozi", m, "coin"), 0)

def test_bekor_refunds_once(self):
    m, cust = make_customer_member(self.shop, "+998900000305", coin=30)
    with patch("marketplace.sotuv.murojaat._notify"):
        b = frappe.get_doc("Coin Buyurtma", coin.sotib_ol(cust, self.shop, make_coin_tovar(self.shop, coin=30))["buyurtma"])
    b.holat = "Bekor"; b.save(ignore_permissions=True)
    b.reload(); b.save(ignore_permissions=True)                               # qayta saqlash
    self.assertEqual(frappe.db.get_value("Sayt Mijozi", m, "coin"), 30)
    b.holat = "Yangi"
    with self.assertRaises(frappe.ValidationError):
        b.save(ignore_permissions=True)

def test_coin_tovar_price_positive(self):
    with self.assertRaises(frappe.ValidationError):
        make_coin_tovar(self.shop, coin=0)
```
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.** `sotib_ol`: find `Sayt Mijozi {shop, customer}` (else `frappe.throw(_("Avval saytga kiring"))`); tovar must exist, `faol`, same shop (else `frappe.throw(_("Bu tovar coin bilan sotilmaydi"))`); create `Coin Buyurtma`, then `harakat(m, -coin, "Xarid", coin_buyurtma=b.name, izoh=tovar.nomi)` (it locks and refuses insufficient balance — the throw rolls the whole request back); then insert the Murojaat **directly** (`frappe.get_doc({"doctype": "Murojaat", "shop", "telefon", "ism", "manba": "Coin", "holat": "Yangi", "izoh": f"🪙 Coin bilan: {nomi} ({coin} coin) · {b.name}"}).insert(ignore_permissions=True)` filling any other reqd field `murojaat.json` declares) and call `sotuv.murojaat._notify(doc)`. Do **not** use `save_lead`: its open-lead dedup would swallow this request. Store `b.murojaat`. `CoinBuyurtma.validate`: from `Bekor` to anything else → `frappe.throw(_("Bekor qilingan buyurtmani qayta ochib bo‘lmaydi"))`; `on_update`: when `holat` changed to `Bekor` → `harakat(sayt_mijozi, coin, "Qaytarildi", coin_buyurtma=name)`.
- [ ] **Step 4: Run tests, expect PASS.**
- [ ] **Step 5: Commit** `feat: coin do‘koni — Coin Tovar, Coin Buyurtma, menejerga murojaat, bekor qilinsa coin qaytadi`.

### Task 4: Customer pages — Profil coin card and `/s/<shop>/coin`

**Files:**
- Create: `P/www/storefront/coin.py`, `P/www/storefront/coin.html`
- Modify: `P/hooks.py` route `{"from_route": "/s/<shop>/coin", "to_route": "storefront/coin"}`
- Modify: `P/phone_login.py` `page_context` (`context.coin` = balance for the logged-in customer in this shop, 0 if none), `P/www/storefront/profil.html` (coin card first in `.pf-content`: «🪙 {coin} coin», «Do‘stlarni taklif qiling — har bir yangi do‘st uchun 5 coin», link «Coin va tarix»), `P/templates/storefront/macros.html` `profile_side` (nav link «Coin» with balance badge)
- Modify: `P/public/js/storefront.js` (`initCoin()`: copy/share link, buy button), `P/public/css/storefront.css`
- Test: `P/tests/test_coin.py` (context), Playwright throwaway `e2e_coin.py`

**Interfaces:**
- Consumes: `coin.havola`, `coin.mask_phone`, `Coin Tovar`, `Coin Harakati`, API `coin_ol`.
- Produces: `coin.sahifa(customer: str, shop: str) -> dict` with keys `qoldiq, havola, tovarlar [{name, nomi, rasm, tavsif, coin, yetadi: bool, kerak: int}], tarix [{miqdor, turi, telefon (masked), sana, izoh}], taklif_soni, yangi_soni`.

- [ ] **Step 1: Write the failing tests**
```python
def test_sahifa_lists_history_and_products(self):
    owner, cust = make_customer_member(self.shop, "+998900000401", coin=0)
    coin.harakat(owner, 5, "Referal", dost_telefon="+998900000402")
    coin.harakat(owner, 0, "Referal: oldin bor", dost_telefon="+998900000403")
    make_coin_tovar(self.shop, coin=3); make_coin_tovar(self.shop, coin=50)
    make_coin_tovar(self.shop, coin=1, faol=0); make_coin_tovar(self.other_shop, coin=1)
    s = coin.sahifa(cust, self.shop)
    self.assertEqual((s["qoldiq"], s["taklif_soni"], s["yangi_soni"]), (5, 2, 1))
    self.assertEqual([(t["coin"], t["yetadi"], t["kerak"]) for t in s["tovarlar"]], [(3, True, 0), (50, False, 45)])
    self.assertEqual(s["tarix"][0]["telefon"], "+998 90 *** ** 03")
    self.assertIn("?ref=", s["havola"])
```
Playwright: owner logs in, opens `/s/<shop>/coin`, copies the link; a fresh browser context opens the link, logs in with a new number + `4444` (tick oferta); the owner reloads → balance 5, history shows `+5` with the masked phone; with balance ≥ a coin product price «Coin bilan olish» shows «✓ Sotib oldingiz, menejerimiz siz bilan bog‘lanadi» and the balance drops. Screenshots 390px/1440px.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.** Page (logged-in only, guest → redirect to profil like `profil_info.py`): header card with balance and the link (buttons «Nusxalash» via `navigator.clipboard`, «Ulashish» via `navigator.share` when available); tabs (`initTabs` from part 2, or a local equivalent if part 2 is not merged) «Coin bilan olish» / «Tarix». Product cards: image, name, description, «{coin} coin», button «Coin bilan olish» (enabled when `yetadi`) or disabled «Yana {kerak} coin kerak»; confirm dialog «{nomi} — {coin} coin. Olasizmi?»; on success replace the button with the ✓ message and update the balance; button disabled while the request runs. History rows: `+5` green / `+0` gray / `−30` red, text by type: Referal → «{telefon} ro‘yxatdan o‘tdi», «Referal: oldin bor» → «{telefon} oldin ro‘yxatdan o‘tgan», Xarid → «{izoh}», Qaytarildi → «Coin qaytarildi», Admin → «Do‘kon tomonidan o‘zgartirildi»; date `dd.mm.yyyy`. Above the list: «Taklif qilganlaringiz: {taklif_soni} (yangi {yangi_soni})». Empty states: no products → «Hozircha coin bilan olinadigan tovar yo‘q»; no history → «Hali coin yo‘q. Havolani do‘stlaringizga yuboring».
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit** `feat: Profilda coin, coin sahifasi — referal havola, tarix, coin bilan olish`.

### Task 5: Admin — sidebar links and «Referal Hisobot»

**Files:**
- Create: `P/marketplace/report/referal_hisobot/{__init__.py, referal_hisobot.json, referal_hisobot.py, referal_hisobot.js}` (pattern: `P/marketplace/report/marketplace_savdo_hisoboti/`)
- Modify: `P/dokon/sidebar/dokon/dokon.json` (after «Sayt mijozlari»/«Izohlar»: «Coin tovarlari» → Coin Tovar, «Coin buyurtmalari» → Coin Buyurtma, «Coin tarixi» → Coin Harakati, «Referal hisobot» → Report «Referal Hisobot»; renumber `idx`), `P/sotuv/sidebar/sotuv/sotuv.json` («Coin buyurtmalari»)
- Test: `P/tests/test_coin.py`

**Interfaces:**
- Produces: Script Report «Referal Hisobot», `ref_doctype: "Sayt Mijozi"`, roles System Manager, Marketplace Manager, Shop Seller, Shop Sales Manager. `execute(filters) -> (columns, data)`; filter `shop` (Link Shop) used only for admins — shop users always get `permissions.get_user_shop()`. Columns (fieldnames): `sayt_mijozi` («Mijoz», Link), `telefon`, `yangi` («Yangi do‘stlar (+5)», Int), `oldin_bor` («Oldin bor (+0)», Int), `olgan` («Olgan coin», Int), `sarflagan` («Sarflagan coin», Int), `qoldiq` (Int). Only customers with at least one ledger row; sorted by `yangi` desc.

- [ ] **Step 1: Write the failing test**
```python
def test_referal_hisobot_counts(self):
    owner = make_sayt_mijozi(self.shop, "+998900000501")
    coin.harakat(owner, 5, "Referal", dost_telefon="+998900000502")
    coin.harakat(owner, 5, "Referal", dost_telefon="+998900000503")
    coin.harakat(owner, 0, "Referal: oldin bor", dost_telefon="+998900000504")
    coin.harakat(owner, -4, "Xarid")
    make_sayt_mijozi(self.other_shop, "+998900000505")
    from marketplace.marketplace.report.referal_hisobot.referal_hisobot import execute
    cols, data = execute({"shop": self.shop})
    row = next(r for r in data if r["sayt_mijozi"] == owner)
    self.assertEqual((row["yangi"], row["oldin_bor"], row["olgan"], row["sarflagan"], row["qoldiq"]), (2, 1, 10, 4, 6))
```
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement** (one grouped SQL over `Coin Harakati` joined to `Sayt Mijozi`, `olgan` = sum of positive `miqdor`, `sarflagan` = −sum of negative `miqdor`, `qoldiq` from `Sayt Mijozi.coin`). Sidebar items. `bench --site marketplace.local migrate`.
- [ ] **Step 4: Run** `--module marketplace.tests.test_coin`, then the whole app suite `--app marketplace`; report any failure by name. Isolation check in the browser (Desk) as a member of a second shop: Coin tovarlari / Coin buyurtmalari / Coin tarixi / Referal hisobot / Izohlar show only that shop’s rows. Stop the bench.
- [ ] **Step 5: Commit** `feat: admin — coin bo‘limlari va Referal hisobot`.
