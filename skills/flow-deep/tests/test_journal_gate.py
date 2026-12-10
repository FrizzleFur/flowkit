"""Exercise Stage 5 before and after another process persists a write intent or receipt."""
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest import mock

import test_stage5_gate as fixtures

sys.path.insert(0, str(fixtures.SCRIPTS))
import run_journal as journal
import stage5_gate as gate
import verify_stage5 as verifier


class JournalGateTests(unittest.TestCase):
    setUp = fixtures.GateTests.setUp
    cmd = fixtures.GateTests.cmd
    bind = fixtures.GateTests.bind
    check = fixtures.GateTests.check
    gate = fixtures.GateTests.gate

    def prepare(self):
        command = fixtures.COMMAND.replace("test -f .plan/green", "echo run >> .plan/commands && test -f .plan/green")
        external = fixtures.EXTERNAL.replace("cat .plan/receipt", "echo query >> .plan/queries && cat .plan/receipt")
        self.spec.write_text(fixtures.HEADER + command + "\n" + external + "\n")
        (self.plan / "green").touch()
        self.receipt = {"operationId": "report", "reference": "receipt-123", "status": "pass"}
        (self.plan / "receipt").write_text(json.dumps(self.receipt))
        self.bind()
        self.check()
        latest = self.latest()
        # 契约命令查到了本单回执，但运行存储里没有这次写入的登记：不算通过（2026-12-10 收紧）。
        self.assertEqual((latest["decision"]["status"], latest["decision"]["reason"]), ("PARTIAL", "missing-evidence"))
        self.scope = latest["scope"]

    def latest(self):
        return verifier.load_record(self.plan / "acceptance.json")["runs"][-1]

    @contextlib.contextmanager
    def write(self):
        with contextlib.closing(gate.connect(self.root)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            journal.ensure_schema(db)
            yield db

    def intent(self, worktree=None, scope=None, item="C3", op="report", task="delivery"):
        location = str(worktree or self.root)
        with self.write() as db:
            journal.claim(db, "task", task, "worker", location, 0)
            journal.start(db, "task", task, "worker", location, 1, scope or self.scope, item, op,
                          "test-service", "fixture-hash")

    def adopt(self):
        with self.write() as db:
            journal.claim(db, "task", "delivery", "worker", str(self.root), 0)
            adopted = journal.adopt(db, "task", "delivery", "worker", str(self.root), 1, self.scope,
                                    "C3", "report", "test-service", "fixture-hash")
            self.assertFalse(adopted["should_submit"])
            return journal.resolve(db, "task", "report", self.receipt)

    def test_receipt_without_registration_is_not_done_until_it_is_adopted(self):
        self.prepare()
        current = self.latest()
        self.assertEqual(next(r for r in current["checks"] if r["id"] == "C3")["status"], "missing")
        self.assertIn("没有登记", current["details"]["C3"]["note"])
        self.assertIn("不要重发", current["details"]["C3"]["note"])
        observed = next(e for e in current["evidence"] if e["checkId"] == "C3")
        # 查到的回执原样留档，提交入口据此拒绝重发；它没有登记，所以不算通过。
        self.assertEqual(observed["outcome"], "pass")
        self.assertNotIn("journalRevision", observed)
        refused = self.gate("apply")
        self.assertEqual((refused["status"], refused["action"], refused["reason"]),
                         ("PARTIAL", "finish", "missing-evidence"))
        self.assertFalse(refused["should_dispatch"])
        # 旧版验收器留下的「通过」状态，闸门同样不认。
        path = self.plan / "acceptance.json"
        record = verifier.load_record(path)
        next(r for r in record["runs"][-1]["checks"] if r["id"] == "C3")["status"] = "pass"
        record["integrity"] = verifier.seal(record)
        path.write_text(json.dumps(record), encoding="utf-8")
        stale = self.gate("apply")
        self.assertEqual((stale["status"], stale["reason"]), ("PARTIAL", "missing-evidence"))
        self.assertFalse(stale["should_dispatch"])
        # 补登记并查回本单之后才判完成，证据里留下补记标记。
        self.assertTrue(self.adopt()["applied"])
        self.check()
        self.assertEqual(self.gate("apply")["status"], "DONE")
        latest = self.latest()
        self.assertTrue(next(e for e in latest["evidence"] if e["checkId"] == "C3")["adopted"])
        self.assertIn("事后补登记", latest["details"]["C3"]["note"])
        self.assertEqual(self.counts(), (2, 1))

    def resolve(self, status="pass", op="report"):
        with self.write() as db:
            return journal.resolve(db, "task", op, dict(self.receipt, status=status, operationId=op))

    def baseline(self, ok):
        return self.cmd(fixtures.VERIFY, "baseline", self.plan, "--repo", self.root,
                        "--env", "fixture", "--run-id", "task", ok=ok)

    def counts(self):
        return tuple(len((self.plan / name).read_text().splitlines()) for name in ("commands", "queries"))

    def test_intent_blocks_prior_done_and_all_checks_until_read_only_recovery(self):
        self.prepare()
        self.intent()
        decision = self.gate("apply")
        self.assertEqual((decision["action"], decision["reason"]), ("wait", "reconcile-external-state"))
        self.assertFalse(decision["should_dispatch"])
        self.assertIn("recover", self.baseline((2,)).stderr)
        self.assertIn("recover", self.cmd(fixtures.GATE, "close", "--run-id", "task", ok=(2,)).stderr)
        self.check()
        self.assertEqual(self.latest()["decision"]["status"], "BLOCKED")
        self.assertEqual(self.counts(), (1, 1))
        self.resolve()
        self.assertEqual(self.gate("apply")["reason"], "missing-evidence")
        self.check()
        self.assertEqual(self.gate("apply")["status"], "DONE")
        self.assertEqual(self.counts(), (2, 1))
        evidence = next(e for e in self.latest()["evidence"] if e["checkId"] == "C3")
        stored = json.loads((self.plan.parent / evidence["reference"]).read_text())
        self.assertEqual(stored["receipt"], self.receipt)
        self.assertEqual(stored["revision"], evidence["journalRevision"])
        self.assertFalse(self.resolve()["applied"])
        self.assertEqual(self.gate("apply")["status"], "DONE")
        self.baseline((0,))
        self.assertEqual(self.counts(), (3, 1))

    def test_stored_failure_supersedes_success_from_contract_query(self):
        self.prepare()
        self.intent()
        self.resolve(status="fail")
        (self.plan / "green").unlink()
        self.check()
        current = self.latest()
        self.assertEqual(next(r for r in current["checks"] if r["id"] == "C3")["status"], "fail")
        self.assertEqual(current["decision"]["action"], "finish")
        self.assertEqual(self.gate("apply")["action"], "finish")
        self.assertEqual(self.counts(), (2, 1))

    def test_another_worktree_with_identical_commit_cannot_supply_the_receipt(self):
        self.prepare()
        other = Path(self.temp.name) / ".plan" / "worktree"
        subprocess.run(["git", "worktree", "add", "-q", "--detach", str(other), "HEAD"],
                       cwd=self.root, check=True)
        self.intent(worktree=other.resolve())
        self.resolve()
        self.check()
        self.assertEqual(self.gate("apply")["reason"], "missing-evidence")
        self.assertEqual(self.counts(), (2, 1))

    def test_receipt_arrives_before_reinspection_and_invalidates_old_success(self):
        self.prepare()
        self.intent()
        self.resolve()
        self.assertEqual(self.gate("apply")["reason"], "missing-evidence")
        self.check()
        self.assertEqual(self.gate("apply")["status"], "DONE")
        evidence = next(e for e in self.latest()["evidence"] if e["checkId"] == "C3")
        log = self.plan.parent / evidence["reference"]
        log.write_text("{}")
        self.assertEqual(self.gate("apply")["reason"], "missing-evidence")
        (self.root / "source").write_text("new snapshot")
        self.check()
        self.assertEqual(self.gate("apply")["reason"], "missing-evidence")
        self.assertEqual(self.counts(), (3, 1))

    def test_changed_contract_cannot_relabel_an_existing_receipt(self):
        self.prepare()
        self.intent()
        self.resolve()
        for replacement in ("操作号：new-report", "操作号：report"):
            with self.subTest(replacement=replacement):
                text = self.spec.read_text()
                if replacement.endswith("new-report"):
                    text = text.replace("操作号：report", replacement)
                else:
                    text = text.replace("操作号：new-report", replacement).replace("| C3 |", "| C4 |")
                self.spec.write_text(text)
                operation = replacement.split("：")[-1]
                (self.plan / "receipt").write_text(json.dumps(dict(self.receipt, operationId=operation)))
                self.check()
                self.assertEqual(self.gate("apply")["reason"], "missing-evidence")
                self.assertEqual(self.counts()[1], 1)

    def test_older_grant_is_not_returned_after_new_write(self):
        self.prepare()
        (self.plan / "green").unlink()
        self.check()
        self.assertTrue(self.gate("apply")["should_dispatch"])
        self.intent()
        self.assertEqual(self.gate("apply")["reason"], "reconcile-external-state")
        self.resolve()
        self.assertEqual(self.gate("apply")["reason"], "missing-evidence")
        self.assertEqual(self.gate("apply")["attempts_used"], 1)

    def test_cancelled_run_remains_read_only_until_the_unknown_write_is_reconciled(self):
        self.prepare()
        self.intent()
        self.gate("cancel")
        cancelled = self.gate("apply")
        self.assertEqual(cancelled["reason"], "cancelled")
        self.assertFalse(cancelled["should_dispatch"])
        self.assertEqual(cancelled["unresolved_writes"], ["report"])
        self.assertIn("recover", cancelled["note"])
        self.assertIn("recover", self.cmd(fixtures.GATE, "close", "--run-id", "task", ok=(2,)).stderr)
        self.check("--cancelled")
        self.assertEqual(self.latest()["decision"]["reason"], "cancelled")
        self.assertEqual(self.latest()["unresolved_writes"], ["report"])
        self.assertEqual(self.counts(), (1, 1))
        self.resolve()
        self.assertEqual(self.gate("apply")["reason"], "cancelled")
        self.assertTrue(self.gate("close")["closed"])

    def test_intent_appearing_during_inspection_stops_further_commands(self):
        self.prepare()
        original = verifier.run_command

        def register_after_query(command, repo, timeout):
            result = original(command, repo, timeout)
            if "cat .plan/receipt" in command:
                self.intent()
            return result

        args = ["verify", "run", str(self.plan), "--repo", str(self.root),
                "--env", "fixture", "--run-id", "task"]
        with mock.patch.object(sys, "argv", args), mock.patch.object(verifier, "run_command", register_after_query):
            with contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(ValueError, "recover"):
                verifier.main()
        self.assertEqual(self.counts(), (1, 2))
        self.assertEqual(self.gate("apply")["reason"], "reconcile-external-state")
