"""Coin sahifasi (telefonda): referal statistikasi doim ko'rinadi, birinchi sovg'a kartasi birinchi ekranda, «Qanday ishlaydi?»
yig'ilgan/ochiq, tablar yopishqoq, nusxalash/ulashish, tarixdagi «Xarid qildi · +5» / «Oldin ro‘yxatdan o‘tgan · +0», gorizontal
aylanish yo'q (360/390/430/1024/1440), «Havolamni olish» holati. Talab: do'konda kamida 1 ta faol Coin Tovar (demo)."""
import json
from playwright.sync_api import sync_playwright
import _helpers as h

PH = "+998900000093"
OVERFLOW = "document.scrollingElement.scrollWidth <= innerWidth"
FIRST_TOP = "document.querySelector('.cn-item').getBoundingClientRect().top"
COLS = "getComputedStyle(document.querySelector('.cn-grid')).gridTemplateColumns.split(' ').length"
STATS = "[...document.querySelectorAll('.cn-stat b')].map(e=>e.textContent)"
SHOT = h.SHOTS


def seed():
    """Referal tarixi (yangi 5 coin + oldin bor 0 coin) va sinov sovg'alari (sahifa aylantiriladigan bo'lsin)."""
    return json.loads(h.bench_run('''
from marketplace import coin
shop, phone = sys.argv[1], sys.argv[2]
m = frappe.db.get_value("Sayt Mijozi", {"shop": shop, "phone": phone})
coin.harakat(m, 5, "Referal", dost_telefon="+998901112233")
coin.harakat(m, 0, "Referal: oldin bor", dost_telefon="+998901112244")
names = [frappe.get_doc({"doctype": "Coin Tovar", "shop": shop, "nomi": f"E2E sovg'a {i}", "coin": 50 + i, "faol": 1, "rasm": "/files/e2e.png"}).insert(ignore_permissions=True).name for i in range(4)]
frappe.db.commit(); print("RESULT" + json.dumps(names))''', h.SHOP, PH).split("RESULT", 1)[1])


def cleanup(names):
    h.bench_run('''
shop, phone, names = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
for n in names: frappe.delete_doc("Coin Tovar", n, force=1, ignore_permissions=True)
m = frappe.db.get_value("Sayt Mijozi", {"shop": shop, "phone": phone})
if m:
    frappe.db.delete("Coin Harakati", {"sayt_mijozi": m}); frappe.db.delete("Sayt Mijozi", {"name": m})
frappe.db.commit()''', h.SHOP, PH, json.dumps(names))
    h.cleanup_phone(PH)


