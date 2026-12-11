#!/usr/bin/env python3
"""Builds data/data.json from public Google News RSS + your manual data/prices.csv.
Usage: python fetch_data.py          (live)
       python fetch_data.py --demo   (sample data, no network)
       python fetch_data.py --offline (only data/manual_news.json, no network)
Add your own stories to data/manual_news.json; they are always kept.
Optional: set ANTHROPIC_API_KEY to get an AI-written brief; otherwise a rule-based brief is used."""
import csv, json, os, re, sys, urllib.parse, urllib.request, xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).parent
CFG = json.loads((ROOT / "config.json").read_text())
NOW = datetime.now(timezone.utc)
OFFLINE = "--offline" in sys.argv   # skip the network, use manual_news.json only

TAGS = {
    "launch": ["launch", "unveil", "introduc", "new variant", "rolls out", "debut"],
    "price": ["price hike", "price cut", "price increase", "raises price", "hikes price", "mrp", "price war", "costlier", "cheaper"],
    "promotion": ["offer", "discount", "promo", "campaign", "advert", "ad film", "ambassador", "sponsor", "free"],
    "expansion": ["expan", "plant", "factory", "capacity", "invest", "acqui", "distribution", "enters"],
    "risk": ["warehouse fire", "inventory loss", "recall", "ban", "fssai", "penalty", "lawsuit", "complaint", "shortage", "strike", "fine", "probe", "decline", "falls", "drops"],
    "funding": ["raise", "funding", "series", "stake", "valuation", "unicorn"],
    "growth": ["growth", "record", "surge", "rises", "market share", "profit", "gains", "jumps"],
}
WEIGHT = {"launch": 3, "price": 3, "promotion": 2, "expansion": 2, "funding": 2, "risk": 1, "growth": 1}
PATTERNS = {t: re.compile(r"\b(" + "|".join(map(re.escape, k)) + ")", re.I) for t, k in TAGS.items()}

def fetch_news(query):
    loc = CFG["news_locale"]
    q = f'{query} when:{CFG["days_back"]}d'
    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode({"q": q, **loc})
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 fmcg-monitor"})
    try:
        root = ET.fromstring(urllib.request.urlopen(req, timeout=20).read())
    except Exception as e:
        print(f"  ! failed '{query}': {e}", file=sys.stderr); return []
    out = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        src = it.findtext("source") or ""
        if " - " in title: title = title.rsplit(" - ", 1)[0]
        try: dt = parsedate_to_datetime(it.findtext("pubDate")).astimezone(timezone.utc)
        except Exception: continue
        out.append({"title": title, "url": it.findtext("link"), "source": src, "date": dt.isoformat()})
    return out

def demo_items():
    d = lambda n: (NOW - timedelta(days=n)).isoformat()
    rows = [
        ("DEMO: Britannia unveils new millet cookie range in southern markets", "Demo Wire", 1),
        ("DEMO: Parle runs extra-pack offer on Parle-G across general trade", "Demo Wire", 2),
        ("DEMO: Sunfeast price cut on Dark Fantasy as discount war heats up", "Demo Wire", 3),
        ("DEMO: Oreo ad campaign targets Gen Z with new ambassador", "Demo Wire", 4),
        ("DEMO: Britannia invests in new plant to expand capacity", "Demo Wire", 6),
        ("DEMO: Palm oil shortage may push biscuit makers to raise price", "Demo Wire", 7),
        ("DEMO: FSSAI probe on labelling hits a packaged snacks maker", "Demo Wire", 9),
        ("DEMO: Parle reports record growth in rural distribution", "Demo Wire", 11),
    ]
    return [{"title": t, "url": "https://example.com", "source": s, "date": d(n)} for t, s, n in rows]

def classify(item, brands):
    low = item["title"]
    if "tags" not in item:
        item["tags"] = [t for t, p in PATTERNS.items() if p.search(low)]
    item["brands"] = [b for b in brands if b.lower() in low.lower()] or ["Category"]
    return item

def collect(demo):
    brands = CFG["competitors"] + [CFG["our_brand"]]
    raw = demo_items() if demo else []
    if not demo and not OFFLINE:
        cat = CFG["category"]
        for c in CFG["competitors"] + [CFG["our_brand"]]:
            print("fetching", c); raw += fetch_news(f'"{c}" {cat}')
        for t in CFG["topics"]:
            print("fetching topic", t); raw += fetch_news(f"{cat} {t} {CFG['region']}")
    cutoff = NOW - timedelta(days=CFG["days_back"])
    mf = ROOT / "data" / "manual_news.json"   # hand-curated items, kept regardless of age
    manual = [dict(m, curated=True) for m in json.loads(mf.read_text(encoding="utf-8"))] if mf.exists() else []
    seen, items = set(), []
    for it in manual + raw:
        key = re.sub(r"\W+", "", it["title"].lower())[:80]
        if key in seen or (not it.get("curated") and datetime.fromisoformat(it["date"]) < cutoff): continue
        seen.add(key); items.append(classify(it, brands))
    return sorted(items, key=lambda x: x["date"], reverse=True)

