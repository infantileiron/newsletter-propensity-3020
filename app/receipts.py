"""试读回执的种子、快照抓取与迟到补记。"""

from app.domain.contracts import (EDITIONS, LATE_RECEIPT, SEED_COMPLETION,
                                  SEED_DISTRIBUTION)
from app.errors import BusinessError, Conflict
from app.jsoncodec import integer, text
from app import journal

REGION_NAMES = {"north": "北区", "south": "南区"}


def seed(db):
    """每个版次写入 1000 份试读回执，区内完读率精确等于约定的每百份完读数。"""
    existing = db.execute("SELECT COUNT(*) FROM receipts").fetchone()[0]
    if existing:
        return {"created": False, "receipts": existing}
    for edition in EDITIONS:
        db.execute("INSERT INTO editions(edition,label) VALUES (?,?)",
                   (edition, {"old": "旧版", "new": "新版"}[edition]))
    sequence = 0
    for edition in EDITIONS:
        for region, copies in SEED_DISTRIBUTION.items():
            completed_total = SEED_COMPLETION[edition][region] * copies // 100
            for index in range(copies):
                sequence += 1
                completed = 1 if index < completed_total else 0
                receipt_id = f"{edition.upper()}-{region.upper()}-{index + 1:04d}"
                db.execute(
                    "INSERT INTO receipts(receipt_id,edition,region,completed,sequence,source) "
                    "VALUES (?,?,?,?,?,?)",
                    (receipt_id, edition, region, completed, sequence, "seed"))
    total = db.execute("SELECT COUNT(*) FROM receipts").fetchone()[0]
    journal.append(db, "seed", "seed", {"receipts": total})
    return {"created": True, "receipts": total}


def snapshot(db):
    """在同一事务/同一快照内抓取各版次各发行区的已收回执批次。"""
    batches = {edition: {region: {"completed": 0, "returned": 0} for region in REGION_NAMES}
               for edition in EDITIONS}
    rows = db.execute(
        "SELECT edition,region,COUNT(*) AS returned,SUM(completed) AS completed "
        "FROM receipts GROUP BY edition,region")
    for row in rows:
        batches[row["edition"]][row["region"]] = {
            "completed": row["completed"], "returned": row["returned"]}
    totals = {edition: sum(batches[edition][region]["returned"] for region in REGION_NAMES)
              for edition in EDITIONS}
    return {"batches": batches, "receipt_totals": totals}


def get_receipt(db, receipt_id):
    row = db.execute("SELECT * FROM receipts WHERE receipt_id=?", (receipt_id,)).fetchone()
    return dict(row) if row else None


def list_receipts(db, edition=None, region=None, limit=100):
    clauses, values = [], []
    if edition is not None:
        if edition not in EDITIONS:
            raise BusinessError("edition 只能是 old 或 new")
        clauses.append("edition=?")
        values.append(edition)
    if region is not None:
        if region not in REGION_NAMES:
            raise BusinessError("region 只能是 north 或 south")
        clauses.append("region=?")
        values.append(region)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    values.append(integer(limit, "limit", 1, 1000))
    rows = db.execute(
        f"SELECT receipt_id,edition,region,completed,sequence,source,received "
        f"FROM receipts{where} ORDER BY sequence LIMIT ?", values)
    return [dict(row) for row in rows]


def register(db, actor, payload):
    """补记一份回执；相同 receipt_id 重放不重复计入，换内容则冲突。"""
    receipt_id = text(payload.get("receipt_id"), "receipt_id", 96)
    edition = text(payload.get("edition"), "edition", 8)
    region = text(payload.get("region"), "region", 8)
    if edition not in EDITIONS:
        raise BusinessError("edition 只能是 old 或 new")
    if region not in REGION_NAMES:
        raise BusinessError("region 只能是 north 或 south")
    completed = payload.get("completed")
    if type(completed) is not bool:
        raise BusinessError("completed 必须是布尔值")
    source = text(payload.get("source", "manual"), "source", 40)
    existing = get_receipt(db, receipt_id)
    if existing is not None:
        same = (existing["edition"] == edition and existing["region"] == region
                and bool(existing["completed"]) == completed)
        if not same:
            raise Conflict("同一回执编号已经登记了不同内容")
        return {"receipt_id": receipt_id, "duplicate": True, "recorded": False}
    sequence = db.execute("SELECT COALESCE(MAX(sequence),0)+1 FROM receipts").fetchone()[0]
    db.execute(
        "INSERT INTO receipts(receipt_id,edition,region,completed,sequence,source) "
        "VALUES (?,?,?,?,?,?)",
        (receipt_id, edition, region, 1 if completed else 0, sequence, source))
    journal.append(db, actor, "register_receipt",
                   {"receipt_id": receipt_id, "edition": edition,
                    "region": region, "completed": completed, "source": source})
    return {"receipt_id": receipt_id, "duplicate": False, "recorded": True,
            "edition": edition, "region": region, "completed": completed}


def register_late(db, actor):
    """题目指定的旧版南区迟到回执补记入口。"""
    return register(db, actor, dict(LATE_RECEIPT, completed=bool(LATE_RECEIPT["completed"])))