names = []
try:
    with sync_playwright() as p:
        br = p.chromium.launch()
        ctx0 = br.new_context(); h.login(ctx0, PH); ctx0.close()   # mijoz + Sayt Mijozi yaratiladi
        names = seed()
        for w, hh in ((360, 740), (390, 844), (430, 932), (1024, 768), (1440, 900)):
            mob = w < 900
            ctx = br.new_context(viewport={"width": w, "height": hh}, device_scale_factor=2 if mob else 1, has_touch=mob, is_mobile=mob,
                                 permissions=["clipboard-read", "clipboard-write"])
            h.login(ctx, PH)
            pg = ctx.new_page(); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.add_init_script("window.__shared = null; navigator.share = (d) => { window.__shared = d; return Promise.resolve(); };")
            pg.goto(f"{h.BASE}/s/{h.SHOP}/coin"); pg.wait_for_selector(".cn-item"); pg.wait_for_timeout(600)
            assert pg.evaluate(OVERFLOW), f"{w}: gorizontal aylanish"
            assert pg.evaluate(STATS) == ["2", "1", "5"], (w, pg.evaluate(STATS))      # taklif / yangi / topilgan coin
            labels = pg.locator(".cn-stat span").all_inner_texts()
            assert labels == ["Taklif qilganlar", "Xarid qilganlar", "Topilgan coin"], labels
            assert all(pg.locator(".cn-stat").nth(i).is_visible() for i in range(3))
            # tushuntirish kartasi: birinchi kirishda hero ustida, ✕ bilan yopiladi, qayta kirganda umuman chiqmaydi
            assert pg.locator("#cn-intro").is_visible() and pg.locator("#cn-intro .cn-steps li").count() == 3
            assert pg.evaluate("document.querySelector('#cn-intro').getBoundingClientRect().bottom <= document.querySelector('.cn-hero').getBoundingClientRect().top")
            assert pg.evaluate("document.querySelector('.cn-hero .cn-steps, .cn-hero details') === null")
            box = pg.locator("[data-coin-intro-close]").bounding_box(); assert box["width"] >= 44 and box["height"] >= 44, box
            assert pg.locator("[data-coin-intro-close]").get_attribute("aria-label") == "Yopish"
            assert pg.evaluate(OVERFLOW), f"{w}: intro bilan aylanish"
            if w in (390, 1440):
                (SHOT.parent / "t3b").mkdir(exist_ok=True); pg.screenshot(path=str(SHOT.parent / "t3b" / f"coin_{w}_intro.png"))
            pg.locator("[data-coin-intro-close]").click(); pg.wait_for_selector("#cn-intro", state="detached", timeout=3000)
            if w in (390, 1440):
                pg.screenshot(path=str(SHOT.parent / "t3b" / f"coin_{w}_after_close.png"))
            assert pg.evaluate("localStorage.getItem('mp_coin_intro_' + SF.shop)") == "1"
            pg.reload(wait_until="commit"); pg.wait_for_selector(".cn-hero")
            assert pg.locator("#cn-intro").count() == 0, "yopilgan karta qayta chiqdi"
            pg.wait_for_selector(".cn-item"); pg.wait_for_timeout(500)
            assert pg.evaluate(OVERFLOW) and pg.evaluate(STATS) == ["2", "1", "5"]
            if mob:
                assert pg.evaluate(FIRST_TOP) <= hh - 80, (w, pg.evaluate(FIRST_TOP))   # birinchi sovg'a birinchi ekranda
                assert pg.evaluate("document.querySelector('.cn-stats').getBoundingClientRect().bottom") < hh // 2
                assert pg.evaluate(COLS) == 2
                # yopishqoq tablar
                pg.evaluate("window.scrollTo(0, 900)"); pg.wait_for_timeout(300)
                top = pg.evaluate("document.querySelector('.pf-tabs').getBoundingClientRect().top")
                assert abs(top) <= 1, (w, top)
                pg.screenshot(path=str(SHOT / f"coin_{w}_sticky.png"))
                pg.evaluate("window.scrollTo(0, 0)")
            else:
                assert pg.evaluate(COLS) == 3
            if w == 390:
                pg.screenshot(path=str(SHOT / "coin_390_first_screen.png"))
                pg.screenshot(path=str(SHOT / "coin_390_full.png"), full_page=True)
            # nusxalash va ulashish
            link = pg.evaluate("document.querySelector('[data-coin-link]').dataset.coinLink")
            pg.locator("[data-coin-copy]").click(); pg.wait_for_timeout(200)
            assert pg.locator("[data-coin-copy] span").inner_text() == "Nusxalandi"
            assert pg.evaluate("navigator.clipboard.readText()") == link
            pg.locator("[data-coin-share]").click(); pg.wait_for_timeout(200)
            assert pg.evaluate("window.__shared && window.__shared.url") == link
            # tarix
            pg.locator("#tab-tarix").click(); pg.wait_for_timeout(300)
            rows = pg.locator(".cn-row")
            txt = [r.inner_text().replace("\n", " ") for r in rows.all()]
            assert any("Xarid qildi" in t and t.endswith("+5") for t in txt), txt
            assert any("Oldin ro‘yxatdan o‘tgan" in t and t.endswith("+0") for t in txt), txt
            assert pg.evaluate(OVERFLOW) and pg.locator(".cn-stat").first.is_visible()
            pg.screenshot(path=str(SHOT / f"coin_{w}_tarix.png"))
            assert not errs, errs
            ctx.close()
        # 1 ustunli to'r (<360px)
        ctx = br.new_context(viewport={"width": 320, "height": 640}, is_mobile=True, has_touch=True); h.login(ctx, PH)
        pg = ctx.new_page(); pg.goto(f"{h.BASE}/s/{h.SHOP}/coin"); pg.wait_for_selector(".cn-item")
        assert pg.evaluate(COLS) == 1 and pg.evaluate(OVERFLOW)
        pg.screenshot(path=str(SHOT / "coin_320.png")); ctx.close()
        # Sayt Mijozi yo'q (boshqa do'konda kirgan): «Havolamni olish», statistika nollar
        h.bench_run('''
shop, phone = sys.argv[1], sys.argv[2]
m = frappe.db.get_value("Sayt Mijozi", {"shop": shop, "phone": phone})
frappe.db.delete("Coin Harakati", {"sayt_mijozi": m}); frappe.db.delete("Sayt Mijozi", {"name": m}); frappe.db.commit()''', h.SHOP, PH)
        for w, hh in ((390, 844), (1440, 900)):
            ctx = br.new_context(viewport={"width": w, "height": hh}, is_mobile=w < 900, has_touch=w < 900); h.login(ctx, PH)
            h.bench_run('''
shop, phone = sys.argv[1], sys.argv[2]
m = frappe.db.get_value("Sayt Mijozi", {"shop": shop, "phone": phone})
if m: frappe.db.delete("Coin Harakati", {"sayt_mijozi": m}); frappe.db.delete("Sayt Mijozi", {"name": m}); frappe.db.commit()''', h.SHOP, PH)
            pg = ctx.new_page(); pg.goto(f"{h.BASE}/s/{h.SHOP}/coin"); pg.wait_for_selector("[data-coin-join]")
            assert pg.evaluate(STATS) == ["0", "0", "0"] and pg.evaluate(OVERFLOW)
            assert pg.locator("[data-coin-join]").is_visible() and not pg.locator("[data-coin-link]").count()
            if w == 390:
                assert pg.evaluate(FIRST_TOP) <= hh - 80, pg.evaluate(FIRST_TOP)
            pg.screenshot(path=str(SHOT / f"coin_{w}_join.png")); ctx.close()
        br.close()
finally:
    cleanup(names)
print("PASS coin_page")
