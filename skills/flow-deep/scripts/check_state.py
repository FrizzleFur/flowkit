#!/usr/bin/env python3
"""check_state.py — 校验 STATE.md 的关键字段（只读，无副作用）

STATE.md 的「在等谁」恢复时一眼决定要不要找人，所以它必须是由最新回报状态推导出来的，
不能凭感觉填。本脚本把这条规则变成机检。

用法：
    python3 check_state.py <plan-dir>/STATE.md

校验项：
    Status        ∈ initializing / thinking / planning / executing / verifying / completed
    Waiting on    ∈ user / agent / external / none
    Latest return ∈ none / DONE / DONE_WITH_CONCERNS / NEEDS_CONTEXT / BLOCKED
一致性：
    Latest return 为 BLOCKED / NEEDS_CONTEXT 时，Waiting on 不能是 none（没人处理的阻塞不是「谁也不等」）
    Status 为 completed 时，Waiting on 不能是 agent 或 user

退出码：0 通过；1 不通过（逐条打印原因）；2 文件不存在或参数错误。
"""
import os
import re
import sys

ALLOWED = {
    "Status": {"initializing", "thinking", "planning", "executing", "verifying", "completed"},
    "Waiting on": {"user", "agent", "external", "none"},
    "Latest return": {"none", "done", "done_with_concerns", "needs_context", "blocked"},
}
# 允许的写法与大小写：Status / Waiting on 不区分大小写；Latest return 按「不区分大小写、空白转下划线」归一
FIELD = re.compile(r"^\s*(Status|Waiting on|Latest return)\s*:\s*(.*?)\s*(?:[#（(].*)?$", re.I | re.M)


def norm_value(field, v):
    if field == "Latest return":
        return re.sub(r"[\s\-]+", "_", v.strip().lower())
    return v.strip().lower()


def validate(text):
    """Return normalized handoff fields and validation errors."""
    vals, problems = {}, []
    for field in ("Status", "Waiting on", "Latest return"):
        # 同一字段出现多次时取第一处；Phase Progress 表头里的 Status 不带冒号，不会被匹配
        ms = [m for m in FIELD.findall(text) if m[0].lower() == field.lower()]
        if not ms:
            problems.append("缺少字段「%s」（STATE.md 模板见 references/context-management.md）" % field)
            continue
        name, raw = ms[0]
        v = norm_value(field, raw)
        if v not in ALLOWED[field]:
            problems.append("「%s」的取值 %r 不在允许范围 %s" % (field, raw or "(空)", sorted(ALLOWED[field])))
        else:
            vals[field] = v
    if not problems:
        if vals["Latest return"] in ("blocked", "needs_context") and vals["Waiting on"] == "none":
            problems.append("最新回报是 %s，但 Waiting on 为 none——未处理的阻塞必须写明在等谁（通常是 user）" % vals["Latest return"].upper())
        if vals["Status"] == "completed" and vals["Waiting on"] in ("agent", "user"):
            problems.append("Status 已是 completed，但 Waiting on 仍为 %s——要么还没完成，要么不再等谁" % vals["Waiting on"])
    return vals, problems


def main():
    if len(sys.argv) != 2:
        print("用法: python3 check_state.py <STATE.md>", file=sys.stderr)
        sys.exit(2)
    path = sys.argv[1]
    if not os.path.isfile(path):
        print("error: 文件不存在: %s" % path, file=sys.stderr)
        sys.exit(2)
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        text = f.read()

    vals, problems = validate(text)
    if problems:
        print("STATE.md 校验未通过: %s" % path)
        for p in problems:
            print("  - " + p)
        sys.exit(1)
    print("STATE.md 校验通过: Status=%s Waiting on=%s Latest return=%s" % (vals["Status"], vals["Waiting on"], vals["Latest return"]))
    sys.exit(0)


if __name__ == "__main__":
    main()
