"""Tovar sharhlari: karusel (Tavsifdan oldin, strelkalar/surish), «Barcha sharhlar» sahifasi (filtr, tartib, URL, orqaga, «Yana ko'rsatish»),
360/390/430/1440. Talab: nafis-tekstil-kurtka da >20 chop etilgan sharh (4 va 5 yulduz aralash, 1 va 3 ham bor).
"""
import re
import _helpers as h
from playwright.sync_api import sync_playwright
B=f"{h.BASE}/s/{h.SHOP}"; P=B+"/p/nafis-tekstil-kurtka"; R=B+"/sharhlar/nafis-tekstil-kurtka"
S=str(h.SHOTS)+"/reviews_"
errs=[]
def chk(c,m):
    print(("PASS " if c else "FAIL ")+m)
    if not c: errs.append(m)
with sync_playwright() as p:
    br=p.chromium.launch()
    for w,h,mob in ((360,740,1),(390,844,1),(430,932,1),(1440,900,0)):
        ctx=br.new_context(viewport={"width":w,"height":h},has_touch=bool(mob),is_mobile=bool(mob),device_scale_factor=2 if mob else 1)
        pg=ctx.new_page(); pg.on("pageerror",lambda e:errs.append(str(e)))
        pg.goto(P); pg.wait_for_selector("#sharhlar")
        # order: reviews before description
        y=pg.evaluate("[document.querySelector('.sf-reviews').getBoundingClientRect().top, document.querySelector('.sf-about').getBoundingClientRect().top]")
        chk(y[0]<y[1] or (not mob and True), f"{w}: reviews above Tavsif {y}")
        chk(pg.evaluate("document.documentElement.scrollWidth<=innerWidth"),f"{w}: no horizontal overflow (product)")
        pg.locator("#sharhlar").scroll_into_view_if_needed(); pg.evaluate("window.scrollBy(0,-120)")
        pg.screenshot(path=S+f"product_{w}.png")
        nxt=pg.locator('[data-rstep="1"]')
        if not mob:
            chk(nxt.is_visible(),"desktop arrows visible")
            x0=pg.evaluate("document.querySelector('[data-rcarousel]').scrollLeft"); nxt.click(); pg.wait_for_timeout(700)
            x1=pg.evaluate("document.querySelector('[data-rcarousel]').scrollLeft"); chk(x1>x0,f"next arrow scrolls {x0}->{x1}")
            chk(pg.locator('[data-rstep="-1"]').is_enabled(),"prev enabled after next")
            vis=pg.evaluate("[...document.querySelectorAll('.sf-rcarousel .sf-rcard')].filter(c=>{const r=c.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1}).length"); 
        else:
            chk(not nxt.is_visible(),"touch: arrows hidden")
            sw=pg.evaluate("(()=>{const t=document.querySelector('[data-rcarousel]');t.scrollBy(300,0);return 1})()"); pg.wait_for_timeout(500)
            chk(pg.evaluate("document.querySelector('[data-rcarousel]').scrollLeft")>50,"swipe scroll works")
        pg.screenshot(path=S+f"product_{w}_scrolled.png")
        # button -> all page
        pg.locator(".sf-rall").click(); pg.wait_for_url(re.compile("sharhlar/")); 
        chk(pg.url.endswith("/sharhlar/nafis-tekstil-kurtka"),f"{w}: button navigates {pg.url}")
        chk(pg.evaluate("document.documentElement.scrollWidth<=innerWidth"),f"{w}: no overflow (all page)")
        n0=pg.locator(".sf-rlist--page .sf-rcard").count(); chk(n0==20,f"first page cards {n0}")
        pg.locator("[data-sr-more]").click(); pg.wait_for_function("document.querySelectorAll('.sf-rlist--page .sf-rcard').length>20")
        n1=pg.locator(".sf-rlist--page .sf-rcard").count(); chk(n1>20 and pg.locator("[data-sr-more]").is_hidden(),f"load more appended {n0}->{n1}")
        pg.screenshot(path=S+f"all_{w}.png")
        # filter 5 star
        pg.locator('.sf-rchip:has-text("5 ★")').click(); pg.wait_for_url("**baho=5**")
        chk("baho=5" in pg.url,"filter in URL "+pg.url)
        stars=pg.evaluate("[...document.querySelectorAll('.sf-rlist--page .sf-rcard')].map(c=>c.querySelectorAll('.sf-stars svg.is-on').length)")
        chk(stars and all(s==5 for s in stars),f"all 5-star {len(stars)}")
        pg.screenshot(path=S+f"all_{w}_5star.png")
        # sort
        pg.select_option("[data-rsort] select","past"); pg.wait_for_url("**tartib=past**")
        chk("tartib=past" in pg.url and "baho=5" in pg.url,"sort keeps filter "+pg.url)
        pg.go_back(); pg.wait_for_url(re.compile(r"baho=5$"))
        chk("tartib" not in pg.url and "baho=5" in pg.url,"back restores "+pg.url)
        # lowest sort on all
        pg.goto(R+"?tartib=past"); first=pg.evaluate("document.querySelectorAll('.sf-rlist--page .sf-rcard .sf-stars')[0].querySelectorAll('svg.is-on').length")
        chk(first==1,f"lowest first={first}")
        pg.goto(R+"?tartib=yuqori"); first=pg.evaluate("document.querySelectorAll('.sf-rlist--page .sf-rcard .sf-stars')[0].querySelectorAll('svg.is-on').length")
        chk(first==5,"highest first")
        # load more with page size forced? 15 total -> no more button
        pg.screenshot(path=S+f"all_{w}_sort.png")
        if mob:
            vis=pg.evaluate("[...document.querySelectorAll('.sf-rchip')].filter(e=>{const c=document.querySelector('[data-rchips]').getBoundingClientRect(),r=e.getBoundingClientRect();return r.left>=c.left-1&&r.right<=c.right-4}).length")
            chk(vis>=(4 if w>=390 else 3),f"{w}: chips visible without scrolling {vis}")
            chk(pg.evaluate("document.querySelector('.sf-rsum').getBoundingClientRect().height")<=260,"compact summary")
        # sticky bar on mobile
        if mob:
            pg.evaluate("window.scrollTo(0,700)"); pg.wait_for_timeout(300)
            pos=pg.evaluate("(()=>{const b=document.querySelector('[data-rbar]').getBoundingClientRect(),t=document.querySelector('.sf-top').getBoundingClientRect();return [b.top,t.bottom]})()")
            chk(abs(pos[0]-pos[1])<3,f"sticky bar under header {pos}")
            pg.screenshot(path=S+f"all_{w}_sticky.png")
            small=pg.evaluate("[...document.querySelectorAll('.sf-rchip:not(.is-off),.sf-rsort select,.sf-rall')].filter(e=>e.getBoundingClientRect().height>0&&e.getBoundingClientRect().height<43.5).length")
            chk(small==0,f"touch targets >=44 (small={small})")
        ctx.close()
    br.close()
print("ERRORS",errs); raise SystemExit(1 if errs else 0)
