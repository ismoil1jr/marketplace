# Task 3 report: coin shop

## RED (before implementation; module marketplace.tests.test_coin, Ran 51, failures=2, errors=10)
ERROR: test_bajarildi_then_bekor_refunds, test_bekor_refunds_once, test_coin_tovar_needs_shop, test_coin_tovar_price_positive,
test_seller_cannot_inflate_coin_on_order, test_sotib_ol_deducts_and_creates_lead, test_sotib_ol_not_enough,
test_sotib_ol_notifies_once, test_sotib_ol_rejects_inactive_and_foreign, test_sotib_ol_twice_balance_for_one
(ImportError: Module import failed for Coin Tovar / AttributeError: module 'marketplace.coin' has no attribute 'sotib_ol')
FAIL: test_harakat_coin_buyurtma_is_link (('Data', None) != ('Link','Coin Buyurtma')), test_murojaat_manba_has_coin ('Coin' not in options)
(All in new class CoinShopCase; existing ReferalCase subclasses CoinCase so new tests live in a separate class to avoid re-running.)

## GREEN
test_coin: `Ran 51 tests ... OK`; test_doctype_json: `Ran 1 test ... OK`
Whole suite `--app marketplace`: `Ran 330 tests ... OK` and `Ran 9 tests ... OK` (two runners: unit + integration)

## What fires on Murojaat insert
No doc_events/hooks for Murojaat (only permission_query_conditions); controller has only validate (normalises phone, sets mijoz_ismi) and on_trash.
No auto-assignment, call-agent or Telegram trigger on insert. Notification is only via explicit `_notify(lead)` (Notification Log + realtime + enqueued Telegram notify_new_lead, after commit), called once (test_sotib_ol_notifies_once).

## Files
coin.py (sotib_ol), api.py (coin_ol, POST, 20/10min, _require_customer), permissions.py (coin_tovar_query, coin_buyurtma_query), hooks.py (queries, has_permission, Coin Tovar before_validate set_shop),
doctype coin_tovar + coin_buyurtma (json/py/list js), coin_harakati.json (Link), murojaat.json (manba +Coin, modified bumped), tests/test_coin.py.

## Self-review
- sotib_ol locks Sayt Mijozi (FOR UPDATE), validates tovar (exists/faol/shop) and balance before any insert; harakat re-checks.
- Guard: non-admin may change only holat on existing Coin Buyurtma (PermissionError); tested with a seller (coin=9999 refused, holat change allowed).
- Refund once on transition to Bekor (get_doc_before_save); Bajarildi->Bekor refunds; reopening refused.
- Coin Tovar: shop required (Uzbek message «Do‘kon tanlanmagan»), coin > 0; nomi/tavsif stored plain. Murojaat izoh plain text (no emoji).
- murojaat link set via db.set_value (bypasses guard).

## Concerns
- Murojaat `ism` = Sayt Mijozi.full_name (falls back to Customer name / phone).
- Lead `telefon` is validated by Murojaat (needs valid phone; Sayt Mijozi.phone is +998 format).
- Coin Tovar admin w/o selected shop must set shop in the form; field is read_only, so admins can create only via panel with a shop selected or via API with explicit shop.
