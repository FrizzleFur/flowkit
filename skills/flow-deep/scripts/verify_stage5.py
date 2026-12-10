#!/usr/bin/env python3
"""Flow Kit Stage 5 影子验收。按用户确认的契约运行检查并保存原始证据。

check 校验契约，baseline 在施工前取基线，confirm 登记人工原话，run 逐项核对，
verdict 将模型原判与同次程序判定并排记录。各子命令的参数见 --help。
外部命令须为契约中已授权的只读查询。影子结果供对照，宿主沿用原退出路径。
"""
import argparse
import contextlib
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sqlite3
import sys
import tempfile
import time
import uuid

# Isolated Python does not include the entry script's directory on its import path.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

SCHEMA = "flow-deep.acceptance/2"
HEAD = ["编号", "成功标准", "类型", "必验", "检查内容", "验收人"]
MODES = ("command", "human", "external")
SCOPE_KEYS = ("runId", "contractRevision", "snapshot", "environment")
# 目标、验证计划和一票否决项沿用 mandate.py 的二级标题别名及后缀约定。
TITLES = {
    "Objective": ("objective", "目标"),
    "Success Criteria": ("success criteria", "成功标准"),
    "Verification Plan": ("verification plan", "verification", "验证", "自检"),
    "Critical Errors": ("critical errors", "critical error", "一票否决"),
}
HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$", re.M)
ID = re.compile(r"^C\d+$")
SC = re.compile(r"\bSC(\d+)\b")
OP = re.compile(r"操作号[:：]\s*`?([A-Za-z0-9_.:-]+)`?\s*$")


# ---------- 契约 ----------
def section(text, title):
    """取二级标题 title 的正文（到下一个一二级标题为止）；找不到返回空串。"""
    lines = []
    selected = False
    for line in text.splitlines():
        heading = HEADING.match(line)
        if heading and len(heading.group(1)) <= 2:
            name = re.sub(r"^[0-9.]+\s*", "", heading.group(2).strip().lower())
            selected = len(heading.group(1)) == 2 and name.startswith(TITLES[title])
        elif selected:
            lines.append(line)
    return "\n".join(lines)


def split_row(line):
    """按竖线切表格行；代码段（反引号内）与转义的竖线不算分隔符。"""
    cells, buf, code, i = [], [], False, 0
    while i < len(line):
        ch = line[i]
        if ch == "\\" and i + 1 < len(line) and line[i + 1] == "|":
            buf.append("|")
            i += 2
            continue
        if ch == "`":
            code = not code
            buf.append(ch)
        elif ch == "|" and not code:
            cells.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
        i += 1
    cells.append("".join(buf).strip())
    if cells and not cells[0]:
        cells = cells[1:]
    if cells and not cells[-1]:
        cells = cells[:-1]
    return cells


def table_rows(block, head):
    """在 block 里找表头为 head 的表，返回数据行（去掉表头与分隔行）；找不到返回 None。"""
    lines = block.split("\n")
    for i, line in enumerate(lines):
        if [c.replace(" ", "") for c in split_row(line)] == head:
            rows = []
            for nxt in lines[i + 1:]:
                if not nxt.strip().startswith("|"):
                    break
                cells = split_row(nxt)
                if all(re.fullmatch(r":?-{2,}:?", c.replace(" ", "")) for c in cells if c) and any(cells):
                    continue
                rows.append(cells)
            return rows
    return None


def uncode(s):
    s = s.strip()
    if len(s) >= 2 and s[0] == "`" and s[-1] == "`":
        s = s[1:-1]
    return s.strip()


