"""Katalog filtri (Uzum uslubida): narx slayderi, rang, o'lcham, chegirma, sotuvda bor; telefonda pastdan oyna.
Vitrina (nafis-tekstil), Katalog (bunyod-mebel), Story (nafis-tekstil vaqtincha story shablonida)."""
import json
from playwright.sync_api import sync_playwright
import _helpers as h

VITRINA, KATALOG = h.SHOP, "bunyod-mebel"
CARD = "c=>({code:c.dataset.code,p:+c.dataset.price,k:JSON.parse(c.dataset.skus||'[]'),g:(c.dataset.groups||c.dataset.group||'').split('|'),sale:!!c.dataset.sale,st:c.dataset.instock})"
SHOWN = f"[...document.querySelectorAll('[data-grid] .sf-card:not([hidden])')].map({CARD})"
ALL = f"[...document.querySelectorAll('[data-grid] .sf-card')].map({CARD})"
TOTAL = "document.querySelectorAll('[data-grid] .sf-card').length"
DIGITS = "(s)=>+document.querySelector(s).value.replace(/\\D/g,'')"
LOCKED = "getComputedStyle(document.documentElement).overflow==='hidden'"


def shown(pg):
    return pg.evaluate(SHOWN)


def set_layout(shop, layout):
    return h.bench_run(f'''
from marketplace import storefront
old = frappe.db.get_value("Shop", "{shop}", "layout_style")
frappe.db.set_value("Shop", "{shop}", "layout_style", "{layout}"); frappe.db.commit()
frappe.cache.delete_value(storefront._cache_key("{shop}")); frappe.clear_cache()
print("RESULT" + old)''').split("RESULT", 1)[1].strip()


def check_facets(pg, scope):
    """Rang + o'lcham kesishmasi, chegirma, narx maydoniga chegaradan tashqari raqam, slayder, tozalash."""
    total = pg.evaluate(TOTAL)
    lo, hi = pg.evaluate(DIGITS, f"{scope} [data-min]"), pg.evaluate(DIGITS, f"{scope} [data-max]")
    clipped = pg.evaluate("(s)=>[...document.querySelectorAll(s)].filter(i=>i.scrollWidth>i.clientWidth+1).length", f"{scope} [data-min], {scope} [data-max]")
    assert clipped == 0, f"narx maydoni kesilgan: {scope}"
    assert 0 < lo < hi, (lo, hi)
    # «gacha» ga eng arzonidan kichik son: chegaraga qisiladi, ikkala maydon = eng arzon narx
    pg.locator(f"{scope} [data-max]").fill(str(lo - 1)); pg.locator(f"{scope} [data-max]").press("Enter"); pg.wait_for_timeout(200)
    assert pg.evaluate(DIGITS, f"{scope} [data-max]") == lo == pg.evaluate(DIGITS, f"{scope} [data-min]")
    cards = shown(pg); assert cards and all(c["p"] <= lo for c in cards), cards
    pg.locator(f"{scope} [data-reset-filters]:visible").first.click(); pg.wait_for_timeout(200)
    assert pg.evaluate(TOTAL) == len(shown(pg)) == total and pg.evaluate(DIGITS, f"{scope} [data-max]") == hi
    # Slayder: o'ng tutqich o'rtaga — «gacha» maydoni ham o'zgaradi, tovarlar shu narxgacha
    pg.locator(f"{scope} [data-range-max]").fill("500"); pg.wait_for_timeout(200)
    mid = pg.evaluate(DIGITS, f"{scope} [data-max]"); assert lo < mid < hi, (lo, mid, hi)
    assert all(c["p"] <= mid for c in shown(pg))
    pg.locator(f"{scope} [data-reset-filters]:visible").first.click(); pg.wait_for_timeout(200)
    colors = pg.locator(f"{scope} input[data-facet=colors]")
    if colors.count():
        color = colors.nth(2).get_attribute("value")      # «Ko'k» — apostrofli
        colors.nth(2).check(); pg.wait_for_timeout(200)
        cards = shown(pg); assert cards and all(any(k[0] == color for k in c["k"]) for c in cards), (color, cards)
        size_btn = pg.locator(f"{scope} button[data-facet=sizes]").first
        size = size_btn.get_attribute("data-value"); size_btn.click(); pg.wait_for_timeout(200)
        assert size_btn.get_attribute("aria-pressed") == "true"
        # Rang + o'lcham — bitta variantda (juftlik), alohida emas
        assert all(any(k == [color, size] for k in c["k"]) for c in shown(pg)), (color, size, shown(pg))
        pg.locator(f"{scope} [data-reset-filters]:visible").first.click(); pg.wait_for_timeout(200)
        assert not colors.nth(2).is_checked() and size_btn.get_attribute("aria-pressed") == "false"
    if pg.locator(f"{scope} [data-sale-only]").count():
        pg.locator(f"{scope} [data-sale-only]").check(); pg.wait_for_timeout(200)
        cards = shown(pg); assert cards and all(c["sale"] for c in cards) and len(cards) < total
        pg.locator(f"{scope} [data-reset-filters]:visible").first.click(); pg.wait_for_timeout(200)
    if pg.locator(f"{scope} input[data-instock]").count():
        pg.locator(f"{scope} input[data-instock]").check(); pg.wait_for_timeout(200)
        cards = shown(pg); assert all(c["st"] == "1" for c in cards)
        # Chegara — joriy natijadagi eng arzon / eng qimmat narx (Tugagan qimmat tovar hisobga kirmaydi)
        prices = [c["p"] for c in cards if c["p"]]
        assert (pg.evaluate(DIGITS, f"{scope} [data-min]"), pg.evaluate(DIGITS, f"{scope} [data-max]")) == (min(prices), max(prices)), prices
        pg.locator(f"{scope} [data-reset-filters]:visible").first.click(); pg.wait_for_timeout(200)
    assert len(shown(pg)) == total
    assert pg.locator("[data-filter-count]:visible").count() == 0


