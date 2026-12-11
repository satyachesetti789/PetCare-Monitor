#!/usr/bin/env python3
"""Builds data/platforms.json: multi-platform pet-food price & promo intel.

Sources:
  1. data/platforms.csv  - curated rows you/your team maintain (Amazon, Flipkart,
     Nykaa, Supertails, Heads Up For Tails, ...). This is the master catalog and
     works with NO API keys.
  2. Amazon PA-API 5.0   - LIVE Amazon prices, only if these GitHub Actions secrets
     exist: AMAZON_PA_ACCESS_KEY, AMAZON_PA_SECRET_KEY (plus partner_tag in config).
     PA-API needs an active Associates account with recent qualifying sales.
     Flipkart / Nykaa / D2C sites have no public API, so they stay CSV-driven.

Output data/platforms.json: {platforms, rows:[{brand,product,pack,platform,
price,mrp,promo_pct,url,live}], source:{amazon:'live'|'none', note}}

No third-party packages: SigV4 signing is done with the stdlib.
"""
import csv, hashlib, hmac, json, os, re, sys, urllib.parse, urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).parent
try:
    CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
except Exception as e:
    sys.exit("config.json error: " + str(e))

AMAZON = CFG.get("amazon", {})
PLATFORM_PRODUCTS = CFG.get("platform_products", [])
STOP = {"dog", "cat", "food", "pet", "adult", "puppy", "kitten", "for", "the", "a",
        "with", "and", "amp", "new", "kg", "g", "gm", "ml", "l", "pack", "dry", "wet"}


def norm_pack(s):
    m = re.search(r"(\d+(?:\.\d+)?)\s*(kg|g|gm|ml|l)\b", s or "", re.I)
    if not m:
        return ""
    v = float(m.group(1))
    val = str(int(v)) if v == int(v) else str(v)
    return val + m.group(2).lower()


def sig_words(s, brand_words):
    toks = re.findall(r"[a-z0-9]+", (s or "").lower())
    out = []
    for t in toks:
        if t in brand_words or t in STOP or re.fullmatch(r"\d+", t):
            continue
        out.append(t)
    return out


def match_key(brand, product, pack):
    brand_words = set(re.findall(r"[a-z0-9]+", (brand or "").lower()))
    return (brand.strip().lower(), norm_pack(pack), frozenset(sig_words(product, brand_words)))


# ----------------------------------------------------------------- Amazon PA-API
def _sign(key, msg):
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def _sig_key(key, date_stamp, region, service):
    k = _sign(("AWS4" + key).encode(), date_stamp)
    k = _sign(k, region); k = _sign(k, service); k = _sign(k, "aws4_request")
    return k


