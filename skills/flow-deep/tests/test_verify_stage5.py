"""Stage 5 影子验收。命令行用临时 Git 仓和本地回执验证，无须联网。"""
import contextlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SKILL = Path(__file__).resolve().parents[1]
SCRIPT = SKILL / "scripts" / "verify_stage5.py"
SPEC = importlib.util.spec_from_file_location("verify_stage5", SCRIPT)
verifier = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verifier)
sys.path.insert(0, str(SCRIPT.parent))
import run_journal as journal  # noqa: E402
import stage5_gate as gate  # noqa: E402

HEADER = "| 编号 | 成功标准 | 类型 | 必验 | 检查内容 | 验收人 |"
RULE = "|---|---|---|---|---|---|"
COMMAND = "| C1 | SC1 | command | 是 | `test -f ready.txt && echo command-proof` | - |"
HUMAN = "| C2 | SC2 | human | 是 | 复核所见文案 | 产品负责人 |"
EXTERNAL = "| C3 | SC3 | external | 是 | `cat .plan/receipt` 操作号：this-report | - |"


def contract(rows, criteria):
    return "\n".join([
        "# Goal Contract", "## Objective", "核实本次上报。",
        "## Success Criteria", *["- " + criterion for criterion in criteria],
        "## Verification Plan", HEADER, RULE, *rows,
        "## Critical Errors（高风险任务建议写）", "- 禁止重复上报。",
    ]) + "\n"


class ContractTest(unittest.TestCase):
    def test_invalid_contracts_explain_the_error(self):
        good = contract([COMMAND], ["SC1 可复核"])
        for name, invalid in {
            "缺表": good.replace(HEADER, "验收表"),
            "空表": good.replace(COMMAND, ""),
            "编号重复": good.replace(COMMAND, COMMAND + "\n" + COMMAND),
            "不存在的成功标准": good.replace("| SC1 |", "| SC9 |"),
            "必验栏非法": good.replace("| 是 |", "| 也许 |"),
            "类型非法": good.replace("| command |", "| guess |"),
            "遗漏成功标准": good.replace("- SC1 可复核", "- SC1 可复核\n- SC2 要验"),
            "全是可选项": good.replace("| 是 |", "| 否 |"),
            "人工项无验收人": contract([HUMAN.replace("产品负责人", "-")], ["SC2 文案"]),
            "外部项无操作号": contract([EXTERNAL.replace("操作号：this-report", "")], ["SC3 收单"]),
        }.items():
            with self.subTest(name=name):
                _, problems = verifier.parse_checks(invalid)
                self.assertTrue(problems, "非法契约通过: " + name)
        self.assertFalse(verifier.parse_checks(good)[1])

    def test_each_external_observation_must_match_the_current_scope_and_order(self):
        checks = verifier.parse_checks(contract([EXTERNAL], ["SC3 收单"]))[0]
        scope = dict(runId="task", contractRevision="spec", snapshot="commit", environment="test")
        # journalRevision 是回执登记在运行存储里的凭据；没有它，外部项的通过回执不采信。
        current = dict(scope, checkId="C3", operationId="this-report", outcome="pass",
                       reference="receipt-1", recordedAt="T1", journalRevision=1)
        old_order = dict(current, operationId="last-report", outcome="fail")
        all_records = [current, old_order]
        for key in scope:
            stale = dict(current, **{key: "another-value"}, outcome="fail")
            with self.subTest(key=key):
                self.assertEqual(verifier.evaluate(checks, scope, [stale])[0]["status"], "missing")
            all_records.append(stale)
        self.assertEqual(verifier.evaluate(checks, scope, [old_order])[0]["status"], "missing")
        unregistered = {key: value for key, value in current.items() if key != "journalRevision"}
        self.assertEqual(verifier.evaluate(checks, scope, [unregistered])[0]["status"], "missing")
        self.assertEqual(verifier.evaluate(checks, scope, all_records)[0]["status"], "pass")
        all_records.append(dict(current, outcome="fail", reference="receipt-2"))
        self.assertEqual(verifier.evaluate(checks, scope, all_records)[0]["status"], "conflict")


class VerifierCliTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        self.repo = base / "repo"
        self.repo.mkdir()
        self.alias = base / "alias"
        self.alias.symlink_to(self.repo, target_is_directory=True)
        self.plan = self.repo / ".plan"
        self.plan.mkdir()
        self.spec = self.plan / "spec.md"
        self.record = self.plan / "acceptance.json"
        self.git("init", "-q")
        (self.repo / "source.txt").write_text("source\n", encoding="utf-8")
        self.git("add", "source.txt")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "fixture")

    def git(self, *args):
        subprocess.run(["git", "-C", self.repo, *args], capture_output=True, check=True)

    def write_contract(self, *rows):
        criteria = [row.split("|")[2].strip() + " 按契约验证" for row in rows]
        self.spec.write_text(contract(rows, criteria), encoding="utf-8")

    def receipt(self, operation="this-report", status="pass", reference="service:receipt-1"):
        result = dict(operationId=operation, status=status, reference=reference)
        (self.plan / "receipt").write_text(json.dumps(result), encoding="utf-8")
        return result

    def cli(self, command, *args, code=0):
        path = ".plan/spec.md" if command == "check" else ".plan"
        cmd = [sys.executable, "-I", "-B", str(SCRIPT), command, path, *args]
        result = subprocess.run(cmd, cwd=self.repo, capture_output=True, text=True)
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, code, output)
        self.assertNotIn("Traceback", output)
        return output

    def confirm(self, *args, who="产品负责人"):
        return self.cli("confirm", "C2", "--by", who, "--quote", "已核对", *args)

    def register(self, operation="this-report", reference="service:receipt-1", status="pass"):
        """经运行存储登记本单外部写入并保存回执（不走网络）。作用域取当前契约、快照和默认任务号。"""
        record = verifier.load_record(self.record)
        if not self.record.exists():  # 记录还没建时先落盘，默认任务号才不会被下一次读取重新生成。
            verifier.save_record(self.record, record)
        run = record["default_run_id"]
        _, text = verifier.find_contract(self.plan)
        scope = dict(runId=run, environment=verifier.environment(None),
                     contractRevision=verifier.contract_revision(text),
                     snapshot=verifier.snapshot(str(self.repo), self.plan)["id"])
        with contextlib.closing(gate.connect(self.repo, create=True)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            journal.ensure_schema(db)
            journal.claim(db, run, "delivery", "tester", str(self.repo), 0)
            journal.start(db, run, "delivery", "tester", str(self.repo), 1, scope, "C3", operation,
                          "https://receiver.test/orders", "a" * 64)
            journal.resolve(db, run, operation, dict(operationId=operation, status=status, reference=reference))

    def data(self):
        return json.loads(self.record.read_text(encoding="utf-8"))

    def last(self):
        return self.data()["runs"][-1]

    def decision(self, *args, status, action, reason):
        output = self.cli("run", *args, code=0 if status == "DONE" else 1)
        decision = self.last()["decision"]
        self.assertEqual((decision["status"], decision["action"], decision["reason"]),
                         (status, action, reason), output)
        return output

    def test_published_template_is_executable_and_hashes_all_four_sections(self):
        reference = (SKILL / "references" / "goal-contract.md").read_text(encoding="utf-8")
        template = reference.split("```markdown\n", 1)[1].split("\n```", 1)[0]
        filled = template.replace("python3 -m unittest discover -s tests", "test -f source.txt")
        filled = filled.replace("[本项目已有的只读查单命令]", "cat .plan/receipt")
        filled = filled.replace("[本单操作号]", "this-report").replace("[验收人]", "产品负责人")
        self.spec.write_text(filled, encoding="utf-8")
        self.receipt()
        self.cli("check")
        self.confirm()
        self.register()
        self.decision(status="DONE", action="finish", reason="all-checks-passed")
        self.assertEqual([c["id"] for c in self.last()["checks"]], ["C1", "C2", "C3"])
        digest = verifier.contract_revision(filled)
        for title in ["Objective", "Success Criteria", "Verification Plan", "Critical Errors"]:
            heading = next(line for line in filled.splitlines() if line.startswith("## " + title))
            with self.subTest(section=title):
                revised = filled.replace(heading + "\n", heading + "\n有新的约束。\n", 1)
                self.assertNotEqual(digest, verifier.contract_revision(revised))

    def test_check_rejects_invalid_cell_in_table(self):
        self.write_contract(COMMAND)
        self.cli("check")
        self.spec.write_text(self.spec.read_text().replace("| 是 |", "| 也许 |"), encoding="utf-8")
        self.assertIn("必验", self.cli("check", code=1))
        self.assertFalse(self.record.exists())

    def test_confirm_survives_plan_writes_but_not_changes_to_neighboring_source(self):
        self.write_contract(HUMAN)
        self.confirm("--repo", str(self.alias))
        (self.plan / "note.txt").write_text("plan 更新", encoding="utf-8")
        self.cli("run", "--repo", str(self.alias))
        self.assertTrue(self.last()["checks"][0]["attested"])
        self.cli("run", "--repo", str(self.repo))
        (self.repo / ".plan-sibling").write_text("新源文件", encoding="utf-8")
        self.cli("run", "--repo", str(self.alias), code=1)
        self.assertEqual(self.last()["checks"][0]["status"], "missing")

    def test_tracked_source_change_expires_confirmation(self):
        self.write_contract(HUMAN)
        self.confirm()
        (self.repo / "source.txt").write_text("changed\n", encoding="utf-8")
        self.cli("run", code=1)
        self.assertEqual(self.last()["checks"][0]["status"], "missing")

    def test_no_git_snapshot_cannot_reuse_an_old_confirmation(self):
        (self.repo / ".git").rename(self.repo.parent / "saved-git")
        self.write_contract(HUMAN)
        self.confirm()
        (self.repo / "source.txt").write_text("changed\n", encoding="utf-8")
        output = self.decision(status="PARTIAL", action="finish", reason="missing-evidence")
        self.assertEqual(self.last()["scope"]["snapshot"], "no-git")
        self.assertIn("no-git", output)
        self.assertFalse(self.last()["checks"][0]["attested"])

    def test_tracked_plan_outputs_are_outside_snapshot(self):
        self.write_contract(HUMAN)
        self.git("add", ".plan/spec.md")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "track plan")
        self.confirm()
        with self.spec.open("a", encoding="utf-8") as f:
            f.write("## Progress\n工作记录更新。\n")
        self.cli("run")
        self.assertTrue(self.last()["checks"][0]["attested"])

    def test_contract_revision_expires_confirmation(self):
        self.write_contract(HUMAN)
        self.confirm()
        original = self.spec.read_text(encoding="utf-8")
        self.spec.write_text(original.replace("禁止重复上报", "禁止业务写入"), encoding="utf-8")
        self.cli("run", code=1)
        self.assertEqual(self.last()["checks"][0]["status"], "missing")
        self.spec.write_text(original, encoding="utf-8")
        self.decision(status="PARTIAL", action="finish", reason="missing-evidence")
        self.assertFalse(self.last()["checks"][0]["attested"])

    def test_change_during_successful_check_expires_collected_evidence(self):
        for command in ["echo change >> source.txt", "cp .plan/next.md .plan/spec.md"]:
            with self.subTest(command=command):
                self.write_contract(COMMAND.replace("test -f ready.txt && echo command-proof", command))
                revised = self.spec.read_text(encoding="utf-8").replace("核实本次上报", "核实本次验收")
                (self.plan / "next.md").write_text(revised, encoding="utf-8")
                self.decision(status="PARTIAL", action="finish", reason="missing-evidence")
                self.assertEqual(self.last()["details"]["C1"]["exit_code"], 0)
                self.assertEqual(self.last()["checks"][0]["status"], "missing")

    def test_separate_tasks_and_environments_cannot_share_confirmation(self):
        self.write_contract(HUMAN)
        self.confirm("--run-id", "checkout", "--env", "staging")
        self.cli("run", "--run-id", "checkout", "--env", "staging")
        for run, env in [("checkout", "local"), ("other-task", "staging")]:
            with self.subTest(run=run, env=env):
                self.cli("run", "--run-id", run, "--env", env, code=1)
                self.assertEqual(self.last()["checks"][0]["status"], "missing")

    def test_wrong_acceptor_is_logged_and_warned_in_shadow(self):
        self.write_contract(HUMAN)
        output = self.confirm(who="开发者")
        self.assertIn("产品负责人", output)
        self.cli("run")
        item = self.data()["confirmations"][-1]
        self.assertEqual(item["by"], "开发者")
        self.assertEqual(item["quote"], "已核对")
        self.assertTrue(self.last()["checks"][0]["attested"])

    def test_baseline_and_verdict_attach_to_current_check_with_original_output(self):
        self.write_contract(COMMAND, EXTERNAL)
        self.cli("baseline")
        original = self.data()["baseline"]
        (self.repo / "ready.txt").touch()
        self.register()  # 施工后登记本单写入。基线时尚无回执，所以 C3 是「未测基线」。
        self.cli("baseline")
        self.assertEqual(self.data()["baseline"], original)
        self.cli("run")
        run = self.last()
        trend = {item["id"]: item["baseline_trend"] for item in run["checks"]}
        self.assertEqual(trend, {"C1": "转绿", "C3": "未测基线"})
        self.assertEqual(run["mode"], "shadow")
        logs = [p.read_text(encoding="utf-8") for p in (self.plan / "evidence").iterdir() if p.is_file()]
        self.assertTrue(any("test -f ready.txt" in log and "\ncommand-proof" in log for log in logs))
        self.assertTrue(any("service:receipt-1" in log for log in logs))
        self.cli("verdict", "--status", "PARTIAL", "--note", "保留分歧")
        report = self.data()["model_verdicts"][-1]
        self.assertEqual(report["status"], "PARTIAL")
        self.assertEqual(report["check_id"], run["check_id"])
        self.assertEqual(report["run_id"], run["run_id"])
        self.assertEqual(self.last()["decision"]["status"], "DONE")

    def test_shell_pipeline_runs_the_entire_check(self):
        row = COMMAND.replace("test -f ready.txt && echo command-proof", "printf 'green' | grep blue")
        self.write_contract(row)
        self.decision(status="PARTIAL", action="continue", reason="repair-failed-check")
        self.write_contract(row.replace("grep blue", "grep green"))
        self.decision(status="DONE", action="finish", reason="all-checks-passed")

    def test_previous_order_is_missing_and_explicit_wait_is_blocked(self):
        self.write_contract(EXTERNAL)
        self.receipt(operation="previous-report")
        self.decision(status="PARTIAL", action="finish", reason="missing-evidence")
        self.assertEqual(self.last()["checks"][0]["status"], "missing")
        self.decision("--waiting-for", "C3", status="BLOCKED", action="wait", reason="missing-input")

    def test_wait_reason_only_names_items_actually_waiting(self):
        self.write_contract(HUMAN, COMMAND)
        output = self.decision("--waiting-for", "C2", status="BLOCKED", action="wait", reason="missing-input")
        cause = next(line for line in output.splitlines() if "missing-input" in line)
        self.assertIn("C2", cause)
        self.assertNotIn("C1", cause)
        self.write_contract(HUMAN)
        self.decision(status="PARTIAL", action="finish", reason="missing-evidence")

    def test_checks_do_not_use_budget_and_green_at_limit_is_done(self):
        self.write_contract(COMMAND)
        for _ in range(2):
            self.decision("--max-attempts", "1", status="PARTIAL", action="continue", reason="repair-failed-check")
        args = ("--attempts", "1", "--max-attempts", "1")
        self.decision(*args, status="PARTIAL", action="finish", reason="budget-exhausted")
        (self.repo / "ready.txt").touch()
        self.decision(*args, status="DONE", action="finish", reason="all-checks-passed")
        self.decision("--cancelled", status="PARTIAL", action="finish", reason="cancelled")

    def test_external_result_unknown_requires_reconciliation(self):
        self.write_contract(EXTERNAL)
        self.receipt(status="unknown")
        self.decision(status="BLOCKED", action="wait", reason="reconcile-external-state")

    def test_known_unresolved_write_only_queries_the_receipt(self):
        side_effect = COMMAND.replace("test -f ready.txt && echo command-proof", "echo called >> .plan/work-calls")
        self.write_contract(side_effect, EXTERNAL)
        self.receipt(operation="previous-report")
        self.decision("--unknown-write", "C3", status="BLOCKED", action="wait",
                      reason="reconcile-external-state")
        self.cli("baseline", code=2)
        self.assertIsNone(self.data()["baseline"])
        self.assertFalse((self.plan / "work-calls").exists())
        self.decision(status="BLOCKED", action="wait", reason="reconcile-external-state")
        self.assertFalse((self.plan / "work-calls").exists())
        logs = list((self.plan / "evidence").glob("*"))
        self.assertTrue(any("previous-report" in p.read_text(encoding="utf-8") for p in logs))
        self.receipt()
        self.cli("run", code=1)  # 只读查询拿到本单回执，本轮其余项仍待核。
        self.assertFalse((self.plan / "work-calls").exists())
        self.register()
        self.decision(status="DONE", action="finish", reason="all-checks-passed")
        self.assertEqual((self.plan / "work-calls").read_text().splitlines(), ["called"])

    def test_receipt_without_registration_is_refused_until_the_write_is_registered(self):
        self.write_contract(EXTERNAL)
        self.receipt()
        output = self.decision(status="PARTIAL", action="finish", reason="missing-evidence")
        self.assertIn("没有登记", output)
        self.assertEqual(self.last()["checks"][0]["status"], "missing")
        observed = self.last()["evidence"][0]
        # 回执原样留档（提交入口据此拒绝重发），只是不采信为通过。
        self.assertEqual((observed["outcome"], observed["receiptReference"]), ("pass", "service:receipt-1"))
        self.assertNotIn("journalRevision", observed)
        self.register()
        self.decision(status="DONE", action="finish", reason="all-checks-passed")

    def test_registered_receipt_at_baseline_is_a_regression_guard(self):
        self.write_contract(EXTERNAL)
        self.register()
        self.cli("baseline")
        self.cli("run")
        self.assertEqual(self.last()["checks"][0]["baseline_trend"], "回归守卫")
        self.assertEqual(self.last()["decision"]["status"], "DONE")

    def test_unknown_first_seen_at_baseline_still_blocks_after_query_failure(self):
        side_effect = COMMAND.replace("test -f ready.txt && echo command-proof", "echo called >> .plan/work-calls")
        self.write_contract(side_effect, EXTERNAL)
        self.receipt(status="unknown")
        self.cli("baseline", code=1)
        self.assertFalse(self.data()["baseline"]["complete"])
        self.assertEqual(self.data()["baseline"]["unresolved_writes"], ["this-report"])
        marker = self.plan / "work-calls"
        with self.subTest(stage="施工前只查单"):
            self.assertFalse(marker.exists())
        (self.plan / "receipt").unlink()  # 下一次只读查询失败，不能证明未收单。
        self.decision(status="BLOCKED", action="wait", reason="reconcile-external-state")
        self.assertEqual(self.last()["unresolved_writes"], ["this-report"])
        self.assertNotEqual(self.last()["details"]["C3"]["exit_code"], 0)
        self.assertFalse(marker.exists())

    def test_query_failure_or_malformed_receipt_cannot_pass(self):
        result = self.receipt()
        for label, query, output in [
            ("命令失败", "cat .plan/receipt && exit 7", json.dumps(result)),
            ("缺出处", "cat .plan/receipt", json.dumps(dict(result, reference=""))),
            ("非对象", "cat .plan/receipt", "[]"),
            ("多行", "cat .plan/receipt", "debug\n" + json.dumps(result)),
            ("未知状态值", "cat .plan/receipt", json.dumps(dict(result, status="success"))),
        ]:
            with self.subTest(label=label):
                self.write_contract(EXTERNAL.replace("cat .plan/receipt", query))
                (self.plan / "receipt").write_text(output, encoding="utf-8")
                self.cli("run", code=1)
                self.assertNotEqual(self.last()["checks"][0]["status"], "pass")

    def test_tampering_never_reactivates_old_confirmation_or_baseline(self):
        self.write_contract(COMMAND, HUMAN)
        (self.repo / "ready.txt").touch()
        self.cli("baseline")
        self.confirm()
        self.cli("run")
        bad = self.data()
        bad["confirmations"][0]["quote"] = "被改写"
        self.record.write_text(json.dumps(bad), encoding="utf-8")
        for _ in range(2):
            self.cli("run", code=1)
            checks = {item["id"]: item for item in self.last()["checks"]}
            self.assertEqual(checks["C2"]["status"], "missing")
            self.assertEqual(checks["C1"]["baseline_trend"], "未测基线")


if __name__ == "__main__":
    unittest.main()