def check_sheet(pg, name):
    """Telefon: «Filtr» → pastdan oyna, orqa sahifa qulf, tugmadagi son, Esc / «ko'rsatish» yopadi, badge."""
    sheet = pg.locator("[data-filter-sheet]")
    assert not sheet.is_visible()
    pg.locator("[data-filter-open]:visible").click(); pg.wait_for_timeout(350)
    assert sheet.is_visible() and pg.evaluate(LOCKED)
    check_facets(pg, "[data-filter-sheet]")
    pg.locator("[data-filter-sheet] input[data-facet=colors]").first.check(); pg.wait_for_timeout(200)
    n = len(shown(pg))
    assert pg.locator("[data-filter-apply]").inner_text().startswith(f"{n} ta"), pg.locator("[data-filter-apply]").inner_text()
    pg.screenshot(path=str(h.SHOTS / f"filter_{name}_sheet.png"))
    pg.keyboard.press("Escape"); pg.wait_for_timeout(350)
    assert not sheet.is_visible() and not pg.evaluate(LOCKED)
    badge = pg.locator("[data-filter-count]:visible")
    assert badge.count() == 1 and badge.inner_text() == "1", badge.count()
    pg.locator("[data-filter-open]:visible").click(); pg.wait_for_timeout(350)
    pg.locator("[data-filter-apply]").click(); pg.wait_for_timeout(350)
    assert not sheet.is_visible() and not pg.evaluate(LOCKED)
    pg.locator("[data-filter-open]:visible").click(); pg.wait_for_timeout(350)
    pg.locator("[data-filter-sheet] [data-reset-filters]:visible").click(); pg.wait_for_timeout(200)
    pg.locator("[data-filter-close]").click(); pg.wait_for_timeout(350)
    assert not sheet.is_visible() and pg.evaluate(TOTAL) == len(shown(pg))


