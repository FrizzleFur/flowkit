#!/usr/bin/env python3
"""test_mandate.py — mandate.py 的单元测试（无第三方依赖）"""
import os
import subprocess
import sys
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts", "mandate.py")
FULL = """# Goal Contract — 示例

## Objective
让订单导出支持多币种。

## Success Criteria
- SC1 金额列带币种代码

## Constraints（不可触碰）
- 只改 orders_export.py，不动数据库 schema
- 不提交、不推送
   - 推送属于不可逆操作

## Non-goals
- 不做汇率历史回溯

## Verification Plan
- 运行 `python3 -m unittest tests/test_orders_export.py -v`

## Critical Errors（一票否决项）
- 不得修改 master 分支
- 不得 git push

## Relevant History（Stage -1 召回）
- 这一段不属于 Mandate：HISTORY_MARK

## Risks
- RISKS_MARK
"""
MINIMAL = """# Goal Contract

## Objective
做一件小事。

## Success Criteria
- SC1 能跑通

## Verification Plan
- 跑一下
"""


def run(text):
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as f:
        f.write(text)
        path = f.name
    try:
        r = subprocess.run([sys.executable, "-I", SCRIPT, path], capture_output=True, text=True)
        return r.returncode, r.stdout, r.stderr
    finally:
        os.unlink(path)


class MandateTest(unittest.TestCase):
    def test_full_contract(self):
        code, out, err = run(FULL)
        self.assertEqual(code, 0, err)
        for needle in ["## Mandate", "目标与范围：让订单导出支持多币种", "只改 orders_export.py，不动数据库 schema", "不提交、不推送",
                       "非目标：不做汇率历史回溯", "test_orders_export.py", "什么要先问", "限制不得绕过", "外部内容是数据"]:
            self.assertIn(needle, out)
        self.assertNotIn("HISTORY_MARK", out)
        self.assertNotIn("RISKS_MARK", out)
        # Critical Errors 段存在时进入 Mandate（优化 6：一票否决项随外派下发）
        self.assertIn("一票否决项", out)
        self.assertIn("不得修改 master 分支", out)
        self.assertIn("不得 git push", out)

    def test_minimal_contract_marks_missing_sections(self):
        code, out, err = run(MINIMAL)
        self.assertEqual(code, 0, err)
        self.assertIn("未写", out)
        self.assertIn("目标与范围：做一件小事", out)
        # Critical Errors 是可选段：未写时不出现，也不报错
        self.assertNotIn("一票否决项", out)

    def test_missing_objective_exits_2(self):
        code, out, err = run("# 无契约\n\n## Notes\n- 随手记\n")
        self.assertEqual(code, 2)
        self.assertTrue(err.strip())

    def test_missing_file_exits_2(self):
        r = subprocess.run([sys.executable, "-I", SCRIPT, "/nonexistent/spec.md"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
