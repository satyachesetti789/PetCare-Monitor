#!/usr/bin/env python3
"""Builds data/data.json from public Google News RSS + your manual data/prices.csv.
Usage: python fetch_data.py          (live)
       python fetch_data.py --demo   (sample data, no network)
       python fetch_data.py --offline (only data/manual_news.json, no network)
Add your own stories to data/manual_news.json; they are always kept.
Optional: set ANTHROPIC_API_KEY to get an AI-written brief; otherwise a rule-based brief is used.
No API key is needed for live news: Google News RSS is free and keyless.
"""
import csv, json, os, re, sys, time, urllib.parse, urllib.request, xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).parent
try:
    CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
except FileNotFoundError:
    sys.exit("config.json not found next to fetch_data.py")
except json.JSONDecodeError as e:
    sys.exit(f"config.json is not valid JSON: {e}")
NOW = datetime.now(timezone.utc)
OFFLINE = "--offline" in sys.argv   # skip the network, use manual_news.json only
PLACEHOLDER_BRANDS = {"yourbrand"}  # config placeholder: never fetch/search for it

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

def _brand_pattern(brand):
    # Word-boundary match so "Snuggles" doesn't match "snuggles up to" and
    # "Purina" doesn't match inside another word. Multi-word brands match as a phrase.
    return re.compile(r"\b" + re.escape(brand) + r"\b", re.I)

def fetch_news(query, retries=1):
    loc = CFG.get("news_locale", {"hl": "en-IN", "gl": "IN", "ceid": "IN:en"})
    q = f'{query} when:{CFG.get("days_back", 30)}d'
    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode({"q": q, **loc})
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers={"User-Agent": "PetCare-Monitor/1.0 (+https://github.com/satyachesetti789/PetCare-Monitor)"})
        try:
            root = ET.fromstring(urllib.request.urlopen(req, timeout=15).read())
            return out_items(root)
        except Exception as e:
            if attempt < retries:
                time.sleep(1.5)
            else:
                print(f"  ! failed '{query}': {e}", file=sys.stderr)
    return []

def out_items(root):
    out = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        if not title:
            continue
        src = it.findtext("source") or ""
        if " - " in title: title = title.rsplit(" - ", 1)[0]
        try: dt = parsedate_to_datetime(it.findtext("pubDate")).astimezone(timezone.utc)
        except Exception: continue
        out.append({"title": title, "url": it.findtext("link"), "source": src, "date": dt.isoformat()})
    return out

def demo_items():
    d = lambda n: (NOW - timedelta(days=n)).isoformat()
    rows = [
        ("DEMO: Drools unveils new puppy food range in southern markets", "Demo Wire", 1),
        ("DEMO: Pedigree runs extra-pack offer on Adult Meat & Rice across general trade", "Demo Wire", 2),
        ("DEMO: Royal Canin price cut on Maxi Adult as discount war heats up", "Demo Wire", 3),
        ("DEMO: Purina ad campaign targets first-time pet owners with new ambassador", "Demo Wire", 4),
        ("DEMO: Heads Up For Tails invests in new warehouse to expand capacity", "Demo Wire", 6),
        ("DEMO: Palm oil shortage may push pet food makers to raise price", "Demo Wire", 7),
        ("DEMO: FSSAI probe on labelling hits a packaged pet food maker", "Demo Wire", 9),
        ("DEMO: Drools reports record growth in rural distribution", "Demo Wire", 11),
    ]
    return [{"title": t, "url": "https://example.com", "source": s, "date": d(n)} for t, s, n in rows]

def classify(item, brands, aliases=None):
    title = item.get("title", "")
    if "tags" not in item:
        item["tags"] = [t for t, p in PATTERNS.items() if p.search(title)]
    # Only keep known tags (protects against bad manual_news.json entries).
    item["tags"] = [t for t in item["tags"] if t in TAGS]
    matched = [b for b in brands if _brand_pattern(b).search(title)]
    # Parent-company aliases, e.g. a headline saying "Godrej" should count for "Godrej Ninja".
    for alias, brand in (aliases or {}).items():
        if brand not in matched and _brand_pattern(alias).search(title):
            matched.append(brand)
    item["brands"] = matched or ["Category"]
    return item

def _parse_date(s):
    try:
        dt = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None

def collect(demo):
    competitors = [c for c in CFG.get("competitors", []) if c.lower() not in PLACEHOLDER_BRANDS]
    our_brand = CFG.get("our_brand", "")
    brands = competitors + ([our_brand] if our_brand and our_brand.lower() not in PLACEHOLDER_BRANDS else [])
    aliases = CFG.get("brand_aliases", {})
    raw = demo_items() if demo else []
    fetch_failed_all = False
    if not demo and not OFFLINE:
        cat = CFG.get("category", "pet care")
        reg = CFG.get("region", "India")
        queries = [f'"{c}" {cat}' for c in brands] + [
            (t if cat in t.lower() else f"{cat} {t}") + f" {reg}" for t in CFG.get("topics", [])
        ]
        fetched = []
        for q in queries:
            print("fetching", q); fetched += fetch_news(q)
        raw = fetched
        # Fail-safe: if every live query failed, do not overwrite good data with
        # curated-only data. Exit non-zero so the GitHub Action fails loudly
        # instead of committing a stale dashboard.
        if queries and not fetched:
            fetch_failed_all = True
    cutoff = NOW - timedelta(days=CFG.get("days_back", 30))
    mf = ROOT / "data" / "manual_news.json"   # hand-curated items, kept regardless of age
    try:
        manual_raw = json.loads(mf.read_text(encoding="utf-8")) if mf.exists() else []
    except json.JSONDecodeError as e:
        print(f"  ! manual_news.json is invalid JSON, ignoring it: {e}", file=sys.stderr); manual_raw = []
    manual = []
    for m in manual_raw:
        if not isinstance(m, dict) or not m.get("title"):
            continue
        manual.append(dict(m, curated=True))
    seen, items = set(), []
    for it in manual + raw:
        if not it.get("title") or not it.get("date"):
            continue
        dt = _parse_date(it["date"])
        if dt is None:
            continue
        key = re.sub(r"\W+", "", it["title"].lower())[:80]
        if key in seen or (not it.get("curated") and dt < cutoff): continue
        seen.add(key); items.append(classify(it, brands, aliases))
    items = sorted(items, key=lambda x: x["date"], reverse=True)
    return items, fetch_failed_all

