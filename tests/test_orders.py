from app.errors import BusinessError, Conflict, Forbidden, Missing
from tests.support import CatalogCase, EDITOR, PUBLISHER, VIEWER


class OrderTests(CatalogCase):
    def test_two_candidate_orders_each_total_1000(self):
        self.seed()
        orders = self.service.candidates(VIEWER)["orders"]
        self.assertEqual({row["order_id"] for row in orders},
                         {"renewal-first", "bookfair-first"})
        for row in orders:
            self.assertEqual(row["north_copies"] + row["south_copies"], 1000)

    def test_adopt_persists_and_report_tracks_it(self):
        self.seed()
        adopted = self.service.adopt(PUBLISHER, {"order_id": "bookfair-first"}, "adopt-1")
        self.assertTrue(adopted["changed"])
        listing = self.service.adopted(VIEWER)["adopted"]
        self.assertEqual(listing["order_id"], "bookfair-first")
        # 不传 order_id 时直接出本次采用印单的成效。
        report = self.service.report(VIEWER)
        self.assertEqual(report["order_id"], "bookfair-first")
        self.assertEqual(report["uplift_pct_points"], 3.0)
        self.assertEqual(report["regressing_region_count"], 1)

    def test_adopt_is_idempotent_and_rejects_switching_order(self):
        self.seed()
        first = self.service.adopt(PUBLISHER, {"order_id": "renewal-first"}, "k")
        replay = self.service.adopt(PUBLISHER, {"order_id": "renewal-first"}, "k")
        self.assertTrue(first["changed"])
        # 同键重放读回首次响应，不再产生第二次采用。
        self.assertEqual(replay, first)
        with self.assertRaises(Conflict):
            self.service.adopt(PUBLISHER, {"order_id": "bookfair-first"}, "k2")
        # 新键重复采用同一印单也被拒绝，必须显式换印单决策。
        with self.assertRaises(Conflict):
            self.service.adopt(PUBLISHER, {"order_id": "renewal-first"}, "k3")

    def test_adopt_unknown_order_404(self):
        self.seed()
        with self.assertRaises(Missing):
            self.service.adopt(PUBLISHER, {"order_id": "ghost"}, "k")

    def test_adopted_report_before_adoption_is_404(self):
        self.seed()
        with self.assertRaises(Missing):
            self.service.adopted_report(VIEWER)

    def test_editor_and_viewer_cannot_adopt(self):
        self.seed()
        for actor in (VIEWER, EDITOR):
            with self.assertRaises(Forbidden):
                self.service.adopt(actor, {"order_id": "renewal-first"}, "k-" + actor.name)

    def test_add_order_validation_and_duplicates(self):
        self.seed()
        created = self.service.add_order(
            EDITOR, {"order_id": "balanced", "north_copies": 500, "south_copies": 500,
                     "note": "均衡"}, "add-1")
        self.assertEqual(created["total"], 1000)
        with self.assertRaises(BusinessError):
            self.service.add_order(
                EDITOR, {"order_id": "bad", "north_copies": 700, "south_copies": 200,
                         "note": "不足千份"}, "add-2")
        with self.assertRaises(Conflict):
            self.service.add_order(
                EDITOR, {"order_id": "dup-mix", "north_copies": 200, "south_copies": 800,
                         "note": "重复配比"}, "add-3")

    def test_viewer_cannot_add_order(self):
        self.seed()
        with self.assertRaises(Forbidden):
            self.service.add_order(
                VIEWER, {"order_id": "x", "north_copies": 300, "south_copies": 700}, "k")

    def test_audit_records_adoption_and_seed_but_viewer_cannot_read(self):
        self.seed()
        self.service.adopt(PUBLISHER, {"order_id": "renewal-first"}, "k")
        events = self.service.audit(PUBLISHER)["events"]
        actions = [event["action"] for event in events]
        self.assertIn("adopt_order", actions)
        with self.assertRaises(Forbidden):
            self.service.audit(VIEWER)
