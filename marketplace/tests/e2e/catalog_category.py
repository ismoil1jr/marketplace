"""Vitrina: kategoriya tanlanganda to'r buzilmaydi; yangilash/havola bir xil; ?q= eskirib qolmaydi; URLSearchParams.size yo'q brauzer."""
from playwright.sync_api import sync_playwright
import _helpers as h

BOX = "(s)=>{const r=document.querySelector(s).getBoundingClientRect();return {x:r.x,y:r.y,w:r.width,h:r.height}}"
SHOWN = "[...document.querySelectorAll('.sf-grid .sf-card:not([hidden])')].map(c=>c.dataset.name).sort()"
NO_SIZE = "Object.defineProperty(URLSearchParams.prototype,'size',{get(){return undefined}})"   # iOS <=16 Safari
with sync_playwright() as p:
    br = p.chromium.launch()
    for w, hh in ((1440, 900), (1280, 800), (390, 844)):
        ctx = br.new_context(viewport={"width": w, "height": hh}); ctx.add_init_script(NO_SIZE); pg = ctx.new_page()
        errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(f"{h.BASE}/s/{h.SHOP}?utm_source=tg")
        total = pg.evaluate("document.querySelectorAll('.sf-grid .sf-card').length")
        for phase in ("click", "reload"):
            if phase == "click":
                pg.locator("button[data-group='Telefon']:visible").first.click(); pg.wait_for_timeout(500)
            else:
                pg.reload(); pg.wait_for_timeout(1200)
            names = pg.evaluate(SHOWN); assert names == ["iphone 17 pro max", "kurtka"], names
            sub, grid = pg.evaluate(BOX, ".sf-subcats"), pg.evaluate(BOX, "[data-grid]")
            assert sub["y"] < grid["y"] and abs(sub["x"] - grid["x"]) < 2, (sub, grid)
            if w >= 1024:
                filt = pg.evaluate(BOX, ".sf-filters")
                assert grid["x"] > filt["x"] + filt["w"] and grid["w"] > 600, (filt, grid)
            assert "utm_source=tg" in pg.url and "kategoriya=Telefon" in pg.url, pg.url    # boshqa parametrlar yo'qolmaydi
            pg.screenshot(path=str(h.SHOTS / f"category_{w}_{phase}.png"))
        pg.locator(".sf-subcats [data-subgroup='Xiaomi']").click(); pg.wait_for_timeout(300)
        assert pg.evaluate(SHOWN) == ["kurtka"]
        pg.locator("button[data-group='']:visible").first.click(); pg.wait_for_timeout(300)
        assert "kategoriya" not in pg.url and pg.evaluate("document.querySelectorAll('.sf-grid .sf-card:not([hidden])').length") == total
        # eskirgan ?q=: qidiruv tozalanib kategoriya tanlansa, yangilashda qidiruv qayta chiqmasin
        pg.goto(f"{h.BASE}/s/{h.SHOP}?q=kurtka"); pg.wait_for_timeout(600)
        assert pg.evaluate("document.querySelectorAll('.sf-grid .sf-card:not([hidden])').length") < total
        pg.locator("[data-search]:visible").first.fill(""); pg.wait_for_timeout(400)
        pg.locator("button[data-group='Telefon']:visible").first.click(); pg.wait_for_timeout(300)
        assert "q=" not in pg.url, pg.url
        pg.reload(); pg.wait_for_timeout(800)
        assert pg.evaluate(SHOWN) == ["iphone 17 pro max", "kurtka"] and pg.evaluate("document.querySelector('[data-search]').value") == ""
        # noma'lum / maxsus kategoriya qiymati e'tiborsiz va havoladan olib tashlanadi
        pg.goto(f"{h.BASE}/s/{h.SHOP}?kategoriya=__fav"); pg.wait_for_timeout(500)
        assert pg.evaluate("document.querySelectorAll('.sf-grid .sf-card:not([hidden])').length") == total and "kategoriya" not in pg.url
        assert not errs, errs
        ctx.close()
    br.close()
print("PASS catalog_category")
