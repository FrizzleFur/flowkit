#!/usr/bin/env python3
"""Test the generated handoff independently of a model or an approval hook."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import check_state
import flow_state


class TestFlowState(unittest.TestCase):
    def setUp(self):
        fixture = tempfile.TemporaryDirectory()
        self.addCleanup(fixture.cleanup)
        self.plan = Path(fixture.name)
        self.path = self.plan / "STATE.md"

    def read(self):
        text = self.path.read_text(encoding="utf-8")
        fields, problems = check_state.validate(text)
        self.assertFalse(problems, problems)
        return text, fields

    def test_repairs_legacy_fields_and_preserves_notes(self):
        self.path.write_text(
            "# 原任务\n\n"
            "- run_id: previous\n"
            "- current_stage: 3\n"
            "- status: finished\n"
            "Status: completed\n"
            "Waiting on: user\n"
            "Latest return: DONE / finish / all-checks-passed\n"
            "Next Action: 旧计划\n\n"
            "## 决策历史\n"
            "- 验收口径保持不变\n\n"
            "```markdown\nStatus: 历史示例\n```\n",
            encoding="utf-8",
        )
        self.assertEqual(flow_state.write(self.plan, "new"), self.path)
        content, fields = self.read()
        self.assertEqual(fields, {"Status": "executing", "Waiting on": "none", "Latest return": "none"})
        self.assertTrue(content.startswith("# 原任务\n"))
        self.assertIn("Run ID: new\n", content)
        self.assertIn("Stage: 4\n", content)
        self.assertNotIn("previous", content)
        self.assertNotIn("Status: completed", content)
        self.assertIn("## 决策历史\n- 验收口径保持不变\n", content)
        self.assertIn("```markdown\nStatus: 历史示例\n```", content)

    def test_replay_keeps_state_stable_and_counts_only_finished_tasks(self):
        tasks = (
            {"task_id": "export", "worker": "first", "status": "finished", "revision": 2},
            {"task_id": "send", "worker": "second", "status": "claimed", "revision": 1},
        )
        path = flow_state.write(self.plan, "a", tasks=tasks)
        original, _ = self.read()
        before = path.stat().st_ino
        flow_state.write(self.plan, "a", tasks=reversed(tasks))
        self.assertEqual(self.read()[0], original)
        self.assertEqual(path.stat().st_ino, before)
        self.assertIn("1/2", original)
        self.assertIn("export", original)
        self.assertIn("first", original)
        self.assertIn("send", original)
        self.assertIn("second", original)

    def test_only_success_projects_completed_and_preserves_check_reference(self):
        gate = {"status": "DONE", "action": "finish", "reason": "all-checks-passed", "check_id": "proof-id"}
        flow_state.write(self.plan, "a", gate)
        content, fields = self.read()
        self.assertEqual(fields, {"Status": "completed", "Waiting on": "none", "Latest return": "done"})
        self.assertIn("Stage: 5\n", content)
        self.assertIn("proof-id", content)
        self.assertIn("DONE / finish / all-checks-passed", content)
        self.assertIn("Latest return: DONE\n", content)

    def test_waiting_keeps_distinct_human_and_external_states(self):
        gate = {"status": "BLOCKED", "reason": "missing-input", "action": "wait"}
        for source in ("user", "external"):
            with self.subTest(source=source):
                flow_state.write(self.plan, "a", gate, waiting_on=source)
                _, fields = self.read()
                self.assertEqual(fields, {"Status": "verifying", "Waiting on": source, "Latest return": "blocked"})
        flow_state.write(self.plan, "a", dict(gate, reason="reconcile-external-state", unresolved_writes=["op-51"]))
        content, fields = self.read()
        self.assertEqual(fields["Waiting on"], "external")
        self.assertIn("op-51", content)
        self.assertIn("只读查单", content)

    def test_partial_and_cancelled_never_project_completed(self):
        for action, reason in (
            ("continue", "repair-failed-check"),
            ("finish", "missing-evidence"),
            ("finish", "budget-exhausted"),
            ("finish", "cancelled"),
        ):
            with self.subTest(reason=reason):
                flow_state.write(self.plan, "a", {"status": "PARTIAL", "action": action, "reason": reason})
                content, fields = self.read()
                self.assertEqual(fields["Status"], "verifying")
                self.assertNotEqual(fields["Latest return"], "done")
                self.assertIn(f"PARTIAL / {action} / {reason}", content)

    def test_invalid_inputs_leave_previous_state_intact(self):
        initial = flow_state.write(self.plan, "a").read_text(encoding="utf-8")
        with self.assertRaises(ValueError):
            flow_state.write(self.plan, "a", {"status": "BLOCKED", "reason": "missing-input", "action": "wait"})
        self.assertEqual(self.path.read_text(encoding="utf-8"), initial)
        with self.assertRaises(ValueError):
            flow_state.write(self.plan, "a\nLatest return: DONE")
        self.assertEqual(self.path.read_text(encoding="utf-8"), initial)
        malformed = "<!-- flowkit:state begin -->\n手写文字不可丢失\n"
        self.path.write_text(malformed, encoding="utf-8")
        with self.assertRaises(ValueError):
            flow_state.write(self.plan, "a")
        self.assertEqual(self.path.read_text(encoding="utf-8"), malformed)


if __name__ == "__main__":
    unittest.main()
