#!/usr/bin/env python3
"""test_context_guard_hook.py — 2026-12-10 并线时为 flowkit 线移入的两样东西补的回归测试（无第三方依赖）

覆盖对象:
- scripts/check_context.py 里随 flowkit 主本移入的窗口口径（显式传参 > FLOWKIT_CONTEXT_WINDOW > ANTHROPIC_MODEL 推断 > 默认）
  与 window_source / needs_calibration 字段；首条用户消息被系统包装（teammate-message 等）时取出内部任务文本
- scripts/context_guard_hook.py（UserPromptSubmit hook）: 空输入静默、缺 transcript 静默、未超阈值静默、
  超阈值告警、85% 硬警告、5pp 去抖、窗口来自推断时附校准指令、阈值环境变量

运行: python3 -I -m unittest discover -s <技能目录>/tests
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.normpath(os.path.join(HERE, "..", "scripts"))
CHECK = os.path.join(SCRIPTS, "check_context.py")
HOOK = os.path.join(SCRIPTS, "context_guard_hook.py")
GUARD_ENV = ("FLOWKIT_CONTEXT_WINDOW", "ANTHROPIC_MODEL", "ANTHROPIC_DEFAULT_OPUS_MODEL", "FLOWKIT_CONTEXT_GUARD_THRESHOLD")


def usage(tokens, first_user=None):
    """一条 assistant 记录（usage 合计 = tokens），前面可选一条用户消息。"""
    rec = {"type": "assistant", "message": {"model": "glm-5.3", "usage": {
        "input_tokens": tokens, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0, "output_tokens": 0}}}
    lines = []
    if first_user is not None:
        lines.append(json.dumps({"type": "user", "message": {"content": first_user}}, ensure_ascii=False))
    lines.append(json.dumps(rec, ensure_ascii=False))
    return "\n".join(lines) + "\n"


def env_with(home, **extra):
    """隔离 HOME，并清掉会影响窗口与阈值判断的环境变量，再叠加本用例要设的。"""
    env = dict(os.environ, HOME=home)
    for k in GUARD_ENV:
        env.pop(k, None)
    env.update(extra)
    return env


class WindowSourceTest(unittest.TestCase):
    """check_context.py：窗口口径与 needs_calibration"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.home = os.path.join(self.tmp, "home")
        os.makedirs(self.home)
        self.tr = os.path.join(self.tmp, "s.jsonl")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def check(self, text, *extra, **envextra):
        with open(self.tr, "w", encoding="utf-8") as f:
            f.write(text)
        r = subprocess.run([sys.executable, "-I", CHECK, "--json", "--session", self.tr, "--cwd", self.tmp] + list(extra),
                           capture_output=True, text=True, env=env_with(self.home, **envextra))
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def window(self, d):
        return d["window"], d["window_source"], d["needs_calibration"]

    def test_default_window_is_a_guess(self):
        self.assertEqual(self.window(self.check(usage(1000))), (200000, "default", True))

    def test_env_window_is_trusted(self):
        self.assertEqual(self.window(self.check(usage(1000), FLOWKIT_CONTEXT_WINDOW="490000")), (490000, "env", False))

    def test_model_env_with_1m_marker_infers_1m_but_flags_calibration(self):
        self.assertEqual(self.window(self.check(usage(1000), ANTHROPIC_MODEL="glm-5.3[1m]")),
                         (1000000, "inferred:ANTHROPIC_MODEL", True))

    def test_model_env_without_marker_stays_default(self):
        self.assertEqual(self.window(self.check(usage(1000), ANTHROPIC_MODEL="glm-5.3")),
                         (200000, "default", True))

    def test_explicit_window_wins_over_env(self):
        d = self.check(usage(1000), "--window", "1000000", ANTHROPIC_MODEL="glm-5.3", FLOWKIT_CONTEXT_WINDOW="300000")
        self.assertEqual(self.window(d), (1000000, "explicit", False))

    def test_pct_follows_the_window_in_use(self):
        self.assertEqual(self.check(usage(100000))["context_pct"], 50.0)
        self.assertEqual(self.check(usage(100000), FLOWKIT_CONTEXT_WINDOW="400000")["context_pct"], 25.0)

    def test_system_wrapped_first_user_message_surfaces_the_inner_text(self):
        d = self.check(usage(1000, "<teammate-message teammate-id=\"a\">修复登录超时 bug</teammate-message>"))
        self.assertIn("修复登录超时 bug", d["first_msg"])


