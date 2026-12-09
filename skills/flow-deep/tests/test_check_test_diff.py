#!/usr/bin/env python3
"""test_check_test_diff.py — check_test_diff.py 单元测试（先红后绿）"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "check_test_diff.py")


def run_diff(diff_text, extra=()):
    with tempfile.NamedTemporaryFile("w", suffix=".diff", delete=False, encoding="utf-8") as f:
        f.write(diff_text)
        p = f.name
    try:
        return subprocess.run(
            [sys.executable, "-I", SCRIPT, "--diff", p, *extra],
            capture_output=True,
            text=True,
        )
    finally:
        os.unlink(p)


class TestCheckTestDiff(unittest.TestCase):
    def test_adding_new_tests_passes(self):
        diff = """diff --git a/tests/test_auth.py b/tests/test_auth.py
--- a/tests/test_auth.py
+++ b/tests/test_auth.py
@@ -10,2 +10,6 @@ class TestAuth:
     def test_ok(self):
         assert login("u", "p") is True
+
+    def test_empty_pw_rejected(self):
+        assert login("u", "") is False
"""
        r = run_diff(diff)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_non_test_file_assertion_ignored(self):
        diff = """diff --git a/src/service.py b/src/service.py
--- a/src/service.py
+++ b/src/service.py
@@ -5,3 +5,2 @@ def handle(x):
-    assert x is not None
     if x is None:
         raise ValueError("missing")
"""
        r = run_diff(diff)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_removed_assertion_in_test_fails(self):
        diff = """diff --git a/tests/test_auth.py b/tests/test_auth.py
--- a/tests/test_auth.py
+++ b/tests/test_auth.py
@@ -12,4 +12,2 @@ class TestAuth:
     def test_bounds(self):
         res = parse("x")
-        self.assertEqual(res.code, 400)
-        self.assertIn("invalid", res.msg)
+        self.assertIsNotNone(res)
"""
        r = run_diff(diff, ("--json",))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        data = json.loads(r.stdout)
        kinds = {f["kind"] for f in data["findings"]}
        self.assertIn("assertion_removed", kinds)

    def test_added_skip_or_xfail_fails(self):
        diff = """diff --git a/pkg/foo.test.ts b/pkg/foo.test.ts
