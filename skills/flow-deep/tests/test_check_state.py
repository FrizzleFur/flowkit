#!/usr/bin/env python3
"""test_check_state.py — check_state.py 的单元测试（无第三方依赖）"""
import os
import subprocess
import sys
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts", "check_state.py")
BASE = """# Flow-Deep State

## Current Position
Stage: 4
Phase: 2
Status: %s
Waiting on: %s
Latest return: %s

## Phase Progress

| Phase | Description | Status | Key Decision |
|-------|-------------|--------|--------------|
| 1 | 摸清接口 | completed | - |
"""


def run(status, waiting, ret):
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as f:
        f.write(BASE % (status, waiting, ret))
        path = f.name
    try:
        r = subprocess.run([sys.executable, "-I", SCRIPT, path], capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr
    finally:
        os.unlink(path)


class CheckStateTest(unittest.TestCase):
    def test_valid_combinations(self):
        for args in [("executing", "user", "BLOCKED"), ("executing", "agent", "DONE"), ("verifying", "external", "none"),
                     ("completed", "none", "DONE"), ("executing", "none", "DONE_WITH_CONCERNS")]:
            code, out = run(*args)
            self.assertEqual(code, 0, "%s → %s" % (args, out))

    def test_unresolved_blocker_cannot_wait_on_nobody(self):
        for args in [("executing", "none", "BLOCKED"), ("executing", "none", "NEEDS_CONTEXT")]:
            code, out = run(*args)
            self.assertEqual(code, 1, "%s 应不通过" % (args,))

    def test_completed_cannot_still_be_waiting(self):
        for args in [("completed", "agent", "DONE"), ("completed", "user", "BLOCKED")]:
            code, out = run(*args)
            self.assertEqual(code, 1, "%s 应不通过" % (args,))

    def test_invalid_values(self):
        for args in [("finished", "none", "DONE"), ("executing", "somebody", "DONE"), ("executing", "none", "FAILED")]:
            code, out = run(*args)
            self.assertEqual(code, 1, "%s 应不通过" % (args,))

    def test_missing_fields_fail(self):
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as f:
            f.write("# Flow-Deep State\n\n## Current Position\nStage: 4\nStatus: executing\n\n## Phase Progress\n\n| Status |\n|---|\n| completed |\n")
            path = f.name
        try:
            r = subprocess.run([sys.executable, "-I", SCRIPT, path], capture_output=True, text=True)
        finally:
            os.unlink(path)
        self.assertEqual(r.returncode, 1)
        self.assertIn("Waiting on", r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