def parse_checks(text):
    """解析必验项表。返回 (checks, problems)；problems 非空即契约不合格。"""
    checks, problems = [], []
    sc_ids = sorted({"SC%s" % x for x in SC.findall(section(text, "Success Criteria"))})
    plan = section(text, "Verification Plan")
    if not plan:
        return [], ["契约里没有「## Verification Plan」一段"]
    rows = table_rows(plan, HEAD)
    if rows is None:
        return [], ["Verification Plan 下没有必验项表（表头应为：%s）" % " | ".join(HEAD)]
    if not rows:
        return [], ["必验项表为空"]
    seen = set()
    for n, cells in enumerate(rows, 1):
        if len(cells) != len(HEAD):
            problems.append("必验项表第 %d 行有 %d 列，应为 %d 列" % (n, len(cells), len(HEAD)))
            continue
        cid, crit, mode, req, content, acceptor = cells
        cid, crit = uncode(cid), uncode(crit)
        mode = uncode(mode).lower()
        if not ID.match(uncode(cid)):
            problems.append("第 %d 行的编号 %r 不合规范（应为 C 加序号）" % (n, cid))
            continue
        if cid in seen:
            problems.append("编号 %s 重复" % cid)
            continue
        seen.add(cid)
        if not crit:
            problems.append("%s 没写对应哪条成功标准" % cid)
        elif not sc_ids:
            problems.append("%s 想绑定成功标准 %s，但 Success Criteria 没有编号（写成 `- SC1 …`）" % (cid, uncode(crit)))
        elif uncode(crit) not in sc_ids:
            problems.append("%s 对应的成功标准 %s 不在 Success Criteria 里（现有：%s）" % (cid, uncode(crit), "、".join(sc_ids)))
        if mode not in MODES:
            problems.append("%s 的类型 %r 不在 %s 里" % (cid, mode, "/".join(MODES)))
            continue
        flag = uncode(req).lower()
        if flag == "是":
            required = True
        elif flag == "否":
            required = False
        else:
            problems.append("%s 的「必验」一栏是 %r，只能填「是」或「否」" % (cid, req))
            continue
        content = content.strip()
        op = OP.search(content) if mode == "external" else None
        command = uncode(content[:op.start()].rstrip(" ｜|")) if op else uncode(content)
        if not command:
            problems.append("%s 没写检查内容" % cid)
        elif mode == "command" and "`" not in content and len(command) > 120:
            # 没用代码段包起来又很长，多半是把说明和命令混在了一起
            problems.append("%s 的命令请用反引号包起来，说明另写" % cid)
        if mode == "human" and acceptor.strip(" `") in ("", "-", "—"):
            problems.append("%s 是人工项，必须写验收人" % cid)
        if mode == "external" and not (op and command):
            problems.append("%s 是外部回执项，检查内容要有一条只读查询命令并写明「操作号：<本次业务操作号>」" % cid)
        checks.append({"id": cid, "criterion": uncode(crit), "mode": mode, "required": required,
                       "command": command, "acceptor": None if acceptor.strip(" `") in ("", "-", "—") else acceptor.strip(" `"),
                       "operation_id": op.group(1) if op else None})
    if rows and not problems:
        for sc in sc_ids:
            mine = [c for c in checks if c["criterion"] == sc]
            if not mine:
                problems.append("成功标准 %s 没有任何必验项" % sc)
            elif not any(c["required"] for c in mine):
                problems.append("成功标准 %s 的必验项都标成了「否」，等于没有验收" % sc)
    return checks, problems


def contract_revision(text):
    """契约版本：对目标、成功标准、验证计划、一票否决项四段的内容取摘要；这四段任何一处改了，版本就变。"""
    parts = [section(text, title).strip() for title in TITLES]
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode("utf-8")).hexdigest()


def find_contract(plan_dir):
    """Goal Contract 写在 spec.md；写在 findings.md 开头时用那个文件。"""
    for name in ("spec.md", "findings.md"):
        p = os.path.join(plan_dir, name)
        if os.path.isfile(p):
            with open(p, encoding="utf-8", errors="replace") as f:
                text = f.read()
            if name == "spec.md" or section(text, "Verification Plan"):
                return p, text
    return None, ""


