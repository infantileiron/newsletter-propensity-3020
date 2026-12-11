import http.client
import json
import os
import statistics
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request, urlopen

from app.access import Actor
from app.domain.contracts import LATE_RECEIPT
from app.http_api import create_server
from tests.support import CatalogCase, EDITOR, PUBLISHER, VIEWER

VIEW_TOKEN = "fixture-viewer-token-0001-24chars"
EDIT_TOKEN = "fixture-editor-token-0002-24chars"
PUBLISH_TOKEN = "fixture-publisher-token-0003-24chars"
TOKENS = {
    VIEW_TOKEN: VIEWER,
    EDIT_TOKEN: Actor("http-editor", "editor"),
    PUBLISH_TOKEN: Actor("http-publisher", "publisher"),
}
REPO_ROOT = str(Path(__file__).resolve().parents[1])
ROLE_TOKENS = {"viewer": VIEW_TOKEN, "editor": EDIT_TOKEN, "publisher": PUBLISH_TOKEN}


class HttpTests(CatalogCase):
    def setUp(self):
        super().setUp()
        self.server = create_server(("127.0.0.1", 0), self.service, TOKENS)
        self.thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        self.thread.start()
        self.addCleanup(self._close)
        self.seed()

    def _close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(2)

    def request(self, verb, path, role=None, body=None, extra=None, key=None):
        headers = {}
        if role is not None:
            headers["Authorization"] = f"Bearer {ROLE_TOKENS[role]}"
        if body is not None:
            headers["Content-Type"] = "application/json"
        if key is not None:
            headers["Idempotency-Key"] = key
        headers.update(extra or {})
        client = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            client.request(verb, path, json.dumps(body) if body is not None else None, headers)
            response = client.getresponse()
            raw = response.read()
            return response.status, dict(response.getheaders()), json.loads(raw) if raw else {}
        finally:
            client.close()

    def test_health_is_public_but_profile_requires_token(self):
        status, _, body = self.request("GET", "/healthz")
        self.assertEqual(status, 200)
        self.assertEqual(body["status"], "ok")
        status, headers, _ = self.request("GET", "/v1/profile")
        self.assertEqual(status, 401)
        self.assertEqual(headers["WWW-Authenticate"], "Bearer")
        status, _, body = self.request("GET", "/v1/profile", "viewer")
        self.assertEqual(status, 200)
        self.assertIn("换版", body["title"])

    def test_role_gates(self):
        for role in ("viewer", "editor"):
            self.assertEqual(self.request("POST", "/v1/adopt", role,
                                          {"order_id": "renewal-first"}, key="k")[0], 403)
            self.assertEqual(self.request("GET", "/v1/audit", role)[0], 403)
        self.assertEqual(self.request("GET", "/v1/audit", "publisher")[0], 200)
        self.assertEqual(self.request("POST", "/v1/late-receipt", "viewer")[0], 403)
        self.assertEqual(self.request("POST", "/v1/orders", "viewer",
                                      {"order_id": "z", "north_copies": 1,
                                       "south_copies": 999})[0], 403)

    def test_adopt_and_report_flow_with_idempotency(self):
        status, _, body = self.request("POST", "/v1/adopt", "publisher",
                                       {"order_id": "bookfair-first"}, key="adopt-1")
        self.assertEqual(status, 200)
        self.assertTrue(body["changed"])
        status, _, replay = self.request("POST", "/v1/adopt", "publisher",
                                         {"order_id": "bookfair-first"}, key="adopt-1")
        self.assertEqual(status, 200)
        self.assertEqual(replay, body)
        status, _, report = self.request("GET", "/v1/adopted-report", "viewer")
        self.assertEqual(status, 200)
        self.assertEqual(report["report"]["uplift_pct_points"], 3.0)
        self.assertEqual(report["report"]["regressing_region_count"], 1)
        self.assertEqual(report["report"]["snapshot"]["receipt_totals"],
                         {"old": 1000, "new": 1000})

    def test_late_receipt_over_http_is_idempotent_and_queryable_by_edition(self):
        first_status, _, first = self.request("POST", "/v1/late-receipt", "editor", key="late-1")
        self.assertEqual((first_status, first["recorded"]), (200, True))
        _, _, replay = self.request("POST", "/v1/late-receipt", "editor", key="late-1")
        self.assertEqual(replay, first)
        status, _, detail = self.request(
            "GET", f"/v1/receipts/{LATE_RECEIPT['receipt_id']}", "viewer")
        self.assertEqual(status, 200)
        self.assertEqual((detail["edition"], detail["region"], detail["completed"]),
                         ("old", "south", 0))
        status, _, listing = self.request("GET", "/v1/receipts?edition=old&region=south&limit=5",
                                          "viewer")
        self.assertEqual(status, 200)
        self.assertLessEqual(len(listing["receipts"]), 5)

    def test_structural_validation_errors(self):
        status, _, body = self.request("GET", "/v1/report?order_id=ghost", "viewer")
        self.assertEqual((status, body["error"]), (404, "not_found"))
        status, _, body = self.request("GET", "/v1/receipts?region=west", "viewer")
        self.assertEqual(status, 400)
        status, _, _ = self.request("GET", "/v1/audit?after=1&after=2", "publisher")
        self.assertEqual(status, 400)
        status, _, _ = self.request(
            "POST", "/v1/orders", "editor", {"order_id": "bad", "north_copies": 1,
                                             "south_copies": 1})
        self.assertEqual(status, 400)
        status, _, _ = self.request("GET", "/v1/no-such-endpoint", "viewer")
        self.assertEqual(status, 404)

    def test_four_concurrent_readers_consistent_snapshot_under_write(self):
        self.request("POST", "/v1/adopt", "publisher",
                     {"order_id": "renewal-first"}, key="adopt")
        start = threading.Barrier(5)      # 4 读者 + 1 写者同时放行
        writer_done = threading.Event()
        results = []

        def reader():
            start.wait()
            # 先读补记前快照，再等写者完成后读补记后快照。
            _, _, before = self.request("GET", "/v1/adopted-report", "viewer")
            writer_done.wait(2)
            for _ in range(10):
                _, _, report = self.request("GET", "/v1/adopted-report", "viewer")
                results.append(report["report"])

        def writer():
            start.wait()
            self.request("POST", "/v1/late-receipt", "editor", key="late-during-reads")
            writer_done.set()

        threads = [threading.Thread(target=reader) for _ in range(4)]
        threads.append(threading.Thread(target=writer))
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertTrue(writer_done.is_set())
        # 每次出数的增幅与区数都对得上同一批回执：只有两个自洽快照。
        signatures = {(report["uplift_pct_points"], report["regressing_region_count"],
                       tuple(sorted(report["snapshot"]["receipt_totals"].items())))
                      for report in results}
        self.assertTrue(signatures <= {
            (-3.0, 1, (("new", 1000), ("old", 1000))),
            (-2.98, 1, (("new", 1000), ("old", 1001))),
        })
        self.assertIn((-2.98, 1, (("new", 1000), ("old", 1001))), signatures)
        # 同一份报告内，两个版次的计数都来自同一个快照，不允许跨批次拼接。
        for report in results:
            totals = report["snapshot"]["receipt_totals"]
            self.assertEqual(sum(region["returned"] for region in
                                 report["editions"]["old"]["regions"].values()), totals["old"])
            self.assertEqual(sum(region["returned"] for region in
                                 report["editions"]["new"]["regions"].values()), totals["new"])

    def test_p95_latency_under_four_concurrent_query_workers(self):
        self.request("POST", "/v1/adopt", "publisher",
                     {"order_id": "renewal-first"}, key="adopt")
        latencies = []
        lock = threading.Lock()

        def query_worker():
            client = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
            local = []
            for _ in range(30):
                start = time.perf_counter()
                client.request("GET", "/v1/adopted-report",
                               headers={"Authorization": f"Bearer {VIEW_TOKEN}"})
                response = client.getresponse()
                self.assertEqual(response.status, 200)
                response.read()
                local.append((time.perf_counter() - start) * 1000.0)
            client.close()
            with lock:
                latencies.extend(local)

        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda _: query_worker(), range(4)))
        p95 = statistics.quantiles(latencies, n=100, method="inclusive")[94]
        self.assertLess(p95, 90.0, f"p95={p95:.2f}ms 超过 90ms")


