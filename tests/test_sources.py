"""Delfi card parsing and the failure behaviour of the merge step."""
import unittest
from unittest import mock

from bs4 import BeautifulSoup

import scraper

# Card markup as published by Delfi (whole card is the link); the first two
# cards are real listings of 16/12/2026. The Thessaloniki card is synthetic,
# because the pages checked that day had no Thessaloniki listing.
DELFI_PAGE = """
<main>
<a href="https://delfiproperties.gr/en/property/dp-gr05280-monokatoikia-150-tm-se-oikopedo-538-tm-giannitsa-pella">
 <div><span>Available</span><img><div><h6>€76,000 <small>reserved price</small></h6>
 <div><i></i> Gianitsa, Pella | Detached House</div><div>150 sqm</div></div></div></a>
<a href="https://delfiproperties.gr/en/property/dp-gr05271-diamerisma-105-tm-me-3-theseis-stathmefsis-apothiki-karditsa">
 <div><span>Available</span><div><h6>€128,000 reserved price</h6>
 <div>Karditsa, Karditsa | Apartment</div><div>3 Beds | 2 Baths | 105 sqm</div></div></div></a>
<a href="https://delfiproperties.gr/en/property/dp-gr09999-test-kalamaria">
 <div><span>Available</span><div><h6>€95,000 reserved price</h6>
 <div>Kalamaria, Thessaloniki | Apartment</div><div>2 Beds | 1 Baths | 72,50 sqm</div></div></div></a>
</main>"""


class DelfiTest(unittest.TestCase):
    def test_card_fields(self):
        f = scraper.delfi_card_fields("Available €76,000 reserved price Gianitsa, Pella | Detached House 150 sqm")
        self.assertEqual(f, {"location": "Gianitsa, Pella", "type": "Detached House"})
        f = scraper.delfi_card_fields("Available €128,000 reserved price Karditsa, Karditsa | Apartment 3 Beds | 2 Baths | 105 sqm")
        self.assertEqual(f, {"location": "Karditsa, Karditsa", "type": "Apartment"})

    def test_scrape_keeps_thessaloniki_and_scans_all_pages(self):
        pages = {}
        def fake_get(session, url):
            pages[url] = pages.get(url, 0) + 1
            return DELFI_PAGE if "page=" not in url else DELFI_PAGE.replace("dp-gr0", "dp-gr1") if url.endswith("page=2") else DELFI_PAGE
        with mock.patch.object(scraper, "get", side_effect=fake_get), mock.patch.object(scraper, "DELFI_DELAY", 0):
            items = scraper.scrape_delfi(None)
        # page 2 has new (non-Thessaloniki-only) links so scanning continues; page 3 repeats → stop
        self.assertTrue(any(u.endswith("page=3") for u in pages))
        self.assertFalse(any(u.endswith("page=4") for u in pages))
        self.assertEqual({i["reference"] for i in items}, {"DP-GR09999", "DP-GR19999"})
        item = next(i for i in items if i["reference"] == "DP-GR09999")
        self.assertEqual((item["price"], item["sqm"], item["address"]), (95000, 72.5, "Kalamaria, Thessaloniki"))
        self.assertEqual(item["transaction"], "Auction")
        self.assertIn("Kalamaria", item["title"])

    def test_same_area_name_elsewhere_is_excluded(self):
        page = DELFI_PAGE.replace("Kalamaria, Thessaloniki", "Panorama, Pallini, East Attica")
        with mock.patch.object(scraper, "get", return_value=page), mock.patch.object(scraper, "DELFI_DELAY", 0):
            self.assertEqual(scraper.scrape_delfi(None), [])

    def test_no_thessaloniki_listing_is_not_an_error(self):
        page = DELFI_PAGE.split('<a href="https://delfiproperties.gr/en/property/dp-gr09999')[0] + "</main>"
        with mock.patch.object(scraper, "get", return_value=page), mock.patch.object(scraper, "DELFI_DELAY", 0):
            self.assertEqual(scraper.scrape_delfi(None), [])
        self.assertIn("0 στην περιοχή", scraper.DELFI_NOTE[0])

    def test_layout_change_is_an_error(self):
        with mock.patch.object(scraper, "get", return_value="<html>" + "x" * 500 + "</html>"), \
             mock.patch.object(scraper, "DELFI_DELAY", 0):
            with self.assertRaises(RuntimeError):
                scraper.scrape_delfi(None)


class MergeTest(unittest.TestCase):
    NOW = "2026-12-16T13:00:00+02:00"

    def history(self):
        return {"records": {
            "p:1": {"key": "p:1", "source": "Prosperty", "active": True, "status": "ACTIVE", "title": "A", "first_seen": "x"},
            "e:1": {"key": "e:1", "source": "eAuction24", "active": True, "status": "ACTIVE", "title": "B", "first_seen": "x"},
            "e:old": {"key": "e:old", "source": "eAuction24", "active": False, "status": "REMOVED",
                      "removed_at": "2026-12-10T10:00:00+02:00"},
            "e:ancient": {"key": "e:ancient", "source": "eAuction24", "active": False, "status": "REMOVED",
                          "removed_at": "2026-01-01T10:00:00+02:00"},
        }}

    def test_failed_source_keeps_last_data(self):
        h = self.history()
        out = scraper.merge(h, {"Prosperty": [], "eAuction24": [{"key": "e:1", "source": "eAuction24", "title": "B"}]},
                            {"Prosperty": False, "eAuction24": True}, self.NOW, "2026-W51", "2026-11-16T13:00:00+02:00")
        p = next(r for r in out if r["key"] == "p:1")
        self.assertTrue(p["stale"])
        self.assertTrue(h["records"]["p:1"]["active"])  # history untouched
        self.assertNotIn("stale", h["records"]["p:1"])

    def test_recently_removed_visible_old_removed_not(self):
        out = scraper.merge(self.history(), {"eAuction24": [{"key": "e:1", "source": "eAuction24", "title": "B"}]},
                            {"eAuction24": True}, self.NOW, "2026-W51", "2026-11-16T13:00:00+02:00")
        keys = {r["key"] for r in out}
        self.assertIn("e:old", keys)
        self.assertNotIn("e:ancient", keys)

    def test_history_never_loses_records(self):
        h = self.history()
        before = set(h["records"])
        scraper.merge(h, {"Prosperty": [], "eAuction24": []}, {"Prosperty": False, "eAuction24": False},
                      self.NOW, "2026-W51", "")
        self.assertEqual(set(h["records"]), before)


if __name__ == "__main__":
    unittest.main()
