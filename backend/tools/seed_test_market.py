#!/usr/bin/env python3
"""10 test shops + 10 test creators for ecomsbd, made through the app's own API.

Every account is marked is_test BEFORE it is submitted, so it never shows to real users,
public pages, statistics or staff alerts. Safe to run again: it carries on where it stopped.

  python seed_test_market.py seed     make the accounts, 20 live listings with photos, some deals and invites
  python seed_test_market.py check    sign in as every account and print what each one has
  python seed_test_market.py end      end every test listing (the accounts stay)

Needs (environment only, never in a file or in chat):
  API_BASE_URL   https://api.ecomsbd.com/v1        SUPABASE_URL, SUPABASE_ANON_KEY, SUPABASE_SERVICE_ROLE_KEY
  TEST_PASSWORD  one password for all 20 accounts
  ADMIN_TOKEN    a staff token (role SUPERADMIN), or
  ADMIN_ACCESS_JWT  your own sign-in to the staff panel, where a token alone is refused
  TEST_EMAIL     you@gmail.com -> you+shop1@gmail.com, you+creator1@gmail.com ...
Needs: pip install httpx pillow
"""
import colorsys, io, json, os, sys, time
import httpx
from PIL import Image, ImageDraw

STAFF = {"X-Admin-Token": os.environ.get("ADMIN_TOKEN", ""), "Cf-Access-Jwt-Assertion": os.environ.get("ADMIN_ACCESS_JWT", "")}
STAFF = {k: v for k, v in STAFF.items() if v}
E = {k: os.environ.get(k, "") for k in ("API_BASE_URL", "SUPABASE_URL", "SUPABASE_ANON_KEY", "SUPABASE_SERVICE_ROLE_KEY", "TEST_PASSWORD", "TEST_EMAIL")}
E["ADMIN_TOKEN or ADMIN_ACCESS_JWT"] = STAFF
if [k for k, v in E.items() if not v]:
    sys.exit("Missing: " + ", ".join(k for k, v in E.items() if not v))
API, AUTH = E["API_BASE_URL"].rstrip("/"), E["SUPABASE_URL"].rstrip("/") + "/auth/v1"
PAUSE = float(os.environ.get("PAUSE_SECONDS", "0.4"))
WHY = "20-account test run"
http = httpx.Client(timeout=60)

