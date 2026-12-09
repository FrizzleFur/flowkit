#!/usr/bin/env python3
"""dream_audit.py — auto-skill 离线 Dreaming 经验库体检脚本（只读，无副作用）

依据：Anthropic《The components of agent memory》(2026-11-06)——定期离线核查记忆库，
识别顶层索引膨胀、条目堆积、过时记录、重复关键词与 [[互链]] 断链，避免记忆腐化。

用法:
    python3 dream_audit.py --root ~/.agents/skills/auto-skill [--max-entries 20] [--max-keywords 50] [--stale-days 90] [--json]

退出码:
    0: 未发现需要整理的项
    1: 发现需要 Dreaming 整理的项（逐条列出）
    2: 目录或索引文件不存在/格式错误
"""

import argparse
import datetime
import json
import os
import re
import sys

WIKILINK_RE = re.compile(r"\[\[([^\[\]\n|#]+?)(?:[|#][^\[\]\n]+)?\]\]")
FENCE_RE = re.compile(r"```[\s\S]*?```")
INLINE_CODE_RE = re.compile(r"`[^`\n]+`")
H2_RE = re.compile(r"^##\s+", re.M)


def strip_code(text):
    text = FENCE_RE.sub("", text)
    return INLINE_CODE_RE.sub("", text)


def parse_date(s):
    if not s or not isinstance(s, str):
        return None
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s.strip())
    if not m:
        return None
    try:
        return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def collect_known_targets(root):
    known = set()
    for sub in ("experience", "knowledge-base"):
        d = os.path.join(root, sub)
        if not os.path.isdir(d):
            continue
        for name in os.listdir(d):
            if name.endswith(".md"):
                stem = name[:-3]
                known.add(stem)
                known.add(name)
                if stem.startswith("skill-"):
                    known.add(stem[len("skill-"):])
    return known


