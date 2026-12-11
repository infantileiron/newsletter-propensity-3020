import argparse
import os

from app.domain.contracts import PROFILE


def parser():
    root = argparse.ArgumentParser(prog="python3 -m app", description=PROFILE["summary"])
    root.add_argument("--db", default=os.environ.get("CATALOG_DB", "data/catalog.sqlite3"),
                      help="SQLite state file")
    root.add_argument("--actor", default="local-operator")
    root.add_argument("--role", choices=("editor", "publisher", "viewer"), default="publisher")
    commands = root.add_subparsers(dest="command", required=True)
    for name, help_text in {
        "seed": "写入新旧两版各 1000 份试读回执与两张备选印单",
        "profile": "打印场景与接口说明",
        "demo": "复现辛普森式假增幅并预演两张备选印单的换版成效",
        "status": "检查数据库、WAL 模式与当前采用印单",
        "candidates": "列出两张 1000 份备选印单",
        "adopted": "查看本次采用的印单",
        "simpson": "复现主任看到的 0/18/36 百分点现象及同印单正确算法",
    }.items():
        commands.add_parser(name, help=help_text)
    report = commands.add_parser("report", help="按印单出换版增幅与退步区数（不传 order_id 用采用印单）")
    report.add_argument("--order-id")
    commands.add_parser("adopted-report", help="采用印单及其换版成效合并出数")
    receipts = commands.add_parser("receipts", help="按版次/发行区列回执")
    receipts.add_argument("--edition", choices=("old", "new"))
    receipts.add_argument("--region", choices=("north", "south"))
    receipts.add_argument("--limit", type=int, default=100)
    receipt = commands.add_parser("receipt", help="按回执编号查询（重启后仍可查补记）")
    receipt.add_argument("receipt_id")
    audit = commands.add_parser("audit", help="读审计事件")
    audit.add_argument("--after", type=int, default=0)
    add_order = commands.add_parser("add-order", help="登记一张 1000 份印单（JSON 输入）")
    add_order.add_argument("input")
    add_order.add_argument("--key", required=True, help="幂等键，重试请复用")
    adopt = commands.add_parser("adopt", help="采用一张印单作为本次印单（JSON 输入）")
    adopt.add_argument("input")
    adopt.add_argument("--key", required=True, help="幂等键，重试请复用")
    register = commands.add_parser("register-receipt", help="补记一份回执（JSON 输入）")
    register.add_argument("input")
    register.add_argument("--key", required=True, help="幂等键，重试请复用")
    late = commands.add_parser("late-receipt", help="补记题目指定的旧版南区迟到回执")
    late.add_argument("--key", default="late-old-south-0001")
    serve = commands.add_parser("serve", help="启动标准库 HTTP 服务")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", default=8000, type=int)
    serve.add_argument("--seed", action="store_true")
    return root
