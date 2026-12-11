# Pet Care Competitor & Trend Monitor (India)

A free, public-data-only dashboard for marketing executives. No company data is used.

**What it shows:** a one-page brief (threats, opportunities, one suggested action), competitor activity scores, price and promo changes, a filtered news feed, and a Google Trends comparison link.

## Set up (10 minutes)

1. Create a new GitHub repo and upload all these files, keeping the folder structure.
2. Edit `config.json`: your category, region, your brand, and 3 to 5 competitors.
3. Turn on hosting: **Settings > Pages > Deploy from branch > main / root**.
4. Run the first update: **Actions > Update monitor data > Run workflow** (you may need to enable Actions first). It also runs every Monday morning.
5. Open `https://<your-username>.github.io/<repo-name>/`.

The site already shows curated pet care data. The first run adds live news, and replaces the hand-written brief with a rules-based or AI one.

## Curated stories

`data/manual_news.json` holds hand-picked stories from public sources (the starting set was researched on 11 Dec 2026). They are always kept, whatever their age. Add your own entries in the same format: date, source, title, url, optional tags.

## Prices

Public prices can't be fetched reliably, so add them by hand in `data/prices.csv` (the starter rows are a single Netmeds listing snapshot, so no price changes show yet) (one row per product per check). The dashboard compares the latest two rows for each product.

## Optional: AI-written brief

Without a key, the brief is built from simple keyword rules at zero cost. For a sharper brief, add a repo secret named `ANTHROPIC_API_KEY` (**Settings > Secrets and variables > Actions**). One weekly run costs a few cents. Only public headlines and your price rows are sent. Check your company policy on that first.

## Run locally

```
python fetch_data.py          # live data
python fetch_data.py --offline # curated stories only, no network
python fetch_data.py --demo   # sample data
python -m http.server         # then open http://localhost:8000
```

## Notes

- Data comes from Google News RSS headlines. Headlines only; follow the links for the full stories.
- Topic tags (launch, price, promotion and so on) are keyword matches, so treat them as a first filter, not a verdict.
- Put the repo and Pages site under your own account, and keep the repo private if your plan allows Pages on private repos.