def brand_stats(items):
    stats = {}
    for it in items:
        for b in it["brands"]:
            s = stats.setdefault(b, {"brand": b, "mentions": 0, "signal": 0, **{t: 0 for t in TAGS}})
            s["mentions"] += 1
            for t in it["tags"]:
                if t in s:
                    s[t] += 1; s["signal"] += WEIGHT[t]
    return sorted(stats.values(), key=lambda s: -s["signal"])

def price_changes():
    f = ROOT / "data" / "prices.csv"
    if not f.exists(): return []
    groups = {}
    try:
        with f.open(encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            for r in reader:
                try:
                    comp = (r.get("competitor") or "").strip()
                    prod = (r.get("product") or "").strip()
                    pack = (r.get("pack") or "").strip()
                    date = (r.get("date") or "").strip()
                    price = float(str(r.get("price", "")).replace(",", "").strip())
                except (ValueError, AttributeError):
                    print(f"  ! skipping bad prices.csv row (bad price): {r}", file=sys.stderr); continue
                if not comp or not prod or not date:
                    print(f"  ! skipping prices.csv row (missing competitor/product/date): {r}", file=sys.stderr); continue
                groups.setdefault((comp, prod, pack), []).append(
                    {"date": date, "price": price, "promo": (r.get("promo") or "").strip()})
    except Exception as e:
        print(f"  ! could not read prices.csv: {e}", file=sys.stderr); return []
    out = []
    for (comp, prod, pack), rows in groups.items():
        rows.sort(key=lambda r: r["date"]); last = rows[-1]
        prev = rows[-2] if len(rows) > 1 else None
        p1 = last["price"]; p0 = prev["price"] if prev else None
        change = round((p1 - p0) / p0 * 100, 1) if p0 else None  # p0==0 -> None, no ZeroDivisionError
        # Keep a short price history so the dashboard can draw a sparkline as
        # snapshots accumulate; the latest point is last.
        history = [{"date": r["date"], "price": r["price"]} for r in rows[-8:]]
        out.append({"competitor": comp, "product": prod, "pack": pack, "date": last["date"],
                    "price": p1, "previous": p0, "change_pct": change,
                    "promo": last.get("promo", ""), "history": history})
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
    payload = {"category": CFG.get("category"), "region": CFG.get("region"), "our_brand": CFG.get("our_brand"),
               "brand_signals": stats[:6], "price_changes": prices[:8],
               "news": [{"t": i["title"], "u": i["url"], "tags": i["tags"], "brands": i["brands"]} for i in items[:40]]}
    prompt = ("You advise FMCG marketing executives. Using ONLY this public data, return JSON only: "
              '{"headline": str, "threats": [{"text": str, "url": str}], "opportunities": [{"text": str, "url": str}], "action": str}. '
              "Max 3 threats, 3 opportunities, one action. Plain language, no hype, cite the url from the data. Do not invent facts.\n" + json.dumps(payload))
    body = json.dumps({"model": os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-4-6"), "max_tokens": 1000, "messages": [{"role": "user", "content": prompt}]}).encode()
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", body,
        {"content-type": "application/json", "x-api-key": key, "anthropic-version": "2023-06-01"})
    try:
        txt = json.loads(urllib.request.urlopen(req, timeout=60).read())["content"][0]["text"]
        brief = json.loads(re.sub(r"```json|```", "", txt).strip())
        # Validate shape and that URLs come from the fetched data (no hallucinated links).
        if not isinstance(brief.get("headline"), str) or not isinstance(brief.get("action"), str):
            raise ValueError("AI brief missing headline/action")
        known_urls = {i["url"] for i in items if i.get("url")}
        for section in ("threats", "opportunities"):
            entries = brief.get(section)
            if not isinstance(entries, list):
                raise ValueError(f"AI brief missing {section}")
            for e in entries:
                if not isinstance(e, dict) or not isinstance(e.get("text"), str):
                    raise ValueError(f"AI brief bad entry in {section}")
                if e.get("url") and e["url"] not in known_urls:
                    e["url"] = ""  # drop invented URL, keep the text
        brief["source"] = "ai"; return brief
    except Exception as e:
        print("AI brief failed, using rules:", e, file=sys.stderr); return None

def main():
    demo = "--demo" in sys.argv
    items, fetch_failed_all = collect(demo)
    if fetch_failed_all:
        sys.exit("All live news fetches failed; keeping existing data/data.json unchanged. "
                 "Check network / Google News RSS availability and re-run.")
    stats = brand_stats(items); prices = price_changes()
    brief = (None if demo or OFFLINE else ai_brief(items, stats, prices)) or rule_brief(items, stats, prices)
    out = {"generated": NOW.isoformat(), "demo": demo, "config": {k: CFG.get(k) for k in ("category", "region", "our_brand", "competitors", "trends_geo", "days_back")},
           "brief": brief, "brands": stats, "prices": prices, "items": items}
    data_dir = ROOT / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "data.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"wrote data/data.json: {len(items)} items")

if __name__ == "__main__": main()