# ---------- 快照与环境 ----------
def git(repo, *args):
    try:
        r = subprocess.run(["git", "-C", repo] + list(args), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except OSError:
        return None
    return r.stdout if r.returncode == 0 else None


def git_path(repo, flag):
    data = git(str(repo), "rev-parse", flag)
    if data is None:
        raise ValueError("需要有 Git 元数据的工作目录")
    return (repo / os.fsdecode(data).rstrip("\n")).resolve()


def open_run_store(repo, create=False):
    directory = git_path(repo, "--git-common-dir") / "flowkit"
    path = directory / "stage5.sqlite3"
    if not create and not path.is_file():
        return None
    if create:
        directory.mkdir(mode=0o700, exist_ok=True)
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    return db


def snapshot(repo, exclude=None):
    """受检内容的指纹：HEAD 加上工作区里所有会影响的改动（已跟踪文件的改动 + 未跟踪文件的内容）。
    不在 git 仓库里时记 no-git——这时无法绑定受检内容，结论里会提示。"""
    top = git(repo, "rev-parse", "--show-toplevel")
    if top is None:
        return {"id": "no-git", "head": None, "dirty": None}
    root = os.path.realpath(os.fsdecode(top).rstrip("\n"))
    head_raw = git(root, "rev-parse", "--verify", "HEAD")
    head = head_raw.decode().strip() if head_raw else None
    paths = ["."]
    if exclude:
        rel = os.path.relpath(os.path.realpath(exclude), root)
        if rel == ".":
            paths.extend([":(exclude,literal)acceptance.json", ":(exclude,literal)evidence", ":(exclude,literal)STATE.md"])
        elif rel != ".." and not rel.startswith(".." + os.sep):
            paths.append(":(exclude,literal)" + rel)
    # 用同一排除规则判断已跟踪改动、未跟踪内容和 dirty，记录不会改变自身的快照。
    diff = git(root, "diff", "--no-ext-diff", "--binary", head or "--cached", "--", *paths)
    others = git(root, "ls-files", "--others", "--exclude-standard", "-z", "--", *paths)
    if diff is None or others is None:
        raise ValueError("Git 无法读取完整的受检工作区")
    if head is None:
        unstaged = git(root, "diff", "--no-ext-diff", "--binary", "--", *paths)
        if unstaged is None:
            raise ValueError("Git 无法读取未暂存的改动")
        diff += unstaged
    digest = hashlib.sha256(diff)
    for name in sorted(n for n in others.split(b"\0") if n):
        path = os.path.join(root, os.fsdecode(name))
        digest.update(name + b"\0")
        if os.path.islink(path):
            digest.update(b"link:" + os.fsencode(os.readlink(path)))
        elif os.path.isfile(path):
            digest.update(str(os.stat(path).st_mode).encode() + b"\0")
            with open(path, "rb") as f:
                for chunk in iter(lambda: f.read(1 << 16), b""):
                    digest.update(chunk)
        else:
            raise ValueError("无法为未跟踪文件生成快照：" + os.fsdecode(name))
    dirty = bool(diff or others)
    label = head or "unborn"
    return {"id": label + ("+" + digest.hexdigest() if dirty else ""), "head": head, "dirty": dirty}


def environment(name):
    return name or "local:" + socket.gethostname().split(".")[0]


# ---------- 记录文件（单写者：只有本脚本写它） ----------
def seal(record):
    body = {k: v for k, v in record.items() if k != "integrity"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def new_record():
    return {"schema": SCHEMA, "default_run_id": uuid.uuid4().hex, "baseline": None,
            "runs": [], "confirmations": [], "model_verdicts": []}


def load_record(path):
    if not os.path.isfile(path):
        return new_record()
    try:
        with open(path, encoding="utf-8") as f:
            record = json.load(f)
    except (UnicodeError, ValueError):
        record = None
    if isinstance(record, dict) and record.get("schema") == SCHEMA and record.get("integrity") == seal(record):
        return record
    # 旧草稿记录没有任务绑定；损坏或旧版均不能续用其确认、基线和预算。
    print("提示：记录版本不兼容或校验值对不上，此前的确认、基线和运行记录不再采信。", file=sys.stderr)
    return new_record()


def save_record(path, record):
    record["integrity"] = seal(record)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=os.path.dirname(path), delete=False) as f:
        try:
            json.dump(record, f, ensure_ascii=False, indent=1, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
            os.replace(f.name, path)
        finally:
            if os.path.exists(f.name):
                os.unlink(f.name)


def same_scope(a, b):
    return all(a.get(k) and a.get(k) == b.get(k) for k in SCOPE_KEYS)


# ---------- 取证 ----------
def run_command(cmd, cwd, timeout):
    start = time.monotonic()
    try:
        result = subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, timeout=timeout)
        code, stdout, stderr, timed_out = result.returncode, result.stdout, result.stderr, False
    except subprocess.TimeoutExpired as exc:
        code, stdout, stderr, timed_out = None, exc.stdout or b"", exc.stderr or b"", True
    return {"exit_code": code, "stdout": stdout.decode("utf-8", "replace"), "stderr": stderr.decode("utf-8", "replace"),
            "timed_out": timed_out, "duration_ms": round((time.monotonic() - start) * 1000)}


def journal_actions(repo, scope, db=None):
    """Read this run and environment across worktrees, including writes under an older contract."""
    if scope.get("snapshot") == "no-git":
        return []
    if db is None:
        connection = open_run_store(Path(repo).resolve())
        if connection is None:
            return []
        with contextlib.closing(connection):
            return journal_actions(repo, scope, db=connection)
    from run_journal import actions_for_run
    return [action for action in actions_for_run(db, scope["runId"])
            if action["scope"]["environment"] == scope["environment"]]


def journal_versions(actions):
    return {a["op_id"]: a["revision"] for a in actions}


def require_journal_current(repo, scope, actions):
    current = journal_actions(repo, scope)
    if journal_versions(current) != journal_versions(actions):
        if any(a["receipt"] is None for a in current):
            raise ValueError("取证期间登记了未决写入，请用 run_store.py recover 只查本单")
        raise ValueError("取证期间运行存储已变化，请重新运行 Stage 5")


def worktree_for_checks(repo, actions):
    if actions:
        return str(git_path(Path(repo).resolve(), "--show-toplevel"))
    return None


def related_actions(check, actions):
    if check["mode"] != "external":
        return []
    return [a for a in actions if a["op_id"] == check["operation_id"] or a["item_id"] == check["id"]]


def matching_action(check, scope, worktree, related):
    return next((a for a in related if a["item_id"] == check["id"] and a["op_id"] == check["operation_id"]
                 and a["worktree"] == worktree and same_scope(a["scope"], scope)), None)


def failed_required_write(checks, scope, worktree, actions):
    for check in checks:
        if check["required"] and check["mode"] == "external":
            action = matching_action(check, scope, worktree, actions)
            if action and action["receipt"] and action["receipt"]["status"] == "fail":
                return True
    return False


def collect(check, scope, args, check_id, actions, worktree):
    require_journal_current(args.repo, scope, actions)
    related = related_actions(check, actions)
    if not related:
        record, note = observe(check, scope, args.repo, args.plan, check_id, args.timeout)
        if (check["mode"] == "external" and record["outcome"] == "pass"
                and record.get("operationId") == check["operation_id"]):
            # 回执原样留档（提交入口据此拒绝重发），但运行存储里没有这次写入，不采信为通过。
            note = ("有回执但没有登记：这次写入没有经过 run_store.py，不采信为通过。"
                    "不要重发；按 run-recovery.md 用 adopt 补登记后复验")
        return record, note
    source = matching_action(check, scope, worktree, related)
    record = dict(scope, checkId=check["id"], source="external", recordedAt=now(), exitCode=None,
                  timedOut=False, durationMs=0, reference=None, outcome="missing")
    if not source or not source["receipt"]:
        return record, "运行存储缺少与本单、检查项、工作树及当前验收范围一致的回执"
    receipt = source["receipt"]
    if (receipt["operationId"] != check["operation_id"] or receipt["status"] not in ("pass", "fail")
            or not receipt["reference"]):
        return record, "运行存储中的回执未核实本单"
    directory = Path(args.plan) / "evidence"
    directory.mkdir(exist_ok=True)
    path = directory / ("%s-%s.log" % (check_id, check["id"]))
    with path.open("x", encoding="utf-8") as log:
        json.dump(source, log, ensure_ascii=False, sort_keys=True)
        log.write("\n")
    record.update(outcome=receipt["status"], operationId=receipt["operationId"],
                  receiptReference=receipt["reference"], journalRevision=source["revision"],
                  reference=os.path.relpath(path, Path(args.plan).resolve().parent))
    if source.get("adopted"):
        record["adopted"] = True
        return record, "事后补登记的本单回执：" + receipt["reference"]
    return record, "已保存的本单回执：" + receipt["reference"]


def observe(check, scope, repo, plan_dir, check_id, timeout):
    """执行契约中已确认的命令。外部项只调用查单命令，stdout 必须是一条带出处的回执。"""
    result = run_command(check["command"], repo, timeout)
    ev_dir = os.path.join(plan_dir, "evidence")
    os.makedirs(ev_dir, exist_ok=True)
    path = os.path.join(ev_dir, "%s-%s.log" % (check_id, check["id"]))
    with open(path, "x", encoding="utf-8") as f:
        f.write("$ %s\n\n%s" % (check["command"], result["stdout"]))
        if result["stderr"]:
            f.write("\n[stderr]\n" + result["stderr"])
    record = dict(scope, checkId=check["id"], source=check["mode"], recordedAt=now(),
                  exitCode=result["exit_code"], timedOut=result["timed_out"], durationMs=result["duration_ms"],
                  reference=os.path.relpath(path, os.path.dirname(os.path.abspath(plan_dir))))
    succeeded = result["exit_code"] == 0
    if check["mode"] == "command":
        record["outcome"] = "pass" if succeeded else "fail"
        return record, "命令超时" if result["timed_out"] else ""
    record["outcome"] = "missing"
    if not succeeded:
        return record, "只读查询超时" if result["timed_out"] else "只读查询失败，未取得可核实的回执"
    try:
        receipt = json.loads(result["stdout"])
    except ValueError:
        receipt = None
    if (not isinstance(receipt, dict) or not isinstance(receipt.get("operationId"), str)
            or not receipt["operationId"].strip() or receipt.get("status") not in ("pass", "fail", "unknown")
            or not isinstance(receipt.get("reference"), str) or not receipt["reference"].strip()):
        return record, "回执缺少可核实的操作号、状态或出处"
    record.update(outcome=receipt["status"], operationId=receipt["operationId"], receiptReference=receipt["reference"])
    if record["operationId"] != check["operation_id"]:
        return record, "回执属于另一笔操作 %s，本单尚缺证据" % record["operationId"]
    return record, "回执出处：" + record["receiptReference"]


def now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# ---------- 判定（纯函数，与网页的 evaluateEvidence / decideStop 同规则） ----------
def evaluate(required_checks, scope, observations):
    """按范围键筛出本次运行的证据，再按必验项逐项匹配；external 项还须操作号一致。
    同一项出现互相矛盾的结果时保留 conflict，不猜。"""
    ready = scope.get("snapshot") != "no-git" and all(isinstance(scope.get(k), str) and scope[k] for k in SCOPE_KEYS)
    current = [r for r in observations if ready and all(r.get(k) == scope[k] for k in SCOPE_KEYS)]
    out = []
    for check in required_checks:
        match = [r for r in current if r["checkId"] == check["id"]]
        if check["mode"] == "external":
            match = [r for r in match if r.get("operationId") == check["operation_id"]]
        # 外部项只采信运行存储里登记过的回执（带 journalRevision）；直接查到的回执可能来自绕过登记的写入。
        outcomes = sorted({r["outcome"] for r in match if r.get("outcome") in ("pass", "fail", "unknown")
                           and (check["mode"] != "external" or r["outcome"] != "pass" or "journalRevision" in r)})
        out.append({"checkId": check["id"], "status": outcomes[0] if len(outcomes) == 1 else ("conflict" if outcomes else "missing")})
    return out


def decide(state):
    """业务状态与下一步动作分开返回。顺序照网页；attempts 是本次运行此前已续跑的次数。"""
    if state["cancelled"]:
        return {"status": "PARTIAL", "action": "finish", "reason": "cancelled"}
    if state["unknown_side_effect"]:
        return {"status": "BLOCKED", "action": "wait", "reason": "reconcile-external-state"}
    if state["required_checks_passed"]:
        return {"status": "DONE", "action": "finish", "reason": "all-checks-passed"}
    if state["waiting_for_input"]:
        return {"status": "BLOCKED", "action": "wait", "reason": "missing-input"}
    if state["has_safe_repair"]:
        if state["attempts"] >= state["max_attempts"]:
            return {"status": "PARTIAL", "action": "finish", "reason": "budget-exhausted"}
        return {"status": "PARTIAL", "action": "continue", "reason": "repair-failed-check"}
    return {"status": "PARTIAL", "action": "finish", "reason": "missing-evidence"}


# ---------- 子命令 ----------
def load_checks(path):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    checks, problems = parse_checks(text)
    if problems:
        print("必验项表未通过: " + path)
        for problem in problems:
            print("  - " + problem)
        raise SystemExit(1)
    return text, checks


def check_contract(path):
    _, checks = load_checks(path)
    print("必验项表合法: %d 项（必验 %d 项）" % (len(checks), sum(c["required"] for c in checks)))
    for c in checks:
        print("  %s → %s  %s  %s  %s" % (c["id"], c["criterion"], c["mode"],
              "必验" if c["required"] else "可选", c["command"]))
        if c["mode"] == "human":
            print("    验收人：" + c["acceptor"])
        if c["mode"] == "external":
            print("    本单操作号：" + c["operation_id"])
    return 0


def current_baseline(record, scope):
    for base in reversed(record.get("baselines", [])):
        if not base.get("expired") and all(scope[k] == base["scope"][k] for k in ("runId", "environment", "contractRevision")):
            return base
    return None


def still_current(args, scope):
    _, text = find_contract(args.plan)
    return (contract_revision(text) == scope["contractRevision"]
            and snapshot(args.repo, args.plan)["id"] == scope["snapshot"])


def baseline_trend(baseline, cid, status):
    # 基线和施工后快照按设计可以不同；任务、环境和契约必须一致。
    if not baseline:
        return "未测基线"
    if status not in ("pass", "fail"):
        return "本次未核实"
    before = baseline["checks"].get(cid, {}).get("status")
    if before == "pass":
        return "回归守卫" if status == "pass" else "改坏了"
    if before == "fail":
        return "转绿" if status == "pass" else "仍未过"
    return "未测基线"


def baseline(args, record, scope, checks):
    actions = journal_actions(args.repo, scope)
    if any(a["receipt"] is None for a in actions):
        raise ValueError("写入结果未知，先用 run_store.py recover 只查本单")
    if unfinished_writes(record, scope) - {a["op_id"] for a in actions}:
        raise ValueError("有尚未核实的写入，先运行 run 只读查单")
    existing = current_baseline(record, scope)
    if existing:
        print("本次任务、契约和环境已有施工前基线，沿用原记录。")
        return 0 if existing.get("complete", True) else 1
    check_id = uuid.uuid4().hex
    results = {}
    worktree = worktree_for_checks(args.repo, actions)
    pending = set()
    for c in sorted(checks, key=lambda item: item["mode"] != "external"):
        if c["mode"] == "human":
            continue
        if pending:
            results[c["id"]] = {"status": "missing", "note": "发现结果未知的写入，跳过其余基线检查"}
            continue
        observation, note = collect(c, scope, args, check_id, actions, worktree)
        status = evaluate([c], scope, [observation])[0]["status"]
        results[c["id"]] = {"status": status, "note": note, "evidence": observation}
        if (c["mode"] == "external" and observation.get("operationId") == c["operation_id"]
                and observation["outcome"] == "unknown"):
            pending.add(c["operation_id"])
        print("  %s %s  %s  %s" % (c["id"], c["mode"], status, note))
    require_journal_current(args.repo, scope, actions)
    if not still_current(args, scope):
        if not pending:
            raise ValueError("基线检查中受检内容或契约发生变化，请重新取证")
        for item in results.values():
            item.update(status="missing", note="取证期间受检内容或契约发生变化，本轮证据失效")
    record["baseline"] = {"recorded_at": now(), "run_id": scope["runId"], "check_id": check_id,
                          "scope": scope, "checks": results, "complete": not pending,
                          "unresolved_writes": sorted(pending)}
    record.setdefault("baselines", []).append(record["baseline"])
    remember_writes(record, scope, pending)
    print("基线已记录: %s（快照 %s）" % (os.path.join(args.plan, "acceptance.json"), scope["snapshot"]))
    if pending:
        print("施工前基线不完整：写入结果未知，下一步运行 run 只查本单。")
        return 1
    return 0


def confirm(args, record, scope, checks):
    check = next((c for c in checks if c["id"] == args.item and c["mode"] == "human"), None)
    if not check:
        raise ValueError(args.item + " 不是人工项")
    expected = check["acceptor"]
    record["confirmations"].append(dict(scope, checkId=args.item, by=args.by, quote=args.quote,
                                        expectedAcceptor=expected, source="human", outcome="pass", attested=True,
                                        recordedAt=now()))
    print("已记录 %s 的人工确认：%s「%s」（代记）" % (args.item, args.by, args.quote))
    if args.by != expected:
        print("提示：契约指定的验收人是「%s」，实际登记为「%s」。" % (expected, args.by))
    return 0


def verdict(args, record, task_id):
    matches = [r for r in record["runs"] if r["run_id"] == task_id]
    if args.check_id:
        matches = [r for r in matches if r["check_id"] == args.check_id]
    if not matches:
        raise ValueError("本次任务没有可比对的程序判定，请先运行 run")
    latest = matches[-1]
    record["model_verdicts"].append({"status": args.status, "note": args.note, "recordedAt": now(),
                                     "run_id": task_id, "check_id": latest["check_id"]})
    actual = latest["decision"]["status"]
    print("模型结论 %s，程序结论 %s（%s），检查编号 %s" %
          (args.status, actual, "一致" if args.status == actual else "不一致，请按项记录分歧", latest["check_id"]))
    return 0


def remember_writes(record, scope, operations):
    tasks = record.setdefault("unresolved_operations", {})
    tasks.setdefault(scope["runId"], {})[scope["environment"]] = sorted(operations)


def unfinished_writes(record, scope):
    by_env = record.get("unresolved_operations", {}).get(scope["runId"], {})
    if scope["environment"] in by_env:
        return set(by_env[scope["environment"]])
    # 兼容已有的影子记录，其未决操作只存于最近一次复验。
    for run in reversed(record["runs"]):
        if run["run_id"] == scope["runId"] and run["scope"]["environment"] == scope["environment"]:
            return set(run["unresolved_writes"])
    return set()


def run_checks(args, record, scope, checks):
    check_id = uuid.uuid4().hex
    external = {c["id"]: c for c in checks if c["mode"] == "external"}
    waitable = {c["id"] for c in checks if c["mode"] in ("external", "human") and c["required"]}
    if set(args.unknown_write) - external.keys():
        raise ValueError("--unknown-write 只能指定契约中的外部回执项")
    if set(args.waiting_for) - waitable:
        raise ValueError("--waiting-for 只能指定契约中的必验人工或外部回执项")
    pending = unfinished_writes(record, scope)
    pending.update(external[cid]["operation_id"] for cid in args.unknown_write)
    actions = journal_actions(args.repo, scope)
    worktree = worktree_for_checks(args.repo, actions)
    pending.difference_update(a["op_id"] for a in actions if a["receipt"] is not None)
    durable_pending = {a["op_id"] for a in actions if a["receipt"] is None}
    pending.update(durable_pending)
    only_reconcile = bool(pending)
    observations = []
    details = {c["id"]: {"reference": None, "exit_code": None, "note": ""} for c in checks}
    # 先查单。已知写入未决时只查该操作；取得明确回执后，下一次 run 再恢复普通检查。
    ordered = sorted(checks, key=lambda c: c["mode"] != "external")
    for c in ordered:
        cid = c["id"]
        if args.cancelled:
            details[cid]["note"] = "任务已取消"
            continue
        if durable_pending:
            details[cid]["note"] = "写入结果未知，用 run_store.py recover 只查本单"
            continue
        if c["mode"] == "human":
            continue
        if (only_reconcile or pending) and not (c["mode"] == "external" and c["operation_id"] in pending):
            details[cid]["note"] = "本轮只查未决操作的回执"
            continue
        obs, note = collect(c, scope, args, check_id, actions, worktree)
        observations.append(obs)
        details[cid] = {"reference": obs["reference"], "exit_code": obs["exitCode"], "timed_out": obs["timedOut"],
                        "duration_ms": obs["durationMs"], "note": note}
        if c["mode"] == "external" and obs.get("operationId") == c["operation_id"]:
            if obs["outcome"] == "unknown":
                pending.add(c["operation_id"])
            elif obs["outcome"] in ("pass", "fail"):
                pending.discard(c["operation_id"])

    confirms = {x["checkId"]: x for x in record["confirmations"]
                if scope["snapshot"] != "no-git" and not x.get("expired") and same_scope(x, scope)}
    usable = observations
    require_journal_current(args.repo, scope, actions)
    if not still_current(args, scope):
        confirms, usable = {}, []
        for detail in details.values():
            detail["note"] = (detail["note"] + " 本轮检查期间受检内容或契约已改变，请以新快照复验").strip()
    outcomes = evaluate(checks, scope, usable + list(confirms.values()))
    statuses = {o["checkId"]: o["status"] for o in outcomes}
    base = current_baseline(record, scope)
    rows = []
    for c in checks:
        cid = c["id"]
        human = c["mode"] == "human"
        if human and cid in confirms:
            attestation = confirms[cid]
            details[cid]["note"] = "人工代记：%s「%s」" % (attestation["by"], attestation["quote"])
            if attestation["by"] != c["acceptor"]:
                details[cid]["note"] += "（契约指定 %s）" % c["acceptor"]
        rows.append({"id": cid, "criterion": c["criterion"], "mode": c["mode"], "required": c["required"],
                     "status": statuses[cid], "attested": human and cid in confirms,
                     "baseline_trend": "-" if human else baseline_trend(base, cid, statuses[cid])})
    unmet = [r["id"] for r in rows if r["required"] and r["status"] != "pass"]
    waiting = [cid for cid in unmet if cid in args.waiting_for and statuses[cid] == "missing"]
    repair = [r["id"] for r in rows if r["required"] and r["mode"] == "command" and r["status"] == "fail"]
    flags = {"cancelled": args.cancelled, "unknown_side_effect": bool(pending), "required_checks_passed": not unmet,
             "waiting_for_input": bool(waiting), "attempts": args.attempts, "max_attempts": args.max_attempts,
             "has_safe_repair": bool(repair) and not failed_required_write(checks, scope, worktree, actions)}
    decision = decide(flags)
    reasons = {"missing-input": waiting, "repair-failed-check": repair}
    if decision["reason"] == "reconcile-external-state":
        affected = [cid for cid, c in external.items() if c["operation_id"] in pending]
    else:
        affected = reasons.get(decision["reason"], unmet)
    run = {"run_id": scope["runId"], "check_id": check_id, "recorded_at": now(), "scope": scope, "mode": "shadow",
           "checks": rows, "evidence": observations, "details": details, "inputs": flags,
           "required_checks_passed": not unmet, "decision": decision, "reason_checks": affected,
           "waiting_for": sorted(set(args.waiting_for)),
           "unresolved_writes": sorted(pending)}
    if actions:
        run.update(journal_versions=journal_versions(actions), worktree=worktree)
    record["runs"].append(run)
    remember_writes(record, scope, pending)
    print(render(run, args.plan))
    return 0 if decision["status"] == "DONE" else 1


def render(run, plan):
    names = {"pass": "过", "fail": "没过", "unknown": "未知", "missing": "未验", "conflict": "矛盾"}
    lines = ["## 影子验收", "", "| 编号 | 成功标准 | 类型 | 必验 | 基线 | 本次 | 证据 |",
             "|---|---|---|---|---|---|---|"]
    for row in run["checks"]:
        d = run["details"][row["id"]]
        evidence = []
        if d["reference"]:
            exit_info = "（退出码 %s）" % d["exit_code"] if d["exit_code"] is not None else ""
            evidence.append("`%s`%s" % (d["reference"], exit_info))
        if d["note"]:
            evidence.append(d["note"].replace("|", "\\|").replace("\n", " "))
        lines.append("| %s | %s | %s | %s | %s | %s | %s |" %
                     (row["id"], row["criterion"], row["mode"], "是" if row["required"] else "否",
                      row["baseline_trend"], names[row["status"]], " ".join(evidence) or "—"))
    desc = {"all-checks-passed": "全部必验项通过", "missing-input": "等待明确指定的输入",
            "budget-exhausted": "获准续跑次数已用完", "cancelled": "任务已取消",
            "repair-failed-check": "可本地修复的失败项", "missing-evidence": "必验项尚未证实通过",
            "reconcile-external-state": "写入结果未知，只查单、不重发"}
    d = run["decision"]
    extra = "、".join(run["reason_checks"])
    if d["reason"] == "reconcile-external-state":
        extra += "（操作号 %s）" % "、".join(run["unresolved_writes"])
    lines += ["", "程序结论：%s / %s / %s。%s%s" %
              (d["status"], d["action"], d["reason"], desc[d["reason"]], "：" + extra if extra else ""),
              "记录：%s，任务号 %s，检查编号 %s，快照 %s，环境 %s" %
              (os.path.join(plan, "acceptance.json"), run["run_id"], run["check_id"],
               run["scope"]["snapshot"], run["scope"]["environment"])]
    if d["reason"] == "cancelled" and run.get("journal_versions") and run["unresolved_writes"]:
        lines.append("已取消，仍有待核对的写入：%s。可用 run_store.py recover 只查本单。" %
                     "、".join(run["unresolved_writes"]))
    if run["scope"]["snapshot"] == "no-git":
        lines.append("提示：无法绑定受检内容（非 Git 工作区）。")
    return "\n".join(lines)


def nonempty(value):
    if not value.strip():
        raise argparse.ArgumentTypeError("参数不得为空")
    return value.strip()


def count(value):
    if not re.fullmatch(r"[0-9]+", value):
        raise argparse.ArgumentTypeError("请输入非负整数")
    return int(value)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="cmd", required=True)
    subs.add_parser("check", help="展示并校验必验项表").add_argument("path")
    for cmd, help_text in (("baseline", "施工前取证"), ("confirm", "登记人工确认"), ("run", "本次影子复验"),
                           ("verdict", "记录模型结论")):
        sub = subs.add_parser(cmd, help=help_text)
        sub.add_argument("plan")
        sub.add_argument("--run-id", type=nonempty, help="任务运行号（同一次任务保持不变）")
        if cmd == "verdict":
            sub.add_argument("--status", required=True, choices=("DONE", "PARTIAL", "BLOCKED"))
            sub.add_argument("--note", default="")
            sub.add_argument("--check-id", help="要比对的检查编号；默认本任务最近一遍")
            continue
        sub.add_argument("--repo", default=os.getcwd())
        sub.add_argument("--env", type=nonempty)
        if cmd == "confirm":
            sub.add_argument("item")
            sub.add_argument("--by", type=nonempty, required=True)
            sub.add_argument("--quote", type=nonempty, required=True)
        else:
            sub.add_argument("--timeout", type=count, default=600)
        if cmd == "run":
            sub.add_argument("--attempts", type=count, default=0, help="宿主报告的本次实际续跑次数")
            sub.add_argument("--max-attempts", type=count, default=3)
            sub.add_argument("--cancelled", action="store_true")
            sub.add_argument("--waiting-for", action="append", default=[], metavar="C编号")
            sub.add_argument("--unknown-write", action="append", default=[], metavar="C编号")
    args = parser.parse_args()
    if args.cmd == "check":
        return check_contract(args.path)
    if not os.path.isdir(args.plan):
        raise ValueError("找不到计划目录：" + args.plan)
    path = os.path.join(args.plan, "acceptance.json")
    record = load_record(path)
    task_id = args.run_id or record["default_run_id"]
    if args.cmd == "verdict":
        status = verdict(args, record, task_id)
    else:
        contract, _ = find_contract(args.plan)
        if not contract:
            raise ValueError("计划目录里没有目标契约")
        if not os.path.isdir(args.repo):
            raise ValueError("找不到仓库目录：" + args.repo)
        text, checks = load_checks(contract)
        scope = {"runId": task_id, "contractRevision": contract_revision(text), "snapshot": snapshot(args.repo, args.plan)["id"],
                 "environment": environment(args.env)}
        if record.get("contract_revision") != scope["contractRevision"]:
            # 即使稍后恢复旧版契约的文字，也要重新确认，原记录仅留作审计。
            for item in record["confirmations"] + record.get("baselines", []):
                item["expired"] = True
        record["contract_revision"] = scope["contractRevision"]
        actions = {"baseline": baseline, "confirm": confirm, "run": run_checks}
        status = actions[args.cmd](args, record, scope, checks)
    save_record(path, record)
    return status


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, sqlite3.Error) as error:
        print("error: " + str(error), file=sys.stderr)
        sys.exit(2)