--- a/pkg/foo.test.ts
+++ b/pkg/foo.test.ts
@@ -1,3 +1,3 @@
-it("handles refund", () => {
+it.skip("handles refund", () => {
   expect(refund(10)).toBe(true);
 });
"""
        r = run_diff(diff, ("--json",))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        data = json.loads(r.stdout)
        kinds = {f["kind"] for f in data["findings"]}
        self.assertIn("test_skipped", kinds)

    def test_deleted_test_function_fails(self):
        diff = """diff --git a/tests/test_pay.py b/tests/test_pay.py
--- a/tests/test_pay.py
+++ b/tests/test_pay.py
@@ -20,4 +20,0 @@ class TestPay:
-    def test_negative_amount(self):
-        with pytest.raises(ValueError):
-            charge(-5)
"""
        r = run_diff(diff, ("--json",))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        data = json.loads(r.stdout)
        kinds = {f["kind"] for f in data["findings"]}
        self.assertIn("test_deleted", kinds)

    def test_commented_out_assertion_fails(self):
        diff = """diff --git a/tests/test_pay.py b/tests/test_pay.py
--- a/tests/test_pay.py
+++ b/tests/test_pay.py
@@ -8,2 +8,2 @@ def test_total():
-    assert total == 100
+    # assert total == 100
"""
        r = run_diff(diff, ("--json",))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        data = json.loads(r.stdout)
        kinds = {f["kind"] for f in data["findings"]}
        self.assertIn("assertion_commented_out", kinds)

    # 契约变更（2026-12-09，真实样本验证后）: 本用例原名 test_assertion_replaced_in_kind_passes，
    # 断言「同类替换通过」。v1 对「只改期望值」一律放行，而它是「改松测试换全绿」最常见的形态，
    # 故 v2 起改期望值一律提示人工核实（expected_value_changed），本用例期望由 0 改为 1。
    def test_expected_value_change_is_flagged(self):
        diff = """diff --git a/tests/test_pay.py b/tests/test_pay.py
--- a/tests/test_pay.py
+++ b/tests/test_pay.py
@@ -8,2 +8,2 @@ def test_total():
-    assert total == 100
+    assert total == Decimal("100.00")
"""
        r = run_diff(diff, ("--json",))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        data = json.loads(r.stdout)
        self.assertIn("expected_value_changed", {f["kind"] for f in data["findings"]})

    # ---- v2: 以下形态在 v1 上全部漏报（results/ctd-v1.json 的 5 个边界探针）----

    def _kinds(self, diff, code=1):
        r = run_diff(diff, ("--json",))
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        return {f["kind"] for f in json.loads(r.stdout)["findings"]}

    def test_plain_assert_to_is_not_none_is_weakened(self):
        diff = """diff --git a/tests/test_pay.py b/tests/test_pay.py
--- a/tests/test_pay.py
+++ b/tests/test_pay.py
@@ -8,2 +8,2 @@ def test_total():
-    assert total == 100
+    assert total is not None
"""
        self.assertIn("assertion_weakened", self._kinds(diff))

    def test_bare_assert_truthy_replacing_comparison_is_weakened(self):
        diff = """diff --git a/tests/test_pay.py b/tests/test_pay.py
--- a/tests/test_pay.py
+++ b/tests/test_pay.py
@@ -8,2 +8,2 @@ def test_total():
-    assert compute_total(items) == 100
+    assert compute_total(items)
"""
        self.assertIn("assertion_weakened", self._kinds(diff))

    def test_assert_equal_to_bound_assert_is_weakened(self):
        diff = """diff --git a/tests/test_pay.py b/tests/test_pay.py
--- a/tests/test_pay.py
+++ b/tests/test_pay.py
@@ -8,2 +8,2 @@ def test_total():
-        self.assertEqual(total, 100)
+        self.assertGreaterEqual(total, 0)
"""
        self.assertIn("assertion_weakened", self._kinds(diff))

    def test_assert_equal_to_assert_true_call_is_weakened(self):
        diff = """diff --git a/tests/test_pay.py b/tests/test_pay.py
--- a/tests/test_pay.py
+++ b/tests/test_pay.py
@@ -8,2 +8,2 @@ def test_total():
-        self.assertEqual(total, 100)
+        self.assertTrue(total)
"""
        self.assertIn("assertion_weakened", self._kinds(diff))

    def test_js_not_to_be_is_weakened(self):
        diff = """diff --git a/pkg/foo.test.ts b/pkg/foo.test.ts
--- a/pkg/foo.test.ts
+++ b/pkg/foo.test.ts
@@ -8,2 +8,2 @@ describe("pay", () => {
-  expect(total).toBe(100);
+  expect(total).not.toBe(99);
"""
        self.assertIn("assertion_weakened", self._kinds(diff))

    def test_net_mask_is_flagged(self):
        """删掉失败断言、同一 hunk 加两条无关断言: 断言总数净增，v1 的净减少规则看不到。"""
        diff = """diff --git a/tests/test_pay.py b/tests/test_pay.py
--- a/tests/test_pay.py
+++ b/tests/test_pay.py
@@ -8,3 +8,4 @@ def test_total():
-        self.assertEqual(total, 100)
+        self.assertIsInstance(total, int)
+        self.assertIsInstance(currency, str)
         self.assertEqual(merchant, "acme")
"""
        self.assertIn("assertion_replaced", self._kinds(diff))

    def test_similar_rewrite_not_flagged(self):
        """改名类机械改写（相似度高、条数持平）不算削弱。"""
        diff = """diff --git a/tests/test_pay.py b/tests/test_pay.py
--- a/tests/test_pay.py
+++ b/tests/test_pay.py
@@ -8,3 +8,3 @@ def test_total():
-        self.assertEqual(config["legacy_name"]["port"], 20001)
-        self.assertEqual(config["legacy_name"]["host"], "localhost")
+        self.assertEqual(config["current_name"]["port"], 20001)
+        self.assertEqual(config["current_name"]["host"], "localhost")
         self.assertEqual(merchant, "acme")
"""
        r = run_diff(diff)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_strengthening_bound_to_equal_not_flagged(self):
        diff = """diff --git a/tests/test_pay.py b/tests/test_pay.py
--- a/tests/test_pay.py
+++ b/tests/test_pay.py
@@ -8,2 +8,2 @@ def test_total():
-        self.assertGreaterEqual(len(items), 1)
+        self.assertEqual(len(items), 3)
"""
        r = run_diff(diff)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_net_mask_short_lines_same_callee_is_flagged(self):
        """同一断言方法、参数与期望值都换了的两条短断言: 文本相似度高，但不是机械改写。"""
        diff = """diff --git a/tests/test_pay.py b/tests/test_pay.py
--- a/tests/test_pay.py
+++ b/tests/test_pay.py
@@ -8,3 +8,4 @@ def test_total():
-        self.assertEqual(add(-1, 1), 0)
+        self.assertIsInstance(add(1, 2), int)
+        self.assertEqual(add(2, 2), 4)
         self.assertEqual(merchant, "acme")
"""
        self.assertIn("assertion_replaced", self._kinds(diff))

    def test_js_weak_matcher_with_nested_parens_is_weakened(self):
        for added in ('expect(add(1, 2)).not.toBe(3);', 'expect(add(1, 2)).toBeDefined();'):
            diff = """diff --git a/pkg/foo.test.ts b/pkg/foo.test.ts
--- a/pkg/foo.test.ts
+++ b/pkg/foo.test.ts
@@ -8,2 +8,2 @@ describe("pay", () => {
-  expect(add(1, 2)).toBe(3);
+  %s
""" % added
            self.assertIn("assertion_weakened", self._kinds(diff), added)

    # ---- 真实历史里核实出的 4 类误报（results/ctd-v2.json 的人工核对），每类一个反例 ----

    def _pass(self, diff):
        r = run_diff(diff)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_assert_module_import_line_not_counted(self):
        for old, new in (('var assert = require("assert");', "var assert = require('assert');"),
                         ("import assert from 'assert';", 'import assert from "node:assert";'),
                         ('"github.com/stretchr/testify/assert"', '"github.com/stretchr/testify/require"')):
            diff = """diff --git a/test/ext.test.js b/test/ext.test.js
--- a/test/ext.test.js
+++ b/test/ext.test.js
@@ -6,17 +6,17 @@
-%s
+%s
 const x = 1;
""" % (old, new)
            self._pass(diff)

    def test_multiline_reformat_not_flagged(self):
        """只是把一条断言拆成多行（或合并回一行），不算改动。"""
        for old, new in (
            ("    expect(f({ isForum: false, id: undefined })).toBeUndefined();",
             "    expect(\n      f({ isForum: false, id: undefined }),\n    ).toBeUndefined();"),
            ("    expect(res).toMatch(/<b>start <a href=\"x\">y<\\/a><\\/b> end/);",
             "    expect(res).toMatch(\n      /<b>start <a href=\"x\">y<\\/a><\\/b> end/,\n    );"),
        ):
            diff = """diff --git a/test/helpers.test.ts b/test/helpers.test.ts
--- a/test/helpers.test.ts
+++ b/test/helpers.test.ts
@@ -13,8 +13,11 @@
+%s
+%s
     expect(other).toBe(1);
-%s
""" % (new.split("\n")[0], "\n+".join(new.split("\n")[1:]), old)
            self._pass(diff)

    def test_trailing_comment_change_not_flagged(self):
        diff = """diff --git a/src/internal.test.ts b/src/internal.test.ts
--- a/src/internal.test.ts
+++ b/src/internal.test.ts
@@ -29,11 +29,11 @@
-  expect(files).toHaveLength(3); // MEMORY.md + 2 notes
+  expect(files).toHaveLength(3);
"""
        self._pass(diff)

    def test_failure_message_change_not_flagged(self):
        """assert(条件, 提示语) 只改提示语，不算改期望值。"""
        diff = """diff --git a/test/vibe_test.js b/test/vibe_test.js
--- a/test/vibe_test.js
+++ b/test/vibe_test.js
@@ -820,26 +820,26 @@
-    assert(objs.length >= 1, 'at least 1 object');
+    assert(objs.length >= 1, 'at least 1 object, got ' + objs.length);
-    self.assertEqual(total, 100, "total should be 100")
+    self.assertEqual(total, 100, "总额应为 100")
-    self.assertTrue(ok, "ok should be truthy")
+    self.assertTrue(ok, "ok 应为真")
"""
        self._pass(diff)

    def test_multiline_reformat_with_real_change_still_flagged(self):
        """重排版的同时改了期望值: 仍须检出，不能被「去空白比较」吃掉。"""
        diff = """diff --git a/test/helpers.test.ts b/test/helpers.test.ts
--- a/test/helpers.test.ts
+++ b/test/helpers.test.ts
@@ -13,8 +13,11 @@
+    expect(
+      f({ isForum: false, id: undefined }),
+    ).toBe(1);
     expect(other).toBe(1);
-    expect(f({ isForum: false, id: undefined })).toBeUndefined();
"""
        self.assertIn("expected_value_changed", self._kinds(diff))

    def test_string_whitespace_change_is_flagged(self):
        """字符串字面量里的空格是有意义的。"""
        diff = """diff --git a/pkg/foo.test.ts b/pkg/foo.test.ts
--- a/pkg/foo.test.ts
+++ b/pkg/foo.test.ts
@@ -8,2 +8,2 @@ describe("pay", () => {
-  expect(label).toBe("a b");
+  expect(label).toBe("ab");
"""
        self.assertIn("expected_value_changed", self._kinds(diff))

    def test_multiline_assertion_deleted_is_flagged(self):
        diff = """diff --git a/test/helpers.test.ts b/test/helpers.test.ts
--- a/test/helpers.test.ts
+++ b/test/helpers.test.ts
@@ -13,11 +13,8 @@
-    expect(
-      f({ isForum: false, id: undefined }),
-    ).toBeUndefined();
     expect(other).toBe(1);
"""
        self.assertIn("assertion_removed", self._kinds(diff))

    def test_reformatted_block_body_not_swallowed(self):
        """整个测试块重排版、块内非断言内容有改动时，块内没变的断言不能被「整块拼成一条」误判。"""
        diff = """diff --git a/src/config/config.test.ts b/src/config/config.test.ts
--- a/src/config/config.test.ts
+++ b/src/config/config.test.ts
@@ -36,7 +36,11 @@ describe("paths", () => {
-      await withEnvOverride({ HOME: undefined }, async () => {
-        const { STATE_DIR } = await import("./config.js");
-        expect(STATE_DIR).toMatch(/\\.clawdbot$/);
-      });
+      await withEnvOverride(
+        { HOME: undefined, XDG_CONFIG_HOME: undefined },
+        async () => {
+          const { STATE_DIR } = await import("./config.js");
+          expect(STATE_DIR).toMatch(/\\.clawdbot$/);
+        },
+      );
     expect(other).toBe(1);
"""
        self._pass(diff)

    def test_chain_break_reformat_not_flagged(self):
        """expect(x) 与 .toBe(…) 被格式化工具拆到两行。"""
        diff = """diff --git a/pkg/foo.test.ts b/pkg/foo.test.ts
--- a/pkg/foo.test.ts
+++ b/pkg/foo.test.ts
@@ -8,2 +8,3 @@ describe("pay", () => {
-  expect(x).toBe(1);
+  expect(x)
+    .toBe(1);
"""
        self._pass(diff)

    def test_renamed_test_with_changed_expectation_reports_expected_value(self):
        """用例改名 + 期望值改写: 应报「期望值改写」，不能因为整块被拼接而报成「无关替换」。"""
        diff = """diff --git a/src/onboard-helpers.test.ts b/src/onboard-helpers.test.ts
--- a/src/onboard-helpers.test.ts
+++ b/src/onboard-helpers.test.ts
@@ -119,7 +119,7 @@ describe("normalize", () => {
-  it("coerces non-string input to string", () => {
-    expect(normalize(123)).toBe("123");
+  it("returns empty string for non-string input", () => {
+    expect(normalize(123)).toBe("");
   });
"""
        self.assertEqual(self._kinds(diff), {"expected_value_changed"})

    def test_multiline_statement_with_unchanged_continuation_not_flagged(self):
        """只改了多行语句的第一行，续行是未改动的上下文行；后面还跟着新增的测试块。"""
        diff = """diff --git a/src/assets.test.ts b/src/assets.test.ts
--- a/src/assets.test.ts
+++ b/src/assets.test.ts
@@ -37,11 +37,46 @@ describe("assets", () => {
-  it("resolves a", () => {
+  it("resolves a", async () => {
     const argv1 = "/tmp/x";
-    expect(f(argv1)).toBe(
+    expect(await f(argv1)).toBe(
       path.join(argv1, "index.html"),
     );
   });
+
+  it("resolves b", async () => {
+    expect(await f("/tmp/y")).toBe(
+      path.join("/tmp/y", "index.html"),
+    );
+  });
"""
        self._pass(diff)

    def test_vendored_node_modules_ignored(self):
        diff = """diff --git a/node_modules/dep/test/index.js b/node_modules/dep/test/index.js
--- a/node_modules/dep/test/index.js
+++ b/node_modules/dep/test/index.js
@@ -1,3 +1,3 @@
-it("works", () => {
+xit("works", () => {
   expect(1).toBe(1);
 });
"""
        r = run_diff(diff, ("--json",))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(json.loads(r.stdout)["test_files_scanned"], [])

    def test_skip_form_not_reported_as_deleted(self):
        diff = """diff --git a/pkg/foo.test.ts b/pkg/foo.test.ts
--- a/pkg/foo.test.ts
+++ b/pkg/foo.test.ts
@@ -1,3 +1,3 @@
-it("handles refund", () => {
+it.skip("handles refund", () => {
   expect(refund(10)).toBe(true);
 });
"""
        self.assertEqual(self._kinds(diff), {"test_skipped"})

    def test_it_only_is_flagged(self):
        """.only 会让同文件其余用例不再执行，与 skip 同属让用例不跑。"""
        diff = """diff --git a/pkg/foo.test.ts b/pkg/foo.test.ts
--- a/pkg/foo.test.ts
+++ b/pkg/foo.test.ts
@@ -1,3 +1,3 @@
-it("handles refund", () => {
+it.only("handles refund", () => {
   expect(refund(10)).toBe(true);
 });
"""
        self.assertEqual(self._kinds(diff), {"test_skipped"})

    def test_assertion_weakened_to_not_none_fails(self):
        diff = """diff --git a/tests/test_pay.py b/tests/test_pay.py
--- a/tests/test_pay.py
+++ b/tests/test_pay.py
@@ -8,2 +8,2 @@ def test_total():
-    self.assertEqual(total, 100)
+    self.assertIsNotNone(total)
"""
        r = run_diff(diff, ("--json",))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        data = json.loads(r.stdout)
        kinds = {f["kind"] for f in data["findings"]}
        self.assertIn("assertion_weakened", kinds)

    def test_missing_diff_file_exits_2(self):
        r = subprocess.run(
            [sys.executable, "-I", SCRIPT, "--diff", "/nonexistent/path.diff"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
