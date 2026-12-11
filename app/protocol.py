from urllib.parse import parse_qs, urlsplit

from app.errors import BusinessError, Missing, PayloadTooLarge
from app.jsoncodec import MAX_BODY, load, object_value


EMPTY_BODY_POSTS = frozenset({"/v1/late-receipt"})


def read_body(handler, path):
    lengths = handler.headers.get_all("Content-Length", [])
    if path in EMPTY_BODY_POSTS:
        if lengths and int(lengths[0] or 0) > 0:
            raise BusinessError("This endpoint takes no request body")
        return {}
    if handler.headers.get("Transfer-Encoding"):
        raise BusinessError("Chunked request bodies are unsupported")
    if handler.headers.get_content_type() != "application/json":
        raise BusinessError("Content-Type must be application/json")
    if len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdecimal():
        raise BusinessError("Provide a valid Content-Length")
    count = int(lengths[0])
    if not 0 < count <= MAX_BODY:
        raise PayloadTooLarge("JSON body must contain between 1 byte and 1 MiB")
    raw = handler.rfile.read(count)
    if len(raw) != count:
        raise BusinessError("Request body was incomplete")
    return object_value(load(raw))


def target(path):
    split = urlsplit(path)
    if split.scheme or split.netloc or split.fragment:
        raise BusinessError("Invalid request target")
    try:
        query = parse_qs(split.query, keep_blank_values=True, max_num_fields=8)
    except ValueError as error:
        raise BusinessError("Too many query parameters") from error
    if any(len(values) != 1 for values in query.values()):
        raise BusinessError("Repeated query parameter")
    return split.path, {key: values[0] for key, values in query.items()}


def query_integer(query, field, default=None, minimum=1, maximum=1000):
    raw = query.get(field)
    if raw is None and default is not None:
        return default
    if raw is None or not raw.isascii() or not raw.isdecimal() or len(raw) > 10:
        raise BusinessError(f"Invalid {field}")
    value = int(raw)
    if not minimum <= value <= maximum:
        raise BusinessError(f"{field} must be between {minimum} and {maximum}")
    return value


def _edition_filter(value):
    if value is None:
        return None
    if value not in ("old", "new"):
        raise BusinessError("edition must be old or new")
    return value


def _region_filter(value):
    if value is None:
        return None
    if value not in ("north", "south"):
        raise BusinessError("region must be north or south")
    return value


def dispatch_get(service, actor, path, query):
    if path == "/v1/profile":
        return service.profile()
    if path == "/v1/candidates":
        return service.candidates(actor)
    if path == "/v1/adopted":
        return service.adopted(actor)
    if path == "/v1/report":
        return service.report(actor, query.get("order_id"))
    if path == "/v1/adopted-report":
        return service.adopted_report(actor)
    if path == "/v1/simpson":
        return service.simpson(actor)
    if path == "/v1/receipts":
        return service.receipt_listing(
            actor, _edition_filter(query.get("edition")),
            _region_filter(query.get("region")),
            query_integer(query, "limit", default=100))
    if path.startswith("/v1/receipts/"):
        receipt_id = path[len("/v1/receipts/"):]
        if not receipt_id or "/" in receipt_id:
            raise Missing("No such endpoint")
        return service.receipt_detail(actor, receipt_id)
    if path == "/v1/audit":
        return service.audit(actor, query_integer(query, "after", default=0, minimum=0, maximum=2**31 - 1))
    raise Missing("No such endpoint")


def dispatch_post(service, actor, path, payload, key):
    if path == "/v1/orders":
        return service.add_order(actor, payload, key)
    if path == "/v1/adopt":
        return service.adopt(actor, payload, key)
    if path == "/v1/receipts":
        return service.register_receipt(actor, payload, key)
    if path == "/v1/late-receipt":
        return service.late_receipt(actor, key)
    raise Missing("No such endpoint")
