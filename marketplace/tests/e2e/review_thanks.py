"""Sharhdan keyin «Rahmat» kartasi: yangi sharh (oxirgi karta ham, 390px) va tahrir; ko'rinadi va fokus oladi."""
from playwright.sync_api import sync_playwright
import _helpers as h

PH = "+998900000088"
TITLE, NEW, UPD = "Rahmat, hurmatli mijoz!", "Izohingiz biz uchun juda muhim va qadrli.", "Izohingiz yangilandi."
IN_VIEW = "()=>{const r=document.querySelector('[data-rv-thanks]').getBoundingClientRect();return r.top>=0&&r.bottom<=innerHeight}"
try:
    with sync_playwright() as p:
        br = p.chromium.launch()
        for w, hh in ((1440, 900), (390, 844)):
            ctx = br.new_context(viewport={"width": w, "height": hh}); h.login(ctx, PH, named=False)
            h.cleanup_phone(PH); h.login(ctx, PH, named=False); h.make_delivered_orders(PH, 4)
            pg = ctx.new_page(); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.goto(f"{h.BASE}/s/{h.SHOP}/baholash"); pg.wait_for_selector("[data-rv-new]")
            th = pg.locator("[data-rv-thanks]"); assert th.is_hidden()
            n = pg.locator("[data-rv-new]").count(); assert n >= 2, n
            c = pg.locator("[data-rv-new]").nth(n - 1)            # OXIRGI karta: rahmat ekrandan tashqarida qolmasin
            c.scroll_into_view_if_needed()
            c.locator("[data-star='5']").click(); c.locator("textarea").fill("Zo‘r <b>tovar</b>")
            c.locator("[data-rv-submit]").click()
            th.wait_for(state="visible", timeout=5000); pg.wait_for_timeout(900)
            assert th.locator("h2").text_content() == TITLE and th.locator("p").text_content() == NEW
            assert th.locator("svg use").first.get_attribute("href") == "#i-check"
            assert pg.evaluate(IN_VIEW), "rahmat kartasi ekranda emas"
            assert pg.evaluate("document.activeElement===document.querySelector('[data-rv-thanks]')"), "fokus kartada emas"
            pg.screenshot(path=str(h.SHOTS / f"thanks_{w}_new_last.png"))
            assert pg.locator("[data-rv-count='done']").inner_text() == "1"
            pg.locator("#tab-done").click(); assert th.is_visible()
            d = pg.locator("[data-rv-done]").first
            th.locator("[data-rv-thanks-close]").focus(); th.locator("[data-rv-thanks-close]").click(); assert th.is_hidden()
            assert pg.evaluate("document.activeElement.getAttribute('role')") == "tab", "yopilgach fokus tabga o'tmadi"
            d.locator("[data-rv-edit]").click(); d.locator("[data-star='4']").click(); d.locator("textarea").fill("Yangilandi")
            d.locator("[data-rv-submit]").click()
            th.wait_for(state="visible", timeout=5000); pg.wait_for_timeout(900)
            assert th.locator("p").text_content() == UPD and pg.evaluate(IN_VIEW)
            assert "yana 1 marta" in d.locator("[data-rv-edit]").inner_text()
            pg.screenshot(path=str(h.SHOTS / f"thanks_{w}_edit.png"))
            if w == 1440:                                          # fokus/sichqoncha ustida bo'lsa 12 s dan keyin ham yashirilmaydi
                th.hover(); pg.wait_for_timeout(13500); assert th.is_visible(), "fokus/hover paytida yashirildi"
                pg.mouse.move(5, 5); pg.evaluate("document.activeElement.blur()"); pg.wait_for_timeout(3800)
                assert th.is_hidden(), "fokus/hover ketgach yashirilmadi"
            assert not errs, errs
            ctx.close()
        br.close()
finally:
    h.cleanup_phone(PH)
print("PASS review_thanks")