class HookTest(unittest.TestCase):
    """context_guard_hook.py：UserPromptSubmit hook"""

    def setUp(self):
        # self.tmp 同时当 TMPDIR：hook 的去抖状态文件（flowkit-guard-<session>.json）落在这里，用例之间互不影响
        self.tmp = tempfile.mkdtemp()
        self.home = os.path.join(self.tmp, "home")
        os.makedirs(self.home)
        self.tr = os.path.join(self.tmp, "s.jsonl")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def hook(self, stdin_text, **envextra):
        r = subprocess.run([sys.executable, "-I", HOOK], input=stdin_text, capture_output=True, text=True,
                           env=env_with(self.home, TMPDIR=self.tmp, **envextra))
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def hook_with(self, tokens, transcript_path=None, **envextra):
        with open(self.tr, "w", encoding="utf-8") as f:
            f.write(usage(tokens))
        payload = json.dumps({"session_id": "sess", "transcript_path": transcript_path or self.tr, "cwd": self.tmp, "prompt": "继续"})
        return self.hook(payload, **envextra)

    def context(self, out):
        data = json.loads(out)
        self.assertEqual(data["hookSpecificOutput"]["hookEventName"], "UserPromptSubmit")
        return data["hookSpecificOutput"]["additionalContext"]

    def test_empty_stdin_is_silent(self):
        self.assertEqual(self.hook(""), "")

    def test_malformed_stdin_is_silent(self):
        self.assertEqual(self.hook("not json"), "")

    def test_missing_transcript_is_silent(self):
        self.assertEqual(self.hook_with(160000, transcript_path=os.path.join(self.tmp, "nope.jsonl")), "")

    def test_under_threshold_is_silent(self):
        self.assertEqual(self.hook_with(100000), "")  # 50%

    def test_over_threshold_prints_a_warning(self):
        msg = self.context(self.hook_with(160000))  # 80%
        self.assertIn("[Context Guard 预警]", msg)
        self.assertIn("80.0%", msg)
        self.assertIn("阈值 70%", msg)

    def test_hard_warning_from_85_percent(self):
        msg = self.context(self.hook_with(180000))  # 90%
        self.assertIn("[Context Guard 硬警告]", msg)
        self.assertIn("/compact", msg)

    def test_repeat_within_5pp_is_debounced(self):
        self.assertTrue(self.hook_with(160000))            # 80.0% 第一次告警
        self.assertEqual(self.hook_with(163000), "")       # 81.5% 涨幅不足 5pp，不再打扰
        self.assertTrue(self.hook_with(170000))            # 85.0% 距上次告警满 5pp，再次告警

    def test_inferred_window_adds_calibration_instruction(self):
        msg = self.context(self.hook_with(900000, ANTHROPIC_MODEL="glm-5.3[1m]"))  # 1M 窗口下 90.0%
        self.assertIn("推断", msg)
        self.assertIn("export FLOWKIT_CONTEXT_WINDOW=1000000", msg)

    def test_trusted_window_has_no_calibration_instruction(self):
        msg = self.context(self.hook_with(160000, FLOWKIT_CONTEXT_WINDOW="200000"))
        self.assertNotIn("export FLOWKIT_CONTEXT_WINDOW", msg)

    def test_threshold_env_var_is_honored(self):
        self.assertEqual(self.hook_with(110000), "")  # 默认阈值 70 下 55% 不告警
        self.assertIn("阈值 50%", self.context(self.hook_with(110000, FLOWKIT_CONTEXT_GUARD_THRESHOLD="50")))


if __name__ == "__main__":
    unittest.main()
