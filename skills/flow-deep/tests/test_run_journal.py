"""Transactional task and operation records, including replay and independent connections."""
import concurrent.futures
import importlib.util
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "run_journal.py"
SERVICE = "https://receiver.test/records"
# 补记标记（adopted 列）加入之前的表结构，用来验证旧库的读取与升级。
LEGACY = """CREATE TABLE journal_tasks (
    run_id TEXT NOT NULL, task_id TEXT NOT NULL, worker TEXT NOT NULL, worktree TEXT NOT NULL,
    revision INTEGER NOT NULL, status TEXT NOT NULL, event_id TEXT, result_json TEXT,
    PRIMARY KEY (run_id, task_id), UNIQUE (run_id, event_id));
CREATE TABLE journal_actions (
    run_id TEXT NOT NULL, task_id TEXT NOT NULL, item_id TEXT NOT NULL, op_id TEXT NOT NULL,
    service TEXT NOT NULL, environment TEXT NOT NULL, payload_hash TEXT NOT NULL,
    scope_json TEXT NOT NULL, receipt_json TEXT, last_error TEXT, revision INTEGER NOT NULL,
    PRIMARY KEY (run_id, op_id), UNIQUE (environment, service, op_id),
    FOREIGN KEY (run_id, task_id) REFERENCES journal_tasks (run_id, task_id))"""


class JournalTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("run_journal", SCRIPT)
        cls.j = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.j)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "db"
        self.db = self.open_db()
        self.addCleanup(self.db.close)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self.j.ensure_schema(self.db)
        self.scope = {"runId": "r", "contractRevision": "contract", "snapshot": "code", "environment": "pre"}
        self.receipt = {"operationId": "op", "status": "pass", "reference": "receipt-417"}

    def open_db(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        return db

    def txn(self, fn, *args):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            return fn(self.db, *args)

    def claim(self, worker="A", worktree=None, revision=0, task="t", run="r"):
        return self.txn(self.j.claim, run, task, worker, worktree or str(self.root), revision)

    def start(self, revision=1, scope=None, op="op", digest="a" * 64, item="C1", service="https://receiver.test/records"):
        return self.txn(self.j.start, "r", "t", "A", str(self.root), revision,
                        scope or self.scope, item, op, service, digest)

    def test_schema_is_transactional_and_old_store_can_be_read_without_migration(self):
        old = sqlite3.connect(":memory:")
        self.addCleanup(old.close)
        old.row_factory = sqlite3.Row
        self.assertEqual(self.j.actions_for_run(old, "absent"), [])
        old.execute("BEGIN IMMEDIATE")
        self.j.ensure_schema(old)
        self.assertTrue(old.in_transaction)
        old.rollback()
        self.assertEqual(old.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0], 0)

    def test_claim_is_exclusive_replays_are_not_admissions(self):
        self.assertTrue(self.claim()["claimed"])
        replay = self.claim()
        self.assertFalse(replay["claimed"])
        self.assertEqual(replay["revision"], 1)
        for worker, path in [("B", str(self.root)), ("A", str(self.root / "different-tree"))]:
            with self.subTest(worker=worker, path=path), self.assertRaises(self.j.Conflict) as ex:
                self.claim(worker, path)
            self.assertEqual(ex.exception.revision, 1)
        with self.assertRaises(self.j.Conflict) as ex:
            self.claim(revision=7, task="new")
        self.assertEqual(ex.exception.revision, 0)
        self.assertIsNone(self.j.task_state(self.db, "r", "new"))

    def test_start_and_replay_match_the_immutable_request(self):
        self.claim()
        self.assertTrue(self.start()["should_submit"])
        self.assertFalse(self.start()["should_submit"])
        for change in [dict(digest="b" * 64), dict(scope=dict(self.scope, snapshot="other")),
                       dict(item="C2"), dict(service="https://different.test/records")]:
            with self.subTest(change=change), self.assertRaises(self.j.Conflict):
                self.start(**change)
        current = self.j.task_state(self.db, "r", "t")
        self.assertEqual(current["revision"], 2)
        self.assertEqual(len(self.j.actions_for_run(self.db, "r")), 1)
        with self.assertRaises(self.j.Conflict):
            self.start(revision=1, op="op-2")
        self.assertTrue(self.start(revision=current["revision"], op="op-2", item="C2")["should_submit"])

    def test_wrong_receipt_remains_pending_and_terminal_result_cannot_be_overwritten(self):
        self.claim()
        self.start()
        for bad in [dict(self.receipt, status="unknown"), dict(self.receipt, operationId="other"),
                    dict(self.receipt, reference=" "), [self.receipt]]:
            with self.subTest(receipt=bad), self.assertRaises(ValueError):
                self.txn(self.j.resolve, "r", "op", bad)
        self.assertIsNone(self.j.action(self.db, "r", "op")["receipt"])
        first = self.txn(self.j.resolve, "r", "op", self.receipt)
        self.assertTrue(first["applied"])
        self.assertEqual(first["revision"], 3)
        self.assertFalse(self.txn(self.j.resolve, "r", "op", dict(reversed(list(self.receipt.items()))))["applied"])
        with self.assertRaises(self.j.Conflict):
            self.txn(self.j.resolve, "r", "op", dict(self.receipt, status="fail"))
        self.assertEqual(self.j.action(self.db, "r", "op")["receipt"], self.receipt)
        self.assertEqual(self.j.task_state(self.db, "r", "t")["revision"], 3)

    def test_definitive_failure_is_terminal_and_replaying_submit_cannot_send(self):
        self.claim()
        self.start()
        self.txn(self.j.resolve, "r", "op", dict(self.receipt, status="fail"))
        replay = self.start()
        self.assertFalse(replay["should_submit"])
        self.assertEqual(replay["receipt"]["status"], "fail")

    def test_finish_rejects_pending_or_stale_and_deduplicates_events(self):
        self.claim()
        self.start()
        payload = {"artifact": "report.json", "count": 2}
        args = ("r", "t", "A", str(self.root), "e1")
        with self.assertRaises(self.j.Conflict):
            self.txn(self.j.finish, *args, 2, payload)
        self.txn(self.j.resolve, "r", "op", self.receipt)
        with self.assertRaises(self.j.Conflict) as ex:
            self.txn(self.j.finish, *args, 2, payload)
        first = self.txn(self.j.finish, *args, ex.exception.revision, payload)
        self.assertTrue(first["applied"])
        self.assertEqual(first["status"], "finished")
        replay = self.txn(self.j.finish, *args, 3, dict(reversed(list(payload.items()))))
        self.assertFalse(replay["applied"])
        self.assertEqual(replay["revision"], 4)
        for event, data in [("e1", dict(payload, count=3)), ("different", payload)]:
            with self.subTest(event=event), self.assertRaises(self.j.Conflict):
                self.txn(self.j.finish, *args[:4], event, 4, data)
        with self.assertRaises(self.j.Conflict):
            self.txn(self.j.finish, "r", "t", "B", str(self.root), "e1", 4, payload)
        with self.assertRaises(self.j.Conflict):
            self.start(revision=4, op="another-op")
        self.claim(task="another")
        with self.assertRaises(self.j.Conflict):
            self.txn(self.j.finish, "r", "another", "A", str(self.root), "e1", 1, payload)
        self.assertEqual(self.j.task_state(self.db, "r", "another")["revision"], 1)

    def test_operation_id_cannot_send_again_under_a_different_run_in_same_service(self):
        self.claim()
        self.start()
        self.claim(run="r2")
        with self.assertRaises(self.j.Conflict):
            self.txn(self.j.start, "r2", "t", "A", str(self.root), 1, dict(self.scope, runId="r2"),
                     "C1", "op", "https://receiver.test/records", "a" * 64)
        self.assertEqual(self.j.actions_for_run(self.db, "r2"), [])

    def test_concurrent_result_appends_preserve_other_committed_state(self):
        self.claim()
        self.start()
        self.start(revision=2, op="op-2", item="C2")
        ops = ["op", "op-2"] * 3
        barrier = threading.Barrier(len(ops))

        def record(op):
            db = self.open_db()
            try:
                barrier.wait(timeout=10)
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    return self.j.resolve(db, "r", op, dict(self.receipt, operationId=op))["applied"]
            finally:
                db.close()

        with concurrent.futures.ThreadPoolExecutor(max_workers=len(ops)) as pool:
            results = list(pool.map(record, ops))
        self.assertEqual(sorted(op for op, applied in zip(ops, results) if applied), ["op", "op-2"])
        self.assertEqual(self.j.task_state(self.db, "r", "t")["revision"], 5)

    def test_errors_and_transport_metadata_cannot_overwrite_a_receipt(self):
        self.claim()
        self.start()
        for message in ["response lost", "lookup timeout"]:
            record = self.txn(self.j.note_error, "r", "op", message)
            self.assertEqual(record["revision"], 2)
            self.assertEqual(record["last_error"], message)
        first = self.txn(self.j.resolve, "r", "op", dict(self.receipt, httpTime="first"))
        repeat = self.txn(self.j.resolve, "r", "op", dict(self.receipt, httpTime="second"))
        self.assertTrue(first["applied"])
        self.assertFalse(repeat["applied"])
        self.assertEqual(repeat["receipt"], self.receipt)
        late = self.txn(self.j.note_error, "r", "op", "old request timed out")
        self.assertIsNone(late["last_error"])
        self.assertEqual(late["receipt"], self.receipt)
        self.assertEqual(self.j.task_state(self.db, "r", "t")["revision"], 3)

    def test_rollback_of_intent_also_rolls_back_task_revision(self):
        self.claim()
        self.db.execute("BEGIN IMMEDIATE")
        intent = self.j.start(self.db, "r", "t", "A", str(self.root), 1,
                              self.scope, "C1", "op", "https://receiver.test/records", "a" * 64)
        self.assertTrue(intent["should_submit"])
        self.db.rollback()
        self.assertIsNone(self.j.action(self.db, "r", "op"))
        self.assertEqual(self.j.task_state(self.db, "r", "t")["revision"], 1)

    def test_pending_item_cannot_be_resubmitted_with_a_new_id_after_contract_change(self):
        self.claim()
        self.start()
        self.claim(task="replacement")
        changed = dict(self.scope, contractRevision="new-contract")
        for task, version in [("t", 2), ("replacement", 1)]:
            with self.subTest(task=task):
                other_op = "new-op-" + task
                with self.assertRaises(self.j.Conflict) as ex:
                    self.txn(self.j.start, "r", task, "A", str(self.root), version, changed, "C1",
                             other_op, "https://receiver.test/records", "b" * 64)
                self.assertEqual(ex.exception.revision, version)
                self.assertIsNone(self.j.action(self.db, "r", other_op))
        self.assertEqual(self.j.task_state(self.db, "r", "t")["revision"], 2)
        self.assertTrue(self.start(revision=2, op="independent-op", item="C2")["should_submit"])

    def test_adopt_records_the_bypass_and_never_permits_sending(self):
        self.claim()
        self.assertNotIn("adopted", self.start())
        self.txn(self.j.resolve, "r", "op", self.receipt)
        self.claim(task="late")
        args = ("r", "late", "A", str(self.root), self.scope, "C1", "late-op", SERVICE, "b" * 64)
        adopted = self.txn(self.j.adopt, *args[:4], 1, *args[4:])
        self.assertFalse(adopted["should_submit"])
        self.assertTrue(adopted["adopted"])
        self.assertIsNone(adopted["receipt"])
        replay = self.txn(self.j.start, *args[:4], 2, *args[4:])
        self.assertFalse(replay["should_submit"])
        self.assertTrue(replay["adopted"])
        with self.assertRaises(self.j.Conflict):  # 补登记同样绑定不可变的请求摘要。
            self.txn(self.j.adopt, *args[:4], 2, *args[4:-1], "c" * 64)
        self.txn(self.j.resolve, "r", "late-op", dict(self.receipt, operationId="late-op"))
        self.assertTrue(self.j.action(self.db, "r", "late-op")["adopted"])
        self.assertNotIn("adopted", self.j.action(self.db, "r", "op"))

    def test_unresolved_lists_every_pending_write_across_runs(self):
        self.assertEqual(self.j.unresolved(self.db), [])
        self.claim()
        self.start()
        self.claim(run="r2", task="other")
        self.txn(self.j.start, "r2", "other", "A", str(self.root), 1, dict(self.scope, runId="r2"),
                 "C1", "op-2", SERVICE, "b" * 64)
        self.assertEqual(sorted(a["op_id"] for a in self.j.unresolved(self.db)), ["op", "op-2"])
        self.txn(self.j.resolve, "r", "op", self.receipt)
        self.assertEqual([a["op_id"] for a in self.j.unresolved(self.db)], ["op-2"])

    def test_store_written_before_the_marker_is_readable_then_upgraded_transactionally(self):
        old = sqlite3.connect(":memory:")
        self.addCleanup(old.close)
        old.row_factory = sqlite3.Row
        old.executescript(LEGACY)
        old.execute("INSERT INTO journal_tasks VALUES ('r','t','A','/nowhere',2,'claimed',NULL,NULL)")
        old.execute("INSERT INTO journal_actions VALUES "
                    "('r','t','C1','op',?,'pre','a',?,NULL,NULL,2)", (SERVICE, json.dumps(self.scope)))
        old.commit()
        before = self.j.action(old, "r", "op")
        self.assertNotIn("adopted", before)  # 补列之前就能读，记录的形状不变。
        def columns():
            return {row[1] for row in old.execute("PRAGMA table_info(journal_actions)")}

        old.execute("BEGIN IMMEDIATE")
        self.j.ensure_schema(old)
        self.assertIn("adopted", columns())
        old.rollback()
        self.assertNotIn("adopted", columns())  # 补列与调用方的写事务同进同退。
        old.execute("BEGIN IMMEDIATE")
        self.j.ensure_schema(old)
        old.commit()
        self.assertEqual(self.j.action(old, "r", "op"), before)
        self.assertEqual(self.j.unresolved(old)[0]["op_id"], "op")
