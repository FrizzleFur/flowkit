"""The same task entry points are used by both skills and both continuation hosts."""
import concurrent.futures
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import unittest
from uuid import uuid4

import test_stage5_gate as fixtures

TASK = fixtures.SCRIPTS / "flow_task.py"
STATE_CHECK = fixtures.SCRIPTS / "check_state.py"


class FlowTaskTests(unittest.TestCase):
    setUp = fixtures.GateTests.setUp
    cmd = fixtures.GateTests.cmd

    def flow(self, action, *flags, rc=0):
        return json.loads(self.cmd(TASK, action, self.plan, "--repo", self.root, *flags, ok=(rc,)).stdout)

    def test_open_and_finish_without_model_state(self):
        (self.plan / "STATE.md").write_text("# 交接\n- status: completed\n\n用户笔记。\n")
        first = self.flow("prepare", "--env", "test")
        self.assertTrue(first["ready"])
        self.assertEqual(first["owner"], "explicit")
        replay = self.flow("prepare")
        self.assertEqual(first["run_id"], replay["run_id"])
        self.assertIn("Status: executing", (self.plan / "STATE.md").read_text())
        (self.plan / "green").touch()
        final = self.flow("finalize")
        self.assertEqual((final["status"], final["reason"]), ("DONE", "all-checks-passed"))
        self.assertFalse(final["should_dispatch"])
        state = (self.plan / "STATE.md").read_text()
        self.assertIn("Latest return: DONE\n", state)
        self.assertIn("用户笔记。", state)
        self.cmd(STATE_CHECK, self.plan / "STATE.md")
        self.flow("prepare", rc=1)
        self.assertEqual((self.plan / "STATE.md").read_text(), state)

    def test_checkpoint_projects_task_progress_without_rechecking(self):
        first = self.flow("prepare")
        store = fixtures.SCRIPTS / "run_store.py"
        run = first["run_id"]
        result = self.plan / "result.json"
        result.write_text('{"artifact":"report.txt"}')
        flags = ("--run-id", run, "--task", "delivery", "--worker", "a")
        self.cmd(store, "claim", *flags, "--revision", 0)
        self.flow("checkpoint")
        self.assertIn("0/1 个已领取子任务已交付", (self.plan / "STATE.md").read_text())
        self.cmd(store, "finish", *flags, "--revision", 1, "--event", "done", "--result", result)
        self.flow("checkpoint")
        self.assertIn("1/1 个已领取子任务已交付", (self.plan / "STATE.md").read_text())
        self.assertEqual(json.loads((self.plan / "acceptance.json").read_text())["runs"], [])

    def test_invalid_contract_does_not_bind(self):
        self.spec.write_text("no contract")
        result = self.cmd(TASK, "prepare", self.plan, ok=(2,))
        self.assertIn("必验项表", result.stderr)
        self.assertFalse((self.root / ".git/flowkit/stage5.sqlite3").exists())

    def test_same_failure_only_releases_one_round_even_on_concurrent_finalize(self):
        self.flow("prepare", "--max-attempts", "2")
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            replies = list(pool.map(lambda _: self.flow("finalize", rc=1), range(3)))
        self.assertEqual(sum(x["should_dispatch"] for x in replies), 1)
        self.assertEqual(len({x["check_id"] for x in replies}), 1)
        self.assertNotIn("Status: completed", (self.plan / "STATE.md").read_text())
        outcome = self.flow("finalize", "--refresh", rc=1)
        self.assertNotEqual(outcome["check_id"], replies[0]["check_id"])
        self.assertTrue(outcome["should_dispatch"])

    def test_launcher_marks_stop_as_sole_owner(self):
        session = str(uuid4())
        import os
        p = subprocess.run([sys.executable, "-I", "-B", str(TASK), "prepare", str(self.plan)],
                           cwd=self.root, text=True, capture_output=True,
                           env=dict(os.environ, FLOWKIT_CLAUDE_REPO=str(self.root), FLOWKIT_CLAUDE_SESSION_ID=session))
        self.assertEqual(p.returncode, 0, p.stderr)
        binding = json.loads(p.stdout)
        self.assertEqual((binding["owner"], binding["session_id"]), ("stop", session))
        outcome = self.flow("finalize", rc=1)
        self.assertFalse(outcome["should_dispatch"])
        self.assertEqual(outcome["attempts_used"], 0)
        event = json.dumps(dict(hook_event_name="Stop", cwd=str(self.root), session_id=session))
        gate = self.cmd(fixtures.GATE, "stop", stdin=event)
        self.assertEqual(json.loads(gate.stdout)["decision"], "block")
        self.assertEqual(self.cmd(fixtures.GATE, "stop", stdin=event).stdout, "")

    def test_unknown_write_only_advises_recovery_and_skips_commands(self):
        self.spec.write_text(fixtures.HEADER + fixtures.COMMAND.replace("test -f", "echo ran >> .plan/ticks; test -f")
                             + "\n" + fixtures.EXTERNAL + "\n")
        first = self.flow("prepare", "--env", "test")
        db = self.root / ".git/flowkit/stage5.sqlite3"
        store = fixtures.SCRIPTS / "run_store.py"
        rid = first["run_id"]
        self.cmd(store, "claim", "--run-id", rid, "--task", "delivery", "--worker", "a", "--revision", 0)
        (self.plan / "payload.json").write_text('{"operationId":"report"}')
        self.cmd(store, "submit", "--run-id", rid, "--task", "delivery", "--worker", "a", "--revision", 1,
                 "--item", "C3", "--service", "http://127.0.0.1:1/orders", "--payload", self.plan/"payload.json",
                 "--timeout", 1, ok=(1,))
        count = (self.plan / "ticks").read_bytes()
        resume = self.flow("prepare", rc=1)
        self.assertFalse(resume["ready"])
        final = self.flow("finalize", "--refresh", rc=1)
        self.assertEqual(final["reason"], "reconcile-external-state")
        self.assertEqual(final["unresolved_writes"], ["report"])
        self.assertFalse(final["should_dispatch"])
        self.assertEqual((self.plan / "ticks").read_bytes(), count)
        self.assertIn("Waiting on: external\n", (self.plan / "STATE.md").read_text())
        self.cmd(STATE_CHECK, self.plan / "STATE.md")
        with sqlite3.connect(db) as cx:
            self.assertEqual(cx.execute("SELECT count(*) FROM grants").fetchone()[0], 0)

    def test_after_authorized_contract_change_requires_new_prepare(self):
        first = self.flow("prepare")
        self.spec.write_text(self.spec.read_text().replace("核验交付", "重新确认目标"))
        bad = self.cmd(TASK, "finalize", self.plan, ok=(2,))
        self.assertIn("prepare", bad.stderr)
        again = self.flow("prepare")
        self.assertEqual(first["run_id"], again["run_id"])
        self.assertTrue(again["ready"])