def audit_store(root, max_entries=20, max_keywords=50, stale_days=90, today=None):
    today = today or datetime.date.today()
    issues = []
    stats = {"experience_items": 0, "kb_categories": 0, "files_scanned": 0, "total_entries": 0}

    exp_dir = os.path.join(root, "experience")
    kb_dir = os.path.join(root, "knowledge-base")
    if not os.path.isdir(exp_dir) and not os.path.isdir(kb_dir):
        return None, f"目录下未找到 experience/ 或 knowledge-base/: {root}"

    known_targets = collect_known_targets(root)

    def check_collection(sub, index_key, id_field, file_field_fn):
        idx_path = os.path.join(root, sub, "_index.json")
        if not os.path.isfile(idx_path):
            return
        with open(idx_path, encoding="utf-8") as f:
            idx = json.load(f)
        rows = idx.get(index_key, [])
        if sub == "experience":
            stats["experience_items"] = len(rows)
        else:
            stats["kb_categories"] = len(rows)

        for row in rows:
            item_id = row.get(id_field, "(unknown)")
            rel_file = file_field_fn(row)
            full_path = os.path.join(root, sub, rel_file)

            # 1. 关键词膨胀与重复
            kws = row.get("keywords", []) or []
            if len(kws) > max_keywords:
                issues.append({
                    "kind": "keyword_bloat",
                    "scope": f"{sub}/{rel_file}",
                    "id": item_id,
                    "detail": f"关键词数 {len(kws)} 超过阈值 {max_keywords}，建议合并归类",
                })
            seen = {}
            dups = []
            for k in kws:
                kl = str(k).strip().lower()
                if kl in seen:
                    dups.append(k)
                else:
                    seen[kl] = k
            if dups:
                issues.append({
                    "kind": "duplicate_keywords",
                    "scope": f"{sub}/{rel_file}",
                    "id": item_id,
                    "detail": f"存在大小写/文本重复关键词 ({len(dups)}): {', '.join(dups[:8])}",
                })

            # 2. 陈旧度检查
            dt = parse_date(row.get("lastUpdated"))
            if dt is not None:
                age = (today - dt).days
                if age > stale_days:
                    issues.append({
                        "kind": "stale_entry",
                        "scope": f"{sub}/{rel_file}",
                        "id": item_id,
                        "detail": f"lastUpdated={row.get('lastUpdated')}（距今 {age} 天 > {stale_days} 天），建议离线复核时效",
                    })

            # 3. 索引文件存在性 + 条目数 + 断链检查
            if not os.path.isfile(full_path):
                issues.append({
                    "kind": "missing_file",
                    "scope": f"{sub}/{rel_file}",
                    "id": item_id,
                    "detail": f"索引指向的文件不存在: {rel_file}",
                })
                continue

            stats["files_scanned"] += 1
            with open(full_path, encoding="utf-8", errors="replace") as f:
                text = f.read()
            entries = len(H2_RE.findall(text))
            stats["total_entries"] += entries
            if entries > max_entries:
                issues.append({
                    "kind": "entry_bloat",
                    "scope": f"{sub}/{rel_file}",
                    "id": item_id,
                    "detail": f"二级标题条目数 {entries} 超过阈值 {max_entries}，建议做 Dreaming 合并/归档/转单测",
                })

            for m in WIKILINK_RE.finditer(strip_code(text)):
                target = m.group(1).strip()
                if not target or target.startswith(":") or target.endswith(":"):
                    continue
                if target not in known_targets:
                    issues.append({
                        "kind": "broken_link",
                        "scope": f"{sub}/{rel_file}",
                        "id": item_id,
                        "detail": f"悬空互链 [[{target}]]（未在 experience/ 或 knowledge-base/ 中找到）",
                    })

    check_collection("experience", "skills", "skillId", lambda r: r.get("file", f"skill-{r.get('skillId', '')}.md"))
    check_collection("knowledge-base", "categories", "name", lambda r: r.get("file", f"{r.get('name', '')}.md"))

    return {
        "root": root,
        "today": today.isoformat(),
        "thresholds": {"max_entries": max_entries, "max_keywords": max_keywords, "stale_days": stale_days},
        "stats": stats,
        "issues_count": len(issues),
        "issues": issues,
    }, None


def main():
    parser = argparse.ArgumentParser(description="auto-skill 经验库离线 Dreaming 体检（只读）")
    parser.add_argument("--root", required=True, help="auto-skill 技能目录路径")
    parser.add_argument("--max-entries", type=int, default=20, help="单文件条目上限（默认 20）")
    parser.add_argument("--max-keywords", type=int, default=50, help="单索引项关键词上限（默认 50）")
    parser.add_argument("--stale-days", type=int, default=90, help="过期复核天数阈值（默认 90）")
    parser.add_argument("--today", default=None, help="指定参考日期 YYYY-MM-DD（便于测试复现）")
    parser.add_argument("--json", action="store_true", help="JSON 输出")
    args = parser.parse_args()

    root = os.path.expanduser(args.root)
    if not os.path.isdir(root):
        print(f"error: 目录不存在: {root}", file=sys.stderr)
        sys.exit(2)

    today = parse_date(args.today) if args.today else datetime.date.today()
    if args.today and today is None:
        print(f"error: 日期格式错误: {args.today}", file=sys.stderr)
        sys.exit(2)

    report, err = audit_store(root, args.max_entries, args.max_keywords, args.stale_days, today)
    if err:
        print(f"error: {err}", file=sys.stderr)
        sys.exit(2)

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        st = report["stats"]
        print(f"Dreaming 体检完成: experience={st['experience_items']} kb={st['kb_categories']} files={st['files_scanned']} entries={st['total_entries']} issues={report['issues_count']}")
        for i, it in enumerate(report["issues"], 1):
            print(f"  {i}. [{it['kind']}] {it['scope']} ({it['id']}) — {it['detail']}")

    sys.exit(1 if report["issues_count"] > 0 else 0)


if __name__ == "__main__":
    main()