with sync_playwright() as p:
    br = p.chromium.launch()
    errs = []

    def page(w, hh, path):
        ctx = br.new_context(viewport={"width": w, "height": hh})
        pg = ctx.new_page(); pg.on("pageerror", lambda e: errs.append(f"{path} {w}: {e}"))
        pg.goto(f"{h.BASE}{path}"); pg.wait_for_timeout(700)
        return ctx, pg

    # Vitrina, kompyuter: chap ustunda
    ctx, pg = page(1440, 900, f"/s/{VITRINA}")
    assert pg.locator(".sf-filters [data-price-range]").is_visible()
    assert pg.locator("[data-filter-open]:visible").count() == 0
    check_facets(pg, ".sf-filters")
    pg.screenshot(path=str(h.SHOTS / "filter_vitrina_1440.png"), full_page=True)
    ctx.close()
    # Vitrina, kompyuter: Rubashka (Jigarrang faqat XL, XXL faqat Qora) «Jigarrang + XXL» da chiqmaydi
    ctx, pg = page(1440, 900, f"/s/{VITRINA}")
    pg.locator(".sf-filters input[data-facet=colors][value=Jigarrang]").check()
    pg.locator(".sf-filters button[data-facet=sizes][data-value=XXL]").click(); pg.wait_for_timeout(200)
    want = sorted(c["code"] for c in pg.evaluate(ALL) if ["Jigarrang", "XXL"] in c["k"])
    assert want and sorted(c["code"] for c in shown(pg)) == want, (want, shown(pg))
    assert f"{VITRINA}-rubashka" not in want
    pg.locator(".sf-filters [data-reset-filters]:visible").first.click(); pg.wait_for_timeout(200)
    # Kategoriya tanlansa narx chegarasi shu kategoriyaning eng arzon / eng qimmat tovari
    group = pg.locator(".sf-catlist button[data-group]:not([data-group='']):not([data-fav-filter])").nth(1)
    group.click(); pg.wait_for_timeout(250)
    prices = [c["p"] for c in shown(pg) if c["p"]]
    if len(set(prices)) > 1:
        assert (pg.evaluate(DIGITS, ".sf-filters [data-min]"), pg.evaluate(DIGITS, ".sf-filters [data-max]")) == (min(prices), max(prices))
    pg.locator(".sf-catlist button[data-group='']").click(); pg.wait_for_timeout(250)
    # Chap ustunda ichki aylantirish chizig'i yo'q, o'ng tutqich va «tozalash» kesilmaydi
    box = pg.evaluate("(()=>{const f=document.querySelector('.sf-filters');const s=getComputedStyle(f);return {oy:s.overflowY,sh:f.scrollHeight,ch:f.clientHeight}})()")
    assert box["oy"] == "visible" and box["sh"] <= box["ch"] + 1, box
    # Qidiruv: yozilganda mos kategoriyalar chiqadi; bosilsa shu kategoriya ochiladi
    pg.locator(".sf-search--top input[data-search]").fill("kurt"); pg.wait_for_timeout(400)
    sug = pg.locator(".sf-suggest [data-suggest-group]")
    assert sug.count() >= 1, "qidiruvda kategoriya taklifi yo'q"
    texts = sug.all_inner_texts(); assert any("Kurtkalar" in t for t in texts), texts
    sug.filter(has_text="Kurtkalar").first.click(); pg.wait_for_timeout(400)
    assert "kategoriya=Kurtkalar" in pg.url, pg.url
    assert shown(pg) and all("Kurtkalar" in c["g"] for c in shown(pg)), shown(pg)
    assert not pg.locator(".sf-suggest").is_visible()
    pg.locator(".sf-search--top input[data-search]").fill("kiyim"); pg.wait_for_timeout(400)
    pg.keyboard.press("Escape"); pg.wait_for_timeout(200)
    assert not pg.locator(".sf-suggest").is_visible()
    ctx.close()
    # Qidiruv tavsif bo'yicha ham («Made in China» — faqat Kurtka tavsifida), kirill va ' / ‘ farqi yo'q
    ctx, pg = page(1440, 900, f"/s/{VITRINA}")
    box = pg.locator(".sf-search--top input[data-search]")

    def search(q):
        box.fill(q); pg.wait_for_timeout(400)
        return [c["code"] for c in shown(pg)]

    def suggested():
        return pg.locator(".sf-suggest [data-suggest-group]").all_inner_texts()

    codes = search("china")
    assert f"{VITRINA}-kurtka" in codes and f"{VITRINA}-iphone-17-pro-max" not in codes, codes
    group = pg.evaluate(f"document.querySelector('[data-code=\"{VITRINA}-kurtka\"]').dataset.group")
    assert any(f"— {group}" in t for t in suggested()), (group, suggested())
    assert f"{VITRINA}-soon" in search("brain"), shown(pg)
    assert f"{VITRINA}-kurtka" in search("КУРТКА"), shown(pg)
    for q in ("ko'ylak", "кўйлак"):
        search(q)
        assert any("Ko‘ylaklar" in t for t in suggested()), (q, suggested())
    assert "q=%D0%BA" in pg.url or "q=кўйлак" in pg.url, pg.url  # havolada mijoz yozgani qoladi
    assert search("") and not pg.locator(".sf-suggest").is_visible()
    ctx.close()
    # Vitrina, telefon: oyna; ochiq holda kompyuter kengligiga o'tsa qulf qolmaydi
    for w in (390, 360):
        ctx, pg = page(w, 844, f"/s/{VITRINA}")
        check_sheet(pg, f"vitrina_{w}")
        assert pg.evaluate("document.documentElement.scrollWidth") <= w
        pg.locator("[data-filter-open]:visible").click(); pg.wait_for_timeout(300)
        pg.set_viewport_size({"width": 1440, "height": 900}); pg.wait_for_timeout(400)
        assert not pg.evaluate(LOCKED) and pg.locator(".sf-filters [data-price-range]").is_visible()
        ctx.close()
    # iPhone: 16px dan kichik maydonga bosilsa Safari sahifani kattalashtiradi (narx maydonlari, telefondagi saralash)
    ctx, pg = page(390, 844, f"/s/{VITRINA}")
    small = pg.evaluate("[...document.querySelectorAll('[data-min],[data-max],.sf-toolbar select')].map(e=>parseFloat(getComputedStyle(e).fontSize)).filter(f=>f<16)")
    assert not small, f"16px dan kichik maydon: {small}"
    ctx.close()
    # Orqaga qaytilganda: brauzer tiklagan belgilash/slayder holati bilan tovarlar mos (katak belgili, ro'yxat to'liq — bo'lmasin)
    ctx, pg = page(1440, 900, f"/s/{VITRINA}")
    total = pg.evaluate(TOTAL)
    pg.locator(".sf-filters input[data-facet=colors]").nth(1).check()
    pg.locator(".sf-filters [data-range-max]").fill("500"); pg.wait_for_timeout(200)
    pg.locator("[data-grid] .sf-card:not([hidden]) a").first.click(); pg.wait_for_load_state(); pg.wait_for_timeout(500)
    pg.go_back(); pg.wait_for_timeout(900)
    color = pg.locator(".sf-filters input[data-facet=colors]").nth(1)
    cards, ticked = shown(pg), color.is_checked()
    moved = pg.evaluate("+document.querySelector('[data-range-max]').value") != 1000
    if ticked or moved:
        mx = pg.evaluate(DIGITS, ".sf-filters [data-max]")
        assert len(cards) < total and all(c["p"] <= mx for c in cards), (ticked, moved, len(cards), total)
        if ticked:
            assert all(any(k[0] == color.get_attribute("value") for k in c["k"]) for c in cards)
        assert pg.locator(".sf-filters [data-reset-filters]:visible").count() == 1
    else:
        assert len(cards) == total
    ctx.close()
    # Eski Safari (iOS 13): MediaQueryList.addEventListener yo'q — sahifa xatosiz, savatga qo'shish ishlaydi
    ctx = br.new_context(viewport={"width": 390, "height": 844})
    ctx.add_init_script("Object.defineProperty(MediaQueryList.prototype, 'addEventListener', {value: undefined})")
    pg = ctx.new_page(); old_errs = []; pg.on("pageerror", lambda e: old_errs.append(str(e)))
    pg.goto(f"{h.BASE}/s/{VITRINA}"); pg.wait_for_timeout(700)
    pg.locator("[data-filter-open]:visible").click(); pg.wait_for_timeout(300)
    assert pg.locator("[data-filter-sheet]").is_visible() and not old_errs, old_errs
    ctx.close()
    # Katalog: mavjud «Filtr» paneli ichida
    for w in (1440, 390):
        ctx, pg = page(w, 900, f"/s/{KATALOG}")
        pg.locator("[data-filter-toggle]").click(); pg.wait_for_timeout(250)
        check_facets(pg, "[data-filter-panel]")
        pg.screenshot(path=str(h.SHOTS / f"filter_katalog_{w}.png"))
        ctx.close()
    # Story: qopqoqdagi filtr tugmasi → oyna
    old = set_layout(VITRINA, "story")
    try:
        for w in (390, 1440):
            ctx, pg = page(w, 844, f"/s/{VITRINA}")
            check_sheet(pg, f"story_{w}")
            ctx.close()
    finally:
        set_layout(VITRINA, old)
    assert not errs, errs
    br.close()
print("PASS catalog_filter")
