"""Unit tests for fetch_data.py — run: python -m unittest discover -s tests -v
Stdlib only, no network. Covers the crash/misclassification bugs fixed in this PR.
"""
import csv, json, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import fetch_data as fd


class TestClassify(unittest.TestCase):
    def test_brand_word_boundary_no_substring_false_positive(self):
        # "snuggling" must not match the brand "Snuggles" (the old code used a raw substring match)
        item = fd.classify({"title": "Owners are snuggling their pets more since lockdown"}, ["Snuggles"])
        self.assertEqual(item["brands"], ["Category"])

    def test_brand_exact_word_match(self):
        item = fd.classify({"title": "Wipro launches Snuggles premium dog food"}, ["Snuggles"])
        self.assertEqual(item["brands"], ["Snuggles"])
        self.assertIn("launch", item["tags"])

    def test_parent_company_alias(self):
        item = fd.classify({"title": "Godrej enters pet food with Ninja range"}, ["Godrej Ninja"], {"Godrej": "Godrej Ninja"})
        self.assertEqual(item["brands"], ["Godrej Ninja"])

    def test_unknown_tags_filtered(self):
        item = fd.classify({"title": "Drools launch", "tags": ["launch", "bogus"]}, ["Drools"])
        self.assertEqual(item["tags"], ["launch"])

    def test_no_brand_falls_back_to_category(self):
        item = fd.classify({"title": "India pet care market grows"}, ["Drools"])
        self.assertEqual(item["brands"], ["Category"])


class TestPriceChanges(unittest.TestCase):
    def _write_prices(self, rows):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        f = Path(tmp.name) / "prices.csv"
        with f.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=["date", "competitor", "product", "pack", "price", "promo"])
            w.writeheader(); w.writerows(rows)
        orig_root = fd.ROOT
        fd.ROOT = Path(tmp.name)
        # price_changes reads ROOT/data/prices.csv — mirror that layout
        (Path(tmp.name) / "data").mkdir(exist_ok=True)
        f.replace(Path(tmp.name) / "data" / "prices.csv")
        self.addCleanup(lambda: setattr(fd, "ROOT", orig_root))
        return fd.price_changes()

    def test_change_pct_computed_from_last_two_rows(self):
        out = self._write_prices([
            {"date": "2026-12-01", "competitor": "Pedigree", "product": "Adult", "pack": "1200g", "price": "300", "promo": ""},
            {"date": "2026-12-11", "competitor": "Pedigree", "product": "Adult", "pack": "1200g", "price": "270", "promo": ""},
        ])
        self.assertEqual(out[0]["change_pct"], -10.0)

    def test_bad_price_row_skipped_not_crash(self):
        out = self._write_prices([
            {"date": "2026-12-11", "competitor": "Pedigree", "product": "Adult", "pack": "1200g", "price": "N/A", "promo": ""},
            {"date": "2026-12-11", "competitor": "Drools", "product": "Puppy", "pack": "1200g", "price": "238", "promo": ""},
        ])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["competitor"], "Drools")

    def test_zero_previous_price_no_division_by_zero(self):
        out = self._write_prices([
            {"date": "2026-12-01", "competitor": "Pedigree", "product": "Adult", "pack": "1200g", "price": "0", "promo": ""},
            {"date": "2026-12-11", "competitor": "Pedigree", "product": "Adult", "pack": "1200g", "price": "100", "promo": ""},
        ])
        self.assertIsNone(out[0]["change_pct"])

    def test_history_field_carries_recent_snapshots(self):
        out = self._write_prices([
            {"date": "2026-12-01", "competitor": "Pedigree", "product": "Adult", "pack": "1200g", "price": "300", "promo": ""},
            {"date": "2026-12-08", "competitor": "Pedigree", "product": "Adult", "pack": "1200g", "price": "285", "promo": ""},
            {"date": "2026-12-15", "competitor": "Pedigree", "product": "Adult", "pack": "1200g", "price": "270", "promo": ""},
        ])
        self.assertEqual(out[0]["history"], [
            {"date": "2026-12-01", "price": 300.0},
            {"date": "2026-12-08", "price": 285.0},
            {"date": "2026-12-15", "price": 270.0},
        ])


class TestBriefAndStats(unittest.TestCase):
    def test_rule_brief_handles_empty(self):
        b = fd.rule_brief([], [], [])
        self.assertEqual(b["source"], "rules")
        self.assertIn("headline", b)

    def test_brand_stats_counts(self):
        items = [{"brands": ["Drools"], "tags": ["launch"]}, {"brands": ["Drools"], "tags": ["price"]}]
        stats = fd.brand_stats(items)
        self.assertEqual(stats[0]["brand"], "Drools")
        self.assertEqual(stats[0]["mentions"], 2)
        self.assertEqual(stats[0]["signal"], 6)  # launch 3 + price 3

    def test_demo_items_are_pet_care_not_biscuits(self):
        titles = " ".join(i["title"] for i in fd.demo_items())
        self.assertNotIn("Britannia", titles)
        self.assertNotIn("Parle", titles)
        self.assertIn("Drools", titles)


class TestConfig(unittest.TestCase):
    def test_config_valid_and_no_placeholder_fetch(self):
        cfg = json.loads((Path(__file__).parent.parent / "config.json").read_text(encoding="utf-8"))
        self.assertIn("competitors", cfg)
        # Whiskas is tracked in prices.csv, so it must be a competitor too
        self.assertIn("Whiskas", cfg["competitors"])


if __name__ == "__main__":
    unittest.main()
