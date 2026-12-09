"""Run the same Stage 5 evidence through independent host processes."""
import concurrent.futures
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
VERIFY = SCRIPTS / "verify_stage5.py"
GATE = SCRIPTS / "stage5_gate.py"
HEADER = """## Objective
核验交付
## Success Criteria
- SC1 本次交付得到验证
## Verification Plan
| 编号 | 成功标准 | 类型 | 必验 | 检查内容 | 验收人 |
|---|---|---|---|---|---|
"""
COMMAND = "| C1 | SC1 | command | 是 | `test -f .plan/green` | - |"
HUMAN = "| C2 | SC1 | human | 是 | 验收文案 | reviewer |"
EXTERNAL = "| C3 | SC1 | external | 是 | `cat .plan/receipt` 操作号：report | - |"


class GateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.plan = self.root / ".plan"
        self.plan.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        (self.root / "source").write_text("original")
        subprocess.run(["git", "add", "source"], cwd=self.root, check=True)
        subprocess.run(["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid",
                        "-c", "commit.gpgsign=false", "commit", "-qm", "initial"], cwd=self.root, check=True)
        self.spec = self.plan / "spec.md"
        self.spec.write_text(HEADER + COMMAND + "\n")

    def cmd(self, script, *args, stdin="", ok=(0,)):
        p = subprocess.run([sys.executable, "-I", "-B", str(script), *map(str, args)],
                           cwd=self.root, input=stdin, text=True, capture_output=True)
        self.assertIn(p.returncode, ok, (args, p.stdout, p.stderr))
        return p

    def check(self, *options, run="task"):
        self.cmd(VERIFY, "run", self.plan, "--repo", ".", "--env", "fixture", "--run-id", run,
                 *options, ok=(0, 1))

    def bind(self, owner="explicit", *args, run="task", session="session", ok=(0,)):
        return self.cmd(GATE, "bind", self.plan, "--run-id", run, "--owner", owner,
                        "--session-id", session, "--env", "fixture", *args, ok=ok)

    def gate(self, op, *args, run="task"):
        return json.loads(self.cmd(GATE, op, "--run-id", run, *args).stdout)

    def stop(self, **kwargs):
        event = dict(hook_event_name="Stop", cwd=str(self.root), session_id="session")
        event.update(kwargs)
        p = self.cmd(GATE, "stop", stdin=json.dumps(event))
        return json.loads(p.stdout) if p.stdout else {}

    def test_only_stop_owner_can_admit_under_contention(self):
        self.bind("stop", "--max-attempts", "1")
        self.check()
        preview = self.gate("apply")
        self.assertFalse(preview["should_dispatch"])
        self.assertEqual(preview["action"], "continue")
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            replies = list(pool.map(lambda _: self.stop(), range(8)))
        grants = [r for r in replies if r.get("decision") == "block"]
        self.assertEqual(len(grants), 1)
        self.assertIn("C1", grants[0]["reason"])
        self.assertIn("evidence/", grants[0]["reason"])
        self.assertEqual(self.stop(stop_hook_active=True), {})
        self.assertEqual(self.gate("inspect")["attempts_used"], 1)
        self.check()
        self.assertEqual(self.gate("inspect")["reason"], "budget-exhausted")
        self.assertEqual(self.stop(), {})
        (self.plan / "green").touch()
        self.check()
        self.assertEqual(self.gate("inspect")["status"], "DONE")

    def test_command_and_ci_replays_cannot_switch_owners(self):
        for owner in ("ci", "explicit"):
            run = owner
            self.bind(owner, run=run, session=run)
            self.check(run=run)
            other = "explicit" if owner == "ci" else "ci"
            first = self.gate("apply", "--entry", other, run=run)
            self.assertFalse(first["should_dispatch"])
            self.assertEqual(self.stop(session_id=run), {})
            reply = self.gate("apply", "--entry", owner, run=run)
            self.assertEqual((reply["status"], reply["action"], reply["reason"]),
                             ("PARTIAL", "continue", "repair-failed-check"))
            self.assertTrue(reply["should_dispatch"])
            self.assertFalse(self.gate("apply", "--entry", owner, run=run)["should_dispatch"])
            self.bind(other, run=run, session=run, ok=(2,))

    def test_cancel_persists_and_unknown_session_is_ignored(self):
        self.bind("stop")
        self.check()
        self.assertEqual(self.stop(session_id="other"), {})
        self.assertEqual(self.stop(hook_event_name="SubagentStop"), {})
        self.assertEqual(self.stop(cwd=str(self.plan.parent.parent)), {})
        self.gate("cancel")
        self.check()
        self.assertEqual(self.stop(), {})
        self.assertEqual(self.gate("inspect")["reason"], "cancelled")

    def test_bad_and_stale_evidence_cannot_admit(self):
        self.bind()
        self.assertFalse(self.gate("apply")["should_dispatch"])
        self.check()
        (self.root / "source").write_text("changed")
        self.assertFalse(self.gate("apply")["should_dispatch"])
        self.check()
        self.spec.write_text(self.spec.read_text().replace("核验交付", "另一目标"))
        self.assertFalse(self.gate("apply")["should_dispatch"])
        self.check()
        record = self.plan / "acceptance.json"
        r = json.loads(record.read_text())
        r["runs"][-1]["decision"]["status"] = "DONE"
        record.write_text(json.dumps(r))
        self.assertFalse(self.gate("apply")["should_dispatch"])

    def test_receipt_missing_waiting_and_unknown(self):
        self.bind()
        self.spec.write_text(HEADER + EXTERNAL + "\n")
        receipt = self.plan / "receipt"
        receipt.write_text(json.dumps(dict(operationId="old", status="pass", reference="receipt")))
        for options, reason in (([], "missing-evidence"), (["--waiting-for","C3"], "missing-input"),
                                (["--unknown-write","C3"], "reconcile-external-state")):
            self.check(*options)
            got = self.gate("apply")
            self.assertEqual(got["reason"], reason)
            self.assertFalse(got["should_dispatch"])
        self.assertEqual(self.gate("inspect")["attempts_used"], 0)

    def test_three_competing_entries_report_one_admission(self):
        self.bind("ci")
        self.check()
        def deliver(entry):
            if entry == "stop":
                return self.stop().get("decision") == "block"
            return self.gate("apply", "--entry", entry)["should_dispatch"]
        with concurrent.futures.ThreadPoolExecutor(max_workers=9) as pool:
            entries = ["explicit", "stop", "ci"] * 3
            admissions = list(pool.map(deliver, entries))
        self.assertEqual([entry for entry, ok in zip(entries, admissions) if ok], ["ci"])
        self.assertEqual(self.gate("inspect")["attempts_used"], 1)

    def test_zero_budget_does_not_hide_previous_orders_missing_evidence(self):
        self.bind("explicit", "--max-attempts", "0")
        self.spec.write_text(HEADER + EXTERNAL + "\n")
        (self.plan / "receipt").write_text(json.dumps(dict(operationId="old",status="pass",reference="r-old")))
        self.check("--max-attempts", "0")
        self.assertEqual(self.gate("apply")["reason"], "missing-evidence")
        run = json.loads((self.plan / "acceptance.json").read_text())["runs"][-1]
        self.assertEqual(run["decision"]["reason"], "missing-evidence")

    def test_probe_needs_actual_callback_for_this_session(self):
        def probe(name):
            return json.loads(self.cmd(GATE, "probe", "--session-id", name).stdout)
        self.assertTrue(probe("session")["explicit_available"])
        self.bind("stop")
        self.assertFalse(probe("session")["matching_stop_observed"])
        self.stop()
        self.assertTrue(probe("session")["matching_stop_observed"])
        self.assertFalse(probe("stranger")["matching_stop_observed"])

    def test_session_can_accept_next_task_only_after_close(self):
        self.bind("stop")
        self.bind("stop", run="next", ok=(2,))
        self.check()
        self.assertEqual(self.stop()["decision"], "block")
        self.gate("close")
        self.assertEqual(self.stop(), {})
        self.bind("stop", run="next")
        self.check(run="next")
        self.assertEqual(self.stop()["decision"], "block")
        self.assertTrue(self.gate("inspect")["closed"])
        self.bind("explicit", ok=(2,))

    def test_baseline_unknown_precedes_missing_or_stale_inspection(self):
        self.bind()
        self.spec.write_text(HEADER + EXTERNAL + "\n")
        (self.plan / "receipt").write_text(json.dumps(dict(operationId="report",status="unknown",reference="receipt")))
        self.cmd(VERIFY, "baseline", self.plan, "--run-id","task","--env","fixture", ok=(1,))
        got = self.gate("apply")
        self.assertEqual(got["reason"], "reconcile-external-state")
        self.assertFalse(got["should_dispatch"])

    def test_registered_ralph_prevents_second_controller(self):
        self.bind("stop")
        self.check()
        state = self.root / ".claude/ralph-loop.local.md"
        state.parent.mkdir()
        state.write_text("---\nsession_id: session\n---")
        self.assertEqual(self.stop(), {})
        self.assertEqual(self.gate("inspect")["reason"], "other-continuation-owner")

    @unittest.skipUnless(shutil.which("ssh-keygen"), "OpenSSH signature verification unavailable")
    def test_only_designated_signer_can_approve_this_inspection(self):
        self.spec.write_text(HEADER + HUMAN + "\n")
        key = self.plan / "reviewer"
        wrong = self.plan / "other"
        for dest in (key, wrong):
            subprocess.run(["ssh-keygen","-q","-t","ed25519","-N","","-f",str(dest)],check=True)
        signers = self.plan / "allowed_signers"
        signers.write_text("reviewer " + key.with_suffix(".pub").read_text()
                           + "other " + wrong.with_suffix(".pub").read_text())
        self.bind("explicit", "--allowed-signers", str(signers))
        self.cmd(VERIFY, "confirm", self.plan, "C2", "--env","fixture","--run-id","task",
                 "--by","reviewer","--quote","模型代记")
        self.check()
        self.assertEqual(self.gate("inspect")["reason"], "missing-evidence")
        msg = self.cmd(GATE,"challenge","--run-id","task","--item","C2").stdout
        sig = self.plan / "approval.sig"
        def sign_with(identity):
            result = subprocess.run(["ssh-keygen","-Y","sign","-f",str(identity),"-n","flowkit-stage5"],
                                    input=msg, text=True, capture_output=True, check=True)
            sig.write_text(result.stdout)
        sign_with(wrong)
        self.cmd(GATE,"approve","--run-id","task","--item","C2","--signature",sig,ok=(2,))
        sign_with(key)
        self.gate("approve","--item","C2","--signature",sig)
        self.assertEqual(self.gate("apply")["status"], "DONE")
        self.check()
        self.assertEqual(self.gate("apply")["reason"], "missing-evidence")
        self.cmd(GATE,"approve","--run-id","task","--item","C2","--signature",sig,ok=(2,))