def brand_stats(items):
    stats = {}
    for it in items:
        for b in it["brands"]:
            s = stats.setdefault(b, {"brand": b, "mentions": 0, "signal": 0, **{t: 0 for t in TAGS}})
            s["mentions"] += 1
            for t in it["tags"]:
                s[t] += 1; s["signal"] += WEIGHT[t]
    return sorted(stats.values(), key=lambda s: -s["signal"])

def price_changes():
    f = ROOT / "data" / "prices.csv"
    if not f.exists(): return []
    groups = {}
    for r in csv.DictReader(f.open(encoding="utf-8")):
        groups.setdefault((r["competitor"], r["product"], r["pack"]), []).append(r)
    out = []
    for (comp, prod, pack), rows in groups.items():
        rows.sort(key=lambda r: r["date"]); last = rows[-1]
        prev = rows[-2] if len(rows) > 1 else None
        p1 = float(last["price"]); p0 = float(prev["price"]) if prev else None
        out.append({"competitor": comp, "product": prod, "pack": pack, "date": last["date"],
                    "price": p1, "previous": p0, "change_pct": round((p1 - p0) / p0 * 100, 1) if p0 else None,
                    "promo": last.get("promo", "")})
    return sorted(out, key=lambda x: abs(x["change_pct"] or 0), reverse=True)

def rule_brief(items, stats, prices):
    pick = lambda tags, n: [i for i in items if set(i["tags"]) & set(tags)][:n]
    threats = [{"text": i["title"], "url": i["url"]} for i in pick(["launch", "price", "promotion", "expansion"], 3)]
    opps = [{"text": i["title"], "url": i["url"]} for i in pick(["risk"], 3)]
    for p in prices:
        if p["change_pct"] and p["change_pct"] <= -5:
            threats.append({"text": f'{p["competitor"]} cut {p["product"]} {p["pack"]} by {abs(p["change_pct"])}%', "url": ""})
        if p["change_pct"] and p["change_pct"] >= 5:
            opps.append({"text": f'{p["competitor"]} raised {p["product"]} {p["pack"]} by {p["change_pct"]}%: room to hold price', "url": ""})
    top = next((s for s in stats if s["brand"] != "Category"), None)
    head = f'{top["brand"]} is the most active competitor this period.' if top else "No major competitor activity found."
    return {"source": "rules", "headline": head, "threats": threats[:4], "opportunities": opps[:4],
            "action": f'Review {top["brand"]}\'s latest moves with the brand team and decide whether to respond this week.' if top else "Keep monitoring."}

def ai_brief(items, stats, prices):
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key: return None
    payload = {"category": CFG["category"], "region": CFG["region"], "our_brand": CFG["our_brand"],
               "brand_signals": stats[:6], "price_changes": prices[:8],
               "news": [{"t": i["title"], "u": i["url"], "tags": i["tags"], "brands": i["brands"]} for i in items[:40]]}
    prompt = ("You advise FMCG marketing executives. Using ONLY this public data, return JSON only: "
              '{"headline": str, "threats": [{"text": str, "url": str}], "opportunities": [{"text": str, "url": str}], "action": str}. '
              "Max 3 threats, 3 opportunities, one action. Plain language, no hype, cite the url from the data. Do not invent facts.\n" + json.dumps(payload))
    body = json.dumps({"model": "claude-sonnet-4-6", "max_tokens": 1000, "messages": [{"role": "user", "content": prompt}]}).encode()
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", body,
        {"content-type": "application/json", "x-api-key": key, "anthropic-version": "2023-06-01"})
    try:
        txt = json.loads(urllib.request.urlopen(req, timeout=60).read())["content"][0]["text"]
        brief = json.loads(re.sub(r"```json|```", "", txt).strip()); brief["source"] = "ai"; return brief
    except Exception as e:
        print("AI brief failed, using rules:", e, file=sys.stderr); return None

def main():
    demo = "--demo" in sys.argv
    items = collect(demo); stats = brand_stats(items); prices = price_changes()
    brief = (None if demo or OFFLINE else ai_brief(items, stats, prices)) or rule_brief(items, stats, prices)
    out = {"generated": NOW.isoformat(), "demo": demo, "config": {k: CFG[k] for k in ("category", "region", "our_brand", "competitors", "trends_geo", "days_back")},
           "brief": brief, "brands": stats, "prices": prices, "items": items}
    (ROOT / "data" / "data.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"wrote data/data.json: {len(items)} items")

if __name__ == "__main__": main()
