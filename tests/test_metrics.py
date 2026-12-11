import unittest

from app.domain.metrics import order_report, percent, simpson_demonstration, validate_order
from app.errors import BusinessError
from tests.support import CatalogCase, VIEWER


def flat_region(completed, returned):
    return {"completed": completed, "returned": returned}


def batches(old_north, old_south, new_north, new_south):
    return {
        "old": {"north": flat_region(*old_north), "south": flat_region(*old_south)},
        "new": {"north": flat_region(*new_north), "south": flat_region(*new_south)},
    }


class PureMetricsTests(unittest.TestCase):
    def test_percent_helpers(self):
        self.assertEqual(percent(160, 200), 80.0)
        self.assertIsNone(percent(1, 0))

    def test_validate_order_requires_1000_copies(self):
        self.assertEqual(validate_order({"order_id": "x", "north_copies": 200,
                                         "south_copies": 800}), {"north": 200, "south": 800})
        for bad in ({"north_copies": 500, "south_copies": 400},
                    {"north_copies": -1, "south_copies": 1001}):
            with self.subTest(bad=bad), self.assertRaises(BusinessError):
                validate_order({"order_id": "x", **bad})

    def test_like_for_like_uplift_is_zero_when_region_rates_match(self):
        # 两地完读率与旧版持平：无论印单怎么排，同印单增幅恒为零，退步区数为零。
        for north in (200, 500, 800):
            report = order_report(
                batches((160, 200), (160, 800), (160, 200), (160, 800)),
                {"order_id": "same", "north_copies": north, "south_copies": 1000 - north})
            self.assertEqual(report["uplift_pct_points"], 0.0)
            self.assertEqual(report["regressing_region_count"], 0)
            self.assertEqual(report["regressing_regions"], [])

    def test_current_rates_on_both_candidate_orders(self):
        data = batches((160, 200), (160, 800), (170, 200), (120, 800))
        renewal = order_report(data, {"order_id": "renewal-first",
                                      "north_copies": 200, "south_copies": 800})
        bookfair = order_report(data, {"order_id": "bookfair-first",
                                       "north_copies": 800, "south_copies": 200})
        self.assertEqual((renewal["uplift_pct_points"], renewal["regressing_region_count"]), (-3.0, 1))
        self.assertEqual(renewal["regressing_regions"], ["south"])
        self.assertEqual((bookfair["uplift_pct_points"], bookfair["regressing_region_count"]), (3.0, 1))
        self.assertEqual(bookfair["regressing_regions"], ["south"])

    def test_regressing_count_counts_each_region_strictly_below_old(self):
        data = batches((100, 200), (400, 800), (90, 200), (400, 800))
        report = order_report(data, {"order_id": "x", "north_copies": 500, "south_copies": 500})
        self.assertEqual(report["regressing_region_count"], 1)
        self.assertEqual(report["regressing_regions"], ["north"])

    def test_simpson_demonstration_reproduces_0_18_36_and_zeroes_like_for_like(self):
        demo = simpson_demonstration()
        apparent = [case["apparent_uplift_pct_points"] for case in demo["cases"]]
        like_for_like = [case["like_for_like_uplift_pct_points"] for case in demo["cases"]]
        self.assertEqual(apparent, [0.0, 18.0, 36.0])
        self.assertEqual(like_for_like, [0.0, 0.0, 0.0])
        self.assertEqual(demo["old_overall_completion_pct"], 32.0)


class SeededMetricsTests(CatalogCase):
    def test_seed_has_exact_per_hundred_rates_and_1000_per_edition(self):
        self.seed()
        with self.service.store.transaction() as db:
            from app.receipts import snapshot
            snap = snapshot(db)
        self.assertEqual(snap["receipt_totals"], {"old": 1000, "new": 1000})
        self.assertEqual(snap["batches"]["old"]["north"], {"completed": 160, "returned": 200})
        self.assertEqual(snap["batches"]["old"]["south"], {"completed": 160, "returned": 800})
        self.assertEqual(snap["batches"]["new"]["north"], {"completed": 170, "returned": 200})
        self.assertEqual(snap["batches"]["new"]["south"], {"completed": 120, "returned": 800})

    def test_seed_is_idempotent(self):
        first = self.seed()
        second = self.seed()
        self.assertTrue(first["receipts"]["created"])
        self.assertFalse(second["receipts"]["created"])
        with self.service.store.transaction() as db:
            from app.receipts import snapshot
            self.assertEqual(snapshot(db)["receipt_totals"]["old"], 1000)

    def test_candidate_reports_match_announced_numbers(self):
        self.seed()
        renewal = self.service.report(VIEWER, "renewal-first")
        bookfair = self.service.report(VIEWER, "bookfair-first")
        self.assertEqual(renewal["uplift_pct_points"], -3.0)
        self.assertEqual(bookfair["uplift_pct_points"], 3.0)
        for report in (renewal, bookfair):
            self.assertEqual(report["regressing_region_count"], 1)
            self.assertEqual(report["regressing_regions"], ["south"])
            self.assertEqual(report["snapshot"]["receipt_totals"], {"old": 1000, "new": 1000})


if __name__ == "__main__":
    unittest.main()
