# Pet Care Competitor & Trend Monitor (India)

A free, public-data-only dashboard for marketing executives. No company data is used.

**Live site:** https://satyachesetti789.github.io/PetCare-Monitor/

**What it shows:** a one-page brief (threats, opportunities, one suggested action), competitor activity scores, price and promo changes, a filtered news feed, and a Google Trends comparison link.

## How live data flows (no API key needed)

```
Google News RSS (free, keyless) ──► fetch_data.py ──► data/data.json ──► index.html (GitHub Pages)
                                      ▲
                    GitHub Actions: .github/workflows/update.yml (daily 08:00 IST + manual run)
```

- **News API:** Google News RSS (`news.google.com/rss/search`). No signup, no key, no cost. `fetch_data.py` queries each competitor + topic in `config.json` for the last `days_back` days.
- **Prices:** cannot be fetched reliably (retailers block scraping), so they are manual — add rows to `data/prices.csv` (see below). The dashboard compares the latest two rows per product.
- **AI brief (optional):** only if you add an `ANTHROPIC_API_KEY` repo secret. Without it, a free rules-based brief is used. Only public headlines + your price rows are sent. Check your company policy first.

## Folder structure (must match exactly)

```
index.html                  # dashboard (served by GitHub Pages from main /)
config.json                 # category, region, your brand, competitors, topics
fetch_data.py               # builds data/data.json (stdlib only, no pip installs)
data/
  data.json                 # generated — do not edit by hand
  manual_news.json          # hand-picked stories, always kept
  prices.csv                # hand-entered prices, one row per product per check
.github/workflows/update.yml # daily update automation
tests/test_fetch_data.py    # unit tests: python -m unittest discover -s tests -v
```

> If files are uploaded flat (no `data/` folder, workflow not under `.github/workflows/`), the site shows "Could not load data/data.json" and the automation never runs. That was the original bug in this repo — now fixed.

## Set up / fix your instance

1. Edit `config.json`: set `our_brand` to your real brand name (it ships as `YourBrand` placeholder — the code skips fetching it until you change it), and confirm the 3–10 `competitors`. `brand_aliases` maps parent companies (Godrej/Wipro/Reliance) to product brands.
2. Hosting is already on: **Settings > Pages > Deploy from branch > main / root**.
3. Run the first update: **Actions > Update monitor data > Run workflow**. It then runs daily at 08:00 IST. If every news fetch fails, the run fails loudly and keeps the previous good `data/data.json` instead of overwriting it with stale data.
4. Open the live site above. If it says "Could not load data/data.json", check Actions for a failed run and the folder structure above.

## Curated stories

`data/manual_news.json` holds hand-picked stories from public sources. They are always kept, whatever their age. Add entries in the same format: `date` (YYYY-MM-DD), `source`, `title`, `url`, optional `tags` (launch, price, promotion, expansion, risk, funding, growth).

## Prices

Add one row per product per check to `data/prices.csv`:

```csv
date,competitor,product,pack,price,promo
2026-12-11,Pedigree,Adult Meat & Rice,1200g,295.80,Netmeds listing
2026-12-18,Pedigree,Adult Meat & Rice,1200g,279.00,Netmeds listing
```

The second row is what makes a price change appear (the starter file has only one snapshot, so everything shows as "new"). Bad rows (non-numeric price, missing fields) are skipped with a warning, not a crash.

## Optional: AI-written brief

Add a repo secret named `ANTHROPIC_API_KEY` (**Settings > Secrets and variables > Actions**). One daily run costs a few cents. The model name can be overridden with an `ANTHROPIC_MODEL` secret. AI output is validated — invented URLs are dropped and malformed output falls back to the rules brief.

## Run locally

```
python fetch_data.py           # live data (needs internet)
python fetch_data.py --offline # curated stories only, no network
python fetch_data.py --demo    # sample pet-care data, no network
python -m unittest discover -s tests -v
python -m http.server          # then open http://localhost:8000 (file:// will not work — fetch() needs http)
```

## Notes

- Data comes from Google News RSS headlines. Headlines only; follow the links for the full stories.
- Topic tags (launch, price, promotion and so on) are keyword matches, so treat them as a first filter, not a verdict.
- Put the repo and Pages site under your own account, and keep the repo private if your plan allows Pages on private repos.