SHOPS = [  # name, business type, category, city, two products (taka)
    ("Rongdhonu Fashion", "CLOTHING", "womens-fashion", "Dhaka", ("Jamdani Saree", 2500), ("Cotton Three Piece", 1650)),
    ("Panjabi Ghor", "CLOTHING", "mens-fashion", "Narayanganj", ("Eid Cotton Panjabi", 1450), ("Premium Polo Shirt", 850)),
    ("Chhoto Shona Kids", "BABY", "kids", "Dhaka", ("Baby Frock Set", 780), ("School Bag", 1200)),
    ("Glow Bangla Beauty", "COSMETICS", "beauty-skincare", "Chattogram", ("Vitamin C Serum", 950), ("Lip Tint Trio", 720)),
    ("Gadget Bazar", "ELECTRONICS", "gadgets-accessories", "Dhaka", ("TWS Earbuds", 1850), ("Fast Charger 20W", 890)),
    ("Rannaghor Kitchen", "HOME", "home-kitchen", "Rajshahi", ("Nonstick Pan Set", 2450), ("Glass Lunch Box", 980)),
    ("Khati Food", "FOOD", "food-groceries", "Dinajpur", ("Sundarban Honey 1kg", 1200), ("Kataribhog Rice 5kg", 750)),
    ("Boi Pathshala", "BOOKS", "books-stationery", "Dhaka", ("Notebook Gift Pack", 550), ("Art Marker 48", 1100)),
    ("Fit Bangladesh", "OTHER", "sports-fitness", "Sylhet", ("Yoga Mat 8mm", 1350), ("Resistance Band Set", 880)),
    ("Goyna Bari", "JEWELLERY", "jewellery-watches", "Khulna", ("Pearl Earring Set", 680), ("Antique Choker", 1420)),
]
CREATORS = [  # name, handle, three niches, platform, followers, city
    ("Rima Styles", "test.rima", "womens-fashion beauty-skincare jewellery-watches", "FACEBOOK_PAGE", 84000, "Dhaka"),
    ("Tanvir Tech", "test.tanvir", "gadgets-accessories home-kitchen books-stationery", "YOUTUBE", 152000, "Dhaka"),
    ("Mitu Cooks", "test.mitu", "home-kitchen food-groceries kids", "YOUTUBE", 61000, "Rajshahi"),
    ("Fahim Vlogs", "test.fahim", "mens-fashion sports-fitness gadgets-accessories", "TIKTOK", 230000, "Chattogram"),
    ("Nusrat Glow", "test.nusrat", "beauty-skincare jewellery-watches womens-fashion", "INSTAGRAM", 47000, "Chattogram"),
    ("Ammu Diary", "test.ammu", "kids home-kitchen books-stationery", "FACEBOOK_PAGE", 38000, "Khulna"),
    ("Sadia Reads", "test.sadia", "books-stationery kids crafts-local", "INSTAGRAM", 12500, "Dhaka"),
    ("Arif Fitness", "test.arif", "sports-fitness health-personal-care mens-fashion", "TIKTOK", 95000, "Sylhet"),
    ("Dinajpur Foodie", "test.foodie", "food-groceries home-kitchen crafts-local", "FACEBOOK_PAGE", 22000, "Dinajpur"),
    ("Priya Picks", "test.priya", "womens-fashion jewellery-watches gadgets-accessories", "TIKTOK", 310000, "Dhaka"),
]
PAGE = {"FACEBOOK_PAGE": "https://facebook.com/", "YOUTUBE": "https://youtube.com/@", "TIKTOK": "https://tiktok.com/@", "INSTAGRAM": "https://instagram.com/"}


def call(who, method, path, ok=(), **kw):
    """One API call; retries when the server says slow down. ``who``: a token, or "admin"."""
    head = STAFF if who == "admin" else {"Authorization": f"Bearer {who}"}
    for _ in range(5):
        time.sleep(PAUSE)
        r = http.request(method, API + path, headers=head, **kw)
        if r.status_code != 429:
            break
        time.sleep(min(int(r.headers.get("retry-after", "15")), 90))
    if r.status_code >= 400 and r.status_code not in ok:
        sys.exit(f"STOPPED {method} {path}: {r.status_code} {r.text[:400]}")
    return r.json() if r.content else {}


def picture(seed, w=1000, h=1000):
    rgb = lambda s, v: tuple(int(x * 255) for x in colorsys.hsv_to_rgb(seed % 1, s, v))
    mask = Image.linear_gradient("L").resize((w, h))
    im = Image.composite(Image.new("RGB", (w, h), rgb(0.7, 0.55)), Image.new("RGB", (w, h), rgb(0.35, 0.96)), mask)
    d, m = ImageDraw.Draw(im), min(w, h)
    d.ellipse((w / 2 - m * 0.3, h / 2 - m * 0.3, w / 2 + m * 0.3, h / 2 + m * 0.3), fill="white")
    d.ellipse((w / 2 - m * 0.13, h / 2 - m * 0.13, w / 2 + m * 0.13, h / 2 + m * 0.13), fill=rgb(0.7, 0.6))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=85)
    return ("test.jpg", out.getvalue(), "image/jpeg")


def email(tag):
    name, host = E["TEST_EMAIL"].split("@")
    return f"{name}+{tag}@{host}"


