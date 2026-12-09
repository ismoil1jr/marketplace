/* Mijoz sahifalari: savat, filtr, galereya. Kutubxonasiz, oddiy JS.
   Savat brauzerda (localStorage) saqlanadi: { "kod": soni }. Narx har doim serverdan olinadi. */
(() => {
	"use strict";

	const SF = window.SF;
	const $ = (sel, root = document) => root.querySelector(sel);
	const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
	// Ko'rib chiqish rejimi (?layout=story) ichki havolalar bo'ylab saqlanadi
	const withPreview = (url) => {
		if (!SF.preview) return url;
		const u = new URL(url, location.origin);
		u.searchParams.set("layout", SF.preview);
		return u.pathname + u.search + u.hash;
	};
	if (SF.preview) {
		document.querySelectorAll(`a[href^="${SF.base}"]`).forEach((a) => (a.href = withPreview(a.getAttribute("href"))));
	}

	const fmt = (n) => Math.round(n).toString().replace(/\B(?=(\d{3})+(?!\d))/g, " ") + " so‘m";

	// ---------- Saqlash (xususiy rejimda localStorage ishlamasligi mumkin) ----------
	const store = {
		get(key, fallback) {
			try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; }
		},
		set(key, value) {
			try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* xotirasiz ham ishlayveradi */ }
		},
	};

	const CART_KEY = `mp_cart:${SF.shop}`;
	const META_KEY = `mp_meta:${SF.shop}`;
	const FAV_KEY = `mp_fav:${SF.shop}`;
	// "To'lovga o'tish" bosilgan buyurtma: {order, lines}. Savat buyurtma yakunlangandagina (to'langan / naqd
	// tasdiqlangan) bo'shaydi — to'lov sahifasidan chiqib ketsa yoki orqaga qaytsa, savat joyida turadi
	const PENDING_KEY = `mp_pending:${SF.shop}`;

	// meta: savat paneli darhol chizilishi uchun nom/narx/rasm nusxasi
	const meta = Object.assign(store.get(META_KEY, {}), SF.catalog || {});
	store.set(META_KEY, meta);

	const unitPrice = (code, q) => {
		const m = meta[code] || {};
		return m.ws && q >= m.wsmin ? m.ws : m.price || 0;
	};

	// URLSearchParams.size eski Safari (iOS <=16) va WebView'larda yo'q — toString() bilan tekshiramiz
	const queryOf = (params) => { const q = params.toString(); return q ? `?${q}` : ""; };

	const cart = {
		all: () => store.get(CART_KEY, {}),
		qty: (code) => cart.all()[code] || 0,
		set(code, qty) {
			const c = cart.all();
			if (qty > 0) c[code] = Math.min(qty, 99); else delete c[code];
			store.set(CART_KEY, c);
			renderCartSummary();
		},
		add: (code, n = 1) => cart.set(code, cart.qty(code) + n),
		count: () => Object.values(cart.all()).reduce((a, b) => a + b, 0),
		total: () => Object.entries(cart.all()).reduce((s, [code, q]) => s + unitPrice(code, q) * q, 0),
	};
	// «Savatda tayyor tursin» tovarlari (storefront.auto_cart): har bir brauzerda bir marta o'zi qo'shiladi —
	// Telegram orqali kirgan-kirmaganidan qat'i nazar. Mijoz o'chirsa — qaytib qo'shilmaydi (ro'yxat AUTO_KEY'da)
	(() => {
		const AUTO_KEY = `mp_auto:${SF.shop}`;
		const done = new Set(store.get(AUTO_KEY, []));
		const c = cart.all();
		let changed = false;
		for (const a of SF.autoCart || []) {
			if (done.has(a.code)) continue;
			done.add(a.code);
			changed = true;
			if ((a.family || [a.code]).some((code) => c[code] > 0)) continue; // shu tovar (biror rangi) savatda bor
			if (!meta[a.code]) meta[a.code] = { name: a.name, variant: a.variant || "", thumb: a.thumb || "", price: a.price };
			c[a.code] = 1;
		}
		if (changed) {
			store.set(CART_KEY, c);
			store.set(META_KEY, meta);
			store.set(AUTO_KEY, [...done]);
		}
	})();

	function toast(text, ms = 1800) {
		const el = $("#sf-toast");
		if (!el) return;
		el.textContent = text;
		el.classList.add("is-on");
		clearTimeout(toast.t);
		toast.t = setTimeout(() => el.classList.remove("is-on"), ms);
	}

	// Tasdiq oynasi (telefonda pastdan chiqadi): «Ha» (chiqish) — qizil, «Yo'q» — yashil. Promise<boolean>
	// Matn HTML'ga tushadi — shuning uchun hammasi escape qilinadi (title'da do'kon admini yozgan tovar nomi bo'lishi mumkin).
	// tone: "ok" — «Ha» yashil (xarid), sukut — «Ha» qizil (chiqish).
	const escHtml = (v) => String(v).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
	function confirmSheet({ title, text = "", yes = "Ha", no = "Yo‘q", tone = "" }) {
		return new Promise((resolve) => {
			const box = document.createElement("div");
			box.className = "sf-share sf-confirm" + (tone ? ` sf-confirm--${tone}` : "");
			box.innerHTML = `<div class="sf-share__panel" role="alertdialog" aria-modal="true" aria-label="${escHtml(title)}">
				<b>${escHtml(title)}</b>${text ? `<p class="sf-confirm__text">${escHtml(text)}</p>` : ""}
				<div class="sf-confirm__btns">
					<button type="button" class="sf-confirm__no" data-no>${escHtml(no)}</button>
					<button type="button" class="sf-confirm__yes" data-yes>${escHtml(yes)}</button>
				</div>
			</div>`;
			const done = (ok) => { box.remove(); document.removeEventListener("keydown", onKey); resolve(ok); };
			const onKey = (e) => { if (e.key === "Escape") done(false); };
			box.addEventListener("click", (e) => {
				if (e.target === box || e.target.closest("[data-no]")) done(false);
				else if (e.target.closest("[data-yes]")) done(true);
			});
			document.addEventListener("keydown", onKey);
			document.body.append(box);
			$("[data-no]", box).focus();
		});
	}

	// ---------- Savat xulosasi: badge, pastki panel, noutbukdagi o'ng panel ----------
	function renderCartSummary() {
		const items = cart.all();
		const count = cart.count();
		const label = `${count} ta mahsulot`;

		$$("[data-cart-count]").forEach((el) => { el.textContent = count; el.hidden = !count; });
		// Nomi/narxi hali kelmagan qatorlar bor ekan «0 so‘m» emas — yon savatdagidek «yuklanmoqda» (pastda ensureMeta)
		const loadingMeta = Object.keys(items).some((code) => !meta[code]);
		$$("[data-cart-total]").forEach((el) => (el.textContent = loadingMeta ? "yuklanmoqda…" : fmt(cart.total())));
		$$("[data-cart-items-label]").forEach((el) => (el.textContent = count ? label : ""));
		$$("[data-cart-qty-label]").forEach((el) => (el.textContent = `${count} ta`));
		const models = Object.keys(items).length;
		$$("[data-cart-summary]").forEach((el) => (el.textContent = `${count} dona · ${models} ta model`));
		renderRowSteppers(items);
		const bar = $("[data-cartbar]");
		if (bar) bar.hidden = !count;
		// Noutbukda o'ng "Savat" paneli faqat savatda narsa bo'lganda (bo'sh panel joy olmasin — kartalar kengroq)
		const layout = $(".sf-layout");
		if (layout) layout.toggleAttribute("data-cart-empty", !count);

		$$("[data-add]").forEach((btn) => {
			const q = items[btn.dataset.add] || 0;
			const badge = $(".sf-add__qty", btn);
			badge.textContent = q;
			badge.hidden = !q;
		});

		const lines = $("[data-side-lines]");
		// Ma'lumoti (nom/narx) hali yo'q kodlar: boshqa oynada qo'shilgan variant, sotuvchi havolasi — serverdan olinadi
		const missing = Object.keys(items).filter((code) => !meta[code]);
		if (missing.length) ensureMeta(missing);
		if (lines) {
			const rows = Object.entries(items).filter(([code]) => meta[code]);
			// Savatda narsa bor ekan «Savat bo'sh» demaymiz: ma'lumot kelguncha yuklanyapti deymiz
			lines.innerHTML = rows.length ? "" : count ? '<p class="sf-muted" data-side-loading>Savat yuklanmoqda…</p>' : '<p class="sf-muted">Savat bo‘sh</p>';
			for (const [code, q] of rows) {
				const m = meta[code];
				const row = document.createElement("a");
				row.className = "sf-pline";
				row.href = withPreview(`${SF.base}/p/${encodeURIComponent(code)}`);
				const img = m.thumb ? document.createElement("img") : document.createElement("span");
				if (m.thumb) { img.src = m.thumb; img.alt = ""; } else img.className = "sf-pline__ph";
				const text = document.createElement("span");
				const name = document.createElement("b");
				name.textContent = m.name;
				const small = document.createElement("small");
				small.textContent = [m.variant, `${q} dona`].filter(Boolean).join(" · ");
				text.append(name, small);
				const price = document.createElement("strong");
				price.textContent = fmt(unitPrice(code, q) * q);
				row.append(img, text, price);
				lines.append(row);
			}
			$("[data-side-total]").hidden = !rows.length || !!missing.length;
		}
	}

	// Savatdagi, lekin nomi/narxi noma'lum kodlar uchun get_cart (savat sahifasidagi bilan bir xil) — bir marta, takrorlanmaydi
	let metaBusy = false;
	const metaTried = new Set();
	async function ensureMeta(codes) {
		if (metaBusy || $("[data-cart-lines]") || !($("[data-side-lines]") || $("[data-cartbar]"))) return;
		const key = codes.slice().sort().join("|");
		if (metaTried.has(key)) return;
		metaTried.add(key);
		metaBusy = true;
		try {
			const lines = Object.entries(cart.all()).map(([code, qty]) => ({ code, qty }));
			const url = `/api/method/marketplace.api.get_cart?shop=${encodeURIComponent(SF.shop)}&lines=${encodeURIComponent(JSON.stringify(lines))}`;
			const res = await fetch(url, { headers: { Accept: "application/json" } });
			if (!res.ok) throw new Error(res.status);
			const data = (await res.json()).message;
			const fresh = {}, names = {};
			for (const l of data.lines) {
				if (l.name) names[l.code] = l.name;
				if (l.qty > 0) fresh[l.code] = l.qty;
				meta[l.code] = { name: l.name, price: l.retail_price ?? l.price, thumb: l.thumb, variant: l.variant, ws: l.wholesale_price, wsmin: l.wholesale_min };
			}
			store.set(META_KEY, meta);
			// Serverda yo'q yoki tugagan tovarlar savatdan olinadi (savat sahifasidagidek); soni o'zgargan bo'lsa ham yangilanadi
			const now = cart.all();
			const dropped = codes.filter((code) => !(code in fresh) && code in now);
			for (const code of dropped) delete now[code];
			store.set(CART_KEY, now);
			// Mijozga aytamiz: tovar sotuvdan chiqqan (nomi bo'lsa — nomi bilan; toast textContent bilan yoziladi)
			if (dropped.length) {
				const known = dropped.map((code) => names[code] || meta[code]?.name).filter(Boolean);
				const who = dropped.length === 1 ? (known[0] || "Bitta tovar") : `${dropped.length} ta tovar`;
				toast(`${who} endi sotuvda yo‘q, savatdan olib tashlandi`, 4500);
			}
		} catch { /* internet yo'q: «yuklanyapti» qoladi, keyingi o'zgarishda qayta uriniladi */ metaTried.delete(key); metaBusy = false; return; }
		metaBusy = false;
		renderCartSummary();
	}
	// Boshqa oynada savat o'zgarsa: u yerda saqlangan nom/narx ham olinadi
	function onCartStorage() {
		Object.assign(meta, store.get(META_KEY, {}));
		renderCartSummary();
	}

	// ---------- C shablon: qatordagi "Qo'shish" → son tanlagich ----------
	function renderRowSteppers(items) {
		$$("[data-row-qty]").forEach((box) => {
			const q = items[box.dataset.rowQty] || 0;
			$(".kt-add", box).hidden = q > 0;
			$(".kt-stepper", box).hidden = q === 0;
			$("[data-row-out]", box).textContent = q;
		});
	}

	function initRowSteppers() {
		$$("[data-row-qty]").forEach((box) => {
			const code = box.dataset.rowQty;
			const max = +box.dataset.max || 99;
			$$("[data-row-step]", box).forEach((b) =>
				b.addEventListener("click", () => {
					const next = cart.qty(code) + +b.dataset.rowStep;
					if (next > max) return toast(`Faqat ${max} ta qolgan`);
					cart.set(code, next);
				})
			);
		});
		$$("[data-price-mode]").forEach((btn) =>
			btn.addEventListener("click", () => {
				const ws = btn.dataset.priceMode === "wholesale";
				$$("[data-price-mode]").forEach((b) => b.classList.toggle("is-active", b === btn));
				$$("[data-ws]").forEach((el) => (el.hidden = !ws));
				$$("[data-retail-note]").forEach((el) => (el.hidden = !ws));
				$$("[data-ws-note]").forEach((el) => (el.hidden = ws));
				$$("[data-ws]").forEach((el) => (el.parentElement.querySelector("[data-retail]").hidden = ws));
			})
		);
	}

	// ---------- Sevimlilar ----------
	const favs = new Set(store.get(FAV_KEY, []));
	const onFavChange = [];

	function initFavorites() {
		// Katalog do'konning barcha ochiq tovarlarini chiqaradi: o'chirilgan yoki saytdan olingan tovar sevimlilarda
		// qolib ketmasin (aks holda tepada «1» turadi, «Sevimlilar» ochilsa — bo'sh). Faqat katalogda tozalanadi
		const grid = $("[data-grid]");
		if (grid) {
			const live = new Set($$(".sf-card[data-code]", grid).map((c) => c.dataset.code));
			const stale = [...favs].filter((code) => !live.has(code));
			if (stale.length) {
				stale.forEach((code) => favs.delete(code));
				store.set(FAV_KEY, [...favs]);
			}
		}
		const syncFilter = () => {
			$$("[data-fav-filter]").forEach((b) => (b.hidden = !favs.size));
			$$("[data-fav-count]").forEach((el) => { el.textContent = favs.size; el.hidden = !favs.size; });
		};
		syncFilter();
		onFavChange.push(syncFilter);
		$$("[data-fav-top]").forEach((b) => b.addEventListener("click", () => { if (!favs.size) toast("Sevimlilar bo‘sh — kartadagi ♥ ni bosing"); }));
		$$("[data-fav]").forEach((btn) => {
			btn.classList.toggle("is-on", favs.has(btn.dataset.fav));
			btn.addEventListener("click", (e) => {
				e.preventDefault();
				const code = btn.dataset.fav;
				favs.has(code) ? favs.delete(code) : favs.add(code);
				$$(`[data-fav="${CSS.escape(code)}"]`).forEach((b) => b.classList.toggle("is-on", favs.has(code)));
				store.set(FAV_KEY, [...favs]);
				toast(favs.has(code) ? "Sevimlilarga qo‘shildi" : "Sevimlilardan olindi");
				onFavChange.forEach((fn) => fn());
			});
		});
	}

	// ---------- Katalog filtri: ikki tutqichli narx slayderi ----------
	// Chegara — joriy natijadagi (kategoriya, qidiruv, rang/o'lcham, sotuvda bor) eng arzon / eng qimmat narx: setBounds().
	// Slayder darhol filtrlaydi, «dan/gacha» maydoni — Enter yoki maydondan chiqqanda (yozib turganda natijalar sakramasin).
	// Chegaradan tashqari son chegaraga qisiladi; chegaraga teng narx = tanlanmagan (null)
	function initPriceRange(onChange) {
		const box = $("[data-price-range]");
		if (!box) return null;
		let lo = +box.dataset.lo, hi = +box.dataset.hi;
		let a = null, b = null;
		const fMin = $("[data-min]", box), fMax = $("[data-max]", box);
		const rMin = $("[data-range-min]", box), rMax = $("[data-range-max]", box), fill = $("[data-range-fill]", box);
		const STEPS = +rMax.max;
		const clamp = (v) => Math.min(hi, Math.max(lo, v));
		const unit = () => 10 ** Math.max(0, Math.floor(Math.log10(Math.max(hi - lo, 1))) - 2); // yaxlit: 1 000, 10 000…
		const toPrice = (pos) => (pos <= 0 ? lo : pos >= STEPS ? hi : clamp(Math.round((lo + ((hi - lo) * pos) / STEPS) / unit()) * unit()));
		const toPos = (v) => (hi > lo ? Math.round(((v - lo) / (hi - lo)) * STEPS) : 0);
		const group = (v) => String(v).replace(/\B(?=(\d{3})+(?!\d))/g, " ");
		const read = (el, fallback) => {
			const d = el.value.replace(/\D/g, "");
			return d ? clamp(+d) : fallback;
		};
		function paint() {
			fill.style.left = `${(rMin.value / STEPS) * 100}%`;
			fill.style.right = `${100 - (rMax.value / STEPS) * 100}%`;
			rMin.style.zIndex = +rMin.value >= STEPS - 5 ? 3 : ""; // ikkalasi o'ng chetda — chap tutqich ustida, ushlasa bo'lsin
		}
		function render() {
			fMin.value = group(a ?? lo);
			fMax.value = group(b ?? hi);
			rMin.value = a == null ? 0 : toPos(a);
			rMax.value = b == null ? STEPS : toPos(b);
			const flat = hi <= lo; // natijada bitta narx — surishga joy yo'q
			rMin.disabled = rMax.disabled = fMin.readOnly = fMax.readOnly = flat;
			box.classList.toggle("is-flat", flat);
			paint();
		}
		function fromSlider(e) {
			if (+rMin.value > +rMax.value) (e.target === rMin ? rMin : rMax).value = e.target === rMin ? rMax.value : rMin.value;
			a = +rMin.value <= 0 ? null : toPrice(+rMin.value);
			b = +rMax.value >= STEPS ? null : toPrice(+rMax.value);
			fMin.value = group(a ?? lo);
			fMax.value = group(b ?? hi);
			paint();
			onChange();
		}
		function fromFields() {
			let x = read(fMin, lo), y = read(fMax, hi);
			if (x > y) [x, y] = [y, x];
			a = x <= lo ? null : x;
			b = y >= hi ? null : y;
			render();
			onChange();
		}
		rMin.addEventListener("input", fromSlider);
		rMax.addEventListener("input", fromSlider);
		[fMin, fMax].forEach((el) => {
			el.addEventListener("change", fromFields);
			el.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); fromFields(); } });
		});
		paint();
		return {
			value: () => ({ min: a ?? 0, max: b ?? Infinity }),
			// Kategoriya / filtr o'zgarganda: yangi chegara, tanlangan narx unga qisiladi
			setBounds(newLo, newHi) {
				if (newLo === lo && newHi === hi) return;
				lo = newLo;
				hi = newHi;
				if (a != null) a = clamp(a) <= lo ? null : clamp(a);
				if (b != null) b = clamp(b) >= hi ? null : clamp(b);
				render();
			},
			// Orqaga qaytilganda brauzer slayder holatini tiklaydi (matn maydonlari autocomplete=off)
			moved: () => +rMin.value !== 0 || +rMax.value !== STEPS,
			restore() {
				a = +rMin.value <= 0 ? null : toPrice(+rMin.value);
				b = +rMax.value >= STEPS ? null : toPrice(+rMax.value);
				render();
			},
			reset() {
				a = b = null;
				render();
			},
		};
	}

	// ---------- Katalog filtri: telefonda pastdan ochiladigan oyna (vitrina < 1100px, story — hamma o'lchamda) ----------
	function initFilterSheet() {
		const sheet = $("[data-filter-sheet]");
		if (!sheet) return;
		const desk = matchMedia("(min-width: 1100px)");
		let opener = null, backdrop = null;
		function open(btn) {
			opener = btn;
			sheet.classList.add("is-open");
			sheet.setAttribute("role", "dialog");
			sheet.setAttribute("aria-modal", "true");
			backdrop = document.createElement("div");
			backdrop.className = "sf-fsheet-backdrop";
			backdrop.addEventListener("click", close);
			sheet.before(backdrop);
			document.documentElement.classList.add("sf-locked");
			$("[data-filter-close]", sheet)?.focus({ preventScroll: true });
		}
		function close() {
			if (!sheet.classList.contains("is-open")) return;
			// Narx maydoniga yozilgan, hali qo'llanmagan son — yopishda qo'llanadi (change)
			if (sheet.contains(document.activeElement)) document.activeElement.blur();
			sheet.classList.remove("is-open");
			sheet.removeAttribute("role");
			sheet.removeAttribute("aria-modal");
			backdrop?.remove();
			backdrop = null;
			document.documentElement.classList.remove("sf-locked");
			if (opener && opener.offsetParent !== null) opener.focus({ preventScroll: true });
		}
		$$("[data-filter-open]").forEach((b) => b.addEventListener("click", () => open(b)));
		$$("[data-filter-close], [data-filter-apply]", sheet).forEach((b) => b.addEventListener("click", close));
		document.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
		// Vitrina: kompyuter kengligida filtr — chap ustun, oyna holati va sahifa qulfi qolmasin
		const onDesk = () => { if (desk.matches && sheet.classList.contains("sf-filters")) close(); };
		if (desk.addEventListener) desk.addEventListener("change", onDesk);
		else desk.addListener?.(onDesk); // Safari < 14
	}

	// ---------- Katalog: kategoriya, qidiruv, narx, saralash ----------
	// Qidiruv kaliti: kichik harf, kirill → lotin, ' ‘ ’ ʻ olib tashlanadi — «кўйлак», «ko'ylak», «ko‘ylak» bir xil
	const CYR = { а: "a", б: "b", в: "v", г: "g", д: "d", е: "e", ё: "yo", ж: "j", з: "z", и: "i", й: "y", к: "k", л: "l", м: "m",
		н: "n", о: "o", п: "p", р: "r", с: "s", т: "t", у: "u", ф: "f", х: "x", ц: "s", ч: "ch", ш: "sh", щ: "sh", ъ: "", ы: "i",
		ь: "", э: "e", ю: "yu", я: "ya", ў: "o", қ: "q", ғ: "g", ҳ: "h" };
	const searchKey = (s) => String(s || "").toLowerCase().replace(/[\u0400-\u04ff]/g, (ch) => CYR[ch] ?? ch)
		.replace(/['‘’ʻʼ`´]/g, "").replace(/\s+/g, " ").trim();
	// Hamma so'z bo'lsin (tartibi muhim emas): «ruchka elektronik» — «TT Elektronik ruchka»
	const hasWords = (hay, key) => !key || key.split(" ").every((w) => hay.includes(w));

	function initCatalog() {
		const grid = $("[data-grid]");
		if (!grid) return;
		const cards = $$(".sf-card", grid);
		const state = { group: "", q: "", min: 0, max: Infinity, sort: "new", instock: false, sale: false, colors: new Set(), sizes: new Set() };
		// Rang/o'lcham: filtr ichida «yoki», filtrlar orasida «va» — bitta variantda (kartada data-skus='[["Oq","M"],…]'):
		// «Jigarrang + XXL» — Jigarrang-XXL varianti bor tovar, Jigarrang-XL + Qora-XXL tovari emas
		const skus = new Map(cards.map((c) => { try { return [c, JSON.parse(c.dataset.skus || "[]")]; } catch { return [c, []]; } }));
		const variantOk = (card) => (!state.colors.size && !state.sizes.size) ||
			skus.get(card).some(([c, z]) => (!state.colors.size || state.colors.has(c)) && (!state.sizes.size || state.sizes.has(z)));
		// Birinchi apply() dan oldin (havoladagi ?kategoriya= darhol chegarani o'zgartiradi)
		const price = initPriceRange(() => apply());
		// Qidiruv: nom + tavsif so'zlari (data-text)
		const hay = new Map(cards.map((c) => [c, searchKey(`${c.dataset.name || ""} ${c.dataset.text || ""}`)]));

		function matchesGroup(card) {
			switch (state.group) {
				case "": return true;
				case "__fav": return favs.has(card.dataset.code);
				case "__new": return !!card.dataset.new;
				case "__sale": return !!card.dataset.sale;
				// Ustma-ust: "Telefonlar" tanlansa — Telefonlar › Xiaomi, Telefonlar › Apple ham
				default: return (card.dataset.groups || card.dataset.group || "").split("|").includes(state.group);
			}
		}

		function apply() {
			let shown = 0;
			// Avval narxdan boshqa hamma filtr; narx chegarasi shu natijadan (Uzum kabi), keyin narx
			const qKey = searchKey(state.q);
			const base = cards.filter((card) =>
				matchesGroup(card) &&
				hasWords(hay.get(card), qKey) &&
				(!state.instock || card.dataset.instock === "1") &&
				(!state.sale || !!card.dataset.sale) &&
				variantOk(card));
			if (price) {
				const prices = base.map((c) => +c.dataset.price).filter((v) => v > 0);
				if (prices.length) price.setBounds(Math.floor(Math.min(...prices)), Math.ceil(Math.max(...prices)));
				Object.assign(state, price.value());
			}
			const inBase = new Set(base);
			for (const card of cards) {
				const p = +card.dataset.price;
				const ok = inBase.has(card) && p >= state.min && p <= state.max;
				card.hidden = !ok;
				if (ok) shown++;
			}
			const sorted = [...cards].sort((a, b) => {
				if (state.sort === "cheap") return a.dataset.price - b.dataset.price;
				if (state.sort === "expensive") return b.dataset.price - a.dataset.price;
				return b.dataset.created.localeCompare(a.dataset.created);
			});
			grid.append(...sorted);
			const counter = $("[data-result-count]");
			if (counter) counter.textContent = `${shown} ta mahsulot`;
			$("[data-no-results]").hidden = shown > 0;
			const filters = (state.min > 0 || state.max !== Infinity ? 1 : 0) + (state.instock ? 1 : 0) + (state.sale ? 1 : 0) +
				(state.colors.size ? 1 : 0) + (state.sizes.size ? 1 : 0);
			const active = state.group || state.q || filters;
			$$("[data-reset-filters]").forEach((b) => (b.hidden = !active));
			// "Filtr" tugmasidagi raqam — nechta filtr yoqilgan; oynadagi tugma — nechta tovar chiqadi
			$$("[data-filter-count]").forEach((badge) => { badge.hidden = !filters; badge.textContent = filters; });
			$$("[data-filter-apply]").forEach((b) => (b.textContent = `${shown} ta mahsulotni ko‘rsatish`));
		}

		onFavChange.push(() => {
			if (state.group === "__fav" && !favs.size) setGroup("");
			else if (state.group === "__fav") apply();
		});

		// Ustma-ust kategoriyalar: {papka: [ichidagilar]} (storefront._category_tree)
		const cats = SF.cats || {};
		const parentOf = {};
		Object.entries(cats).forEach(([p, kids]) => kids.forEach((k) => (parentOf[k] = p)));
		const pathOf = (g) => { const path = []; for (let x = g; x; x = parentOf[x]) path.unshift(x); return path; };
		// Bosh kategoriyalar tugmalari ostida: yo'l (Telefonlar › Xiaomi) va ichki kategoriyalar
		const sub = document.createElement("nav");
		sub.className = "sf-subcats";
		sub.setAttribute("aria-label", "Ichki kategoriyalar");
		sub.hidden = true;
		// Vitrina: noutbukda .sf-main "display: contents" — sub shu yerga qo'yilsa gridning alohida katagi bo'lib, tovarlarni
		// o'ngga suradi va savatni chapga tushiradi. Shuning uchun tovarlar ustuni (.sf-main__body) ichiga, tepasiga qo'yiladi
		const body = $(".sf-main__body");
		if (body) body.prepend(sub);
		else {
			const anchor = $(".sf-main .sf-chips") || $(".st-highlights") || $(".kt-tabs") || grid;
			anchor.parentNode.insertBefore(sub, anchor.nextSibling);
		}

		function renderSub(group) {
			const path = group && !group.startsWith("__") ? pathOf(group) : [];
			// Papka tanlangan bo'lsa — uning ichidagilar; oxirgi kategoriya bo'lsa — qo'shnilari
			const folder = cats[group] ? group : parentOf[group];
			const kids = folder ? cats[folder] || [] : [];
			if (!kids.length && path.length < 2) { sub.hidden = true; sub.innerHTML = ""; return; }
			const esc = (t) => String(t).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
			const crumbs = path.map((p, i) => i < path.length - 1
				? `<button type="button" data-subgroup="${esc(p)}">${esc(p)}</button><span>›</span>`
				: `<b>${esc(p)}</b>`).join("");
			const chips = kids.length
				? `<div class="sf-subcats__chips"><button type="button" class="${group === folder ? "is-active" : ""}" data-subgroup="${esc(folder)}">Hammasi</button>${
					kids.map((k) => `<button type="button" class="${k === group ? "is-active" : ""}" data-subgroup="${esc(k)}">${esc(k)}${cats[k] ? " ›" : ""}</button>`).join("")}</div>`
				: "";
			sub.innerHTML = `<div class="sf-subcats__path">${crumbs}</div>${chips}`;
			sub.hidden = false;
			sub.querySelectorAll("[data-subgroup]").forEach((b) => b.addEventListener("click", () => setGroup(b.dataset.subgroup)));
		}

		// Tanlangan kategoriya havolada (?kategoriya=Telefon): sahifa yangilansa ham, havola yuborilsa ham shu kategoriya ochiladi
		const known = new Set([...Object.keys(cats), ...Object.values(cats).flat(), ...$$("button[data-group]").map((b) => b.dataset.group)].filter((g) => g && !g.startsWith("__")));
		const initParams = new URLSearchParams(location.search);
		// Havola holatga mos: kategoriya va qidiruv ikkalasi ham (eski ?q= yangilanganda qayta chiqib qolmasin)
		function syncUrl() {
			const params = new URLSearchParams(location.search);
			if (state.group && !state.group.startsWith("__")) params.set("kategoriya", state.group); else params.delete("kategoriya");
			if (state.q) params.set("q", state.q); else params.delete("q");
			history.replaceState(history.state, "", location.pathname + queryOf(params) + location.hash);
		}
		function setGroup(group) {
			state.group = group;
			syncUrl();
			const top = group && !group.startsWith("__") ? pathOf(group)[0] : group;
			$$("button[data-group]").forEach((b) => b.classList.toggle("is-active", b.dataset.group === top));
			renderSub(group);
			apply();
		}

		$$("button[data-group]").forEach((b) => b.addEventListener("click", () => setGroup(b.dataset.group)));
		$$("[data-group-jump]").forEach((b) =>
			b.addEventListener("click", (e) => {
				e.preventDefault(); // karusel rasmi <a href="#"> — sahifa sakramasin
				setGroup(b.dataset.groupJump);
				grid.scrollIntoView({ behavior: "smooth", block: "start" });
			})
		);

		const g0 = initParams.get("kategoriya");
		if (g0 && known.has(g0)) setGroup(g0); else if (g0 !== null) syncUrl(); // noma'lum qiymat havolada qolmasin

		let t;
		$$("[data-search]").forEach((input) =>
			input.addEventListener("input", () => {
				clearTimeout(t);
				t = setTimeout(() => {
					state.q = input.value.trim().toLowerCase();
					$$("[data-search]").forEach((other) => other !== input && (other.value = input.value));
					apply();
					syncUrl();
				}, 120);
			})
		);
		// Qidiruvda mos kategoriyalar (Uzum kabi): nomi so'zga mos kategoriyalar (bosilsa — kategoriya, qidiruv tozalanadi) va
		// so'zga mos tovarlar turgan kategoriyalar (bosilsa — shu kategoriya ichida shu so'z)
		const escHtml = (t) => String(t).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
		const catCount = new Map();
		for (const card of cards) {
			for (const g of new Set((card.dataset.groups || card.dataset.group || "").split("|").filter(Boolean))) catCount.set(g, (catCount.get(g) || 0) + 1);
		}
		const suggest = document.createElement("div");
		suggest.className = "sf-suggest";
		suggest.id = "sf-suggest";
		suggest.hidden = true;
		suggest.setAttribute("role", "listbox");
		suggest.setAttribute("aria-label", "Mos kategoriyalar");
		document.body.append(suggest);
		let suggestFor = null;
		function placeSuggest() {
			if (!suggestFor) return;
			const r = (suggestFor.closest("label, form") || suggestFor).getBoundingClientRect();
			Object.assign(suggest.style, { left: `${r.left}px`, top: `${r.bottom + 6}px`, width: `${Math.max(r.width, 260)}px` });
		}
		function closeSuggest() {
			suggest.hidden = true;
			if (suggestFor) { suggestFor.setAttribute("aria-expanded", "false"); suggestFor.removeAttribute("aria-activedescendant"); }
			suggestFor = null;
		}
		function openSuggest(input) {
			const typed = input.value.trim(), q = searchKey(typed);
			if (q.length < 2) return closeSuggest();
			const hits = new Map(); // kategoriya → { n, byName }
			for (const [g, n] of catCount) if (hasWords(searchKey(g), q)) hits.set(g, { n, byName: true });
			for (const card of cards) {
				const g = card.dataset.group;
				if (!g || !hasWords(hay.get(card), q) || hits.get(g)?.byName) continue;
				const hit = hits.get(g) || { n: 0, byName: false };
				hit.n++;
				hits.set(g, hit);
			}
			const list = [...hits].sort((x, y) => y[1].byName - x[1].byName || y[1].n - x[1].n).slice(0, 6);
			if (!list.length) return closeSuggest();
			suggest.innerHTML = `<p class="sf-suggest__title">Kategoriyalar</p>${list.map(([g, hit], i) =>
				`<button type="button" role="option" id="sf-sug-${i}" class="sf-suggest__item" data-suggest-group="${escHtml(g)}" data-by-name="${hit.byName ? 1 : ""}">` +
				`<span>${hit.byName ? `<b>${escHtml(g)}</b>` : `«${escHtml(typed)}» — <b>${escHtml(g)}</b>`}</span><small>${hit.n} ta</small></button>`).join("")}`;
			suggestFor = input;
			input.setAttribute("aria-expanded", "true");
			suggest.hidden = false;
			placeSuggest();
		}
		function pickSuggest(btn) {
			if (btn.dataset.byName) {
				clearTimeout(t);
				state.q = "";
				$$("[data-search]").forEach((input) => (input.value = ""));
			}
			const input = suggestFor;
			closeSuggest();
			input?.blur();
			setGroup(btn.dataset.suggestGroup);
			grid.scrollIntoView({ behavior: "smooth", block: "start" });
		}
		suggest.addEventListener("mousedown", (e) => e.preventDefault()); // bosilganda qidiruv fokusini yo'qotmasin
		suggest.addEventListener("click", (e) => {
			const btn = e.target.closest("[data-suggest-group]");
			if (btn) pickSuggest(btn);
		});
		$$("[data-search]").forEach((input) => {
			input.setAttribute("autocomplete", "off");
			input.setAttribute("role", "combobox");
			input.setAttribute("aria-autocomplete", "list");
			input.setAttribute("aria-controls", "sf-suggest");
			input.setAttribute("aria-expanded", "false");
			input.addEventListener("input", () => openSuggest(input));
			input.addEventListener("focus", () => openSuggest(input));
			input.addEventListener("blur", closeSuggest);
			input.addEventListener("keydown", (e) => {
				if (suggest.hidden || suggestFor !== input) return;
				const items = $$("[data-suggest-group]", suggest);
				const cur = items.findIndex((b) => b.classList.contains("is-active"));
				if (e.key === "ArrowDown" || e.key === "ArrowUp") {
					e.preventDefault();
					const n = (cur + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
					items.forEach((b, i) => b.classList.toggle("is-active", i === n));
					input.setAttribute("aria-activedescendant", items[n].id);
				} else if (e.key === "Enter" && cur >= 0) {
					e.preventDefault();
					pickSuggest(items[cur]);
				} else if (e.key === "Escape") {
					e.stopPropagation();
					closeSuggest();
				}
			});
		});
		window.addEventListener("resize", placeSuggest);
		window.addEventListener("scroll", placeSuggest, { passive: true });

		// Tovar sahifasidagi qidiruvdan kelgan (?q=...): so'z qidiruvga yoziladi, ko'rinib turgan maydon fokuslanadi
		const q0 = initParams.get("q");
		if (q0 !== null) {
			$$("[data-search]").forEach((input) => (input.value = q0));
			state.q = q0.trim().toLowerCase();
			if (state.q) apply();
			syncUrl();
			const hiddenBox = $("[data-search-box][hidden]");
			if (hiddenBox) hiddenBox.hidden = false;
			const visible = $$("[data-search]").find((input) => input.offsetParent !== null);
			if (visible) {
				visible.scrollIntoView({ block: "center" });
				visible.focus({ preventScroll: true });
			}
		}
		// B shablon: qidiruv maydoni tugma bilan ochiladi
		$("[data-toggle-search]")?.addEventListener("click", () => {
			const box = $("[data-search-box]");
			box.hidden = !box.hidden;
			if (!box.hidden) $("input", box).focus();
		});

		// B shablon: kartochka ichidagi rasmlarni surish va "1 / 4" hisoblagich
		$$("[data-slides]").forEach((track) => {
			const counter = $("[data-counter]", track.parentElement);
			if (!counter) return;
			const total = track.children.length;
			track.addEventListener("scroll", () => {
				counter.textContent = `${Math.round(track.scrollLeft / track.clientWidth) + 1} / ${total}`;
			}, { passive: true });
		});

		$("[data-focus-search]")?.addEventListener("click", () => {
			const input = $(".sf-search--inline input");
			input.scrollIntoView({ behavior: "smooth", block: "center" });
			input.focus({ preventScroll: true });
		});


		const instock = $("input[data-instock]");
		instock?.addEventListener("change", () => { state.instock = instock.checked; apply(); });
		const saleOnly = $("input[data-sale-only]");
		saleOnly?.addEventListener("change", () => { state.sale = saleOnly.checked; apply(); });
		$$("input[data-facet]").forEach((cb) =>
			cb.addEventListener("change", () => {
				state[cb.dataset.facet][cb.checked ? "add" : "delete"](cb.value);
				apply();
			})
		);
		$$("button[data-facet]").forEach((b) =>
			b.addEventListener("click", () => {
				const on = b.getAttribute("aria-pressed") !== "true";
				b.setAttribute("aria-pressed", String(on));
				state[b.dataset.facet][on ? "add" : "delete"](b.dataset.value);
				apply();
			})
		);
		$("[data-more-colors]")?.addEventListener("click", (e) => {
			const more = $$("[data-more]");
			more.forEach((el) => (el.hidden = false));
			$("input", more[0])?.focus();
			e.currentTarget.remove();
		});
		initFilterSheet();
		const filterBtn = $("[data-filter-toggle]"), filterPanel = $("[data-filter-panel]");
		filterBtn?.addEventListener("click", () => {
			filterPanel.hidden = !filterPanel.hidden;
			filterBtn.setAttribute("aria-expanded", String(!filterPanel.hidden));
		});
		// Narx, kategoriya ("Hammasi"), qidiruv va sevimlilar filtri — hammasi boshlang'ich holatga
		$$("[data-reset-filters]").forEach((b) =>
			b.addEventListener("click", () => {
				Object.assign(state, { q: "", min: 0, max: Infinity, instock: false, sale: false });
				state.colors.clear();
				state.sizes.clear();
				if (instock) instock.checked = false;
				if (saleOnly) saleOnly.checked = false;
				$$("input[data-facet]").forEach((cb) => (cb.checked = false));
				$$("button[data-facet]").forEach((b) => b.setAttribute("aria-pressed", "false"));
				price?.reset();
				$$("[data-search]").forEach((input) => (input.value = ""));
				clearTimeout(t);
				setGroup("");
			})
		);
		$("[data-sort]")?.addEventListener("change", (e) => { state.sort = e.target.value; apply(); });
		// «Orqaga» bilan qaytilganda brauzer belgilangan katak, slayder va saralashni tiklaydi (Chrome — skriptdan keyin,
		// pageshow paytida) — tovarlar ro'yxati, badge va «tozalash» ham shunga mos bo'lsin
		function restoreFilters() {
			const sortSel = $("[data-sort]");
			const colors = $$("input[data-facet=colors]:checked").map((cb) => cb.value);
			const sizes = $$("button[data-facet=sizes][aria-pressed=true]").map((b) => b.dataset.value);
			const dirty = instock?.checked || saleOnly?.checked || colors.length || sizes.length ||
				(sortSel && sortSel.value !== state.sort) || price?.moved();
			if (!dirty) return;
			Object.assign(state, { instock: !!instock?.checked, sale: !!saleOnly?.checked, colors: new Set(colors), sizes: new Set(sizes) });
			if (sortSel) state.sort = sortSel.value;
			price?.restore();
			apply();
		}
		restoreFilters();
		window.addEventListener("pageshow", (e) => { if (!e.persisted) restoreFilters(); });

		$$("[data-add]").forEach((btn) =>
			btn.addEventListener("click", () => {
				cart.add(btn.dataset.add);
				btn.classList.remove("is-bump");
				void btn.offsetWidth;
				btn.classList.add("is-bump");
				toast("Savatga qo‘shildi");
			})
		);
	}

	// ---------- Rasmni to'liq ekranda ko'rish ----------
	function initLightbox(getImgs, getIndex, onClose) {
		const box = $("[data-lightbox]");
		const track = $("[data-lightbox-track]");
		if (!box || !getImgs().length) return;
		const count = $("[data-lightbox-count]");
		const index = () => Math.round(track.scrollLeft / (track.clientWidth || 1));
		const step = (d) => {
			const n = track.children.length;
			track.scrollTo({ left: ((index() + d + n) % n) * track.clientWidth, behavior: "smooth" });
		};
		const update = () => { count.textContent = `${index() + 1} / ${track.children.length}`; };
		track.addEventListener("scroll", update, { passive: true });

		// Kattalashtirish: ikki barmoq (pinch), ikki marta bosish, kattalashganda bir barmoq bilan surish.
		// Brauzerning o'z zoom'i o'chirilgan (CSS touch-action: pan-x) — u sahifani chap burchakka surib qo'yardi.
		const zoom = { img: null, s: 1, x: 0, y: 0 };
		const pointers = new Map();
		let pinch = null, pan = null, lastTap = 0;
		const clampPos = () => {
			const maxX = ((zoom.s - 1) * zoom.img.clientWidth) / 2, maxY = ((zoom.s - 1) * zoom.img.clientHeight) / 2;
			zoom.x = Math.max(-maxX, Math.min(maxX, zoom.x));
			zoom.y = Math.max(-maxY, Math.min(maxY, zoom.y));
		};
		const render = () => {
			if (!zoom.img) return;
			clampPos();
			const on = zoom.s > 1.01;
			zoom.img.style.transform = on ? `translate(${zoom.x}px, ${zoom.y}px) scale(${zoom.s})` : "";
			zoom.img.classList.toggle("is-zoomed", on);
			// Kattalashganda slaydlar surilmaydi — barmoq rasmni suradi
			track.style.touchAction = on ? "none" : "";
			track.style.overflow = on ? "hidden" : "";
		};
		const resetZoom = () => { if (zoom.img) { zoom.s = 1; zoom.x = zoom.y = 0; render(); } zoom.img = null; };
		// Ekrandagi (cx, cy) nuqta rasmning qaysi nuqtasi — scale o'zgarganda o'sha nuqta joyida qolsin
		const scaleAt = (s, cx, cy, from = zoom) => {
			const r = zoom.img.getBoundingClientRect();
			const mx = r.left + r.width / 2, my = r.top + r.height / 2;
			const ux = (cx - mx - from.x) / from.s, uy = (cy - my - from.y) / from.s;
			zoom.s = Math.max(1, Math.min(4, s));
			zoom.x = cx - mx - zoom.s * ux;
			zoom.y = cy - my - zoom.s * uy;
			render();
		};
		const dist = () => { const [a, b] = [...pointers.values()]; return Math.hypot(a.x - b.x, a.y - b.y); };
		const mid = () => { const [a, b] = [...pointers.values()]; return { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }; };
		track.addEventListener("pointerdown", (e) => {
			if (e.target.tagName !== "IMG") return;
			if (zoom.img !== e.target) resetZoom(), (zoom.img = e.target);
			pointers.set(e.pointerId, { x: e.clientX, y: e.clientY, t: Date.now(), moved: false });
			if (pointers.size === 2) pinch = { d: dist(), s: zoom.s, x: zoom.x, y: zoom.y, m: mid() };
			else if (zoom.s > 1) pan = { x: zoom.x, y: zoom.y, px: e.clientX, py: e.clientY };
		});
		track.addEventListener("pointermove", (e) => {
			const p = pointers.get(e.pointerId);
			if (!p) return;
			if (Math.abs(e.clientX - p.x) > 8 || Math.abs(e.clientY - p.y) > 8) p.moved = true;
			p.x = e.clientX; p.y = e.clientY;
			if (pinch && pointers.size === 2) {
				const m = mid();
				scaleAt((pinch.s * dist()) / pinch.d, m.x, m.y, pinch);
				pinch.m = m;
			} else if (pan && pointers.size === 1) {
				zoom.x = pan.x + e.clientX - pan.px;
				zoom.y = pan.y + e.clientY - pan.py;
				render();
			}
		});
		const lift = (e) => {
			const p = pointers.get(e.pointerId);
			pointers.delete(e.pointerId);
			if (pointers.size < 2) pinch = null;
			if (!pointers.size) pan = null;
			if (!p || p.moved || e.type !== "pointerup") return;
			// Ikki marta tez bosish: 2.5× yoki qaytarish
			const now = Date.now();
			if (now - lastTap < 320) scaleAt(zoom.s > 1 ? 1 : 2.5, e.clientX, e.clientY), (lastTap = 0);
			else lastTap = now;
		};
		track.addEventListener("pointerup", lift);
		track.addEventListener("pointercancel", lift);
		track.addEventListener("scroll", () => { if (zoom.img && zoom.s > 1 && zoom.img !== track.children[index()]?.firstElementChild) resetZoom(); }, { passive: true });

		function open(start) {
			resetZoom();
			const imgs = getImgs();
			track.innerHTML = imgs
				.map((i) => `<figure><img src="${i.dataset.full || i.getAttribute("src")}" alt="${i.alt.replace(/"/g, "&quot;")}" decoding="async" draggable="false"></figure>`)
				.join("");
			box.hidden = false;
			box.classList.toggle("is-single", imgs.length < 2);
			document.documentElement.classList.add("sf-noscroll");
			track.scrollLeft = start * track.clientWidth;
			update();
			// Telefondagi "orqaga" tugmasi sahifadan chiqib ketmasin — avval rasmni yopadi
			history.pushState({ sfLightbox: 1 }, "");
		}
		function close() {
			if (box.hidden) return;
			const i = index();
			resetZoom();
			box.hidden = true;
			document.documentElement.classList.remove("sf-noscroll");
			onClose(i);
		}
		const closeByUser = () => (history.state?.sfLightbox ? history.back() : close());

		$("[data-gallery]").addEventListener("click", (e) => {
			if (e.target.tagName === "IMG") open(getImgs().indexOf(e.target));
		});
		$("[data-lightbox-close]").addEventListener("click", closeByUser);
		$$("[data-lightbox-step]").forEach((b) => b.addEventListener("click", () => step(+b.dataset.lightboxStep)));
		// Rasm atrofidagi bo'sh joy bosilsa ham yopiladi
		track.addEventListener("click", (e) => { if (e.target.tagName !== "IMG") closeByUser(); });
		window.addEventListener("popstate", close);
		document.addEventListener("keydown", (e) => {
			if (box.hidden) return;
			if (e.key === "Escape") closeByUser();
			if (e.key === "ArrowRight") step(1);
			if (e.key === "ArrowLeft") step(-1);
		});
	}

	// ---------- Mahsulot sahifasi ----------
	function initProduct() {
		const track = $("[data-gallery]");
		const dotsBox = $("[data-dots]");
		// Slaydlar: rasm yoki video (Uzum'dagidek video birinchi); to'liq ekran faqat rasmlar uchun
		const slides = track ? [...track.children].filter((el) => el.matches("img, video")) : [];
		const thumbs = $$("[data-thumbs] button");
		const shownSlides = () => slides.filter((s) => !s.hidden);
		const shownImgs = () => shownSlides().filter((s) => s.tagName === "IMG");
		const currentIndex = () => (track ? Math.round(track.scrollLeft / (track.clientWidth || 1)) : 0);
		const goTo = (i, smooth = true) => {
			const n = shownSlides().length;
			if (!n) return;
			track.scrollTo({ left: ((i + n) % n) * track.clientWidth, behavior: smooth ? "smooth" : "auto" });
		};
		// Nuqtalar va chapdagi kichik rasmlar joriy rasmga ergashadi
		const syncActive = () => {
			const cur = shownSlides()[currentIndex()];
			// Faqat ko'rinib turgan video ijro etiladi (batareya, trafik)
			slides.forEach((v) => {
				if (v.tagName !== "VIDEO") return;
				if (v === cur) v.play()?.catch?.(() => {});
				else v.pause();
			});
			if (dotsBox) [...dotsBox.children].forEach((d, k) => d.classList.toggle("is-active", k === currentIndex()));
			thumbs.forEach((t, k) => {
				const on = slides[k] === cur;
				t.classList.toggle("is-active", on);
				if (on) t.scrollIntoView({ block: "nearest", inline: "nearest" });
			});
		};
		if (track) track.addEventListener("scroll", syncActive, { passive: true });
		// Muqovasiz video: birinchi kadr kichik rasm va orqa fon bo'ladi (sotuvchi alohida rasm yuklamasa ham)
		slides.forEach((v, k) => {
			if (v.tagName !== "VIDEO" || v.getAttribute("poster")) return;
			const snap = () => {
				try {
					const c = document.createElement("canvas");
					c.width = v.videoWidth; c.height = v.videoHeight;
					c.getContext("2d").drawImage(v, 0, 0);
					const url = c.toDataURL("image/jpeg", .7);
					v.setAttribute("poster", url);
					if (thumbs[k]) thumbs[k].style.backgroundImage = `url("${url}")`;
					syncActive();
				} catch { /* kadr hali tayyor emas */ }
			};
			v.readyState >= 2 ? snap() : v.addEventListener("loadeddata", snap, { once: true });
		});
		thumbs.forEach((t, k) => {
			const pick = () => goTo(shownSlides().indexOf(slides[k]));
			t.addEventListener("click", pick);
			t.addEventListener("mouseenter", pick);
		});
		$$("[data-gallery-step]").forEach((b) => b.addEventListener("click", () => goTo(currentIndex() + +b.dataset.galleryStep)));
		syncActive();

		// Rang tanlansa — faqat shu rangga bog'langan rasmlar; rang tanlanmagan bo'lsa — hammasi
		const filterGallery = (color, fallback) => {
			if (!slides.length) return;
			const own = color ? slides.filter((i) => i.dataset.color === color) : [];
			slides.forEach((i, k) => {
				i.hidden = own.length > 0 && i.dataset.color !== color;
				if (thumbs[k]) thumbs[k].hidden = i.hidden;
			});
			const shown = shownSlides();
			// Rangga bog'langan rasm yo'q (eski tovarlar): rang rasmiga aylantiramiz
			const idx = own.length ? 0 : Math.max(shown.findIndex((i) => fallback && i.getAttribute("src") === fallback), 0);
			track.scrollTo({ left: idx * track.clientWidth, behavior: own.length ? "auto" : "smooth" });
			if (dotsBox) {
				dotsBox.hidden = shown.length < 2;
				dotsBox.innerHTML = shown.map((_, k) => `<span class="${k === idx ? "is-active" : ""}"></span>`).join("");
			}
			$$("[data-gallery-step]").forEach((b) => (b.hidden = shown.length < 2));
			syncActive();
		};

		initLightbox(shownImgs, () => currentIndex(), (i) => goTo(shownSlides().indexOf(shownImgs()[i]), false));

		// Telefonda — tizimning o'z "Ulashish" oynasi; bo'lmasa (kompyuter) — Telegram / WhatsApp / nusxalash
		$("[data-share]")?.addEventListener("click", async () => {
			const data = { title: document.title, url: location.href };
			if (navigator.share) {
				try { await navigator.share(data); } catch { /* foydalanuvchi bekor qildi */ }
				return;
			}
			shareSheet(data);
		});
		function shareSheet({ title, url }) {
			let box = $("[data-share-sheet]");
			if (!box) {
				const u = encodeURIComponent(url), t = encodeURIComponent(title);
				box = document.createElement("div");
				box.className = "sf-share";
				box.setAttribute("data-share-sheet", "");
				box.innerHTML = `<div class="sf-share__panel" role="dialog" aria-modal="true" aria-label="Ulashish">
					<b>Ulashish</b>
					<a href="https://t.me/share/url?url=${u}&text=${t}" target="_blank" rel="noopener"><svg><use href="#i-tg"/></svg>Telegram orqali yuborish</a>
					<a href="https://wa.me/?text=${t}%20${u}" target="_blank" rel="noopener"><svg><use href="#i-wa"/></svg>WhatsApp orqali yuborish</a>
					<button type="button" data-share-copy><svg><use href="#i-share"/></svg>Havolani nusxalash</button>
					<button type="button" class="sf-share__close" data-share-close>Yopish</button>
				</div>`;
				document.body.append(box);
				box.addEventListener("click", (e) => {
					if (e.target === box || e.target.closest("[data-share-close], a")) box.hidden = true;
				});
				$("[data-share-copy]", box).addEventListener("click", async () => {
					try { await navigator.clipboard.writeText(url); toast("Havola nusxalandi"); } catch { /* ruxsat yo'q */ }
					box.hidden = true;
				});
				document.addEventListener("keydown", (e) => { if (e.key === "Escape") box.hidden = true; });
			}
			box.hidden = false;
		}

		// Pastdagi "O'xshash mahsulotlar" kartalaridagi "+" tugmasi
		$$("[data-related] [data-add]").forEach((btn) =>
			btn.addEventListener("click", () => {
				cart.add(btn.dataset.add);
				toast(`Savatga qo‘shildi · ${cart.count()} ta mahsulot`);
			})
		);

		const buy = $("[data-buy]");
		if (!buy) return;
		// Telefonda panel ekran pastiga yopishgan: sahifa ostidagi bo'shliq uning haqiqiy balandligiga teng bo'lsin,
		// aks holda oxirgi qatorlar (yetkazish, tavsif oxiri) panel ostida qoladi. Izohli "Tez kunda" paneli balandroq.
		const fitBuy = () => document.documentElement.style.setProperty("--buy-h", `${buy.offsetHeight}px`);
		fitBuy();
		if ("ResizeObserver" in window) new ResizeObserver(fitBuy).observe(buy);
		// Uzum kabi: «− N +» — savatdagi soni (0 = savatda yo'q); «+» / «−» savatni darhol o'zgartiradi.
		// Savatda bo'lsa tugma «Savatga o'tish» bo'ladi — bosilsa savat sahifasi ochiladi
		const out = $("[data-qty]", buy);
		const addBtn = $("[data-buy-add]", buy);
		const minus = $('[data-step="-1"]', buy), plus = $('[data-step="1"]', buy);
		let max = +buy.dataset.max || 99;
		let canBuy = !!addBtn; // variantli tovarda: rang/o'lcham tanlangan va o'sha variant omborda bor
		let code = buy.dataset.code; // variantli mahsulotda: tanlangan variant kodi
		const productCode = buy.dataset.code;
		let variantLabel = "";
		let variantPrice = null;

		// ---- Rang va o'lcham (PDF 4-sahifa) ----
		const box = $("[data-variants]");
		if (box) {
			const opt = JSON.parse(box.dataset.variants);
			const hasColors = opt.colors.length > 0, hasSizes = opt.sizes.length > 0;
			const sel = { color: "", size: "" };
			const key = (c, s) => `${c}|${s}`;
			const avail = (c, s) => (opt.variants[key(c, s)]?.qty || 0) > 0;
			// Tanlov bitta bo'lsa — oldindan tanlaymiz. Ranglar ko'p bo'lsa, mijoz bosmaguncha barcha rasmlar ko'rinadi
			if (opt.colors.length === 1) sel.color = opt.colors[0].value;
			if (opt.sizes.length === 1) sel.size = opt.sizes[0];

			// Narx rang/o'lcham bo'yicha har xil bo'lishi mumkin: tanlanmaguncha "…so'mdan", tanlanganda — o'sha
			// variant narxi va chegirma foizi (eski narx shu variantnikidan katta bo'lsagina)
			const nowEl = $("[data-price-now]"), oldEl = $("[data-price-old]"), badgeEl = $("[data-price-badge]");
			const baseText = nowEl?.textContent;
			function showPrice(price) {
				if (!nowEl) return;
				nowEl.textContent = price ? fmt(price) : baseText;
				if (!oldEl) return;
				const old = +oldEl.dataset.priceOld, now = price || +nowEl.dataset.priceNow;
				oldEl.hidden = badgeEl.hidden = !(old > now);
				if (old > now) badgeEl.textContent = `−${Math.round((1 - now / old) * 100)}%`;
			}

			function render() {
				$$("[data-color]", box).forEach((b) => {
					b.classList.toggle("is-active", b.dataset.color === sel.color);
					b.classList.toggle("is-out", !opt.sizes.some((s) => avail(b.dataset.color, s)) && !avail(b.dataset.color, ""));
				});
				$$("[data-size]", box).forEach((b) => {
					b.classList.toggle("is-active", b.dataset.size === sel.size);
					b.classList.toggle("is-out", !avail(hasColors ? sel.color : "", b.dataset.size));
				});
				const lab = $("[data-color-label]", box);
				if (lab) lab.textContent = sel.color || "tanlang";
				const v = opt.variants[key(hasColors ? sel.color : "", hasSizes ? sel.size : "")];
				const ready = (!hasColors || sel.color) && (!hasSizes || sel.size);
				showPrice(ready && v ? v.price : null);
				const stockEl = $("[data-variant-stock]", box);
				// Tez kunda / tugagan: tugma yo'q — rang faqat rasmlarni ko'rsatadi
				if (!addBtn) { stockEl.textContent = ""; return; }
				canBuy = false;
				if (!ready) stockEl.textContent = "Rang va o‘lchamni tanlang";
				else if (!v || v.qty <= 0) stockEl.textContent = "Bu variant tugagan";
				else {
					canBuy = true;
					code = v.code;
					variantPrice = v.price;
					max = v.qty;
					variantLabel = [hasColors && sel.color, hasSizes && sel.size].filter(Boolean).join(" · ");
					stockEl.textContent = v.qty <= 5 ? `${v.qty} ta qolgan` : "Sotuvda bor";
				}
				syncBuy();
			}
			const showColor = (color) => filterGallery(color, opt.colors.find((c) => c.value === color)?.image);
			// Tanlangan rangni yana bossa — tanlov olinadi va yana barcha ranglar rasmi chiqadi
			$$("[data-color]", box).forEach((b) => b.addEventListener("click", () => {
				sel.color = sel.color === b.dataset.color && opt.colors.length > 1 ? "" : b.dataset.color;
				render();
				showColor(sel.color);
			}));
			$$("[data-size]", box).forEach((b) => b.addEventListener("click", () => { sel.size = b.dataset.size; render(); }));
			render();
			if (sel.color) filterGallery(sel.color);
		}

		function syncBuy() {
			if (!addBtn) return;
			const n = canBuy ? cart.qty(code) : 0;
			out.textContent = n;
			minus.disabled = n <= 0;
			plus.disabled = !canBuy || n >= max;
			const inCart = n > 0;
			addBtn.textContent = inCart ? "Savatga o‘tish" : "Savatga qo‘shish";
			addBtn.classList.toggle("is-in-cart", inCart);
			addBtn.disabled = !canBuy;
		}

		function setQty(n) {
			if (code !== productCode) {
				// variant uchun savat paneli ma'lumoti (nom, rasm asosiy mahsulotdan; narx — variantning o'zi)
				meta[code] = { ...meta[productCode], variant: variantLabel, ...(variantPrice ? { price: variantPrice } : {}) };
				store.set(META_KEY, meta);
			}
			const was = cart.qty(code);
			cart.set(code, n);
			if (!was && n > 0) toast(`Savatga qo‘shildi${variantLabel ? ` (${variantLabel})` : ""} · ${cart.count()} ta mahsulot`);
			else if (was && !n) toast("Savatdan olindi");
			syncBuy();
		}

		$$("[data-step]", buy).forEach((b) =>
			b.addEventListener("click", () => {
				if (!canBuy) return;
				const n = cart.qty(code) + +b.dataset.step;
				if (n < 0) return;
				if (n > max) return toast(`Faqat ${max} ta qolgan`);
				setQty(n);
			})
		);
		addBtn?.addEventListener("click", () => {
			if (!canBuy) return;
			if (cart.qty(code) > 0) location.href = withPreview(`${SF.base}/savat`);
			else setQty(1);
		});
		// Boshqa oynada savat o'zgarsa yoki savatdan «orqaga» qaytilsa ham soni to'g'ri tursin
		window.addEventListener("storage", (e) => { if (e.key === CART_KEY) { onCartStorage(); syncBuy(); } });
		window.addEventListener("pageshow", () => { renderCartSummary(); syncBuy(); });
		syncBuy();
	}

	// ---------- Savat sahifasi: narxlar serverdan ----------
	// Majburiy tovar (masalan, o'qiydigan ruchka) olinmagan: savatda ogohlantirish, "To'lovga o'tish" yopiq.
	// Kirgandan keyin savat qayta tekshiriladi — mijoz uni avval olgan bo'lishi mumkin
	let mustBlock = false;
	let undoBlock = false; // majburiy tovar qatori «Qaytarish» oynasida (5 soniya): server hali bilmaydi, lekin to'lov yopiq
	let checkoutMe; // kirgan mijoz (undefined — hali bilinmaydi); «To'lovga o'tish» holati shu va mustBlock'dan hisoblanadi
	let reloadCart = () => {};
	let flushRemovals = () => {};

	// Buyurtma yakunlandi: faqat o'sha buyurtmadagi tovarlar savatdan olinadi (keyin qo'shilganlari qoladi)
	function settleOrder(p) {
		const c = cart.all();
		for (const [code, q] of Object.entries(p?.lines || {})) {
			const left = (c[code] || 0) - q;
			if (left > 0) c[code] = left; else delete c[code];
		}
		store.set(CART_KEY, c);
		store.set(PENDING_KEY, null);
		renderCartSummary();
	}

	// Buyurtma sahifasi: yakunlangan bo'lsa savatni tozalaymiz, bekor qilingan bo'lsa — savat qoladi
	function initOrderState() {
		const el = $("[data-order-state]");
		const p = store.get(PENDING_KEY, null);
		if (!el || !p || p.order !== el.dataset.orderName) return;
		if (el.dataset.orderState === "done") settleOrder(p);
		else if (el.dataset.orderState === "cancelled") store.set(PENDING_KEY, null);
	}

	// «To'lovga o'tish» tugmasi va izoh: har safar (savat, majburiy tovar yoki kirish o'zgarganda) qayta hisoblanadi
	function syncCheckout() {
		const btn = $("[data-checkout-btn]"), hint = $("[data-checkout-hint]");
		if (!btn || !hint) return;
		if (btn.dataset.busy) return; // buyurtma yaratilmoqda
		const blocked = mustBlock || undoBlock;
		const ok = !!checkoutMe && !blocked;
		btn.disabled = !ok;
		hint.hidden = ok;
		hint.textContent = blocked ? "Avval majburiy tovarni savatga qo‘shing" : "Avval telefon raqamingizni tasdiqlang";
	}

	function renderMust(m) {
		const box = $("[data-must]");
		if (!box) return;
		mustBlock = !!(m && m.required);
		box.hidden = !mustBlock;
		syncCheckout();
		if (!mustBlock) { box.textContent = ""; return; }
		const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
		const card = (i) => `
			<div class="sf-must__item">
				${i.thumb ? `<img src="${esc(i.thumb)}" alt="">` : ""}
				<div class="sf-must__info">
					<b>${esc(i.name)}</b>
					<div class="sf-price"><span class="sf-price__now">${fmt(i.price || 0)}</span>${i.old_price ? `<s class="sf-price__old">${fmt(i.old_price)}</s>` : ""}</div>
					${i.discount ? `<span class="sf-must__deal">Siz uchun −${i.discount}% chegirma</span>` : ""}
				</div>
				${!i.in_stock ? `<span class="sf-muted">Hozircha mavjud emas</span>`
					: i.has_variants ? `<a class="sf-btn sf-btn--brand" href="${withPreview(`${SF.base}/p/${encodeURIComponent(i.code)}`)}">Tanlash</a>`
					: `<button class="sf-btn sf-btn--brand" type="button" data-must-add="${esc(i.code)}">Savatga qo‘shish</button>`}
			</div>`;
		box.innerHTML = `
			<h2>${m.items.length > 1 ? "Avval shu tovarlarni xarid qiling" : "Avval shu tovarni xarid qiling"}</h2>
			<p class="sf-muted">Bu do‘kondan buyurtma berish uchun quyidagi ${m.items.length > 1 ? "tovarlarning har biri" : "tovar"} kerak. Savatga qo‘shsangiz — buyurtma beriladi.</p>
			${m.items.map(card).join("")}
			<p class="sf-must__call">Avval boshqa raqam bilan sotib olganmisiz?${m.call_center ? ` Call-center: <a href="tel:${esc(m.call_center)}">${esc(m.call_center)}</a> — eski raqamingizni ayting, tasdiqlab beramiz.` : " Do‘konga qo‘ng‘iroq qiling — eski raqamingizni ayting."}
				${m.logged_in ? "" : " Yoki pastda raqamingizni tasdiqlang: avval olgan bo‘lsangiz, o‘zi taniydi."}</p>`;
		$$("[data-must-add]", box).forEach((b) =>
			b.addEventListener("click", () => {
				cart.add(b.dataset.mustAdd, 1);
				toast("Savatga qo‘shildi");
				reloadCart();
			})
		);
	}

	async function initCart() {
		const box = $("[data-cart-lines]");
		if (!box) return;
		const tpl = $("#sf-line-tpl");

		const pendingBox = $("[data-cart-pending]");

		let loadSeq = 0;
		async function load() {
			const seq = ++loadSeq;
			const sent = JSON.stringify(cart.all());
			const lines = Object.entries(cart.all()).map(([code, qty]) => ({ code, qty }));
			if (!lines.length) return render({ lines: [], total: 0 });
			const p = store.get(PENDING_KEY, null);
			const url = `/api/method/marketplace.api.get_cart?shop=${encodeURIComponent(SF.shop)}&lines=${encodeURIComponent(JSON.stringify(lines))}`
				+ (p?.order ? `&pending=${encodeURIComponent(p.order)}` : "");
			try {
				const res = await fetch(url, { headers: { Accept: "application/json" } });
				if (!res.ok) throw new Error(res.status);
				const data = (await res.json()).message;
				if (seq !== loadSeq) return; // yangiroq so'rov ketgan: eski javob holatni buzmasin
				// So'rov ketgach savat o'zgargan (boshqa oynada ham): eski javob savatni qayta yozib yubormasin
				if (JSON.stringify(cart.all()) !== sent) return load();
				// Buyurtma boshqa sahifada yakunlangan (masalan, Payme ilovasida to'langan) — o'sha tovarlar savatdan olinadi
				if (data.pending?.state === "done") { settleOrder(p); toast("Buyurtmangiz qabul qilingan"); return load(); }
				if (data.pending && data.pending.state !== "pending") store.set(PENDING_KEY, null);
				render(data);
			} catch {
				if (seq !== loadSeq) return; // eski so'rovning xatosi yangi chizilgan savatni buzmasin
				box.innerHTML = '<p class="sf-muted sf-center sf-pad">Savatni yuklab bo‘lmadi. Internetni tekshirib, sahifani yangilang.</p>';
			}
		}

		function render(data) {
			// Serverda yo'q yoki tugagan tovarlarni savatdan tozalaymiz, narxni yangilaymiz
			const fresh = {};
			for (const l of data.lines) {
				if (l.qty > 0) fresh[l.code] = l.qty;
				meta[l.code] = { name: l.name, price: l.retail_price ?? l.price, thumb: l.thumb, variant: l.variant, ws: l.wholesale_price, wsmin: l.wholesale_min };
			}
			const removed = Object.keys(cart.all()).filter((c) => !(c in fresh)).length;
			store.set(CART_KEY, fresh);
			store.set(META_KEY, meta);

			box.innerHTML = "";
			if (!data.lines.length) {
				box.innerHTML = `<div class="sf-empty"><p>Savat bo‘sh</p><a class="sf-btn" href="${withPreview(SF.base)}">Xaridni boshlash</a></div>`;
			}
			for (const l of data.lines) {
				const node = tpl.content.cloneNode(true);
				const href = withPreview(`${SF.base}/p/${encodeURIComponent(l.code)}`);
				$$("[data-link]", node).forEach((a) => (a.href = href));
				const img = $("[data-img]", node);
				if (l.thumb) img.src = l.thumb; else img.remove();
				$("[data-name]", node).textContent = l.name;
				const vEl = $("[data-variant]", node);
				if (l.variant) { vEl.textContent = l.variant; vEl.hidden = false; }
				// Qator summasi (2 ta olinsa — 2 tasining narxi), ostida bittasining narxi: «360 000 so'm × 2»
				$("[data-price]", node).textContent = fmt(l.amount);
				if (l.list_price > l.price) {
					const oldEl = $("[data-old]", node);
					oldEl.textContent = fmt(l.list_price * l.qty);
					oldEl.hidden = false;
				}
				if (l.qty > 1) {
					const unitEl = $("[data-unit]", node);
					unitEl.textContent = `${fmt(l.price)} × ${l.qty}`;
					unitEl.hidden = false;
				}
				$("[data-qty]", node).textContent = l.qty;
				const note = $("[data-note]", node);
				if (l.max_qty < 99 && l.qty >= l.max_qty) { note.hidden = false; note.textContent = `${l.max_qty} ta qolgan`; }
				// Minus 1 dan pastga tushirmaydi: o'chirish faqat savatcha tugmasi yoki surish bilan (5 soniya qaytarish bor)
				$$("[data-line-step]", node).forEach((b) => {
					if (+b.dataset.lineStep < 0 && l.qty <= 1) b.disabled = true;
					b.addEventListener("click", () => {
						const next = l.qty + +b.dataset.lineStep;
						if (next < 1) return;
						if (next > l.max_qty) return toast(`Faqat ${l.max_qty} ta qolgan`);
						cart.set(l.code, next);
						load();
					});
				});
				const wrap = $(".sf-swipe", node);
				wrap.dataset.code = l.code;
				const remove = () => startRemoval(l.code, wrap);
				$$("[data-remove]", node).forEach((b) => b.addEventListener("click", remove));
				swipeToDelete(wrap, remove);
				if (removing.has(l.code)) showUndo(l.code, wrap);
				box.append(node);
			}
			if (pendingBox) {
				const p = data.pending?.state === "pending" ? data.pending : null;
				pendingBox.hidden = !p || !data.lines.length;
				if (p) pendingBox.innerHTML = `Bu savat bilan boshlangan buyurtma hali to‘lanmagan.
					<a class="sf-link" href="${withPreview(p.url)}">To‘lovni davom ettirish →</a>
					<small>Savatni o‘zgartirsangiz — «To‘lovga o‘tish» yangi buyurtma yaratadi, eskisi bekor bo‘ladi.</small>`;
			}
			if (removed) toast("Ba’zi tovarlar tugagani uchun savatdan olindi");

			lastData = data;
			summary();
			renderMust(data.lines.length ? data.mandatory : null);
		}

		// Jami: o'chirilayotgan (5 soniya kutilayotgan) tovar hisobga kirmaydi. Uzum'dagidek: mahsulotlar chegirmasiz
		// narxda, ostida "Chegirma: −X so'm" (aksiya va ulgurji narx farqi), keyin Jami
		let lastData = null;
		function summary() {
			const live = lastData.lines.filter((l) => !removing.has(l.code));
			const count = live.reduce((s, l) => s + l.qty, 0);
			const total = live.reduce((s, l) => s + l.amount, 0);
			const full = live.reduce((s, l) => s + Math.max(l.list_price || 0, l.price) * l.qty, 0);
			const save = Math.round(full - total);
			for (const sel of ["[data-summary]", "[data-checkout]", "[data-checkout-form]", "[data-delivery]"]) {
				const el = $(sel);
				if (el) el.hidden = !count;
			}
			$("[data-summary-label]").textContent = `Mahsulotlar (${count})`;
			$("[data-summary-amount]").textContent = fmt(save > 0 ? full : total);
			const saveRow = $("[data-summary-save]");
			if (saveRow) {
				saveRow.hidden = !(save > 0);
				$("[data-summary-save-amount]").textContent = `−${fmt(save)}`;
			}
			$("[data-summary-total]").textContent = fmt(total);
			// Majburiy tovar qatori olib tashlanmoqda (qaytarish oynasi): «To'lovga o'tish» darhol yopiladi, qaytarilsa — ochiladi
			const must = lastData.mandatory?.must_codes || {};
			const kept = new Set(live.map((l) => must[l.code]).filter(Boolean));
			undoBlock = !!count && Object.values(must).some((tmpl) => !kept.has(tmpl));
			syncCheckout();
		}

		// ---- O'chirish: Uzum'dagidek 5 soniya "Qaytarish", keyin tovar savatdan ketadi ----
		const UNDO_MS = 5000;
		const removing = new Map(); // kod -> {until, timer}
		function startRemoval(code, wrap) {
			if (removing.has(code)) return;
			const until = Date.now() + UNDO_MS;
			removing.set(code, {
				until,
				timer: setTimeout(() => {
					if (!removing.has(code)) return;
					box.querySelector(`.sf-swipe[data-code="${CSS.escape(code)}"]`)?.classList.add("is-gone");
					setTimeout(() => { if (removing.has(code)) { commitRemoval(code); load(); } }, 200);
				}, UNDO_MS),
			});
			showUndo(code, wrap);
			summary();
		}
		function showUndo(code, wrap) {
			const left = Math.max(0, removing.get(code).until - Date.now());
			wrap.classList.add("is-removing");
			wrap.querySelector(".sf-undo")?.remove();
			const el = document.createElement("div");
			el.className = "sf-undo";
			el.setAttribute("role", "status");
			el.innerHTML = `<span>Savatdan olib tashlandi</span><button type="button" class="sf-undo__btn">Qaytarish</button><i class="sf-undo__bar" style="animation-duration:${left}ms"></i>`;
			el.querySelector("button").addEventListener("click", () => {
				clearTimeout(removing.get(code)?.timer);
				removing.delete(code);
				el.remove();
				wrap.classList.remove("is-removing", "is-open", "is-gone");
				const card = $("[data-swipe-card]", wrap);
				if (card) card.style.transform = "";
				summary();
			});
			wrap.append(el);
		}
		function commitRemoval(code) {
			const r = removing.get(code);
			if (!r) return;
			clearTimeout(r.timer);
			removing.delete(code);
			cart.set(code, 0);
		}
		// "To'lovga o'tish" bosilsa yoki sahifadan chiqilsa — kutilayotgan o'chirishlar darhol bajariladi
		flushRemovals = () => [...removing.keys()].forEach(commitRemoval);
		window.addEventListener("pagehide", () => flushRemovals());
		// To'lov sahifasidan "orqaga": brauzer eski sahifani xotiradan ko'rsatadi ("Buyurtma yaratilmoqda…" tugmasi
		// bilan) — yangidan yuklaymiz
		window.addEventListener("pageshow", (e) => e.persisted && location.reload());

		reloadCart = load;
		// Majburiy tovar boshqa oynada (masalan, tovar sahifasidan) qo'shilsa ham savat jonli yangilanadi
		window.addEventListener("storage", (e) => { if (e.key === CART_KEY) load(); });
		load();
	}

	// Savat qatorini chapga surish: qizil "O'chirish" ochiladi; oxirigacha surilsa — darhol o'chadi
	function swipeToDelete(wrap, onDelete) {
		const card = $("[data-swipe-card]", wrap);
		const OPEN = 88;
		let x0 = 0, y0 = 0, dx = 0, base = 0, dragging = false, decided = false;
		const move = (x, animate) => {
			card.style.transition = animate ? "" : "none";
			card.style.transform = x ? `translateX(${x}px)` : "";
			wrap.classList.toggle("is-open", x < 0);
		};
		card.addEventListener("pointerdown", (e) => {
			if (e.pointerType === "mouse" || e.target.closest("button")) return;
			x0 = e.clientX; y0 = e.clientY; dx = 0; dragging = true; decided = false;
			base = wrap.classList.contains("is-open") ? -OPEN : 0;
		});
		card.addEventListener("pointermove", (e) => {
			if (!dragging) return;
			const mx = e.clientX - x0, my = e.clientY - y0;
			if (!decided) {
				if (Math.abs(mx) < 8 && Math.abs(my) < 8) return;
				decided = true;
				if (Math.abs(my) > Math.abs(mx)) { dragging = false; return; } // sahifani aylantirish
				card.setPointerCapture(e.pointerId);
			}
			dx = Math.min(0, base + mx);
			move(dx, false);
		});
		const end = () => {
			if (!dragging) return;
			dragging = false;
			if (!decided) return;
			if (dx < -card.offsetWidth * 0.55) { move(-card.offsetWidth, true); onDelete(); }
			else move(dx < -OPEN / 2 ? -OPEN : 0, true);
		};
		card.addEventListener("pointerup", end);
		card.addEventListener("pointercancel", end);
		// Surilgandan keyingi "click" havolani ochmasin; ochiq qatorga bosilsa — yopiladi
		card.addEventListener("click", (e) => {
			if (decided || wrap.classList.contains("is-open")) {
				e.preventDefault();
				if (!decided) move(0, true);
				decided = false;
			}
		}, true);
	}

	// ---------- Server bilan ishlash ----------
	async function api(method, data, httpMethod = "POST") {
		const url = `/api/method/marketplace.api.${method}`;
		const opts = { method: httpMethod, headers: { Accept: "application/json" } };
		if (httpMethod === "POST") {
			opts.headers["Content-Type"] = "application/json";
			if (SF.csrf) opts.headers["X-Frappe-CSRF-Token"] = SF.csrf;
			opts.body = JSON.stringify(data || {});
		}
		const res = await fetch(url, opts);
		const body = await res.json().catch(() => ({}));
		if (!res.ok) {
			let msg = "Xatolik yuz berdi. Qayta urinib ko‘ring.";
			try {
				const first = JSON.parse(JSON.parse(body._server_messages)[0]);
				msg = first.message.replace(/<[^>]+>/g, "");
			} catch { /* xabarsiz xato */ }
			if (res.status === 429) msg = "Juda ko‘p urinish. Birozdan keyin qayta urinib ko‘ring.";
			throw new Error(msg);
		}
		return body.message;
	}

	// ---------- Kirish: telefon → «robot emasman» (Cloudflare Turnstile) → SMS kod (phone_login.py) ----------
	// Belgilash: macros.html phone_flow(). Kod aynan shu raqam va shu so'rov (rid) uchun — rid faqat shu sahifa xotirasida.
	let turnstileLoading = null;
	function loadTurnstile() {
		if (window.turnstile) return Promise.resolve(window.turnstile);
		if (!turnstileLoading) {
			turnstileLoading = new Promise((resolve, reject) => {
				window.__sfTurnstileReady = () => resolve(window.turnstile);
				const s = document.createElement("script");
				s.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit&onload=__sfTurnstileReady";
				s.async = true;
				s.onerror = () => {
					turnstileLoading = null;
					s.remove();
					reject(new Error("Tekshiruv yuklanmadi. Internetni tekshirib, qayta urinib ko‘ring."));
				};
				document.head.append(s);
			});
		}
		return turnstileLoading;
	}

	// "+998 90 123-45-67", "998901234567", "90 123 45 67" → "901234567"
	const phoneDigits = (v) => {
		let d = (v || "").replace(/\D/g, "");
		if (d.length > 9 && d.startsWith("998")) d = d.slice(3);
		return d.slice(0, 9);
	};
	const formatPhone = (d) => [d.slice(0, 2), d.slice(2, 5), d.slice(5, 7), d.slice(7, 9)].filter(Boolean).join(" ");
	const clock = (sec) => `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}`;

	// flow: [data-sms-auth]. onDone(natija): login — me {name, phone_masked}; phone — yangi profil
	function initPhoneFlow(flow, { onDone }) {
		const purpose = flow.dataset.purpose;
		const steps = Object.fromEntries($$("[data-step]", flow).map((el) => [el.dataset.step, el]));
		const phoneIn = $("[data-phone]", flow), sendBtn = $("[data-send]", flow);
		const ofertaBox = $("[data-oferta]", flow); // faqat kirishda: ommaviy ofertaga rozilik belgisi
		const ofertaOk = () => !ofertaBox || ofertaBox.checked;
		const canSend = () => phoneDigits(phoneIn.value).length === 9 && ofertaOk();
		const codeIn = $("[data-code]", flow), cells = $("[data-cells]", flow), otpBox = $("[data-otp]", flow);
		const resendBtn = $("[data-resend]", flow), timerEl = $("[data-timer]", flow);
		const dark = document.body.classList.contains("layout-story");
		let req = { phone: "", rid: "", length: 4 }, current = "phone", timer = null, widget = null, busy = false, hideTimer = null;

		const setErr = (msg = "") => { const el = $("[data-err]", steps[current]); if (el) el.textContent = msg; };
		const show = (name) => {
			current = name;
			for (const [key, el] of Object.entries(steps)) el.hidden = key !== name;
			steps[name].classList.remove("gl-in");
			void steps[name].offsetWidth; // animatsiya qaytadan boshlansin
			steps[name].classList.add("gl-in");
			setErr("");
		};

		phoneIn.addEventListener("input", () => {
			const d = phoneDigits(phoneIn.value);
			phoneIn.value = formatPhone(d);
			sendBtn.disabled = !canSend() || busy;
			setErr("");
		});
		if (ofertaBox) ofertaBox.addEventListener("change", () => { sendBtn.disabled = !canSend() || busy; setErr(""); });
		phoneIn.addEventListener("keydown", (e) => { if (e.key === "Enter" && !sendBtn.disabled) { e.preventDefault(); sendBtn.click(); } });

		// Turnstile vidjeti: odatda o'zi bir soniyada o'tadi, shubhali bo'lsa «Men robot emasman» belgisini so'raydi
		async function captcha() {
			if (!flow.dataset.siteKey) return ""; // kalit hali kiritilmagan — server «vaqtincha ishlamayapti» deydi
			const box = $("[data-captcha]", steps[current]);
			const ts = await loadTurnstile();
			clearTimeout(hideTimer); // oldingi tekshiruvning «yashirish» taymeri yangi vidjetni yopib qo'ymasin
			if (widget !== null) { try { ts.remove(widget); } catch { /* allaqachon yo'q */ } widget = null; }
			box.hidden = false;
			box.classList.remove("is-done");
			return new Promise((resolve, reject) => {
				widget = ts.render($("[data-captcha-box]", box), {
					sitekey: flow.dataset.siteKey,
					size: "flexible",
					theme: dark ? "dark" : "light",
					callback: (token) => { box.classList.add("is-done"); hideTimer = setTimeout(() => (box.hidden = true), 700); resolve(token); },
					"error-callback": () => { reject(new Error("Tekshiruvdan o‘tib bo‘lmadi. Qayta urinib ko‘ring.")); return true; },
					"expired-callback": () => reject(new Error("Tekshiruv vaqti tugadi. Qayta urinib ko‘ring.")),
					"timeout-callback": () => reject(new Error("Tekshiruv vaqti tugadi. Qayta urinib ko‘ring.")),
				});
			});
		}

		async function send() {
			if (busy) return;
			busy = true;
			const btn = current === "phone" ? sendBtn : resendBtn;
			btn.disabled = true;
			btn.classList.add("is-busy");
			setErr("");
			try {
				const token = await captcha();
				const r = await api("sms_code", {
					shop: SF.shop, phone: req.phone, captcha: token,
					purpose: purpose === "phone" ? "phone" : "login", path: location.pathname,
					...(ofertaBox && ofertaBox.checked ? { oferta: 1 } : {}),
				});
				req.rid = r.rid;
				req.length = r.length || 4;
				$("[data-masked]", flow).textContent = r.masked;
				buildCells();
				show("code");
				countdown(r.resend_after || 60);
				setTimeout(() => codeIn.focus(), 80);
			} catch (e) {
				setErr(e.message);
				$("[data-captcha]", steps[current]).hidden = true;
				if (current === "code") resendBtn.disabled = false;
			} finally {
				busy = false;
				btn.classList.remove("is-busy");
				if (current === "phone") sendBtn.disabled = !canSend();
			}
		}

		sendBtn.addEventListener("click", () => {
			req.phone = "+998" + phoneDigits(phoneIn.value);
			send();
		});
		resendBtn.addEventListener("click", send);
		$("[data-edit-phone]", flow).addEventListener("click", () => {
			clearInterval(timer);
			show("phone");
			phoneIn.focus();
		});

		function countdown(sec) {
			clearInterval(timer);
			let left = sec;
			resendBtn.disabled = true;
			const tick = () => {
				timerEl.textContent = left > 0 ? ` · ${clock(left)}` : "";
				if (left <= 0) { clearInterval(timer); resendBtn.disabled = false; }
				left -= 1;
			};
			tick();
			timer = setInterval(tick, 1000);
		}

		// Kod: bitta haqiqiy input (iOS/Android SMS'dagi kodni o'zi taklif qiladi), ustida 4 ta katak
		function buildCells() {
			cells.style.setProperty("--n", req.length);
			cells.innerHTML = Array.from({ length: req.length }, () => '<span class="gl-otp__cell"></span>').join("");
			codeIn.maxLength = req.length;
			codeIn.value = "";
			otpBox.classList.remove("is-error", "is-ok");
			paint();
		}
		function paint() {
			const v = codeIn.value, focused = document.activeElement === codeIn;
			[...cells.children].forEach((cell, i) => {
				cell.textContent = v[i] || "";
				cell.classList.toggle("is-filled", !!v[i]);
				cell.classList.toggle("is-active", focused && i === Math.min(v.length, req.length - 1));
			});
		}
		codeIn.addEventListener("input", () => {
			codeIn.value = codeIn.value.replace(/\D/g, "").slice(0, req.length);
			otpBox.classList.remove("is-error");
			setErr("");
			paint();
			if (codeIn.value.length === req.length) verify();
		});
		codeIn.addEventListener("focus", paint);
		codeIn.addEventListener("blur", paint);

		async function verify() {
			if (busy) return;
			busy = true;
			otpBox.classList.add("is-busy");
			try {
				const data = { phone: req.phone, code: codeIn.value, rid: req.rid };
				if (purpose !== "phone" && ofertaBox && ofertaBox.checked) data.oferta = 1;
				const r = purpose === "phone" ? await api("change_phone", data) : await api("sms_login", { shop: SF.shop, ...data });
				otpBox.classList.add("is-ok");
				clearInterval(timer);
				codeIn.blur();
				setTimeout(() => (purpose === "login" && r.need_name ? showName() : onDone(r)), 450);
			} catch (e) {
				otpBox.classList.add("is-error");
				setErr(e.message);
				codeIn.value = "";
				paint();
				if (navigator.vibrate) navigator.vibrate(80);
			} finally {
				busy = false;
				otpBox.classList.remove("is-busy");
			}
		}

		// Yangi mijoz: kod to'g'ri — ism va familiya (sessiya allaqachon ochilgan)
		const first = $("[data-first]", flow), last = $("[data-last]", flow), saveName = $("[data-save-name]", flow);
		function showName() {
			show("name");
			setTimeout(() => first.focus(), 80);
		}
		if (saveName) {
			const check = () => (saveName.disabled = !(first.value.trim() && last.value.trim()));
			first.addEventListener("input", check);
			last.addEventListener("input", check);
			last.addEventListener("keydown", (e) => { if (e.key === "Enter" && !saveName.disabled) saveName.click(); });
			saveName.addEventListener("click", async () => {
				saveName.disabled = true;
				saveName.classList.add("is-busy");
				setErr("");
				try {
					const p = await api("save_profile", { first_name: first.value, last_name: last.value });
					onDone({ name: p.name, phone_masked: p.phone_masked, need_name: false });
				} catch (e) {
					setErr(e.message);
					saveName.disabled = false;
				} finally {
					saveName.classList.remove("is-busy");
				}
			});
		}

		return {
			reset() {
				clearInterval(timer);
				req = { phone: "", rid: "", length: 4 };
				phoneIn.value = "";
				sendBtn.disabled = true;
				show("phone");
			},
			showName,
		};
	}

	// ---------- Kirish: telefon raqami → «robot emasman» → SMS kod (Telegram yo'q) ----------
	// Belgilash: macros.html auth_form(). Savat, Profil, "Buyurtmalarim" va buyurtma sahifasida.
	// onUser(me) — kirgandan/chiqqandan keyin (me = null — chiqdi). Qaytaradi: setUser (tashqaridan holatni berish uchun).
	function initAuth(root, onUser = () => {}) {
		const flowEl = $("[data-sms-auth]", root);
		const guest = $("[data-auth-guest]", root), user = $("[data-auth-user]", root);
		let flow = null;
		const setUser = (me) => {
			if (me && me.need_name) {
				// Kirgan, lekin hali ismini yozmagan (masalan, savatga qaytib keldi) — ism qadami
				guest.hidden = false;
				user.hidden = true;
				flow.showName();
				return onUser(null);
			}
			guest.hidden = !!me;
			user.hidden = !me;
			if (me) {
				$("[data-me-name]", user).textContent = me.name;
				$("[data-me-phone]", user).textContent = me.phone_masked;
			} else {
				flow.reset();
			}
			onUser(me);
		};
		flow = initPhoneFlow(flowEl, { onDone: (me) => { toast("Xush kelibsiz ✓"); setUser(me); } });
		$("[data-logout]", root)?.addEventListener("click", async () => {
			await api("logout", {}).catch(() => {});
			setUser(null);
		});
		return setUser;
	}

	// ---------- Rasmiylashtirish: SMS bilan kirish → buyurtma ----------
	function initCheckout() {
		const form = $("[data-checkout-form]");
		if (!form) return;
		const btn = $("[data-checkout-btn]"), hint = $("[data-checkout-hint]");
		const addressField = $("[data-address-field]"), address = $("[data-address]");

		let wasIn = null;
		const setUser = initAuth(form, (me) => {
			checkoutMe = me;
			syncCheckout();
			// Kirdi: majburiy tovarni avval olganmi — savat qayta tekshiriladi
			if (me && wasIn === false) reloadCart();
			wasIn = !!me;
		});

		// Manzil va tanlangan usul eslab qolinadi: "O'zim olaman"ga o'tib qaytsa ham, keyingi buyurtmada ham
		const pickup = $("[data-pickup]");
		const ADDRESS_KEY = "sf_delivery";
		const saved = store.get(ADDRESS_KEY, {});
		if (saved.address) address.value = saved.address;
		const radio = saved.method && $(`input[name=delivery][value="${saved.method}"]`);
		if (radio) radio.checked = true;
		const remember = () =>
			store.set(ADDRESS_KEY, { method: $("input[name=delivery]:checked").value, address: address.value });
		const showDelivery = () => {
			const courier = $("input[name=delivery]:checked").value === "Kuryer";
			addressField.hidden = !courier;
			if (pickup) pickup.hidden = courier;
		};
		$$("input[name=delivery]").forEach((r) => r.addEventListener("change", () => { showDelivery(); remember(); }));
		address.addEventListener("input", remember);
		showDelivery();

		btn.addEventListener("click", async () => {
			const delivery = $("input[name=delivery]:checked").value;
			if (delivery === "Kuryer" && address.value.trim().length < 5) {
				address.focus();
				return toast("Yetkazib berish manzilini yozing");
			}
			btn.disabled = true;
			btn.dataset.busy = "1";
			btn.textContent = "Buyurtma yaratilmoqda…";
			try {
				flushRemovals();
				const lines = Object.entries(cart.all()).map(([code, qty]) => ({ code, qty }));
				const r = await api("place_order", { shop: SF.shop, lines, delivery_method: delivery, address: address.value });
				// Savat hozir tozalanmaydi: to'lov sahifasidan qaytsa joyida bo'lsin. Yakunlanganda — settleOrder
				store.set(PENDING_KEY, { order: r.order, lines: Object.fromEntries(lines.map((l) => [l.code, l.qty])) });
				location.href = withPreview(r.url);
			} catch (e) {
				toast(e.message);
				delete btn.dataset.busy;
				btn.textContent = "To‘lovga o‘tish";
				syncCheckout();
				reloadCart(); // server rad etgan bo'lsa (masalan, majburiy tovar) — holat yangilanadi
			}
		});

		api("me", null, "GET").then(setUser).catch(() => setUser(null));
	}

	// ---------- "Buyurtmalarim" va buyurtma sahifasi: kirish va chiqish ----------
	// Sahifa serverda chiziladi: kirilgach yoki chiqilgach shunchaki qayta yuklanadi.
	function initAccount() {
		const box = $("[data-auth-page]");
		// Referal havola bilan kelgan do'st ro'yxatdan o'tgach — do'konning o'ziga (xaridga), profilga emas
		const fromRef = new URLSearchParams(location.search).has("ref");
		if (box) initAuth(box, (me) => me && setTimeout(() => (fromRef ? location.assign(SF.base) : location.reload()), 400))(null);
		$("[data-orders-logout]")?.addEventListener("click", async (e) => {
			const btn = e.currentTarget;
			// Tasodifan bosilsa chiqib ketmasin — avval so'raladi
			if (!(await confirmSheet({ title: "Rostdan ham chiqasizmi?", text: "Buyurtmalaringizni ko‘rish uchun raqamingizni qayta tasdiqlashingiz kerak bo‘ladi." }))) return;
			btn.disabled = true;
			await api("logout", {}).catch(() => {});
			location.reload();
		});
	}

	// ---------- Profil: tizimdan chiqish, shaxsiy ma'lumotlar, raqamni o'zgartirish ----------
	function initProfile() {
		$("[data-profile-logout]")?.addEventListener("click", async (e) => {
			const btn = e.currentTarget;
			const ok = await confirmSheet({
				title: "Tizimdan chiqasizmi?",
				text: "Qaytib kirish uchun raqamingizga SMS kod keladi. Buyurtmalaringiz saqlanib qoladi.",
				yes: "Chiqish", no: "Qolish",
			});
			if (!ok) return;
			btn.disabled = true;
			await api("logout", {}).catch(() => {});
			location.href = withPreview(SF.base);
		});

		const form = $("[data-profile-form]");
		if (!form) return;
		const save = $("[data-save]", form), cancel = $("[data-cancel]", form), err = $("[data-err]", form);
		const values = () => ({
			first_name: form.elements.first_name.value.trim(),
			last_name: form.elements.last_name.value.trim(),
			birth_date: form.elements.birth_date.value,
			gender: form.querySelector("input[name=gender]:checked")?.value || "",
		});
		const fill = (v) => {
			form.elements.first_name.value = v.first_name;
			form.elements.last_name.value = v.last_name;
			form.elements.birth_date.value = v.birth_date;
			$$("input[name=gender]", form).forEach((r) => (r.checked = r.value === v.gender));
		};
		let saved = values();
		const dirty = () => JSON.stringify(values()) !== JSON.stringify(saved);
		// O'zgarish bor — «Bekor qilish» chiqadi; saqlangach yoki bekor qilingach yo'qoladi
		const refresh = () => {
			const d = dirty();
			cancel.hidden = !d;
			save.disabled = !d;
			form.classList.toggle("is-dirty", d);
		};
		form.addEventListener("input", () => { err.textContent = ""; refresh(); });
		form.addEventListener("change", refresh);
		cancel.addEventListener("click", () => { fill(saved); err.textContent = ""; refresh(); });
		form.addEventListener("submit", async (e) => {
			e.preventDefault();
			if (!dirty()) return;
			save.disabled = true;
			save.classList.add("is-busy");
			try {
				const p = await api("save_profile", values());
				saved = { first_name: p.first_name, last_name: p.last_name, birth_date: p.birth_date, gender: p.gender };
				fill(saved);
				toast("Saqlandi ✓");
			} catch (ex) {
				err.textContent = ex.message;
			} finally {
				save.classList.remove("is-busy");
				refresh();
			}
		});
		addEventListener("beforeunload", (e) => { if (dirty()) { e.preventDefault(); e.returnValue = ""; } });

		// Raqamni o'zgartirish: pastdan chiqadigan oyna, yangi raqamga SMS kod
		const sheet = $("[data-sheet]");
		if (!sheet) return;
		const flowEl = $("[data-sms-auth]", sheet);
		let lastFocus = null;
		const close = () => {
			sheet.classList.remove("is-open");
			setTimeout(() => { sheet.hidden = true; lastFocus?.focus(); }, 380);
		};
		const flow = initPhoneFlow(flowEl, {
			onDone: (p) => {
				$("[data-phone-pretty]").textContent = p.phone_pretty;
				close();
				toast("Telefon raqami o‘zgartirildi ✓");
			},
		});
		$("[data-change-phone]").addEventListener("click", (e) => {
			lastFocus = e.currentTarget;
			flow.reset();
			sheet.hidden = false;
			requestAnimationFrame(() => sheet.classList.add("is-open"));
			setTimeout(() => $("[data-phone]", sheet).focus(), 360);
		});
		$$("[data-sheet-close]", sheet).forEach((b) => b.addEventListener("click", close));
		document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !sheet.hidden) close(); });
	}

	// ---------- Tablar (Buyurtmalarim, Baholash): [data-tabs] ichida [data-tab], panellar [data-tab-panel] ----------
	// data-hash-all="x": ikkinchi tab #x bilan ochiladi va manzilda shunday qoladi (birinchisida hash yo'q)
	function initTabs() {
		$$("[data-tabs]").forEach((seg) => {
			const tabs = $$("[data-tab]", seg);
			const scope = seg.parentElement;
			const hash = seg.dataset.hashAll;
			const pick = (name, focus = false) => {
				tabs.forEach((t, i) => {
					const on = t.dataset.tab === name;
					t.setAttribute("aria-selected", String(on));
					t.tabIndex = on ? 0 : -1;
					if (on) { seg.dataset.active = i; if (focus) t.focus(); }
				});
				$$("[data-tab-panel]", scope).forEach((p) => (p.hidden = p.dataset.tabPanel !== name));
				history.replaceState(null, "", location.pathname + location.search + (hash && name === tabs[1].dataset.tab ? `#${hash}` : ""));
			};
			tabs.forEach((t, i) => {
				t.addEventListener("click", () => pick(t.dataset.tab));
				t.addEventListener("keydown", (e) => {
					if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
					pick(tabs[(i + (e.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length].dataset.tab, true);
				});
			});
			pick(hash && location.hash === `#${hash}` ? tabs[1].dataset.tab : tabs[0].dataset.tab);
		});
	}

	// ---------- Coin sahifasi: havolani nusxalash/ulashish, coin bilan olish ----------
	// Belgilash: macros.html coin_tovar_card/coin_tarix_row, www/storefront/coin.html. Serverdan kelgan matn faqat textContent bilan yoziladi.
	function initCoin() {
		const root = $("[data-coin-page]");
		if (!root) return;
		const shop = root.dataset.shop;
		let balance = Number(root.dataset.balance) || 0;
		let busy = false;

		// Tushuntirish kartasi: ✕ — silliq yo'qoladi va shu brauzerda boshqa chiqmaydi (localStorage bo'lmasa — faqat shu sessiyada).
		// Tugma yo'qolgach fokus hujjat boshiga tushib qolmasin — keyingi sarlavhaga (hero) o'tadi
		const intro = $("[data-coin-intro-close]", root)?.closest(".cn-intro");
		intro?.querySelector("[data-coin-intro-close]").addEventListener("click", () => {
			try { localStorage.setItem(intro.dataset.key, "1"); } catch { /* xotira yo'q */ }
			const done = () => {
				intro.remove();
				$(".cn-hero__title", root)?.focus();
			};
			const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
			if (calm) return done();
			intro.classList.add("is-closing");
			setTimeout(done, 250);
		});

		// Tovar galereyasi: nuqtalar joriy rasmga ergashadi, strelkalar lentani bitta rasmga suradi
		$$("[data-cn-gal]", root).forEach((track) => {
			const box = track.parentElement;
			const dots = $$("[data-cn-dot]", box);
			const counter = $("[data-cn-count]", box);
			const n = dots.length;
			// Kuzatiladigan indeks: silliq aylanish paytida scrollLeft o'qilmaydi — ketma-ket bosish rasm o'tkazib yubormaydi/takrorlamaydi
			let idx = 0, lock = 0;
			const show = () => {
				dots.forEach((d, k) => d.classList.toggle("is-active", k === idx));
				if (counter) counter.textContent = `${idx + 1}/${n}`;
			};
			const goTo = (i, behavior) => {
				idx = (i + n) % n;
				lock = Date.now() + (behavior === "smooth" ? 450 : 0);
				track.scrollTo({ left: idx * track.clientWidth, behavior });
				show();
			};
			const step = (d) => goTo(idx + d, matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth");
			// Barmoq bilan surish: indeks scrollLeft'dan olinadi (dasturiy aylanish tugaguncha emas)
			track.addEventListener("scroll", () => {
				if (Date.now() < lock) return;
				const k = Math.min(n - 1, Math.max(0, Math.round(track.scrollLeft / (track.clientWidth || 1))));
				if (k !== idx) { idx = k; show(); }
			}, { passive: true });
			$$("[data-cn-step]", box).forEach((b) => b.addEventListener("click", () => step(Number(b.dataset.cnStep))));
			track.addEventListener("keydown", (e) => {
				const d = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
				if (!d) return;
				e.preventDefault();
				step(d);
			});
			// Burilish/o'lcham o'zgarsa joriy rasm joyida qolsin
			window.addEventListener("resize", () => goTo(idx, "auto"));
			show();
		});

		// Qoldiq (data-qoldi — mijozlar olishi mumkin): 5 tadan kam bo'lsa «N ta qoldi», 0 — yozuv yo'q (tugmaning o'zida «Tugagan») va tugma yopiq
		const stockLabel = (card) => {
			const el = $("[data-coin-stock]", card);
			if (!el) return;
			const left = Number(card.dataset.qoldi) || 0;
			el.textContent = left <= 0 ? "" : left <= 5 ? `${left} ta qoldi` : "";
			el.hidden = left > 5 || left <= 0 || card.classList.contains("is-done");
			el.classList.toggle("is-out", left <= 0);
		};
		const render = () => {
			$$("[data-coin-bal]").forEach((el) => (el.textContent = balance));
			$$("[data-coin-badge]").forEach((el) => (el.textContent = balance));
			$$("[data-coin-item]").forEach((card) => {
				stockLabel(card);
				if (card.classList.contains("is-done")) return;
				const price = Number(card.dataset.coin);
				const out = (Number(card.dataset.qoldi) || 0) <= 0;
				const btn = $("[data-coin-buy]", card);
				const ok = balance >= price;
				btn.disabled = busy || !ok || out;
				btn.textContent = out ? "Tugagan" : ok ? "Coin bilan olish" : `Yana ${price - balance} coin kerak`;
				card.classList.toggle("is-locked", !ok || out);
				card.classList.toggle("is-out", out);
			});
		};

		// Boshqa do'konda kirgan, bu do'konda hali yozuvi yo'q mijoz: «Havolamni olish» (coin_qoshil), keyin sahifa qayta yuklanadi
		const joinBtn = $("[data-coin-join]", root);
		joinBtn?.addEventListener("click", async () => {
			if (joinBtn.disabled) return;
			const err = $("[data-coin-join-err]", root);
			err.hidden = true;
			joinBtn.disabled = true;
			joinBtn.classList.add("is-busy");
			try {
				await api("coin_qoshil", { shop });
				location.reload();
			} catch (e) {
				err.textContent = e.message;
				err.hidden = false;
				joinBtn.disabled = false;
				joinBtn.classList.remove("is-busy");
			}
		});

		const link = $("[data-coin-link]", root)?.dataset.coinLink;
		const copyBtn = $("[data-coin-copy]", root);
		copyBtn?.addEventListener("click", async () => {
			let ok = false;
			try { await navigator.clipboard.writeText(link); ok = true; } catch {
				const ta = Object.assign(document.createElement("textarea"), { value: link });
				ta.style.cssText = "position:fixed;opacity:0";
				document.body.append(ta);
				ta.select();
				try { ok = document.execCommand("copy"); } catch { /* nusxalab bo'lmadi */ }
				ta.remove();
			}
			const label = $("span", copyBtn);
			label.textContent = ok ? "Nusxalandi" : "Nusxalab bo‘lmadi";
			copyBtn.classList.toggle("is-ok", ok);
			clearTimeout(copyBtn._t);
			copyBtn._t = setTimeout(() => { label.textContent = "Nusxalash"; copyBtn.classList.remove("is-ok"); }, 2000);
		});
		$("[data-coin-share]", root)?.addEventListener("click", async () => {
			const text = `${root.dataset.name} do‘konida men bilan xarid qiling:`;
			if (navigator.share) {
				try { await navigator.share({ title: root.dataset.name, text, url: link }); } catch { /* bekor qilindi */ }
				return;
			}
			window.open(`https://t.me/share/url?url=${encodeURIComponent(link)}&text=${encodeURIComponent(text)}`, "_blank", "noopener");
		});

		const addHistory = (nomi, price) => {
			const list = $("[data-coin-hist]", root);
			const el = (tag, cls, txt) => Object.assign(document.createElement(tag), { className: cls || "", textContent: txt || "" });
			const li = el("li", "cn-row is-minus");
			const ico = el("span", "cn-row__ico");
			ico.setAttribute("aria-hidden", "true");
			ico.innerHTML = '<svg><use href="#i-gift"/></svg>'; // o'zimizning o'zgarmas belgi, ma'lumot emas
			const text = el("span", "cn-row__text");
			const d = new Date();
			const pad = (n) => String(n).padStart(2, "0");
			text.append(el("b", "", nomi), el("small", "", `${pad(d.getDate())}.${pad(d.getMonth() + 1)}.${d.getFullYear()}`));
			li.append(ico, text, el("span", "cn-row__amt", `−${price}`));
			list.prepend(li);
			$("[data-coin-hempty]", root).hidden = true;
			$("[data-coin-hcount]", root).textContent = list.children.length;
		};

		$$("[data-coin-item]", root).forEach((card) => {
			const btn = $("[data-coin-buy]", card);
			const err = $("[data-coin-err]", card);
			btn.addEventListener("click", async () => {
				if (busy || btn.disabled) return;
				const { nomi, tovar } = card.dataset;
				const price = Number(card.dataset.coin);
				err.hidden = true;
				const yes = await confirmSheet({ title: `${nomi} — ${price} coin. Olasizmi?`, yes: "Ha, olaman", no: "Bekor qilish", tone: "ok" });
				if (!yes) return;
				busy = true;
				render();
				btn.disabled = true;
				try {
					const r = await api("coin_ol", { shop, tovar });
					balance = Number(r.qoldiq);
					card.dataset.qoldi = Math.max((Number(card.dataset.qoldi) || 0) - 1, 0);
					card.classList.add("is-done");
					btn.hidden = true;
					// Buyurtma sahifasi (manzilni yozish/tasdiqlash): faqat o'z saytimizdagi yo'l
					const orderLink = $("[data-coin-order]", card);
					if (orderLink && typeof r.url === "string" && r.url.startsWith("/s/")) {
						orderLink.href = r.url;
						orderLink.hidden = false;
					}
					$("[data-coin-done]", card).hidden = false;
					addHistory(nomi, price);
				} catch (e) {
					err.textContent = e.message;
					err.hidden = false;
					// Shu orada oxirgi donasini boshqa mijoz oldi — karta «Tugagan» bo'ladi
					if (/tugagan/i.test(e.message || "")) card.dataset.qoldi = 0;
				} finally {
					busy = false;
					render();
				}
			});
		});
		render();
	}

	// ---------- Tovar sahifasidagi sharhlar karuseli (macros.html review_block) ----------
	// Telefonda barmoq bilan suriladi (scroll-snap); sichqonchali qurilmada strelkalar bir karta qadamida suradi.
	function initReviewCarousel() {
		const track = $("[data-rcarousel]");
		if (!track) return;
		const nav = $("[data-rnav]");
		const prev = $('[data-rstep="-1"]');
		const next = $('[data-rstep="1"]');
		const calm = matchMedia("(prefers-reduced-motion: reduce)");
		const sync = () => {
			const max = track.scrollWidth - track.clientWidth;
			if (nav) nav.hidden = max <= 2;
			if (prev) prev.disabled = track.scrollLeft <= 2;
			if (next) next.disabled = track.scrollLeft >= max - 2;
		};
		const step = (dir) => {
			const card = track.firstElementChild;
			if (!card) return;
			const gap = parseFloat(getComputedStyle(track).columnGap) || 12;
			track.scrollBy({ left: dir * (card.offsetWidth + gap), behavior: calm.matches ? "auto" : "smooth" });
		};
		[prev, next].forEach((btn) => btn && btn.addEventListener("click", () => step(Number(btn.dataset.rstep))));
		let raf = 0;
		track.addEventListener("scroll", () => { cancelAnimationFrame(raf); raf = requestAnimationFrame(sync); }, { passive: true });
		if ("ResizeObserver" in window) new ResizeObserver(sync).observe(track); else window.addEventListener("resize", sync);
		sync();
	}

	// ---------- «Barcha sharhlar» sahifasi (www/storefront/sharhlar.html) ----------
	// Filtr va tartib havolada (server chizadi). Bu yerda: «Yana ko'rsatish» keyingi sahifani qo'shadi, saralash tanlansa
	// forma yuboriladi, tanlangan chip ko'rinishga suriladi, yopishqoq panel tepa panel ostida turadi.
	// Kartalar faqat <template> nusxasi + textContent bilan to'ldiriladi (innerHTML yo'q) — sharh matnidagi <b> tag bo'lmaydi.
	function initReviewsPage() {
		const root = $("[data-rpage]");
		if (!root) return;
		const top = $(".sf-top");
		const bar = $("[data-rbar]", root);
		const setTop = () => root.style.setProperty("--rtop", `${top ? top.offsetHeight : 64}px`);
		setTop();
		window.addEventListener("resize", setTop);
		if (bar) {
			const sentinel = document.createElement("div");
			sentinel.setAttribute("aria-hidden", "true");
			bar.before(sentinel);
			if ("IntersectionObserver" in window) {
				new IntersectionObserver(([e]) => bar.classList.toggle("is-stuck", !e.isIntersecting && e.boundingClientRect.top < 0),
					{ rootMargin: `-${top ? top.offsetHeight : 64}px 0px 0px 0px` }).observe(sentinel);
			}
			const chips = $("[data-rchips]", bar);
			const active = chips && $(".is-active", chips);
			if (active) chips.scrollLeft = Math.max(active.offsetLeft - 16, 0);
			// O'ng chetdagi xiralashish — faqat yana surish mumkin bo'lganda
			const fade = () => chips.classList.toggle("is-end", chips.scrollLeft >= chips.scrollWidth - chips.clientWidth - 2);
			chips.addEventListener("scroll", fade, { passive: true });
			fade();
			const sort = $("[data-rsort] select", bar);
			if (sort) sort.addEventListener("change", () => sort.form.submit());
		}

		const list = $("[data-sr-list]", root);
		const tpl = $("[data-sr-tpl]", root);
		const more = $("[data-sr-more]", root);
		const err = $("[data-sr-err]", root);
		if (!more || !tpl) return;
		let total = Number(root.dataset.total) || 0;

		const card = (r) => {
			const node = tpl.content.firstElementChild.cloneNode(true);
			const ism = r.ism || "";
			$("[data-sr-name]", node).textContent = ism;
			$("[data-sr-ava]", node).textContent = (ism.trim()[0] || "M").toUpperCase();
			$("[data-sr-date]", node).textContent = r.sana || "";
			$$(".sf-stars svg", node).forEach((s, i) => s.classList.toggle("is-on", i < (r.baho || 0)));
			const text = $("[data-sr-text]", node);
			text.textContent = r.matn || "";
			text.hidden = !r.matn;
			const reply = $("[data-sr-reply]", node);
			$("[data-sr-reply-text]", reply).textContent = r.javob || "";
			reply.hidden = !r.javob;
			return node;
		};

		more.addEventListener("click", async () => {
			more.disabled = true;
			err.hidden = true;
			try {
				const p = new URLSearchParams({ shop: SF.shop, item: root.dataset.item, start: list.children.length, tartib: root.dataset.tartib || "yangi" });
				if (root.dataset.baho) p.set("baho", root.dataset.baho);
				const res = await api(`sharhlar?${p}`, null, "GET");
				const rows = (res && res.sharhlar) || [];
				rows.forEach((r) => list.appendChild(card(r)));
				if (res && Number.isFinite(res.royxat_soni)) total = res.royxat_soni;
				if (!rows.length || list.children.length >= total) more.hidden = true;
			} catch (e) {
				err.textContent = "Sharhlarni yuklab bo‘lmadi. Qayta urinib ko‘ring.";
				err.hidden = false;
			} finally {
				more.disabled = false;
			}
		});
	}

	// ---------- Buyurtmalarni baholash (www/storefront/baholash.html) ----------
	// Mijoz matni (matn, javob) FAQAT textContent bilan yoziladi — hech qachon innerHTML emas (XSS).
	function initReviews() {
		const root = $("[data-reviews]");
		if (!root) return;
		const { shop, limit } = root.dataset;
		const tpl = $("[data-rv-tpl]", root);
		const lists = { new: $('[data-rv-list="new"]', root), done: $('[data-rv-list="done"]', root) };

		const sync = () => {
			["new", "done"].forEach((k) => {
				const n = lists[k].children.length;
				$(`[data-rv-count="${k}"]`, root).textContent = n;
				$(`[data-rv-empty="${k}"]`, root).hidden = n > 0;
			});
			const n = lists.new.children.length;
			let badge = $("[data-rv-badge]");
			if (badge) { if (n) badge.textContent = n; else badge.remove(); }
			else if (n) {
				const a = $('.pf-nav__a[href$="/baholash"]');
				if (a) {
					badge = Object.assign(document.createElement("span"), { className: "pf-badge", textContent: n, title: "Baholanmagan tovarlar" });
					badge.dataset.rvBadge = "";
					a.insertBefore(badge, $(".pf-chev", a));
				}
			}
		};

		// Rahmat kartasi: yangi sharh va tahrirdan keyin (har ikki tabda ko'rinadi)
		const thanks = $("[data-rv-thanks]", root);
		let thanksTimer;
		const thank = (edited) => {
			if (!thanks) return;
			$("[data-rv-thanks-title]", thanks).textContent = "Rahmat, hurmatli mijoz!";
			$("[data-rv-thanks-text]", thanks).textContent = edited ? "Izohingiz yangilandi." : "Izohingiz biz uchun juda muhim va qadrli.";
			thanks.hidden = false;
			thanks.classList.remove("is-in"); void thanks.offsetWidth; thanks.classList.add("is-in");
			// Yuborilgan karta o'chadi, ro'yxat pastida bo'lsa rahmat ekrandan tashqarida qoladi: ko'rsatamiz va fokus beramiz
			const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
			thanks.scrollIntoView({ block: "nearest", behavior: calm ? "auto" : "smooth" });
			thanks.focus({ preventScroll: true });
			clearTimeout(thanksTimer);
			armThanks(12000);
		};
		// Karta yoki yopish tugmasi fokusda / ustida sichqoncha turgan bo'lsa yashirilmaydi (kutadi). Yashirilganda fokus tanlangan tabga o'tadi
		const hideThanks = () => {
			clearTimeout(thanksTimer);
			const hadFocus = thanks.contains(document.activeElement);
			thanks.hidden = true;
			if (hadFocus) $('[role="tab"][aria-selected="true"]', root)?.focus({ preventScroll: true });
		};
		function armThanks(ms) {
			clearTimeout(thanksTimer);
			thanksTimer = setTimeout(() => {
				if (thanks.hidden) return;
				if (thanks.matches(":hover") || thanks.contains(document.activeElement)) return armThanks(3000);
				hideThanks();
			}, ms);
		}
		$("[data-rv-thanks-close]", root)?.addEventListener("click", hideThanks);

		const setStars = (el, n) => $$("svg", el).forEach((s, i) => s.classList.toggle("is-on", i < n));
		const editLabel = (card) => {
			const left = Number(card.dataset.left);
			const b = $("[data-rv-edit]", card);
			b.disabled = left <= 0;
			b.textContent = left > 0 ? `Tahrirlash (yana ${left} marta)` : "Tahrirlash yopilgan";
		};
		const fillDone = (card, r) => {
			card.dataset.name = r.name;
			card.dataset.baho = r.baho;
			card.dataset.left = r.tahrir_qoldi;
			const stars = $("[data-rv-stars]", card);
			setStars(stars, r.baho);
			stars.setAttribute("aria-label", `${r.baho} yulduz`);
			const matn = $('[data-f="matn"]', card);
			matn.textContent = r.matn || "";
			matn.hidden = !r.matn;
			$('[data-f="javob"]', card).textContent = r.javob || "";
			$("[data-rv-reply]", card).hidden = !r.javob;
			editLabel(card);
		};

		// Bitta forma: yulduz tanlash (radiogroup) + matn + yuborish. onSubmit(baho, matn) — API chaqiruvi.
		const wire = (form, onSubmit) => {
			const stars = $$("[data-star]", form);
			const text = $("[data-rv-text]", form);
			const err = $("[data-rv-err]", form);
			const btn = $("[data-rv-submit]", form);
			let baho = 0, busy = false;
			const set = (n, focus = false) => {
				baho = n;
				stars.forEach((s, i) => {
					s.setAttribute("aria-checked", String(i + 1 === n));
					s.classList.toggle("is-on", i < n);
					s.tabIndex = i + 1 === (n || 1) ? 0 : -1;
				});
				if (focus) stars[n - 1].focus();
				btn.disabled = busy || !baho;
			};
			stars.forEach((s, i) => {
				s.addEventListener("click", () => set(i + 1));
				s.addEventListener("keydown", (e) => {
					const d = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1 }[e.key];
					if (!d) return;
					e.preventDefault();
					set(Math.min(5, Math.max(1, (baho || i + 1) + d)), true);
				});
			});
			form.addEventListener("submit", async (e) => {
				e.preventDefault();
				if (busy || !baho) return;
				busy = true; btn.disabled = true; err.textContent = "";
				try {
					await onSubmit(baho, text.value.trim());
				} catch (x) {
					err.textContent = x.message;
				}
				busy = false; btn.disabled = !baho;
			});
			return { set, text, err, reset: (n, t) => { set(n); text.value = t; err.textContent = ""; } };
		};

		const wireDone = (card) => {
			const view = $("[data-rv-view]", card);
			const form = $("[data-rv-form]", card);
			const f = wire(form, async (baho, matn) => {
				const left = await api("sharh_tahrirlash", { shop, name: card.dataset.name, baho, matn });
				card.dataset.left = left;
				card.dataset.baho = baho;
				$('[data-f="matn"]', card).textContent = matn;
				$('[data-f="matn"]', card).hidden = !matn;
				setStars($("[data-rv-stars]", card), baho);
				$("[data-rv-stars]", card).setAttribute("aria-label", `${baho} yulduz`);
				editLabel(card);
				close(true);
				thank(true);
			});
			const open = () => {
				f.reset(Number(card.dataset.baho), $('[data-f="matn"]', card).textContent);
				view.hidden = true; form.hidden = false;
				f.text.focus();
			};
			const close = (saved) => {
				form.hidden = true; view.hidden = false;
				if (saved) $("[data-rv-edit]", card).focus();
			};
			$("[data-rv-edit]", card).addEventListener("click", open);
			$("[data-rv-cancel]", card).addEventListener("click", () => { close(false); $("[data-rv-edit]", card).focus(); });
			editLabel(card);
		};
		$$("[data-rv-done]", lists.done).forEach(wireDone);

		$$("[data-rv-new]", lists.new).forEach((card) => {
			wire($("[data-rv-form]", card), async (baho, matn) => {
				const name = await api("sharh_yozish", { shop, item: card.dataset.item, baho, matn });
				const done = tpl.content.firstElementChild.cloneNode(true);
				$$("[data-f]", done).forEach((el) => { el.textContent = ""; });
				const link = $('[data-f="name"]', done);
				link.textContent = $(".rv-name", card).textContent;
				link.href = $(".rv-name", card).href;
				$(".rv-thumb", done).replaceWith($(".rv-thumb", card).cloneNode(true));
				$('[data-f="sana"]', done).textContent = new Date().toLocaleDateString("ru-RU");
				fillDone(done, { name, baho, matn, javob: "", tahrir_qoldi: Number(limit) });
				wireDone(done);
				lists.done.prepend(done);
				card.remove();
				sync();
				thank(false);
			});
		});
		sync();
	}

	// ---------- To'lov sahifasi ----------
	function initPayment() {
		const box = $("[data-pay]");
		if (!box) return;
		const btn = $("[data-pay-btn]");
		const label = () => {
			const m = $("input[name=pay]:checked", box)?.value;
			btn.disabled = !m;
			btn.textContent = m === "Naqd" || !m ? "Buyurtmani tasdiqlash" : `${btn.dataset.total} to‘lash`;
		};
		$$("input[name=pay]", box).forEach((r) => r.addEventListener("change", label));
		label();
		btn.addEventListener("click", async () => {
			const method = $("input[name=pay]:checked", box)?.value;
			btn.disabled = true;
			try {
				const r = await api("choose_payment", { order: box.dataset.order, method });
				if (r.redirect) location.href = r.redirect;
				else location.reload();
			} catch (e) {
				toast(e.message);
				btn.disabled = false;
			}
		});
	}

	// To'lov sahifasida manzilni tuzatish (buyurtma hali do'konga bormagan) — keyingi buyurtma uchun ham eslab qolinadi
	function initAddressEdit() {
		const box = $("[data-addr]");
		if (!box) return;
		const view = $("[data-addr-view]", box), form = $("[data-addr-form]", box);
		const input = $("[data-addr-input]", box), save = $("[data-addr-save]", box);
		const toggle = (editing) => {
			view.hidden = editing;
			form.hidden = !editing;
			if (editing) input.focus();
		};
		$("[data-addr-edit]", box).addEventListener("click", () => toggle(true));
		$("[data-addr-cancel]", box).addEventListener("click", () => {
			input.value = $("[data-addr-text]", box).textContent;
			toggle(false);
		});
		save.addEventListener("click", async () => {
			if (input.value.trim().length < 5) {
				input.focus();
				return toast("Yetkazib berish manzilini yozing");
			}
			save.disabled = true;
			try {
				const r = await api("update_address", { order: box.dataset.order, address: input.value });
				$("[data-addr-text]", box).textContent = r.address;
				store.set("sf_delivery", { ...store.get("sf_delivery", {}), method: "Kuryer", address: r.address });
				toggle(false);
				toast("Manzil saqlandi ✓");
			} catch (e) {
				toast(e.message);
			} finally {
				save.disabled = false;
			}
		});
	}

	// Tayyor savat havolasi: /s/dokon?cart=kod:2,kod2:1 — sotuvchi Direct'da mijozga yuborishi mumkin
	function applyCartLink() {
		const params = new URLSearchParams(location.search);
		const raw = params.get("cart");
		if (!raw) return;
		for (const part of raw.split(",")) {
			const [code, qty] = part.split(":");
			if (code) cart.add(code.trim(), Math.max(1, parseInt(qty, 10) || 1));
		}
		params.delete("cart");
		history.replaceState(null, "", location.pathname + queryOf(params) + location.hash);
	}

	// ---------- Karusel: 5 soniyada o'zi aylanadi, barmoq bilan surilsa to'xtaydi ----------
	function initCarousel() {
		const root = $("[data-carousel]");
		const track = $("[data-carousel-track]");
		if (!root || !track || track.children.length < 2) return;
		const dots = $$("[data-carousel-dot]", root);
		const slides = [...track.children];
		const count = slides.length;
		let current = 0;
		let timer = null;
		// Slayd joyi offsetLeft'dan: banner rejimida telefonda slayd to'liq kenglikda emas (keyingisi chetdan ko'rinadi)
		const go = (i) => track.scrollTo({ left: slides[(i + count) % count].offsetLeft });
		track.addEventListener("scroll", () => {
			const x = track.scrollLeft;
			current = slides.reduce((best, s, i) => (Math.abs(s.offsetLeft - x) < Math.abs(slides[best].offsetLeft - x) ? i : best), 0);
			dots.forEach((d, i) => d.setAttribute("aria-selected", String(i === current)));
		}, { passive: true });
		dots.forEach((d) => d.addEventListener("click", () => { stop(); go(+d.dataset.carouselDot); }));
		$$("[data-carousel-step]", root).forEach((b) => b.addEventListener("click", () => { stop(); go(current + +b.dataset.carouselStep); }));
		const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
		const start = () => { if (!reduce && !timer) timer = setInterval(() => go(current + 1), 5000); };
		const stop = () => { clearInterval(timer); timer = null; };
		track.addEventListener("pointerdown", stop, { passive: true });
		track.addEventListener("touchstart", stop, { passive: true });
		document.addEventListener("visibilitychange", () => (document.hidden ? stop() : start()));
		start();
	}

	// Karusel rasmi slayd o'lchamiga yaqin bo'lsa — to'liq yoyiladi, aks holda butunligicha (xira fon ustida)
	function initSlideFit() {
		const imgs = $$("[data-slide-img]");
		if (!imgs.length) return;
		const fit = (img) => {
			const box = img.closest(".sf-slide");
			if (!img.naturalWidth || !box.clientHeight || box.classList.contains("sf-slide--item")) return;
			const ratio = img.naturalWidth / img.naturalHeight;
			const slot = box.clientWidth / box.clientHeight;
			box.classList.toggle("is-fill", Math.abs(ratio - slot) / slot < 0.18);
		};
		for (const img of imgs) img.complete ? fit(img) : img.addEventListener("load", () => fit(img), { once: true });
		let t;
		addEventListener("resize", () => { clearTimeout(t); t = setTimeout(() => imgs.forEach(fit), 150); }, { passive: true });
	}

	applyCartLink();
	initSlideFit();
	initCarousel();
	renderCartSummary();
	initFavorites();
	initCatalog();
	initProduct();
	initOrderState();
	initCart();
	initRowSteppers();
	initCheckout();
	initAccount();
	initProfile();
	initTabs();
	initReviews();
	initCoin();
	initReviewCarousel();
	initReviewsPage();
	initPayment();
	initAddressEdit();

	// Boshqa tabda savat o'zgarsa, bu yerda ham yangilansin
	window.addEventListener("storage", (e) => e.key === CART_KEY && onCartStorage());
})();
