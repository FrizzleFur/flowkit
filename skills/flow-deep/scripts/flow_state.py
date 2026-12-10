"""Project recorded execution and host decisions into the shared STATE.md handoff."""
import os
from pathlib import Path
import re
import stat
import tempfile

import check_state


BEGIN = "<!-- flowkit:state begin -->"
END = "<!-- flowkit:state end -->"
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
LEGACY_FIELD = re.compile(
    r"^ {0,3}(?:[-+*]\s+)?(?:run[ _]id|stage|current[ _]stage|status|waiting[ _]on|"
    r"latest[ _]return|host[ _]verdict|check[ _]id|next[ _]action)\s*:",
    re.IGNORECASE,
)
NEXT_ACTION = {
    "all-checks-passed": "无",
    "repair-failed-check": "按绑定入口的修复许可处理失败项，然后重新验收。",
    "missing-evidence": "补齐本次必验项的证据后再验收。",
    "budget-exhausted": "修复次数已用完，交接仍未通过的验收项。",
    "cancelled": "本次已取消，保留已有证据。",
    "reconcile-external-state": "按原操作号只读查单，再重新验收。",
    "other-continuation-owner": "核对当前持有续跑许可的入口。",
}


def one_line(value):
    if not isinstance(value, str) or not value.strip() or value.splitlines() != [value]:
        raise ValueError("交接字段须为非空的单行文本")
    return value


def previous_notes(text):
    """Remove the generated block and legacy fields, keeping human notes and examples."""
    kept = []
    fence = ""
    in_managed = False
    for line in text.splitlines():
        if line == BEGIN:
            if in_managed:
                raise ValueError("STATE.md 的程序生成区块重复开始")
            if not fence:
                in_managed = True
                continue
        if line == END and not fence:
            if not in_managed:
                raise ValueError("STATE.md 的程序生成区块缺少起始标记")
            in_managed = False
            continue
        if in_managed:
            continue
        marker = FENCE.match(line)
        if marker:
            delimiter, tail = marker.groups()
            if not fence:
                fence = delimiter
            elif delimiter.startswith(fence) and not tail.strip():
                fence = ""
            kept.append(line)
        elif fence or not LEGACY_FIELD.match(line):
            kept.append(line)
    if in_managed:
        raise ValueError("STATE.md 的程序生成区块缺少结束标记")
    return kept


def state_fields(decision, waiting_on):
    if decision is None:
        return 4, "executing", "none", "none", [], "按已确认计划领取并执行子任务。"
    verdict, action, reason = (one_line(decision.get(key)) for key in ("status", "action", "reason"))
    detail = [f"Host verdict: {verdict} / {action} / {reason}"]
    if decision.get("check_id"):
        detail.append("Check ID: " + one_line(decision["check_id"]))
    pending = decision.get("unresolved_writes", [])
    if pending:
        detail.append("Pending operations: " + "、".join(map(one_line, pending)))
    next_action = NEXT_ACTION.get(reason, "查看本次验收记录及未通过项。")
    if (verdict, action) == ("DONE", "finish"):
        return 5, "completed", "none", "DONE", detail, next_action
    if (verdict, action) == ("BLOCKED", "wait"):
        if reason == "reconcile-external-state":
            waiting_on = "external"
        elif reason == "other-continuation-owner" and waiting_on is None:
            waiting_on = "user"
        if waiting_on not in check_state.ALLOWED["Waiting on"] - {"none"}:
            raise ValueError("交接需要明确记录正在等待的对象")
        if reason == "missing-input":
            next_action = "等待指定的人签认后复验。" if waiting_on == "user" else "等待本次外部证据后复验。"
        return 5, "verifying", waiting_on, "BLOCKED", detail, next_action
    if verdict == "PARTIAL" and action in ("continue", "finish"):
        if reason == "cancelled" and pending:
            next_action += "未决写入可按原操作号只读查单。"
        return 5, "verifying", "none", "none", detail, next_action
    raise ValueError("宿主状态与动作不符合交接契约")


def write(plan: Path, run_id: str, decision=None, *, waiting_on=None, tasks=()) -> Path:
    """Write the standard fields from authoritative data while retaining user-authored prose."""
    path = Path(plan) / "STATE.md"
    if path.is_symlink():
        raise ValueError("STATE.md 须为计划目录中的普通文件")
    old = path.read_text(encoding="utf-8") if path.exists() else ""
    notes = previous_notes(old)
    heading = "# Flow Kit 交接"
    if notes and notes[0].startswith("# "):
        heading = notes.pop(0)
    stage, status, waiting, latest, detail, next_action = state_fields(decision, waiting_on)
    block = [BEGIN, "Run ID: " + one_line(run_id), f"Stage: {stage}", f"Status: {status}",
             f"Waiting on: {waiting}", f"Latest return: {latest}", *detail, "Next Action: " + next_action]
    tasks = sorted(tasks, key=lambda task: task["task_id"])
    if tasks:
        finished = sum(task["status"] == "finished" for task in tasks)
        block.append(f"运行存储进度: {finished}/{len(tasks)} 个已领取子任务已交付")
        for task in tasks:
            label = "已交付" if task["status"] == "finished" else "已领取"
            block.append(f"- {one_line(task['task_id'])} · {one_line(task['worker'])} · {label} · 版本 {task['revision']}")
    block.append(END)
    text = "\n".join([heading, "", *block, "", "\n".join(notes).strip("\n")]).rstrip("\n") + "\n"
    _, problems = check_state.validate(text)
    if problems:
        raise ValueError("生成的 STATE.md 未通过校验：" + "；".join(problems))
    if text == old:
        return path
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else None
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as f:
        temporary = Path(f.name)
        try:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
            if mode is not None:
                os.chmod(temporary, mode)
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
    return path
