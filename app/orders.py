"""备选印单与本次采用决定。"""

from app.domain.contracts import CANDIDATE_ORDERS, TOTAL_CIRCULATION
from app.domain.metrics import validate_order
from app.errors import Conflict, Missing
from app.jsoncodec import text as text_value
from app import journal


def seed(db):
    existing = db.execute("SELECT COUNT(*) FROM print_orders").fetchone()[0]
    if existing:
        return {"created": False, "orders": existing}
    for order in CANDIDATE_ORDERS:
        db.execute(
            "INSERT INTO print_orders(order_id,north_copies,south_copies,note_text) VALUES (?,?,?,?)",
            (order["order_id"], order["north_copies"], order["south_copies"], order["note"]))
    return {"created": True, "orders": len(CANDIDATE_ORDERS)}


def _row(db, order_id):
    return db.execute("SELECT * FROM print_orders WHERE order_id=?", (order_id,)).fetchone()


def candidates(db):
    rows = db.execute(
        "SELECT order_id,north_copies,south_copies,note_text AS note,created "
        "FROM print_orders ORDER BY order_id").fetchall()
    if not rows:
        raise Missing("尚未建立备选印单，请先 seed")
    return [dict(row) for row in rows]


def require_order(db, order_id):
    row = _row(db, order_id)
    if row is None:
        raise Missing(f"印单 {order_id} 不存在；下周只有两张备选印单")
    return dict(row)


def add_order(db, actor, payload):
    order_id = text_value(payload.get("order_id"), "order_id", 64)
    copies = validate_order(payload)
    note = text_value(payload.get("note", ""), "note", 200)
    if _row(db, order_id) is not None:
        raise Conflict("印单编号已存在")
    if db.execute("SELECT 1 FROM print_orders WHERE north_copies=? AND south_copies=?",
                  (copies["north"], copies["south"])).fetchone():
        raise Conflict("相同南北配比的印单已存在")
    db.execute("INSERT INTO print_orders(order_id,north_copies,south_copies,note_text) VALUES (?,?,?,?)",
               (order_id, copies["north"], copies["south"], note))
    journal.append(db, actor, "add_order", {"order_id": order_id, **copies})
    return {"order_id": order_id, **copies, "note": note, "total": TOTAL_CIRCULATION}


def adopt(db, actor, payload):
    order_id = payload["order_id"]
    require_order(db, order_id)
    current = adopted(db)
    if current is not None:
        if current["order_id"] != order_id:
            raise Conflict("本次试读已采用另一张印单",
                           details={"adopted_order": current["order_id"]})
        # 同键重放由 journal.once 读回首次响应；走到这里说明是新请求重复采用。
        raise Conflict("本次试读已采用该印单，请复用原幂等键重放",
                       details={"adopted_order": current["order_id"]})
    db.execute("INSERT INTO adopted_order(singleton,order_id,actor) VALUES (1,?,?)",
               (order_id, actor))
    journal.append(db, actor, "adopt_order", {"order_id": order_id})
    return {**adopted(db), "changed": True}


def adopted(db):
    row = db.execute(
        "SELECT adopted_order.order_id,actor,adopted_at,north_copies,south_copies,"
        "note_text AS note FROM adopted_order JOIN print_orders USING(order_id) "
        "WHERE singleton=1").fetchone()
    return dict(row) if row else None