class CliTests(CatalogCase):
    def run_cli(self, *args, input_json=None):
        return subprocess.run(
            [sys.executable, "-m", "app", "--db", str(self.database), *args],
            input=json.dumps(input_json) if input_json is not None else None,
            capture_output=True, text=True, timeout=20, cwd=REPO_ROOT,
            env={**os.environ, "PYTHONPATH": REPO_ROOT})

    def test_cli_seed_demo_simpson_and_restart_persistence(self):
        demo = self.run_cli("demo")
        self.assertEqual(demo.returncode, 0, demo.stderr)
        payload = json.loads(demo.stdout)
        apparent = [case["apparent_uplift_pct_points"] for case in payload["simpson"]["cases"]]
        self.assertEqual(apparent, [0.0, 18.0, 36.0])
        self.assertTrue(all(case["like_for_like_uplift_pct_points"] == 0.0
                            for case in payload["simpson"]["cases"]))
        # 采用印单（发布角色），再补记迟到回执（编辑角色）。
        adopt = self.run_cli("--role", "publisher", "adopt", "-",
                             "--key", "cli-adopt",
                             input_json={"order_id": "renewal-first"})
        self.assertEqual(adopt.returncode, 0, adopt.stderr)
        late = self.run_cli("--role", "editor", "late-receipt", "--key", "cli-late")
        self.assertEqual(late.returncode, 0, late.stderr)
        # 重放不重复计入。
        replay = self.run_cli("--role", "editor", "late-receipt", "--key", "cli-late")
        self.assertEqual(json.loads(replay.stdout), json.loads(late.stdout))
        # 重新打开服务后按原版次（旧版）仍可查到补记。
        lookup = self.run_cli("receipt", LATE_RECEIPT["receipt_id"])
        self.assertEqual(lookup.returncode, 0, lookup.stderr)
        self.assertEqual(json.loads(lookup.stdout)["edition"], "old")
        report = self.run_cli("adopted-report")
        data = json.loads(report.stdout)
        self.assertEqual(data["report"]["uplift_pct_points"], -2.98)
        self.assertEqual(data["report"]["regressing_region_count"], 1)
        self.assertEqual(data["report"]["snapshot"]["receipt_totals"]["old"], 1001)

    def test_cli_enforces_role_and_structural_errors(self):
        self.run_cli("seed")
        denied = self.run_cli("--role", "viewer", "audit")
        self.assertEqual(denied.returncode, 2)
        self.assertIn("error", json.loads(denied.stderr))
        missing = self.run_cli("report", "--order-id", "ghost")
        self.assertEqual(missing.returncode, 2)
        self.assertEqual(json.loads(missing.stderr)["error"], "not_found")

    def test_http_subprocess_restart_keeps_adoption_and_late_receipt(self):
        self.run_cli("seed")
        self.run_cli("--role", "publisher", "adopt", "-", "--key", "k",
                     input_json={"order_id": "bookfair-first"})
        self.run_cli("--role", "editor", "late-receipt", "--key", "late")
        env = {
            "CATALOG_VIEWER_TOKEN": VIEW_TOKEN, "CATALOG_EDITOR_TOKEN": EDIT_TOKEN,
            "CATALOG_PUBLISHER_TOKEN": PUBLISH_TOKEN,
            "PATH": "/usr/bin:/bin", "PYTHONPATH": REPO_ROOT,
        }
        proc = subprocess.Popen(
            [sys.executable, "-m", "app", "--db", str(self.database), "serve",
             "--host", "127.0.0.1", "--port", "0"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, cwd=REPO_ROOT)
        try:
            first_line = proc.stdout.readline()
            port = json.loads(first_line)["port"]
            for _ in range(50):
                try:
                    urlopen(f"http://127.0.0.1:{port}/healthz", timeout=1).read()
                    break
                except OSError:
                    time.sleep(0.1)
            req = Request(f"http://127.0.0.1:{port}/v1/adopted-report",
                          headers={"Authorization": f"Bearer {VIEW_TOKEN}"})
            body = json.loads(urlopen(req, timeout=5).read())
            self.assertEqual(body["adopted"]["order_id"], "bookfair-first")
            self.assertEqual(body["report"]["snapshot"]["receipt_totals"]["old"], 1001)
        finally:
            proc.terminate()
            proc.wait(timeout=10)
