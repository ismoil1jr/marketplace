"""Yon savat: «Savat 1» + «Savat bo'sh» + «0 so'm» birga chiqmaydi (variant boshqa oynada qo'shilsa, ?cart= havola, yuklanish)."""
from playwright.sync_api import sync_playwright
import _helpers as h

VAR = "nafis-tekstil-kurtka-JIG-L"
STATE = """()=>({header:[...document.querySelectorAll('[data-cart-count]')].map(e=>e.hidden?'':e.textContent).join(''),
  lines:document.querySelector('[data-side-lines]').innerText, total:document.querySelector('.sf-side-cart [data-cart-total]')?.textContent})"""
with sync_playwright() as p:
    br = p.chromium.launch()
    # 1) ?cart= havola (sotuvchi yuborgan variant kodi) — ma'lumot serverdan olinadi
    c = br.new_context(viewport={"width": 1440, "height": 900}); pg = c.new_page()
    pg.goto(f"{h.BASE}/s/{h.SHOP}?cart={VAR}:1"); pg.wait_for_function("document.querySelector('[data-side-lines]').innerText.includes('Kurtka')", timeout=5000)
    s = pg.evaluate(STATE); assert s["header"] == "1" and "Savat bo‘sh" not in s["lines"] and "100" in s["total"], s
    assert "cart=" not in pg.url; c.close()
    # 2) katalog bir oynada, variant boshqasida qo'shiladi
    c = br.new_context(viewport={"width": 1440, "height": 900}); a = c.new_page(); a.goto(f"{h.BASE}/s/{h.SHOP}"); a.wait_for_timeout(500)
    b = c.new_page(); b.goto(f"{h.BASE}/s/{h.SHOP}/p/nafis-tekstil-kurtka"); b.wait_for_selector("[data-buy]")
    b.locator(".sf-swatch[data-color='Jigarrang']").click(); b.locator(".sf-size[data-size='L']").click(); b.wait_for_timeout(200)
    b.locator("[data-buy-add]").click(); b.wait_for_timeout(300)
    a.bring_to_front(); a.wait_for_function("document.querySelector('[data-side-lines]').innerText.includes('Kurtka')", timeout=5000)
    s = a.evaluate(STATE); assert s["header"] == "1" and "Savat bo‘sh" not in s["lines"], s
    a.screenshot(path=str(h.SHOTS / "side_cart_two_tabs.png")); c.close()
    # 3) javob kechiksa — «yuklanmoqda», hech qachon «Savat bo'sh» (son > 0 bo'lganda)
    c = br.new_context(viewport={"width": 1440, "height": 900}); pg = c.new_page()
    held = []; pg.route("**/marketplace.api.get_cart*", lambda r: held.append(r))   # javobni ushlab turamiz
    pg.goto(f"{h.BASE}/s/{h.SHOP}?cart={VAR}:1"); pg.wait_for_timeout(600)
    s = pg.evaluate(STATE); assert "Savat bo‘sh" not in s["lines"] and "yuklanmoqda" in s["lines"], s
    for r in held: r.continue_()
    pg.wait_for_function("document.querySelector('[data-side-lines]').innerText.includes('Kurtka')", timeout=6000)
    c.close()
    # 4) telefon: pastki panelda ma'lumot kelguncha «0 so'm» emas; sotuvdan chiqqan tovar olib tashlansa — mijozga aytiladi
    c = br.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True); pg = c.new_page()
    BAR = "document.querySelector('[data-cartbar] [data-cart-total]')?.textContent || ''"
    held, hold = [], [True]
    pg.route("**/marketplace.api.get_cart*", lambda r: held.append(r) if hold[0] else r.continue_())
    pg.goto(f"{h.BASE}/s/{h.SHOP}?cart={VAR}:1,no-such-item-zz:2"); pg.wait_for_timeout(700)
    bar = pg.evaluate(BAR); assert bar and "yuklanmoqda" in bar and not bar.startswith("0 "), bar
    hold[0] = False                                             # ?cart= havola ketma-ket so'rov yuboradi: hammasini qo'yib yuboramiz
    for r in held: r.continue_()
    pg.wait_for_function("document.querySelector('#sf-toast')?.textContent.includes('endi sotuvda yo')", timeout=6000)
    t = pg.evaluate("document.querySelector('#sf-toast').textContent"); assert t == "Bitta tovar endi sotuvda yo‘q, savatdan olib tashlandi", t
    pg.wait_for_function("!document.querySelector('[data-cartbar]').textContent.includes('yuklanmoqda')", timeout=6000)
    assert "100" in pg.evaluate(BAR) and "yuklanmoqda" not in pg.evaluate(BAR), pg.evaluate(BAR)
    pg.screenshot(path=str(h.SHOTS / "cartbar_390.png")); c.close(); br.close()
print("PASS side_cart")
