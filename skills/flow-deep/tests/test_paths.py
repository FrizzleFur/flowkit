#!/usr/bin/env python3
"""test_paths.py — 技能内不写死安装位置的回归测试

背景: 技能同时安装在 ~/.agents/skills（ZCode）与 ~/.claude/skills（Claude Code），写死任何一个都会在
另一处失效。规则: AI 会读取的文件（SKILL.md 与 references）只允许用 <本技能目录>、<技能根目录> 两个占位符，
唯一的例外是 SKILL.md 里定义占位符的那几行。
"""
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.normpath(os.path.join(HERE, ".."))
HARD = re.compile(r"~/\.claude/skills|~/\.agents/skills|/Users/[^/\s]+/\.claude/skills")


class PathsTest(unittest.TestCase):
    def test_no_hardcoded_skill_paths(self):
        offenders = []
        for root, dirs, files in os.walk(SKILL_DIR):
            dirs[:] = [d for d in dirs if d not in ("tests", "__pycache__")]
            for f in files:
                if not f.endswith(".md"):
                    continue
                p = os.path.join(root, f)
                for i, line in enumerate(open(p, encoding="utf-8").read().split("\n"), 1):
                    if HARD.search(line) and "本技能目录" not in line:
                        offenders.append("%s:%d %s" % (os.path.relpath(p, SKILL_DIR), i, line.strip()[:70]))
        self.assertEqual(offenders, [], "\n".join(offenders))

    def test_placeholders_are_defined(self):
        text = open(os.path.join(SKILL_DIR, "SKILL.md"), encoding="utf-8").read()
        self.assertIn("**本技能目录**", text)
        self.assertIn("<技能根目录>", text)


if __name__ == "__main__":
    unittest.main()
