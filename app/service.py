import platform

from app.access import Actor
from app import journal, orders, receipts
from app.db import Store
from app.domain.contracts import PROFILE
from app.domain.metrics import order_report, simpson_demonstration
from app.errors import Missing
from app.jsoncodec import object_value


class CatalogService:
    def __init__(self, database):
        self.store = Store(database)
        self.store.initialize()

    # ------------------------------------------------------------------ setup
    def seed(self):
        with self.store.transaction(write=True) as db:
            receipt_seed = receipts.seed(db)
            order_seed = orders.seed(db)
            return {"receipts": receipt_seed, "orders": order_seed}

    def profile(self):
        return {
            **PROFILE,
            "simpson_demo": "CLI: python3 -m app demo；接口: GET /v1/simpson",
            "endpoints": [
                "GET  /v1/candidates", "GET  /v1/adopted",
                "GET  /v1/report?order_id=...", "GET  /v1/adopted-report",
                "GET  /v1/receipts", "GET  /v1/receipts/{id}",
                "POST /v1/orders", "POST /v1/adopt",
                "POST /v1/receipts", "POST /v1/late-receipt",
                "GET  /v1/audit", "GET  /v1/simpson",
            ],
        }

    def status(self):
        mode = self.store.check()
        with self.store.transaction() as db:
            adopted = orders.adopted(db)
            totals = receipts.snapshot(db)["receipt_totals"]
        return {"status": "ok", "python": platform.python_version(),
                "journal_mode": mode, "adopted_order": adopted["order_id"] if adopted else None,
                "receipt_totals": totals}

    # ----------------------------------------------------------------- reads
    def candidates(self, actor):
        actor.require("lookup")
        with self.store.transaction() as db:
            return {"orders": orders.candidates(db),
                    "total_circulation": 1000}

    def adopted(self, actor):
        actor.require("lookup")
        with self.store.transaction() as db:
            return {"adopted": orders.adopted(db)}

    def _build_report(self, db, order):
        snap = receipts.snapshot(db)
        report = order_report(snap["batches"], order)
        report["snapshot"] = {"receipt_totals": snap["receipt_totals"]}
        return report

    def report(self, actor, order_id=None):
        actor.require("report")
        with self.store.transaction() as db:
            if order_id is None:
                adopted = orders.adopted(db)
                if adopted is None:
                    raise Missing("尚未采用印单；可在 /v1/candidates 查看备选，或传 order_id 预演")
                order = adopted
            else:
                order = orders.require_order(db, order_id)
            return self._build_report(db, order)

    def adopted_report(self, actor):
        actor.require("report")
        with self.store.transaction() as db:
            adopted = orders.adopted(db)
            if adopted is None:
                raise Missing("本次试读尚未采用印单")
            return {"adopted": {key: adopted[key] for key in
                                ("order_id", "north_copies", "south_copies", "note", "actor", "adopted_at")},
                    "report": self._build_report(db, adopted)}

    def receipt_listing(self, actor, edition=None, region=None, limit=100):
        actor.require("lookup")
        with self.store.transaction() as db:
            return {"receipts": receipts.list_receipts(db, edition, region, limit)}

    def receipt_detail(self, actor, receipt_id):
        actor.require("lookup")
        with self.store.transaction() as db:
            row = receipts.get_receipt(db, receipt_id)
            if row is None:
                raise Missing("回执不存在")
            return row

    def audit(self, actor, after=0):
        actor.require("audit")
        with self.store.transaction() as db:
            return {"events": journal.recent(db, after)}

    def simpson(self, actor):
        actor.require("report")
        return simpson_demonstration()

    # ---------------------------------------------------------------- writes
    def _idempotent(self, db, actor, key, action, payload, operation):
        if key is None:
            return operation()
        return journal.once(db, actor.name, key, action, payload, operation)

    def add_order(self, actor, payload, key=None):
        actor.require("edit")
        payload = object_value(payload)
        with self.store.transaction(write=True) as db:
            return self._idempotent(db, actor, key, "add_order", payload,
                                    lambda: orders.add_order(db, actor.name, payload))

    def adopt(self, actor, payload, key=None):
        actor.require("adopt")
        payload = object_value(payload)
        with self.store.transaction(write=True) as db:
            return self._idempotent(db, actor, key, "adopt_order", payload,
                                    lambda: orders.adopt(db, actor.name, payload))

    def register_receipt(self, actor, payload, key=None):
        actor.require("register")
        payload = object_value(payload)
        with self.store.transaction(write=True) as db:
            return self._idempotent(db, actor, key, "register_receipt", payload,
                                    lambda: receipts.register(db, actor.name, payload))

    def late_receipt(self, actor, key=None):
        actor.require("register")
        from app.domain.contracts import LATE_RECEIPT
        payload = {"receipt_id": LATE_RECEIPT["receipt_id"]}
        with self.store.transaction(write=True) as db:
            def apply_late():
                result = receipts.register_late(db, actor.name)
                result["note"] = LATE_RECEIPT["note"]
                return result
            return self._idempotent(db, actor, key, "late_receipt", payload, apply_late)

    # ------------------------------------------------------------------ demo
    def demo(self):
        self.seed()
        demonstration = simpson_demonstration()
        viewer = Actor("demo-viewer", "viewer")
        preview = []
        with self.store.transaction() as db:
            for order in orders.candidates(db):
                snap = receipts.snapshot(db)
                report = order_report(snap["batches"], order)
                preview.append({"order_id": report["order_id"],
                                "uplift_pct_points": report["uplift_pct_points"],
                                "regressing_region_count": report["regressing_region_count"],
                                "regressing_regions": report["regressing_regions"]})
        return {"project": PROFILE["title"], "simpson": demonstration,
                "candidate_reports": preview}
