"""Savat: majburiy tovar qo'shilgach/olib tashlangach «To'lovga o'tish» jonli yangilanadi; server baribir rad etadi."""
import json
from playwright.sync_api import sync_playwright
import _helpers as h

PH = "+998900000077"
MUST, OTHER, VARIANT_MUST = "nafis-tekstil-ttest-ruchka", "nafis-tekstil-kurtka-JIG-L", "nafis-tekstil-rubashka"
KEY = f"mp_cart:{h.SHOP}"
MSG = "Avval majburiy tovarni savatga qo‘shing"
SET = "(a)=>localStorage.setItem(a[0], JSON.stringify(a[1]))"

try:
    with sync_playwright() as p:
        br = p.chromium.launch(); ctx = br.new_context(viewport={"width": 1280, "height": 900})
        h.login(ctx, PH); h.give_mandatory_confirmation(PH, VARIANT_MUST)  # variantli majburiy tovar «olingan»
        pg = ctx.new_page(); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(f"{h.BASE}/s/{h.SHOP}/savat"); pg.evaluate(SET, [KEY, {OTHER: 1}]); pg.reload()
        pg.wait_for_selector("[data-must]:not([hidden])", state="attached")
        btn, hint = pg.locator("[data-checkout-btn]"), pg.locator("[data-checkout-hint]")
        pg.wait_for_function("document.querySelector('[data-checkout-hint]').textContent.includes('majburiy')")
        assert btn.is_disabled() and MSG in hint.inner_text()
        pg.screenshot(path=str(h.SHOTS / "cart_before_add.png"))
        pg.locator("[data-must-add]").first.click()                       # 1) savat sahifasidagi taklif
        pg.wait_for_function("!document.querySelector('[data-checkout-btn]').disabled", timeout=5000)
        assert hint.is_hidden(); pg.screenshot(path=str(h.SHOTS / "cart_after_add.png"))
        pg.locator("[data-line-step='1']").first.click(); pg.wait_for_timeout(800)   # 2) son o'zgarishi
        assert btn.is_enabled()
        pg2 = ctx.new_page(); pg2.goto(f"{h.BASE}/s/{h.SHOP}/savat"); pg2.wait_for_selector("[data-cart-lines] .sf-line")
        pg2.evaluate(SET, [KEY, {OTHER: 1}])                              # 3) boshqa oynada olib tashlandi
        pg.wait_for_function("document.querySelector('[data-checkout-btn]').disabled", timeout=5000)
        assert MSG in hint.inner_text()
        pg2.evaluate(f"(()=>{{const c=JSON.parse(localStorage.getItem('{KEY}')||'{{}}');c['{MUST}']=1;localStorage.setItem('{KEY}',JSON.stringify(c))}})()")
        pg.wait_for_function("!document.querySelector('[data-checkout-btn]').disabled", timeout=5000)   # 4) boshqa oynada qo'shildi
        trash = f".sf-swipe[data-code='{MUST}'] .sf-line__trash"
        pg.locator(trash).click()                                         # 5) shu sahifada olib tashlash (5 s qaytarish oynasi):
        pg.wait_for_function("document.querySelector('[data-checkout-btn]').disabled", timeout=1500)   # «To'lovga o'tish» DARHOL yopiladi
        assert MSG in hint.inner_text() and hint.is_visible()
        pg.locator(".sf-undo__btn").click()                               # «Qaytarish» — yana ochiladi
        pg.wait_for_function("!document.querySelector('[data-checkout-btn]').disabled", timeout=1500)
        assert hint.is_hidden()
        pg.locator(trash).click()                                         # qayta olib tashlash va 5 soniya kutish — yopiq qoladi
        pg.wait_for_function("document.querySelector('[data-checkout-btn]').disabled", timeout=1500)
        pg.wait_for_timeout(5800); assert btn.is_disabled() and MSG in hint.inner_text()
        r = pg.evaluate("""async (o) => { const res = await fetch('/api/method/marketplace.api.place_order', {method:'POST',
            headers:{'Content-Type':'application/json','X-Frappe-CSRF-Token':SF.csrf},
            body: JSON.stringify({shop:o.shop, lines:[{code:o.code, qty:1}], delivery_method:'Kuryer', address:'Toshkent test manzil'})});
            return [res.status, await res.text()]; }""", {"shop": h.SHOP, "code": OTHER})   # 6) server rad etadi
        assert r[0] >= 400 and "majburiy" in r[1].lower(), r
        assert not errs, errs
        br.close()
finally:
    h.cleanup_phone(PH)
print("PASS cart_must")
