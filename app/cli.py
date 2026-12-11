from pathlib import Path
import logging
import signal
import sys

from app.access import cli_actor, from_environment
from app.cli_args import parser
from app.errors import BusinessError, PayloadTooLarge
from app.http_api import create_server
from app.jsoncodec import MAX_BODY, dump, load, object_value
from app.service import CatalogService


def input_file(path):
    if path == "-":
        raw = sys.stdin.buffer.read(MAX_BODY + 1)
    else:
        with Path(path).open("rb") as handle:
            raw = handle.read(MAX_BODY + 1)
    if len(raw) > MAX_BODY:
        raise PayloadTooLarge("JSON input exceeds 1 MiB")
    return object_value(load(raw))


def stop_server(_signum, _frame):
    raise KeyboardInterrupt


def command_handler(args, service, actor):
    command = args.command
    if command == "serve":
        tokens = from_environment()
        if args.seed:
            service.seed()
        previous_handler = signal.signal(signal.SIGTERM, stop_server)
        with create_server((args.host, args.port), service, tokens) as server:
            print(dump({"status": "listening", "port": server.server_port}), flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                return None
            finally:
                signal.signal(signal.SIGTERM, previous_handler)
    if command in {"seed", "profile", "demo", "status", "candidates", "adopted", "simpson"}:
        return getattr(service, command)(actor) if command in {"candidates", "adopted", "simpson"} \
            else getattr(service, command)()
    if command == "report":
        return service.report(actor, args.order_id)
    if command == "adopted-report":
        return service.adopted_report(actor)
    if command == "receipts":
        return service.receipt_listing(actor, args.edition, args.region, args.limit)
    if command == "receipt":
        return service.receipt_detail(actor, args.receipt_id)
    if command == "audit":
        return service.audit(actor, args.after)
    if command == "late-receipt":
        return service.late_receipt(actor, args.key)
    body = input_file(args.input)
    if command == "add-order":
        return service.add_order(actor, body, args.key)
    if command == "adopt":
        return service.adopt(actor, body, args.key)
    if command == "register-receipt":
        return service.register_receipt(actor, body, args.key)
    raise BusinessError(f"Unknown command: {command}")


def main(argv=None):
    args = parser().parse_args(argv)
    logging.basicConfig(level=logging.WARNING)
    try:
        actor = cli_actor(args.actor, args.role)
        service = CatalogService(args.db)
        result = command_handler(args, service, actor)
        if result is not None:
            print(dump(result))
    except BusinessError as error:
        print(dump(error.body()), file=sys.stderr)
        return 2
    except (ValueError, OSError) as error:
        print(dump({"error": "configuration", "message": str(error)}), file=sys.stderr)
        return 2
    return 0
