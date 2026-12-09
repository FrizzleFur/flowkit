#!/usr/bin/env python3
"""test_dream_audit.py — dream_audit.py 单元测试（先红后绿）"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "dream_audit.py")


def build_store(tmp, exp_index, exp_files, kb_index=None, kb_files=None):
    os.makedirs(os.path.join(tmp, "experience"), exist_ok=True)
    os.makedirs(os.path.join(tmp, "knowledge-base"), exist_ok=True)
    with open(os.path.join(tmp, "experience", "_index.json"), "w", encoding="utf-8") as f:
        json.dump(exp_index, f, ensure_ascii=False, indent=2)
    for name, body in exp_files.items():
        with open(os.path.join(tmp, "experience", name), "w", encoding="utf-8") as f:
            f.write(body)
    with open(os.path.join(tmp, "knowledge-base", "_index.json"), "w", encoding="utf-8") as f:
        json.dump(kb_index or {"categories": []}, f, ensure_ascii=False, indent=2)
    for name, body in (kb_files or {}).items():
        with open(os.path.join(tmp, "knowledge-base", name), "w", encoding="utf-8") as f:
            f.write(body)


def run_audit(root, extra=()):
    return subprocess.run(
        [sys.executable, "-I", SCRIPT, "--root", root, "--today", "2026-12-09", "--json", *extra],
        capture_output=True,
        text=True,
    )


class TestDreamAudit(unittest.TestCase):
    def test_clean_store_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            build_store(
                tmp,
                {"skills": [{"skillId": "flow", "file": "skill-flow.md", "keywords": ["a", "b"], "lastUpdated": "2026-12-01"}]},
                {"skill-flow.md": "## 条目 1\n正常内容\n"},
            )
            r = run_audit(tmp)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            d = json.loads(r.stdout)
            self.assertEqual(d["issues_count"], 0)

    def test_detects_keyword_bloat_and_entry_bloat(self):
        with tempfile.TemporaryDirectory() as tmp:
            kws = [f"k{i}" for i in range(60)]
            entries = "\n".join(f"## 条目 {i}\n内容\n" for i in range(25))
            build_store(
                tmp,
                {"skills": [{"skillId": "flow-deep", "file": "skill-flow-deep.md", "keywords": kws, "lastUpdated": "2026-12-01"}]},
                {"skill-flow-deep.md": entries},
            )
            r = run_audit(tmp)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            kinds = {x["kind"] for x in json.loads(r.stdout)["issues"]}
            self.assertIn("keyword_bloat", kinds)
            self.assertIn("entry_bloat", kinds)

    def test_detects_broken_wikilink_and_missing_indexed_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            build_store(
                tmp,
                {"skills": [
                    {"skillId": "flow", "file": "skill-flow.md", "keywords": ["a"], "lastUpdated": "2026-12-01"},
                    {"skillId": "ghost", "file": "skill-ghost.md", "keywords": ["g"], "lastUpdated": "2026-12-01"},
                ]},
                {"skill-flow.md": "## 条目 1\n关联 [[skill-not-exist]]\n"},
            )
            r = run_audit(tmp)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            kinds = {x["kind"] for x in json.loads(r.stdout)["issues"]}
            self.assertIn("broken_link", kinds)
            self.assertIn("missing_file", kinds)

    def test_detects_stale_entry_and_duplicate_keywords(self):
        with tempfile.TemporaryDirectory() as tmp:
            build_store(
                tmp,
                {"skills": [{"skillId": "old", "file": "skill-old.md", "keywords": ["dup", "DUP", "ok"], "lastUpdated": "2026-06-01"}]},
                {"skill-old.md": "## 条目 1\n旧记录\n"},
            )
            r = run_audit(tmp)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            kinds = {x["kind"] for x in json.loads(r.stdout)["issues"]}
            self.assertIn("stale_entry", kinds)
            self.assertIn("duplicate_keywords", kinds)

    def test_ignores_code_spans_and_posix_classes(self):
        with tempfile.TemporaryDirectory() as tmp:
            build_store(
                tmp,
                {"skills": [{"skillId": "flow", "file": "skill-flow.md", "keywords": ["a"], "lastUpdated": "2026-12-01"}]},
                {"skill-flow.md": "## 条目 1\n正则 `[[:<:]]` 与代码 `[[not-a-link]]` 不应误报\n```\n[[also-code]]\n```\n正常引用 [[skill-flow]]\n"},
            )
            r = run_audit(tmp)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_missing_root_exits_2(self):
        r = run_audit("/nonexistent/auto-skill-dir")
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
