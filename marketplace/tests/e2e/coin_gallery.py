"""Coin sahifasi galereyasi: har rasmga alt, jonli «2/3» hisoblagich, ketma-ket bosish rasm o'tkazmaydi, klaviatura, o'lcham o'zgarishi.
Talab: do'konda 3 ta rasmli faol Coin Tovar bor (demo CT-0207)."""
from playwright.sync_api import sync_playwright
import _helpers as h

PH = "+998900000066"
CNT = "document.querySelector('[data-cn-count]').textContent"
try:
    with sync_playwright() as p:
        br = p.chromium.launch(); ctx = br.new_context(viewport={"width": 1280, "height": 800}); h.login(ctx, PH)
        pg = ctx.new_page(); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(f"{h.BASE}/s/{h.SHOP}/coin"); pg.wait_for_selector("[data-cn-gal]")
        alts = pg.evaluate("[...document.querySelector('[data-cn-gal]').querySelectorAll('img')].map(i=>i.alt)")
        assert [a.rsplit(" ", 1)[1] for a in alts] == ["1/3", "2/3", "3/3"] and all("rasm" in a for a in alts), alts
        assert pg.evaluate(CNT) == "1/3"
        nxt = pg.locator("[data-cn-step='1']").first
        nxt.click(); nxt.click()                      # ketma-ket tez bosish: 1 -> 2 -> 3 (o'tkazib yubormaydi, takrorlamaydi)
        assert pg.evaluate(CNT) == "3/3", pg.evaluate(CNT)
        pg.wait_for_timeout(800)
        assert pg.evaluate("(()=>{const t=document.querySelector('[data-cn-gal]');return Math.round(t.scrollLeft/t.clientWidth)})()") == 2
        pg.locator("[data-cn-gal]").first.focus(); pg.keyboard.press("ArrowRight"); pg.wait_for_timeout(700)   # aylanib 1-rasmga
        assert pg.evaluate(CNT) == "1/3"
        pg.keyboard.press("ArrowLeft"); pg.wait_for_timeout(700)
        assert pg.evaluate(CNT) == "3/3"
        pg.set_viewport_size({"width": 900, "height": 800}); pg.wait_for_timeout(400)   # o'lcham o'zgarsa 3-rasm joyida qoladi
        assert pg.evaluate("(()=>{const t=document.querySelector('[data-cn-gal]');return Math.round(t.scrollLeft/t.clientWidth)})()") == 2
        pg.screenshot(path=str(h.SHOTS / "coin_gallery.png"))
        assert not errs, errs
        br.close()
finally:
    h.cleanup_phone(PH)
print("PASS coin_gallery")
