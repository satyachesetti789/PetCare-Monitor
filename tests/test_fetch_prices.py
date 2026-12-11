"""Unit tests for fetch_prices.py — run: python -m unittest discover -s tests -v
Stdlib only, no network. Covers PA-API parsing, CSV merge, and the no-key fallback.
"""
import csv, json, tempfile, unittest
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).parent.parent))
import fetch_prices as fp


SAMPLE_PA_PAYLOAD = {
    "SearchResult": {"Items": [
        {"ItemInfo": {"Title": {"DisplayValue": "Drools Chicken and Egg Adult Dog Food 10 kg"},
                      "ByLineInfo": {"Brand": {"DisplayValue": "Drools"}}},
         "DetailPageURL": "https://www.amazon.in/dp/X1",
         "Offers": {"Listings": [{"Price": {"Amount": 870.0},
                                  "SavingBasis": {"Amount": 1099.0}}]}},
        {"ItemInfo": {"Title": {"DisplayValue": "Pedigree Adult Meat & Rice 10 kg"},
                      "ByLineInfo": {"Brand": {"DisplayValue": "Pedigree"}}},
         "DetailPageURL": "https://www.amazon.in/dp/X2",
         "Offers": {"Listings": [{"Price": {"Amount": 799.0, "Savings": {"Percentage": 20}}}]}},
        {"ItemInfo": {"Title": {"DisplayValue": "No Offer Item"}},
         "Offers": {"Listings": []}},
    ]}
}


class TestParsing(unittest.TestCase):
    def test_items_to_rows_promo_from_saving_basis(self):
        rows = fp.items_to_rows(SAMPLE_PA_PAYLOAD, "")
        drools = [r for r in rows if r["brand"] == "Drools"][0]
        self.assertEqual(drools["price"], 870.0)
        self.assertEqual(drools["promo_pct"], round((1099 - 870) / 1099 * 100))  # ~21%
        self.assertEqual(drools["platform"], "Amazon")
        self.assertTrue(drools["live"])

    def test_items_to_rows_promo_from_savings_percentage(self):
        rows = fp.items_to_rows(SAMPLE_PA_PAYLOAD, "")
        ped = [r for r in rows if r["brand"] == "Pedigree"][0]
        self.assertEqual(ped["promo_pct"], 20)

    def test_items_without_offers_skipped(self):
        rows = fp.items_to_rows(SAMPLE_PA_PAYLOAD, "")
        self.assertEqual(len(rows), 2)  # the "No Offer Item" is dropped


class TestMatchKey(unittest.TestCase):
    def test_pack_normalised(self):
        self.assertEqual(fp.norm_pack("Chicken & Egg Adult Dog Food, 10 kg"), "10kg")
        self.assertEqual(fp.norm_pack("No pack here"), "")

    def test_keys_join_across_platforms_by_brand_pack_signature(self):
        k1 = fp.match_key("Drools", "Chicken & Egg Adult Dog Food", "10kg")
        # Amazon title differs ("and" vs "&") but signature should still align
        k2 = fp.match_key("Drools", "Drools Chicken and Egg Adult Dog Food 10 kg", "10 kg")
        self.assertEqual(k1, k2)


class TestCsvMerge(unittest.TestCase):
    def _build(self, amazon_rows):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        d = Path(tmp.name) / "data"; d.mkdir()
        csvp = d / "platforms.csv"
        with csvp.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=["brand","product","pack","platform","price","mrp","promo_pct","date","url"])
            w.writeheader()
            w.writerow(dict(brand="Drools",product="Chicken & Egg Adult Dog Food",pack="10kg",platform="Flipkart",price="879",mrp="1099",promo_pct="20",date="2026-12-11",url="x"))
            w.writerow(dict(brand="Drools",product="Chicken & Egg Adult Dog Food",pack="10kg",platform="Amazon",price="999",mrp="1099",promo_pct="9",date="2026-12-11",url="x"))
        # patch ROOT + fetch_amazon_rows
        orig_root = fp.ROOT; fp.ROOT = Path(tmp.name)
        self.addCleanup(lambda: setattr(fp, "ROOT", orig_root))
        orig_fa = fp.fetch_amazon_rows; fp.fetch_amazon_rows = lambda: (amazon_rows, "live" if amazon_rows else "none")
        try:
            fp.main()
        finally:
            fp.fetch_amazon_rows = orig_fa
        return json.loads((d / "platforms.json").read_text(encoding="utf-8"))

    def test_live_amazon_overrides_csv_amazon(self):
        out = self._build([{"brand":"Drools","product":"Drools Chicken and Egg Adult Dog Food 10 kg","pack":"10kg",
                            "platform":"Amazon","price":870.0,"mrp":1099.0,"promo_pct":21,"url":"live","live":True}])
        drools = [r for r in out["rows"] if r["brand"]=="Drools" and r["platform"]=="Amazon"]
        self.assertEqual(len(drools), 1)
        self.assertEqual(drools[0]["price"], 870.0)   # overridden by live
        self.assertTrue(drools[0]["live"])

    def test_no_amazon_keys_passes_through_csv(self):
        out = self._build([])
        self.assertEqual(out["source"]["amazon"], "none")
        self.assertEqual(len(out["rows"]), 2)
        self.assertIn("Amazon", out["platforms"])


if __name__ == "__main__":
    unittest.main()
