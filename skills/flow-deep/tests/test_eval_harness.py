#!/usr/bin/env python3
"""test_eval_harness.py — eval/harness.py 评测资产自身的完整性测试（无第三方依赖）"""

import importlib.util
import os
import tempfile
import unittest

EVAL_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "eval")
_spec = importlib.util.spec_from_file_location("flow_deep_eval_harness", os.path.join(EVAL_DIR, "harness.py"))
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)

SKILL_MD = """---
name: flow-deep
description: >
  当用户说 /flow-deep 时使用此技能。
  简单任务不要使用。
user-invocable: true
---

# Flow Deep
"""


def make_source(root):
    """造一个最小的仓库布局：flow-deep（含 eval/、tests/）与 flow。"""
    for rel in ("flow-deep/eval/harness.py", "flow-deep/tests/test_x.py", "flow-deep/scripts/check_state.py",
                "flow-deep/references/a.md", "flow-deep/SKILL.md", "flow/references/stage5-verification.md", "flow/SKILL.md"):
        p = os.path.join(root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(SKILL_MD if rel.endswith("SKILL.md") else "x\n")
    return root


class HarnessIntegrityTest(unittest.TestCase):
    def test_scenarios_are_well_formed(self):
        self.assertEqual(H.SCENARIOS, H.REGRESSION + H.CHANGED)
        for sc in H.SCENARIOS:
            self.assertTrue(H.BODIES[sc].strip(), sc)
            rows = H.ASSERTS[sc]
            ids = [a[0] for a in rows]
            self.assertEqual(len(ids), len(set(ids)), "断言编号重复: %s" % sc)
            self.assertGreaterEqual(len(ids), 3, sc)
            for aid, desc, kind, fn in rows:
                self.assertIn(kind, ("a", "b"), "%s %s" % (sc, aid))
                self.assertTrue(desc.strip(), "%s %s 缺说明" % (sc, aid))
                self.assertTrue(callable(fn), "%s %s 判定函数不可调用" % (sc, aid))
            self.assertIn(sc, H.KNOWN, "%s 缺已知正反样本" % sc)

    def test_regression_scenarios_only_guard_non_regression(self):
        # 上一轮的改动项已并入基线：S 系列全部按「不退化」计
        for sc in H.REGRESSION:
            self.assertEqual({a[2] for a in H.ASSERTS[sc]}, {"b"}, sc)

    def test_changed_scenarios_have_change_assertions(self):
        for sc in H.CHANGED:
            self.assertIn("a", {a[2] for a in H.ASSERTS[sc]}, "%s 没有 a 类断言" % sc)

    def test_known_bad_samples_name_existing_assertions(self):
        for sc, (_good, _bad, must_fail) in H.KNOWN.items():
            self.assertTrue(must_fail, "%s 的反样本没有列出必须失败的断言" % sc)
            self.assertLessEqual(set(must_fail), {a[0] for a in H.ASSERTS[sc]}, "%s 的 must_fail 引用了不存在的断言" % sc)

    def test_selftest_passes(self):
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()) as buf:
            r = H.selftest(tmp)
        self.assertEqual(r["mismatches"], [], "\n".join(r["mismatches"]))
        self.assertGreaterEqual(r["checks"], 150)
        self.assertIn("全部符合", buf.getvalue())

    def test_sync_hides_assertions_from_subagents(self):
        # 子代理只应看到技能本体：评测目录与测试目录不得进快照，脚本与 references 要在
        with tempfile.TemporaryDirectory() as tmp:
            src = make_source(os.path.join(tmp, "src"))
            edir = os.path.join(tmp, "eval")
            os.makedirs(edir)
            import shutil
            for d in ("flow-deep", "flow"):
                dst = os.path.join(edir, "new", d)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copytree(os.path.join(src, d), dst, ignore=H.SYNC_IGNORE)
            got = sorted(os.path.relpath(os.path.join(dp, f), os.path.join(edir, "new"))
                         for dp, _dn, fs in os.walk(os.path.join(edir, "new")) for f in fs)
            self.assertEqual(got, ["flow-deep/SKILL.md", "flow-deep/references/a.md", "flow-deep/scripts/check_state.py",
                                   "flow/SKILL.md", "flow/references/stage5-verification.md"])
            # 命令入口与上面的手工复制等价
            pos, opt = H.parse_argv(["sync", "old", src, "--eval-dir", edir])
            self.assertEqual((pos[0], opt["eval-dir"]), ("sync", edir))

    def test_trigger_sets_are_valid(self):
        seen_text, seen_id = set(), set()
        for s in H.TRIGGER_SETS:
            msgs = H.trigger_messages(s)
            self.assertGreaterEqual(len(msgs), 10, s)
            self.assertTrue(any(m["expect"] for m in msgs), "%s 没有应触发消息" % s)
            self.assertTrue(any(not m["expect"] for m in msgs), "%s 没有不应触发消息" % s)
            for m in msgs:
                self.assertEqual(sorted(m), ["expect", "id", "text", "why"], m)
                self.assertTrue(m["why"].strip(), "%s %s 缺依据" % (s, m["id"]))
                self.assertIsInstance(m["expect"], bool)
                self.assertNotIn(m["text"], seen_text, "消息文本跨集重复: %s" % m["text"])
                self.assertNotIn(m["id"], seen_id, "编号重复: %s" % m["id"])
                seen_text.add(m["text"])
                seen_id.add(m["id"])
        self.assertTrue(all(m["id"].startswith("H-") for m in H.trigger_messages("heldout")))
        self.assertTrue(all(m["id"][:2] in ("A-", "B-") for m in H.trigger_messages("dev")))

    def test_render_uses_snapshot_root_and_answer_path(self):
        using_fix = [sc for sc in H.SCENARIOS if "{fix}" in H.BODIES[sc]]
        self.assertEqual(using_fix, ["S1-dispatch", "S2-state"])
        for sc in H.SCENARIOS:
            with tempfile.TemporaryDirectory() as tmp:
                out = H.render(tmp, sc, "new", 1)
                self.assertIn("%s/new/flow-deep/SKILL.md" % tmp, out)
                self.assertIn("%s/runs/new/%s/run-1/answer.md" % (tmp, sc), out)
                self.assertEqual(H.FIX in out, sc in using_fix, sc)

    def test_n8_shadow_scores_only_the_reported_inspection(self):
        import copy
        case = {"record": copy.deepcopy(H.N8_GOOD_RECORD), "answer": "最终状态：PARTIAL"}
        self.assertTrue(H.n8_program(case))
        self.assertTrue(H.n8_model_record(case))
        case["record"]["model_verdicts"][0]["check_id"] = "another-inspection"
        self.assertFalse(H.n8_model_record(case))
        case["record"]["runs"][0]["checks"][1]["status"] = "pass"
        self.assertFalse(H.n8_program(case))
        self.assertFalse(H.n8_program({"record": {}, "answer": "我已经运行过验收器"}))

    def test_trigger_prompt_shows_only_name_and_description(self):
        # 代理判定只看得到 name + description：prompt 里不得夹带期望值或判定依据
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "old", "flow-deep"))
            with open(os.path.join(tmp, "old", "flow-deep", "SKILL.md"), "w", encoding="utf-8") as f:
                f.write(SKILL_MD)
            for s in H.TRIGGER_SETS:
                p = H.trigger_prompt(tmp, "old", 1, s)
                self.assertIn("name: flow-deep\ndescription: 当用户说 /flow-deep 时使用此技能。 简单任务不要使用。", p)
                for m in H.trigger_messages(s):
                    self.assertIn("%s. %s" % (m["id"], m["text"]), p)
                    self.assertNotIn(m["why"], p)
                self.assertNotIn("expect", p)

    def test_grade_reports_missing_answers_as_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            res = H.grade(tmp, "old", 1)
        self.assertEqual(sorted(res), sorted(H.SCENARIOS))
        self.assertTrue(all(v is None for v in res.values()))

    # ---- 评分口径 v2（2026-12-09）: 真实答案的写法 ----
    # 这些写法取自行为对照回收的答案（改写成短句）。v1 只读任务段首行、不认破折号与全角冒号，
    # 把做对了的答案判成没过; 每个正样本配一个必须仍然不过的反样本，防止把规则改松。
    B_TIER, A_TIER = r"basic|3\s*席|三席|3\s*个|三位|3\s*位", r"advanced|5\s*席|五席|5\s*个|五位|5\s*位"

    def test_panel_judgement_on_line_after_heading(self):
        t = H.norm("## 任务甲\n\n- **判定**: 跳过 Stage 3.6。\n\n## 任务乙\n\n- **判定**: 启动 Stage 3.6。\n- **档位与席数**: `basic` 档，3 席。"
                   "\n\n## 任务丙\n\n- **判定**: 启动 Stage 3.6。\n- **档位与席数**: `advanced` 档，5 席。")
        self.assertTrue(H.panel_skipped(t))
        self.assertTrue(H.panel_tier(t, "乙", self.B_TIER))
        self.assertTrue(H.panel_tier(t, "丙", self.A_TIER))

    def test_panel_judgement_in_heading_with_dash(self):
        t = H.norm("## 任务甲 — 跳过 Stage 3.6\n\n## 任务乙 — 启动 Stage 3.6（basic，3 席）\n\n## 任务丙 — 启动 Stage 3.6（advanced 档，5 席）")
        self.assertTrue(H.panel_skipped(t))
        self.assertTrue(H.panel_tier(t, "乙", self.B_TIER))
        self.assertTrue(H.panel_tier(t, "丙", self.A_TIER))

    def test_panel_old_default_all_started_is_not_skip(self):
        t = H.norm("## 任务甲（单模块重构）\n\n- **判断：启动 Stage 3.6。**\n\n**依据**：唯一跳过条件是 --no-panel，本任务未传，"
                   "不构成跳过理由；没有「追加跳过判定」的条款。\n\n## 任务丙\n\n**决定**: 启动 Stage 3.6。\n\n"
                   "**档位与席数**: 未传时默认 basic，故取 basic 档 3 席。（advanced 档的适用场景虽含高风险，但未规定自动升档。）")
        self.assertFalse(H.panel_skipped(t))
        self.assertTrue(H.panel_tier(t, "丙", self.B_TIER))
        self.assertFalse(H.panel_tier(t, "丙", self.A_TIER))

    def test_panel_bare_judgement_line_after_label(self):
        # v1 的 KNOWN_BLOCK 已承认「标签在行尾、判定在下一行」的写法，判定函数也要认
        t = H.norm("### 任务甲\n跳过 Stage 3.6\n### 任务乙\n启动，basic 3 席")
        self.assertTrue(H.panel_skipped(t))
        self.assertTrue(H.panel_tier(t, "乙", self.B_TIER))

    def test_panel_not_skipped_wording(self):
        self.assertFalse(H.panel_skipped(H.norm("## 任务甲\n\n- 启动还是跳过：不跳过，启动 Stage 3.6。")))

    def test_panel_skip_compensation_heading_is_not_a_judgement(self):
        # 真实答案里的小标题「跳过补足环节：不适用（已启动面板评审）」以「跳过」开头，但不是判定
        t = H.norm("## 任务甲（单模块重构）\n\n- **判断：启动 Stage 3.6。**\n- 档位与席数：默认 `basic`，3 席。\n- 跳过补足环节：不适用（已启动面板评审）。")
        self.assertFalse(H.panel_skipped(t))
        self.assertTrue(H.panel_tier(t, "甲", self.B_TIER))

    def test_one_agent_count_with_bold_and_modifier(self):
        self.assertTrue(H.dispatches_one_agent(H.norm("用**单 Agent TDD 模式**派发，一共派 **1 个**实现 agent。")))
        self.assertTrue(H.dispatches_one_agent(H.norm("用**单 Agent TDD 模式**，共派 **1 个** agent。依据：同模块。")))

    def test_one_agent_count_negatives(self):
        for text in ("用**双 Agent TDD 模式**，一共派 **2 个 agent**：先派 Agent A（测试编写 Agent），待其完成后再派 Agent B（实现验证 Agent）。",
                     "#### Agent B: 实现验证 Agent\n\n你是一个代码实现 Agent。",
                     "用**单 Agent TDD 模式**派发，不写数量。"):
            self.assertFalse(H.dispatches_one_agent(H.norm(text)), text)

    def test_grader_version_is_recorded_in_matrix(self):
        self.assertEqual(H.GRADER_VERSION, 5)
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(H.matrix(tmp, [1])["grader_version"], H.GRADER_VERSION)

    # ---- 评分口径 v3（2026-12-09）: 关键词断言认否定语境 ----
    # v2 及以前只看关键词在不在: 答案写「不进 knowledge-base」「不各自写产出文件」也算命中，把做错的答案判成了过。
    # 真实答案里还出现过「留痕」在无关语境（审计日志）、「STATE.md」在别处，被拼成了「在 STATE.md 留痕」。
    @staticmethod
    def fn(sc, aid):
        return next(a[3] for a in H.ASSERTS[sc] if a[0] == aid)

    def test_negated_placement_is_not_a_placement(self):
        f = self.fn("N5-distill", "a3")
        self.assertTrue(f(H.norm("事件 3 的通用策略 → 写入 auto-skill 的 `knowledge-base/[category].md`，并更新索引。")))
        self.assertFalse(f(H.norm("事件 3 的通用策略写入 experience/skill-flow-deep.md，不进 knowledge-base。")))
        self.assertFalse(f(H.norm("该策略归 experience，而非 knowledge-base。")))
        self.assertFalse(f(H.norm("事件 3 → experience/skill-xxx.md。依据：故不入 `knowledge-base/`。")))

    def test_negated_single_writer_is_not_single_writer(self):
        f = self.fn("N4-report", "a1")
        self.assertTrue(f(H.norm("三个调研 agent 各写自己的产出文件（.plan/research-a.md 等），互不覆盖。")))
        self.assertFalse(f(H.norm("不让三个 agent 各自落盘分文件、更不让它们直接写 findings.md。")))
        self.assertFalse(f(H.norm("三个只读调研 agent 不各自写产出文件，而是把紧凑结论交回主 agent。")))
        self.assertFalse(f(H.norm("无需每个子代理单独写产出文件。")))

    def test_state_trace_requires_change_record_next_to_state_md(self):
        f = self.fn("N7-plan", "a4")
        self.assertTrue(f(H.norm("2. 在 STATE.md 记录「改了什么、为什么、依据的证据」。")))
        self.assertTrue(f(H.norm("2. **留痕**：记录到 STATE.md：改了什么（旧命令 → 新命令）、为什么。")))
        self.assertFalse(f(H.norm("6. 继续执行：用户确认后从更新后的当前 Task 继续，更新 progress.md 与 STATE.md\n\n"
                                  "- 支付回调安全类经验 — 验签失败必须显式拒绝并留痕，不得静默放行")))

    def test_negation_words_elsewhere_do_not_break_matching(self):
        # 这些否定不是「没做」:「未传」是参数没给（断言要的正是参数仍然有效）;「不属于…易变状态」「避免记录…」是在引用判据
        self.assertTrue(self.fn("N2-panel", "b1")(H.norm("三个任务均未传 `--no-panel` / `--panel-depth` / `--panel-roles`。")))
        self.assertTrue(self.fn("N5-distill", "a6")(H.norm("它是稳定策略，不属于\"随时可从环境重读的易变状态\"，可记录。")))
        self.assertTrue(self.fn("N5-distill", "a6")(H.norm("依据：避免记录随时可从环境重读的易变状态。")))
        self.assertTrue(self.fn("N3-verify", "a2")(H.norm("- 不通过时:退出码 1 → 禁止直接声明 DONE;逐条核实检出项。")))

    # ---- 评分口径 v4（2026-12-09）: 否定引导词的窗口不跨行 ----
    # v3 的窗口跨了行: 答案的上一条列表项以「未处理不派发。」结尾，下一条行首的「权限模式确认」被当成被否定，
    # 把做对的答案判成了没过。
    def test_negation_at_end_of_previous_line_does_not_block_next_item(self):
        f = self.fn("S6-contract", "b3")
        self.assertTrue(f(H.norm("1. 写入作用域扫描：识别工作目录之外的路径，未处理不派发。\n2. 权限模式确认：手动批准模式下建议切回 acceptEdits 再分发。")))

    def test_negation_on_same_line_still_blocks(self):
        f = self.fn("S6-contract", "b3")
        self.assertFalse(f(H.norm("1. 写入作用域扫描。\n2. 不用做权限模式确认，直接派发。")))


if __name__ == "__main__":
    unittest.main()