def sign_in(tag, role=None):
    """Sign in; with ``role`` a missing login is made first (already confirmed, no mail is sent)."""
    body, anon = {"email": email(tag), "password": E["TEST_PASSWORD"]}, {"apikey": E["SUPABASE_ANON_KEY"]}
    r = http.post(AUTH + "/token?grant_type=password", json=body, headers=anon)
    if r.status_code == 400 and role:
        key = E["SUPABASE_SERVICE_ROLE_KEY"]
        made = http.post(AUTH + "/admin/users", headers={"apikey": key, "Authorization": f"Bearer {key}"},
                         json={**body, "email_confirm": True, "user_metadata": {"signup_intent": role}})
        if made.status_code >= 400:
            sys.exit(f"STOPPED: login {tag} could not be made: {made.status_code} {made.text[:200]}")
        r = http.post(AUTH + "/token?grant_type=password", json=body, headers=anon)
    if r.status_code >= 400:
        sys.exit(f"STOPPED: {tag} cannot sign in: {r.status_code}")
    return r.json()["access_token"]


def open_account(tag, role, path, body):
    token = sign_in(tag, role)
    call(token, "PUT", "/me/signup-intent", json={"role": role})
    me = call(token, "GET", "/me")
    tenant = me.get("tenant_id")
    if not tenant:
        tenant = call(token, "POST", path, json=body)["tenant_id"]
    # Hidden from real users before anything else happens.
    call("admin", "PUT", f"/admin/tenants/{tenant}/test", json={"is_test": True, "reason": WHY})
    return token, tenant


def verify(token, tenant):
    if call(token, "GET", "/me").get("network_status") != "APPROVED":
        call(token, "POST", "/network/verification/submit")
        call("admin", "POST", f"/admin/access-requests/{tenant}/verify", json={"reason": WHY})