def _call_paapi(query, cfg, access_key, secret_key):
    host = cfg["host"]; region = cfg["region"]; marketplace = cfg["marketplace"]
    partner_tag = cfg.get("partner_tag", "")
    body = json.dumps({
        "Keywords": query, "ItemCount": 5, "PartnerTag": partner_tag,
        "PartnerType": "Associates", "Marketplace": marketplace,
        "Resources": ["ItemInfo.Title", "ItemInfo.ByLineInfo", "Offers.Listings.Price",
                      "Offers.Listings.SavingBasis", "Offers.Listings.Promotions", "BrowseNodeInfo"]
    }).encode()
    t = datetime.now(timezone.utc)
    amzdate = t.strftime("%Y%m%dT%H%M%SZ"); datestamp = t.strftime("%Y%m%d")
    payload_hash = hashlib.sha256(body).hexdigest()
    canon_headers = f"content-type:application/json\nhost:{host}\nx-amz-date:{amzdate}\n"
    signed_headers = "content-type;host;x-amz-date"
    canon_req = "\n".join(["POST", "/paapi5/searchitems", "", canon_headers, signed_headers, payload_hash])
    scope = f"{datestamp}/{region}/ProductAdvertisingAPI/aws4_request"
    sts = "\n".join(["AWS4-HMAC-SHA256", amzdate, scope, hashlib.sha256(canon_req.encode()).hexdigest()])
    sig = hmac.new(_sig_key(secret_key, datestamp, region, "ProductAdvertisingAPI"), sts.encode(), hashlib.sha256).hexdigest()
    auth = (f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, SignedHeaders={signed_headers}, Signature={sig}")
    req = urllib.request.Request(
        f"https://{host}/paapi5/searchitems", body,
        {"content-type": "application/json", "host": host, "x-amz-date": amzdate,
         "x-amz-target": "com.amazon.paapi5.v1.ProductAdvertisingAPIv1.SearchItems", "Authorization": auth})
    return json.loads(urllib.request.urlopen(req, timeout=25).read())


def _promo_pct(listing):
    try:
        price = listing["Price"]["Amount"]
        if "SavingBasis" in listing and listing["SavingBasis"].get("Amount"):
            sb = listing["SavingBasis"]["Amount"]
            if sb > price:
                return round((sb - price) / sb * 100)
        sv = listing.get("Price", {}).get("Savings", {})
        if sv.get("Percentage") is not None:
            return int(sv["Percentage"])
    except Exception:
        pass
    return 0


def items_to_rows(payload, brand_hint):
    """Pure parser: PA-API SearchItems payload -> list of normalized rows."""
    out = []
    items = (payload.get("SearchResult") or {}).get("Items") or []
    for it in items:
        try:
            title = it["ItemInfo"]["Title"]["DisplayValue"]
        except Exception:
            title = it.get("DetailPageURL", "")
        brand = brand_hint
        try:
            b = it["ItemInfo"]["ByLineInfo"]["Brand"]["DisplayValue"]
            if b: brand = b
        except Exception:
            pass
        listings = (it.get("Offers") or {}).get("Listings") or []
        if not listings:
            continue
        lst = listings[0]
        try:
            price = lst["Price"]["Amount"]
        except Exception:
            continue
        mrp = lst.get("SavingBasis", {}).get("Amount")
        out.append({
            "brand": brand, "product": title, "pack": norm_pack(title) or "1unit",
            "platform": "Amazon", "price": price, "mrp": mrp,
            "promo_pct": _promo_pct(lst), "url": it.get("DetailPageURL", ""), "live": True,
        })
    return out


def fetch_amazon_rows():
    ak = os.environ.get("AMAZON_PA_ACCESS_KEY"); sk = os.environ.get("AMAZON_PA_SECRET_KEY")
    if not (ak and sk) or not AMAZON.get("enabled", False):
        return [], "none"
    rows = []
    for pp in PLATFORM_PRODUCTS:
        q = pp["query"]; brand = pp.get("brand", "")
        try:
            payload = _call_paapi(q, AMAZON, ak, sk)
            rows += items_to_rows(payload, brand)
            print(f"  amazon '{q}': {len(items_to_rows(payload, brand))} items")
        except Exception as e:
            print(f"  ! amazon '{q}' failed: {e}", file=sys.stderr)
    return rows, "live"


# --------------------------------------------------------------------- build
def main():
    f = ROOT / "data" / "platforms.csv"
    groups = {}   # match_key -> {platform: row}
    platforms = set()
    if f.exists():
        try:
            for r in csv.DictReader(f.open(encoding="utf-8")):
                brand = (r.get("brand") or "").strip()
                product = (r.get("product") or "").strip()
                pack = (r.get("pack") or "").strip()
                platform = (r.get("platform") or "").strip()
                if not (brand and product and platform):
                    continue
                try:
                    price = float(str(r.get("price", "")).replace(",", "").strip())
                except (ValueError, AttributeError):
                    print(f"  ! skipping bad platforms.csv row: {r}", file=sys.stderr); continue
                mrp = r.get("mrp")
                mrp = float(str(mrp).replace(",", "").strip()) if mrp not in (None, "", "NA", "N/A") else None
                promo = r.get("promo_pct")
                promo = float(str(promo).replace("%", "").strip()) if promo not in (None, "", "NA", "N/A") else 0.0
                key = match_key(brand, product, pack)
                platforms.add(platform)
                groups.setdefault(key, {})[platform] = {
                    "brand": brand, "product": product, "pack": pack, "platform": platform,
                    "price": price, "mrp": mrp, "promo_pct": promo,
                    "url": (r.get("url") or "").strip(), "live": platform == "Amazon"}
        except Exception as e:
            print(f"  ! could not read platforms.csv: {e}", file=sys.stderr)

    # merge live Amazon
    amazon_rows, amazon_status = fetch_amazon_rows()
    if amazon_rows:
        for ar in amazon_rows:
            key = match_key(ar["brand"], ar["product"], ar["pack"])
            grp = groups.get(key)
            if grp is not None:
                grp["Amazon"] = ar                       # update existing product's Amazon price
            else:
                platforms.add("Amazon")
                groups[key] = {ar["platform"]: ar}       # new Amazon-only product
    elif amazon_status == "live":
        print("  amazon returned no items", file=sys.stderr)

    rows = []
    for grp in groups.values():
        for row in grp.values():
            rows.append(row)

    out = {
        "generated": datetime.now(timezone.utc).isoformat(),
        "source": {"amazon": amazon_status,
                   "note": "Amazon live when AMAZON_PA_* secrets are set; other platforms from data/platforms.csv."},
        "platforms": sorted(platforms),
        "rows": rows,
    }
    (ROOT / "data").mkdir(parents=True, exist_ok=True)
    (ROOT / "data" / "platforms.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"wrote data/platforms.json: {len(rows)} price rows across {len(platforms)} platforms (Amazon: {amazon_status})")


if __name__ == "__main__":
    main()
