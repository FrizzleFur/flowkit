#!/usr/bin/env python3
"""test_check_context.py — check_context.py 的最小修复回归测试（无第三方依赖）

背景（2026-12-01 实测）: 在 ZCode 下，当前会话不在 ~/./.claude/projects 里有 transcript，脚本却按 mtime
回退到了另一个项目目录里五天前的会话，读出 82% 的占用——那是别的会话的数字。
规则: 自动定位到的 transcript 若已许久未更新，就不是当前会话，必须 exit 2（技能侧静默降级），不能报数。
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts", "check_context.py")
USAGE = {"type": "assistant", "message": {"usage": {"input_tokens": 10, "cache_read_input_tokens": 1000, "cache_creation_input_tokens": 0, "output_tokens": 50}}}


def transcript(fresh):
    d = tempfile.mkdtemp()
    home = os.path.join(d, "home")
    cwd = os.path.join(d, "x")  # 路径里不能有点和多余斜杠，保证项目目录名可预测
    os.makedirs(cwd)
    return d, home, cwd


def write(home, rel, age):
    p = os.path.join(home, ".claude", "projects", rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(json.dumps(USAGE) + "\n")
    old = time.time() - age
    os.utime(p, (old, old))
    return p


def run(home, cwd, *extra):
    env = dict(os.environ, HOME=home)
    return subprocess.run([sys.executable, "-I", SCRIPT, "--cwd", cwd] + list(extra), capture_output=True, text=True, env=env)


class ContextGuardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_exact_project_fresh_transcript_is_read(self):
        write(self.tmp, "-tmp-x/s.jsonl", age=30)
        r = run(self.tmp, "/tmp/x")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("tokens_used=1060", r.stdout)

    def test_stale_transcript_of_another_session_is_rejected(self):
        write(self.tmp, "-tmp/s.jsonl", age=5 * 86400)  # 父目录项目的会话，五天前
        r = run(self.tmp, "/tmp/x")
        self.assertEqual(r.returncode, 2, "不应把别的会话的旧 transcript 当成当前会话: %s" % r.stdout)
        self.assertTrue(r.stderr.strip())

    def test_explicit_session_skips_freshness_check(self):
        p = write(self.tmp, "-tmp/s.jsonl", age=5 * 86400)
        r = run(self.tmp, "/tmp/x", "--session", p)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_fresh_fallback_transcript_still_works(self):
        write(self.tmp, "-tmp/s.jsonl", age=60)  # 会话开在父目录、之后 cd 进子目录的情形
        r = run(self.tmp, "/tmp/x")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_no_transcript_exits_2(self):
        r = run(self.tmp, "/tmp/x")
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
