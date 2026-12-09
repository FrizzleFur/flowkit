#!/usr/bin/env python3
"""test_surface.py — flow-deep 技能表面一致性与引用完整性回归测试

对标 DeepSeek Super Agent tests/model-surface.spec.ts：
自动守住模型看到的技能表面（SKILL.md / references / scripts / description）不发生静默漂移、
悬空文件引用、悬空章节指针或加载时序遗漏。
"""

import os
import re
import unittest

DEFAULT_SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL_DIR = os.environ.get("FLOW_DEEP_SURFACE_ROOT", DEFAULT_SKILL_DIR)
REPO_ROOT = os.path.dirname(SKILL_DIR)

LOCAL_REF_RE = re.compile(r"(?<![/\w>])references/([A-Za-z0-9_.-]+\.md)\b")
FLOW_REF_RE = re.compile(r"<技能根目录>/flow/references/([A-Za-z0-9_.-]+\.md)\b")
SCRIPT_REF_RE = re.compile(r"(?:<本技能目录>/|<技能根目录>/flow-deep/|(?<![/\w>]))scripts/([A-Za-z0-9_.-]+\.py)\b")
SECTION_REF_RE = re.compile(
    r"`((?:<技能根目录>/flow/)?references/[A-Za-z0-9_.-]+\.md)`\s*的\s*[「\"]([^」\"\n]+)[」\"]"
)


def read_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def markdown_files():
    files = []
    for top in ("SKILL.md", "OVERVIEW.md"):
        p = os.path.join(SKILL_DIR, top)
        if os.path.isfile(p):
            files.append(p)
    ref_dir = os.path.join(SKILL_DIR, "references")
    if os.path.isdir(ref_dir):
        for name in sorted(os.listdir(ref_dir)):
            if name.endswith(".md"):
                files.append(os.path.join(ref_dir, name))
    return files


def extract_description(skill_md_text):
    m = re.search(r"^---\n(.*?)\n---", skill_md_text, re.S)
    if not m:
        return ""
    fm = m.group(1)
    lines = fm.splitlines()
    out = []
    collecting = False
    for line in lines:
        if line.startswith("description:"):
            rest = line[len("description:"):].strip()
            if rest in (">", ">-", "|", "|-"):
                collecting = True
            else:
                out.append(rest.strip('"\''))
                collecting = False
        elif collecting:
            if line.startswith("  ") or line.startswith("\t") or not line.strip():
                if line.strip():
                    out.append(line.strip())
            else:
                break
    return " ".join(out)


class SurfaceIntegrityTest(unittest.TestCase):
    def test_local_reference_files_exist(self):
        missing = []
        for path in markdown_files():
            text = read_text(path)
            for i, line in enumerate(text.splitlines(), 1):
                # 排除跨技能 <技能根目录>/flow/references/... 与示例路径
                cleaned = re.sub(r"<技能根目录>/flow/references/[A-Za-z0-9_.-]+\.md", "", line)
                cleaned = re.sub(r"flow/references/[A-Za-z0-9_.-]+\.md", "", cleaned)
                for m in LOCAL_REF_RE.finditer(cleaned):
                    target = os.path.join(SKILL_DIR, "references", m.group(1))
                    if not os.path.isfile(target):
                        rel = os.path.relpath(path, SKILL_DIR)
                        missing.append(f"{rel}:{i} -> references/{m.group(1)}")
        self.assertEqual(missing, [], "发现悬空本地 references 引用:\n" + "\n".join(missing))

    def test_cross_skill_flow_references_exist(self):
        missing = []
        for path in markdown_files():
            text = read_text(path)
            for i, line in enumerate(text.splitlines(), 1):
                for m in FLOW_REF_RE.finditer(line):
                    target = os.path.join(REPO_ROOT, "flow", "references", m.group(1))
                    if not os.path.isfile(target):
                        rel = os.path.relpath(path, SKILL_DIR)
                        missing.append(f"{rel}:{i} -> flow/references/{m.group(1)}")
        self.assertEqual(missing, [], "发现悬空跨技能 flow/references 引用:\n" + "\n".join(missing))

    def test_script_references_exist(self):
        missing = []
        for path in markdown_files():
            text = read_text(path)
            for i, line in enumerate(text.splitlines(), 1):
                for m in SCRIPT_REF_RE.finditer(line):
                    target = os.path.join(SKILL_DIR, "scripts", m.group(1))
                    if not os.path.isfile(target):
                        rel = os.path.relpath(path, SKILL_DIR)
                        missing.append(f"{rel}:{i} -> scripts/{m.group(1)}")
        self.assertEqual(missing, [], "发现悬空 scripts 引用:\n" + "\n".join(missing))

    def test_named_section_references_exist(self):
        missing = []
        for path in markdown_files():
            text = read_text(path)
            for i, line in enumerate(text.splitlines(), 1):
                for m in SECTION_REF_RE.finditer(line):
                    ref_raw, section_title = m.group(1), m.group(2)
                    if ref_raw.startswith("<技能根目录>/flow/"):
                        target = os.path.join(REPO_ROOT, "flow", ref_raw[len("<技能根目录>/flow/"):])
                    else:
                        target = os.path.join(SKILL_DIR, ref_raw)
                    if not os.path.isfile(target):
                        continue
                    target_text = read_text(target)
                    headings = re.findall(r"^#{1,6}\s+(.+?)\s*$", target_text, re.M)
                    if not any(section_title in h for h in headings):
                        rel = os.path.relpath(path, SKILL_DIR)
                        missing.append(f"{rel}:{i} -> {ref_raw} 缺少章节「{section_title}」")
        self.assertEqual(missing, [], "发现悬空章节指针:\n" + "\n".join(missing))

    def test_references_loading_table_covers_skill_md(self):
        skill_text = read_text(os.path.join(SKILL_DIR, "SKILL.md"))
        cm_text = read_text(os.path.join(SKILL_DIR, "references", "context-management.md"))
        idx = cm_text.find("## References 加载时序")
        self.assertNotEqual(idx, -1, "context-management.md 缺少「## References 加载时序」")
        table_section = cm_text[idx: cm_text.find("\n## ", idx + 10)]
        cleaned = re.sub(r"<技能根目录>/flow/references/[A-Za-z0-9_.-]+\.md", "", skill_text)
        referenced = sorted(set(LOCAL_REF_RE.findall(cleaned)))
        uncovered = [name for name in referenced if name not in table_section and name != "design-decisions.md"]
        # design-decisions.md 是元设计文档，但若纳入表格更好；这里严格检查全部
        all_uncovered = [name for name in referenced if name not in table_section]
        self.assertEqual(all_uncovered, [], f"SKILL.md 引用的文件未列在「References 加载时序」中: {all_uncovered}")

    def test_description_surface_invariants(self):
        skill_text = read_text(os.path.join(SKILL_DIR, "SKILL.md"))
        desc = extract_description(skill_text)
        self.assertTrue(desc, "SKILL.md 缺少 description")
        self.assertLessEqual(len(desc), 250, f"description 长度 {len(desc)} 超过 250 字符展示截断线")
        self.assertNotIn("→", desc, "description 不应包含流程摘要箭头 →")
        self.assertIn("复杂", desc, "description 缺少「复杂」限定")
        self.assertIn("不要使用", desc, "description 缺少明确禁用边界")


if __name__ == "__main__":
    unittest.main()
