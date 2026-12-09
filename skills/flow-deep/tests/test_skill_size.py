#!/usr/bin/env python3
"""test_skill_size.py — SKILL.md 体量回归测试

背景: Claude Code 在压缩之后只重新附上每个技能的前 20,000 字符（见 Superpowers v7.0.1 版本说明），
      超出部分在本次会话余下时间里不可见。2026-12-08 实测本文件瘦身前为 27,473 字符，
      Stage 5 起的内容都在截断线之后。

口径: 字符数不含换行符；行数对应 FlowKit lint（lint_flowkit.py 的 L3）的 500 行宪法线。运行: python3 -I -m unittest discover -s <技能目录>/tests
"""
import os
import sys
import unittest

SKILL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "SKILL.md")
LIMIT_CHARS = 20000
LIMIT_LINES = 500  # 对应 FlowKit lint 的 L3「宪法 <500 行」


class SkillSizeTest(unittest.TestCase):
    def test_skill_md_under_limit(self):
        with open(SKILL, "r", encoding="utf-8") as f:
            lines = f.read().split("\n")
        chars = sum(len(x) for x in lines)
        self.assertLess(chars, LIMIT_CHARS, "SKILL.md %d 字符（不含换行），达到上限 %d" % (chars, LIMIT_CHARS))
        nlines = len(lines) - (1 if lines and lines[-1] == "" else 0)
        self.assertLessEqual(nlines, LIMIT_LINES, "SKILL.md %d 行，超过宪法线 %d 行" % (nlines, LIMIT_LINES))


if __name__ == "__main__":
    sys.exit(not unittest.main(exit=False).result.wasSuccessful())
