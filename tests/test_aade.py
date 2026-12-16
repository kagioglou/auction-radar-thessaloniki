"""Tests for the AADE auctions parser.

The fixture is an excerpt of the live AADE page of 16/12/2026 (texts and links
copied from the page), so these tests check the parser on real notices.
"""
import pathlib
import unittest
from unittest import mock

import scraper

FIXTURE = pathlib.Path(__file__).resolve().parent / "fixtures" / "aade_dimoprasies_2026-12-16_excerpt.html"


class AadeParserTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = scraper.parse_aade(FIXTURE.read_text(encoding="utf-8"))
        cls.by_no = {r["auction_no"]: r for r in cls.records}

    def test_all_notices_found(self):
        self.assertEqual(len(self.records), 5)
        self.assertEqual(set(self.by_no), {None, "4241", "4240", "4239", "4238"})

    def test_dates_from_official_headings(self):
        self.assertEqual(self.by_no["4239"]["auction_date"], "2026-12-17")
        kastoria = self.by_no[None]
        self.assertEqual(kastoria["auction_date"], "2026-12-22")
        self.assertEqual(kastoria["authority"], "Δημοπρασία Τελωνείου Καστοριάς")

    def test_categories(self):
        self.assertEqual(self.by_no["4238"]["category"], "Οχήματα κυκλοφορίας")
        self.assertEqual(self.by_no["4240"]["category"], "Οχήματα κυκλοφορίας")  # description on the documents line
        otkz = self.by_no["4241"]
        self.assertEqual(otkz["category"], "Διάλυση / ΟΤΚΖ")
        for flag in ("Φορτηγά", "Δίκυκλα", "Τέλους κύκλου ζωής"):
            self.assertIn(flag, otkz["flags"])
        self.assertEqual(self.by_no[None]["category"], "Υλικά / λοιπά")

    def test_real_document_links_kept(self):
        docs = self.by_no["4239"]["documents"]
        self.assertEqual([d["kind"] for d in docs], ["Ανακοίνωση", "Διακήρυξη", "Στοιχεία οχημάτων"])
        for d in docs:
            self.assertTrue(d["url"].startswith("https://www.aade.gr/sites/default/files/dimoprasies/2026-12/"))
            self.assertEqual(d["format"], "PDF")
        # The main link of a notice is its declaration.
        self.assertIn("4239", self.by_no["4239"]["url"].replace("%20", " "))
        self.assertIn("Φωτογραφικό υλικό", [d["kind"] for d in self.by_no["4238"]["documents"]])

    def test_sidebar_links_not_attached(self):
        for r in self.records:
            for d in r["documents"]:
                self.assertNotIn("Odigies", d["url"])
                self.assertNotIn("fek", d["url"].lower())

    def test_no_invented_values(self):
        for r in self.records:
            self.assertIsNone(r["price"])
            self.assertIsNone(r["sqm"])
            self.assertEqual(r["source"], "AADE")

    def test_keys_stable(self):
        again = scraper.parse_aade(FIXTURE.read_text(encoding="utf-8"))
        self.assertEqual([r["key"] for r in again], [r["key"] for r in self.records])
        self.assertEqual(len({r["key"] for r in self.records}), 5)

    def test_layout_change_is_an_error(self):
        with self.assertRaises(RuntimeError):
            scraper.parse_aade("<html><body><main><p>Σελίδα χωρίς δημοπρασίες</p></main></body></html>")

    def test_browser_saved_copy(self):
        """A page saved with Ctrl+S after the accessibility widget ran."""
        html = FIXTURE.read_text(encoding="utf-8").replace(">Διακήρυξη</a>", ">Διακήρυξη - ανοίγει σε νέα καρτέλα</a>")
        records = scraper.parse_aade(html)
        self.assertEqual(len(records), 5)
        self.assertTrue(all(d["label"] != "Διακήρυξη - ανοίγει σε νέα καρτέλα" for r in records for d in r["documents"]))
        self.assertEqual([r["key"] for r in records], [r["key"] for r in self.records])

    def test_excel_document_detected(self):
        doc = scraper.aade_doc("Στοιχεία Οχημάτων", "https://www.aade.gr/sites/default/files/x/4239.xlsx")
        self.assertEqual((doc["kind"], doc["format"]), ("Στοιχεία οχημάτων", "Excel"))

    def test_blocked_live_page_uses_uploaded_copy_any_name(self):
        import tempfile, shutil
        with tempfile.TemporaryDirectory() as tmp:
            tmp = pathlib.Path(tmp)
            shutil.copy(FIXTURE, tmp / "Δημοπρασίες _ ΑΑΔΕ.html")
            with mock.patch.object(scraper, "get", side_effect=RuntimeError("403 Client Error: Forbidden")), \
                 mock.patch.object(scraper, "DATA", tmp):
                records = scraper.scrape_aade(None)
            self.assertEqual(len(records), 5)
            self.assertIn("403", scraper.AADE_NOTE[0])
            self.assertEqual([p.name for p in tmp.glob("*.html")], ["aade_manual.html"])

    def test_postponement_flag(self):
        html = FIXTURE.read_text(encoding="utf-8").replace(
            ">Διακήρυξη</a>\n      <a href=\"/sites/default/files/dimoprasies/2026-12/4241.",
            ">Διακήρυξη</a>\n      <a href=\"/sites/default/files/dimoprasies/2026-12/anavoli_4241.pdf\">Αναβολή Δημοπρασίας</a>\n      <a href=\"/sites/default/files/dimoprasies/2026-12/4241.", 1)
        rec = next(r for r in scraper.parse_aade(html) if r["auction_no"] == "4241")
        self.assertIn("Αναβολή", rec["flags"])
        self.assertIn("Αναβολή", [d["kind"] for d in rec["documents"]])

    def test_blocked_live_page_without_copy_fails_clearly(self):
        with mock.patch.object(scraper, "get", side_effect=RuntimeError("403 Client Error: Forbidden")), \
             mock.patch.object(scraper, "DATA", pathlib.Path("/nonexistent")):
            with self.assertRaises(RuntimeError) as ctx:
                scraper.scrape_aade(None)
        self.assertIn("aade_manual.html", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
