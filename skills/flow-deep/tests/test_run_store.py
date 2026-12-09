"""Exercise the public transport against a receiver that counts every write."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
import unittest

import test_stage5_gate as fixtures
from test_stage5_gate import EXTERNAL, HEADER, SCRIPTS, GATE, VERIFY

STORE = SCRIPTS / "run_store.py"


class Receiver(BaseHTTPRequestHandler):
    def reply(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self.server.requests.append((self.command, self.path, body))
        value = json.dumps(self.server.receipt).encode()
        self.send_response(self.server.code)
        self.send_header("Location", "/another")
        self.send_header("Content-Length", str(len(value)))
        self.end_headers()
        self.wfile.write(value)

    do_GET = do_POST = reply

    def log_message(self, *args):
        pass


class TransportTests(unittest.TestCase):
    setUp = fixtures.GateTests.setUp
    cmd = fixtures.GateTests.cmd
    bind = fixtures.GateTests.bind

    def prepare(self):
        self.spec.write_text(HEADER + EXTERNAL + "\n")
        self.bind()
        self.host = ThreadingHTTPServer(("127.0.0.1", 0), Receiver)
        self.host.requests = []
        self.host.code = 200
        self.host.receipt = {"operationId": "report", "reference": "receipt-src", "status": "pass"}
        thread = threading.Thread(target=self.host.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.host.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(self.host.shutdown)
        self.url = f"http://127.0.0.1:{self.host.server_port}/orders"
        self.payload = self.plan / "payload.json"
        self.payload.write_text('{"operationId":"report"}')
        self.store("claim", "--task", "assignment", "--worker", "A", "--revision", 0)

    def store(self, command, *flags, rc=0):
        result = self.cmd(STORE, command, "--repo", self.root, "--run-id", "task", *flags, ok=(rc,))
        return json.loads(result.stdout)

    def submit(self, rc=0):
        return self.store("submit", "--task", "assignment", "--worker", "A", "--revision", 1,
                          "--item", "C3", "--service", self.url, "--payload", self.payload, rc=rc)

    def recover(self, rc=0):
        return self.store("recover", "--operation", "report", rc=rc)

    def test_confirmed_replay_is_local(self):
        self.prepare()
        self.assertEqual(self.submit()["receipt"]["status"], "pass")
        self.assertFalse(self.submit()["should_submit"])
        self.assertEqual(self.recover()["source"], "stored")
        self.assertEqual([r[:2] for r in self.host.requests], [("POST", "/orders")])

    def test_unknown_is_read_only_even_after_hook_timeout(self):
        self.prepare()
        self.host.code = 307
        self.assertTrue(self.submit(rc=1)["pending"])
        self.assertFalse(self.submit(rc=1)["should_submit"])
        self.store("hook-error", "--operation", "report", "--reason", "timeout")
        self.assertIn("timeout", self.store("status", "--operation", "report")["last_error"])
        self.host.code = 200
        self.host.receipt["operationId"] = "yesterday"
        self.assertTrue(self.recover(rc=1)["pending"])
        self.host.receipt.update(operationId="report", environment="other")
        self.assertTrue(self.recover(rc=1)["pending"])
        self.host.receipt.update(environment="fixture", status="fail")
        self.assertEqual(self.recover()["receipt"]["status"], "fail")
        self.assertEqual(self.recover()["source"], "stored")
        self.assertEqual([r[:2] for r in self.host.requests], [("POST", "/orders")] + [("GET", "/orders/report")] * 3)

    def test_configuration_and_cancelled_run_block_dispatch(self):
        self.prepare()
        self.payload.write_text('{"operationId":"wrong"}')
        self.submit(rc=2)
        self.payload.write_text('{"operationId":"report"}')
        self.cmd(GATE, "cancel", "--run-id", "task")
        self.submit(rc=2)
        self.assertEqual(self.host.requests, [])

    def test_legacy_unknown_operation_cannot_be_submitted_as_a_new_intent(self):
        self.prepare()
        self.cmd(VERIFY, "run", self.plan, "--repo", self.root, "--env", "fixture",
                 "--run-id", "task", "--unknown-write", "C3", ok=(1,))
        self.assertIn("只读", self.submit(rc=2)["error"])
        self.assertEqual(self.host.requests, [])

    def test_temporarily_not_found_cannot_be_saved_as_a_failure_receipt(self):
        self.prepare()
        self.host.code = 404
        self.host.receipt.update(status="fail")
        self.assertTrue(self.submit(rc=1)["pending"])
        self.assertTrue(self.recover(rc=1)["pending"])
        self.host.code = 200
        self.host.receipt.update(status="pass")
        self.assertEqual(self.recover()["receipt"]["status"], "pass")
        self.assertEqual([r[0] for r in self.host.requests], ["POST", "GET", "GET"])

    def test_preexisting_receipt_prevents_new_submission_after_upgrade(self):
        self.prepare()
        (self.plan / "receipt").write_text(json.dumps(self.host.receipt))
        self.cmd(VERIFY, "baseline", self.plan, "--repo", self.root, "--env", "fixture", "--run-id", "task")
        self.assertIn("终局回执", self.submit(rc=2)["error"])
        self.assertEqual(self.host.requests, [])
