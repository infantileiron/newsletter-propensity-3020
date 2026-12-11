import threading

from app.domain.contracts import LATE_RECEIPT
from app.errors import BusinessError, Conflict
from app.receipts import get_receipt, snapshot
from tests.support import CatalogCase, EDITOR, PUBLISHER, VIEWER


class ReceiptTests(CatalogCase):
    def test_late_receipt_is_old_south_non_completion_and_moves_only_old_south(self):
        self.seed()
        before = self.service.report(VIEWER, "renewal-first")
        result = self.service.late_receipt(EDITOR, "late-1")
        self.assertTrue(result["recorded"])
        self.assertEqual(result["receipt_id"], LATE_RECEIPT["receipt_id"])
        with self.service.store.transaction() as db:
            row = get_receipt(db, LATE_RECEIPT["receipt_id"])
            snap = snapshot(db)
        self.assertEqual((row["edition"], row["region"], row["completed"]), ("old", "south", 0))
        # 只动旧版南区：1000 -> 1001，完读数不变，率从 20% 降到 19.975%。
        self.assertEqual(snap["receipt_totals"], {"old": 1001, "new": 1000})
        self.assertEqual(snap["batches"]["old"]["south"], {"completed": 160, "returned": 801})
        self.assertEqual(snap["batches"]["new"]["south"], {"completed": 120, "returned": 800})
        after = self.service.report(VIEWER, "renewal-first")
        self.assertEqual(before["uplift_pct_points"], -3.0)
        self.assertEqual(after["uplift_pct_points"], -2.98)
        # 增幅与区数始终来自同一批回执。
        self.assertEqual(after["snapshot"]["receipt_totals"], snap["receipt_totals"])

    def test_same_idempotency_key_replays_without_double_counting(self):
        self.seed()
        first = self.service.late_receipt(EDITOR, "late-1")
        replay = self.service.late_receipt(EDITOR, "late-1")
        self.assertTrue(first["recorded"])
        self.assertEqual(replay, first)
        with self.service.store.transaction() as db:
            totals = snapshot(db)["receipt_totals"]
        self.assertEqual(totals["old"], 1001)

    def test_different_key_same_receipt_still_deduplicated(self):
        self.seed()
        self.service.late_receipt(EDITOR, "late-1")
        again = self.service.late_receipt(EDITOR, "late-2")
        self.assertTrue(again["duplicate"])
        self.assertFalse(again["recorded"])
        with self.service.store.transaction() as db:
            self.assertEqual(snapshot(db)["receipt_totals"]["old"], 1001)

    def test_same_key_with_different_payload_conflicts(self):
        self.seed()
        payload = {"receipt_id": "NEW-NORTH-X-0001", "edition": "new",
                   "region": "north", "completed": True, "source": "manual"}
        self.service.register_receipt(EDITOR, payload, "k-1")
        with self.assertRaises(Conflict):
            self.service.register_receipt(EDITOR, dict(payload, completed=False), "k-1")

    def test_concurrent_identical_retries_share_one_row(self):
        self.seed()
        outcomes, barrier = [], threading.Barrier(4)

        def worker():
            barrier.wait()
            outcomes.append(self.service.late_receipt(EDITOR, "shared-late"))

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(outcomes), 4)
        self.assertEqual({outcome["receipt_id"] for outcome in outcomes},
                         {LATE_RECEIPT["receipt_id"]})
        with self.service.store.transaction() as db:
            totals = snapshot(db)["receipt_totals"]
        self.assertEqual(totals["old"], 1001)

    def test_restart_preserves_late_receipt_under_original_edition(self):
        self.seed()
        self.service.late_receipt(EDITOR, "late-1")
        # 重新打开服务（同一数据库文件），仍可按旧版查到这次补记。
        from app.service import CatalogService
        reopened = CatalogService(self.database)
        detail = reopened.receipt_detail(VIEWER, LATE_RECEIPT["receipt_id"])
        self.assertEqual(detail["edition"], "old")
        report = reopened.report(VIEWER, "renewal-first")
        self.assertEqual(report["snapshot"]["receipt_totals"]["old"], 1001)
        self.assertEqual(report["uplift_pct_points"], -2.98)

    def test_unknown_receipt_is_structural_404(self):
        self.seed()
        from app.errors import Missing
        with self.assertRaises(Missing):
            self.service.receipt_detail(VIEWER, "NO-SUCH-RECEIPT")

    def test_register_validates_edition_region_and_boolean(self):
        self.seed()
        for bad in (
            {"receipt_id": "X-1", "edition": "west", "region": "north", "completed": True},
            {"receipt_id": "X-2", "edition": "new", "region": "east", "completed": True},
            {"receipt_id": "X-3", "edition": "new", "region": "north", "completed": 1},
        ):
            with self.subTest(bad=bad), self.assertRaises(BusinessError):
                self.service.register_receipt(EDITOR, bad, "bad-" + bad["receipt_id"])

    def test_viewer_cannot_register(self):
        self.seed()
        from app.errors import Forbidden
        with self.assertRaises(Forbidden):
            self.service.late_receipt(VIEWER, "late-1")
        with self.assertRaises(Forbidden):
            self.service.register_receipt(
                VIEWER, {"receipt_id": "X", "edition": "new", "region": "north",
                         "completed": True}, "k")
        self.assertEqual(PUBLISHER.role, "publisher")