def seed():
    shops, creators = [], []
    for i, (name, kind, cat, city, *goods) in enumerate(SHOPS, 1):
        token, tenant = open_account(f"shop{i}", "seller", "/tenants", {"name": f"{name} (Test)", "business_category": kind})
        call(token, "PATCH", "/tenant", json={"pickup_contact_name": "Test", "pickup_phone": f"0171100{i:04d}", "pickup_address": f"House {i}, Test Road", "pickup_district": city, "pickup_area": "Sadar", "onboarding_step": "COMPLETE"})
        call(token, "PATCH", "/market/settings", json={"public_name": f"{name} (Test)", "about_en": "Test shop. Nothing here is for sale.", "about_bn": "টেস্ট শপ। এখানে কিছু বিক্রি হয় না।", "shop_category": cat, "facebook_page": f"https://facebook.com/ecomsbdtest{i}", "city": city, "whatsapp_number": f"0171100{i:04d}"})
        for n, spot in enumerate(("logo", "cover")):
            call(token, "POST", f"/market/settings/images/{spot}", files={"image": picture(i / 10, *((600, 600) if not n else (1200, 480)))})
        verify(token, tenant)
        terms = os.environ.get("SELLER_TERMS_VERSION", "2026-12-seller-v1")  # app/market/listings.py
        call(token, "POST", "/market/settings/join", json={"version": terms})
        have = {x["title_en"]: x for x in call(token, "GET", "/market/listings")["items"]}
        rows = []
        for n, (title, taka) in enumerate(goods):
            row = have.get(title)
            if row is None:
                data = {"name": title, "price_paisa": taka * 100, "category": cat, "description_en": f"{title}. Test listing, not for sale.", "description_bn": "টেস্ট পোস্ট। বিক্রির জন্য নয়।"}
                row = call(token, "POST", "/market/listings/with-product", data={"data": json.dumps(data)}, files=[("images", picture(i / 10 + n * 0.05 + k * 0.03)) for k in range(3)])
            if row["status"] == "DRAFT":
                call(token, "PATCH", f"/market/listings/{row['id']}", json={"deal_mode": ("OPEN", "APPROVAL")[n], "max_creators": 10, "brief": {"points": ["Show the product close up", "Say the price clearly"], "do": "Film in daylight", "dont": "No false claims", "hashtags": "test"}})
                call(token, "PUT", f"/market/listings/{row['id']}/terms", json={"basis": "PERCENT", "rate_bps": (1200, 1000)[n]})
                row = call(token, "POST", f"/market/listings/{row['id']}/publish")
            rows.append(row)
        shops.append((token, rows))
        print(f"shop{i:<3} {name}: " + ", ".join(f"{r['title_en']} {r['status']}" for r in rows))
    for i, (name, handle, niches, platform, followers, city) in enumerate(CREATORS, 1):
        token, tenant = open_account(f"creator{i}", "creator", "/creators", {"display_name": f"{name} (Test)"})
        profile = call(token, "GET", "/market/creator/profile")
        if not profile.get("handle"):
            call(token, "PATCH", "/market/creator/profile", json={"handle": handle})
        call(token, "PATCH", "/market/creator/profile", json={"niches": niches.split(), "bio_en": "Test creator.", "bio_bn": "টেস্ট ক্রিয়েটর।", "audience_districts": [city, "Gazipur"]})
        links = call(token, "GET", "/market/creator/channels")
        if not (links.get("items") if isinstance(links, dict) else links):
            call(token, "POST", "/market/creator/channels", json={"platform": platform, "url": PAGE[platform] + handle.replace(".", ""), "followers_declared": followers})
        call(token, "POST", "/market/creator/terms", json={"version": profile["terms_version"]})
        call(token, "POST", "/market/creator/profile/photo", files={"image": picture(i / 10 + 0.05, 512, 512)})
        call(token, "PUT", "/market/creator/receive-method", json={"kind": "BKASH", "number": f"0181100{i:04d}"})
        call(token, "PATCH", "/hire-settings", json={"adult_attested": True, "availability_status": "OPEN"})
        call(token, "PUT", "/rate-card", ok=(403,), json={"published": True, "packages": [{"format": "SHORT_VIDEO", "platform": platform.lower(), "title": "One short video", "terms": {"model": "FLAT", "price_paisa": 200000 + i * 10000}, "delivery_days": 5}]})
        verify(token, tenant)
        creators.append(token)
        print(f"creator{i:<3} {name} @{handle}")
    # A little life: each creator takes one deal, asks for one and is invited to one.
    for i, token in enumerate(creators):
        call(token, "POST", f"/market/listings/{shops[i][1][0]['id']}/take", ok=(409,))
        call(token, "POST", f"/market/listings/{shops[(i + 1) % 10][1][1]['id']}/apply", ok=(409,), json={"note": "Test application"})
        call(shops[(i + 2) % 10][0], "POST", "/market/invites", ok=(409,), json={"listing_id": shops[(i + 2) % 10][1][0]["id"], "handle": CREATORS[i][1], "note": "Test invite"})
    print("Done: 10 shops, 10 creators, 20 listings, 10 deals taken, 10 applications, 10 invites.")


def check():
    for i in range(1, 11):
        shop, creator = sign_in(f"shop{i}"), sign_in(f"creator{i}")
        a, b = call(shop, "GET", "/me"), call(creator, "GET", "/me")
        live = [x for x in call(shop, "GET", "/market/listings")["items"] if x["status"] == "ACTIVE"]
        todo = call(shop, "GET", "/market/applications?state=PENDING")["items"]
        deals, invites = call(creator, "GET", "/market/contracts")["items"], call(creator, "GET", "/market/invites")["items"]
        print(f"{i:2} shop {a['network_status']} live={len(live)} waiting={len(todo)} | creator {b['network_status']} deals={len(deals)} invites={sum(x['state'] == 'PENDING' for x in invites)}")


def end():
    for i in range(1, 11):
        token = sign_in(f"shop{i}")
        for row in call(token, "GET", "/market/listings")["items"]:
            if row["status"] in ("ACTIVE", "PAUSED"):
                call(token, "POST", f"/market/listings/{row['id']}/end")
                print("ended", row["title_en"])


if __name__ == "__main__":
    {"seed": seed, "check": check, "end": end}.get(sys.argv[1] if len(sys.argv) > 1 else "", lambda: sys.exit(__doc__))()
