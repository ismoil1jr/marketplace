"""Brauzer (Playwright) sinovlari uchun umumiy yordamchilar. Unit-sinov yuguruvchisi bularni ishga tushirmaydi.

Muhit o'zgaruvchilari (hammasi ixtiyoriy):
  SF_BASE_URL  (default http://127.0.0.1:8001)   SF_SHOP (default nafis-tekstil)
  SF_BENCH     (default: shu repo joylashgan bench)   SF_SITE (default marketplace.local)
  SF_SHOTS     (skrinshotlar papkasi, default ./shots)
Mijoz sessiyasi bazaga to'g'ridan-to'g'ri yoziladi (SMS/Turnstile chetlab o'tiladi) — parol yoki kod kerak emas.
"""
import hashlib, json, os, secrets, subprocess
from pathlib import Path

BASE = os.environ.get("SF_BASE_URL", "http://127.0.0.1:8001")
SHOP = os.environ.get("SF_SHOP", "nafis-tekstil")
SITE = os.environ.get("SF_SITE", "marketplace.local")
BENCH = os.environ.get("SF_BENCH") or str(Path(__file__).resolve().parents[5])
SHOTS = Path(os.environ.get("SF_SHOTS", "shots")); SHOTS.mkdir(parents=True, exist_ok=True)


def bench_run(code, *args):
    """Bench Python'ida kod yuritadi (frappe ulangan, Administrator). Chiqishdagi oxirgi RESULT qatorini qaytaradi."""
    pre = f'import frappe,sys,json\nfrappe.init(site="{SITE}", sites_path="{BENCH}/sites"); frappe.connect(); frappe.set_user("Administrator")\n'
    out = subprocess.run([f"{BENCH}/env/bin/python", "-c", pre + code, *args], cwd=f"{BENCH}/sites", capture_output=True, text=True)
    if out.returncode:
        raise RuntimeError(out.stderr[-1500:])
    return out.stdout


def login(context, phone, named=True):
    """Mijozni yaratadi/topadi, sessiya cookie'sini qo'yadi. named=True — ismi bor (savatda «To'lovga o'tish» ishlashi uchun)."""
    code = '''
from frappe.utils import add_days, now_datetime
shop, phone, named = sys.argv[1], sys.argv[2], sys.argv[3] == "1"
cust = frappe.db.get_value("Customer", {"mp_phone": phone})
if not cust:
    cust = frappe.get_doc({"doctype": "Customer", "customer_name": phone, "customer_type": "Individual",
        "customer_group": frappe.db.get_single_value("Selling Settings", "customer_group") or "Individual",
        "territory": frappe.db.get_single_value("Selling Settings", "territory") or "Uzbekistan",
        "mp_phone": phone, "mobile_no": phone}).insert(ignore_permissions=True).name
if named:
    frappe.db.set_value("Customer", cust, {"customer_name": "Test Mijoz", "mp_first_name": "Test"})
token = secrets.token_urlsafe(32)
frappe.get_doc({"doctype": "Customer Session", "customer": cust, "phone": phone,
    "token_hash": hashlib.sha256(token.encode()).hexdigest(), "expires_at": add_days(now_datetime(), 1),
    "last_seen": now_datetime()}).insert(ignore_permissions=True)
if not frappe.db.exists("Sayt Mijozi", {"shop": shop, "phone": phone}):
    frappe.get_doc({"doctype": "Sayt Mijozi", "shop": shop, "phone": phone, "customer": cust, "full_name": phone,
        "first_login": now_datetime(), "last_login": now_datetime(), "login_count": 1}).insert(ignore_permissions=True)
frappe.db.commit()
print("RESULT" + json.dumps({"token": token}))'''
    code = "import hashlib, secrets\n" + code
    token = json.loads(bench_run(code, SHOP, phone, "1" if named else "0").split("RESULT", 1)[1])["token"]
    host = BASE.split("//", 1)[1].split(":")[0].split("/")[0]
    context.add_cookies([{"name": "mp_sid", "value": token, "domain": host, "path": "/"}])


def cleanup_phone(phone):
    """Sinov mijozining sessiyalari, tasdiqlari, buyurtmalari va sharhlarini o'chiradi."""
    bench_run('''
shop, phone = sys.argv[1], sys.argv[2]
cust = frappe.db.get_value("Customer", {"mp_phone": phone})
for dt in ("Majburiy Tasdiq",):
    for n in frappe.get_all(dt, {"shop": shop, "telefon": phone}, pluck="name"): frappe.delete_doc(dt, n, force=1)
for n in frappe.get_all("Customer Session", {"phone": phone}, pluck="name"): frappe.delete_doc("Customer Session", n, force=1)
if cust:
    for so in frappe.get_all("Sales Order", {"customer": cust, "shop": shop}, pluck="name"):
        frappe.db.delete("Sales Order Item", {"parent": so}); frappe.db.delete("Sales Order", {"name": so})
    frappe.db.delete("Tovar Sharhi", {"customer": cust})
frappe.db.commit()
''', SHOP, phone)


def make_delivered_orders(phone, n=4):
    """Mijozga n ta topshirilgan buyurtma (baholanmagan tovarlar uchun). Mijoz oldin login() bilan yaratilgan bo'lsin."""
    out = bench_run('''
from marketplace.tests.test_sharh import delivered_order
shop, phone, n = sys.argv[1], sys.argv[2], int(sys.argv[3])
cust = frappe.db.get_value("Customer", {"mp_phone": phone})
items = frappe.get_all("Item", filters={"shop": shop, "is_published": 1, "variant_of": ["is", "not set"]}, pluck="name", limit=n)
orders = [delivered_order(shop, cust, i) for i in items]
frappe.db.commit(); print("RESULT" + json.dumps(orders))
''', SHOP, phone, str(n))
    return json.loads(out.split("RESULT", 1)[1])


def give_mandatory_confirmation(phone, item):
    """Mijoz majburiy tovarni «avval olgan» (call-center tasdig'i) — shu tovar talab qilinmaydi."""
    bench_run('''
shop, phone, item = sys.argv[1:4]
f = {"shop": shop, "telefon": phone, "tovar": item}
if not frappe.db.exists("Majburiy Tasdiq", f): frappe.get_doc({"doctype": "Majburiy Tasdiq", "tovar_nomi": "e2e", **f}).insert(ignore_permissions=True)
frappe.db.commit()
''', SHOP, phone, item)
