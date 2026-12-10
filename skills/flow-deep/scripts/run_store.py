#!/usr/bin/env python3
"""Claim a task, persist a write before its single POST, recover by GET or local receipt, list unresolved writes."""
import argparse
import contextlib
import hashlib
import http.client
import ipaddress
import json
import math
import os
from pathlib import Path
import sqlite3
import sys
from urllib.parse import quote, urlsplit, urlunsplit

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_journal as journal
import stage5_gate as gate
import verify_stage5 as verifier


def endpoint(url):
    if not url or any(ord(c) <= 32 or ord(c) == 127 for c in url):
        raise ValueError("接收服务地址含空白或控制字符")
    parts = urlsplit(url)
    host = parts.hostname
    if (not host or parts.scheme not in ("http", "https") or parts.username is not None
            or parts.query or parts.fragment or "\\" in url):
        raise ValueError("接收服务须为无账号、查询串和片段的 HTTP(S) 地址")
    try:
        loopback = ipaddress.ip_address(host).is_loopback
    except ValueError:
        loopback = host == "localhost"
    if parts.scheme == "http" and not loopback:
        raise ValueError("非回环接收服务须使用 HTTPS")
    authority = f"[{host}]" if ":" in host else host
    port = parts.port
    if port is not None and (parts.scheme, port) not in (("https", 443), ("http", 80)):
        authority += f":{port}"
    # One collection URL names both the write endpoint and its read-only receipt resources.
    path = parts.path.rstrip("/") or "/"
    if not path.isascii() or any(part in (".", "..") for part in path.split("/")):
        raise ValueError("接收服务路径须已编码且无相对路径段")
    return urlunsplit((parts.scheme, authority, path, "", ""))


def object_file(path):
    with path.open(encoding="utf-8") as f:
        result = json.load(f)
    if not isinstance(result, dict):
        raise ValueError("输入文件须为 JSON 对象")
    return result


def check_scope(binding, repo, item_id, payload):
    plan = Path(binding["plan"])
    _, text = verifier.find_contract(plan)
    checks, problems = verifier.parse_checks(text)
    if problems:
        raise ValueError("契约无效：" + "、".join(problems))
    item = next((c for c in checks if c["id"] == item_id and c["mode"] == "external"), None)
    if not item or item["operation_id"] != payload.get("operationId"):
        raise ValueError("请求的 operationId 须与契约中该外部回执项的本单操作号一致")
    op = item["operation_id"]
    if op in (".", "..") or any(ord(c) < 32 for c in op):
        raise ValueError("业务操作号不能是相对路径段或含控制字符")
    snapshot = verifier.snapshot(str(repo), plan)["id"]
    if snapshot == "no-git":
        raise ValueError("无法取得本次执行的代码快照")
    return dict(runId=binding["run_id"], environment=binding["environment"],
                contractRevision=verifier.contract_revision(text), snapshot=snapshot)


def check_prior_writes(db, binding, scope, operation):
    # Existing journal intents can only be replayed locally by start(). Check older, shadow-only runs too.
    actions = journal.actions_for_run(db, scope["runId"])
    if any(a["op_id"] == operation for a in actions):
        return
    path = Path(binding["plan"]) / "acceptance.json"
    record = verifier.load_record(path)
    if path.exists() and "integrity" not in record:
        raise ValueError("旧验收记录损坏，请先核对已有上报单")
    if verifier.unfinished_writes(record, scope) - {a["op_id"] for a in actions}:
        raise ValueError("旧验收记录仍有未决写入，请先按原契约只读查单")
    evidence = [e for run in record["runs"] for e in run.get("evidence", [])]
    for base in record.get("baselines", []):
        evidence.extend(c.get("evidence", {}) for c in base["checks"].values())
    if any(e.get("runId") == scope["runId"] and e.get("environment") == scope["environment"]
           and e.get("source") == "external" and e.get("operationId") == operation
           and e.get("outcome") in ("pass", "fail") for e in evidence):
        raise ValueError("旧验收记录已有本单终局回执，请只读核对")


def exchange(record, method, payload, timeout):
    parts = urlsplit(record["service"])
    cls = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
    path = parts.path
    if method == "GET":
        path = path.rstrip("/") + "/" + quote(record["op_id"], safe="")
    # http.client neither follows redirects nor retries a POST. Never hold SQLite open across network I/O.
    with contextlib.closing(cls(parts.hostname, parts.port, timeout=timeout)) as client:
        client.request(method, path, body=payload, headers={"Accept": "application/json",
                       **({"Content-Type": "application/json"} if payload is not None else {})})
        response = client.getresponse()
        if not 200 <= response.status < 300:
            raise ValueError(f"{method} HTTP {response.status}，本单尚无可核对的终局回执")
        data = response.read(1024 * 1024 + 1)
    if len(data) > 1024 * 1024:
        raise ValueError("接收服务回执超过读取上限")
    receipt = json.loads(data)
    if (not isinstance(receipt, dict) or receipt.get("operationId") != record["op_id"]
            or receipt.get("status") not in ("pass", "fail") or not isinstance(receipt.get("reference"), str)
            or not receipt["reference"].strip()):
        raise ValueError("回执缺少本单操作号、终局状态或有效出处")
    if "environment" in receipt and receipt["environment"] != record["scope"]["environment"]:
        raise ValueError("回执属于其他环境")
    if "service" in receipt and (not isinstance(receipt["service"], str) or endpoint(receipt["service"]) != record["service"]):
        raise ValueError("回执属于其他接收服务")
    return receipt


@contextlib.contextmanager
def transaction(repo):
    db = gate.connect(repo)
    if db is None:
        raise ValueError("工作树尚未绑定宿主策略，请先运行 stage5_gate.py bind")
    with contextlib.closing(db), db:
        db.execute("BEGIN IMMEDIATE")
        journal.ensure_schema(db)
        yield db


def pending(repo, everything):
    """列出未决写入，不产生外部请求：运行存储里没有回执的意图，加上验收记录里仍未核实的操作号。"""
    try:
        top = gate.git_path(repo, "--show-toplevel")
        db = gate.connect(top)
    except ValueError:  # 没有 Git 元数据就没有运行存储。
        return {"worktree": str(repo), "pending": [], "note": "没有 Git 元数据，未发现运行存储"}
    worktree = os.path.realpath(str(top))
    items = []
    if db is not None:
        with contextlib.closing(db):
            for a in journal.unresolved(db):
                if everything or a["worktree"] == worktree:
                    keys = ("run_id", "task_id", "item_id", "op_id", "service", "environment", "revision", "last_error")
                    items.append(dict({k: a[k] for k in keys}, source="journal"))
            for task in db.execute("SELECT run_id,environment,plan FROM tasks WHERE closed=0 ORDER BY run_id").fetchall():
                plan = Path(task["plan"]).resolve()
                if not everything and str(plan) != worktree and not str(plan).startswith(worktree + os.sep):
                    continue
                record = verifier.load_record(plan / "acceptance.json")
                settled = {a["op_id"] for a in journal.actions_for_run(db, task["run_id"])
                           if a["receipt"] is not None and a["scope"]["environment"] == task["environment"]}
                for op in sorted(verifier.unfinished_writes(record, {"runId": task["run_id"], "environment": task["environment"]}) - settled):
                    items.append({"run_id": task["run_id"], "op_id": op, "environment": task["environment"], "source": "record"})
    return {"worktree": worktree, "pending": items}


def execute(args):
    if args.command == "pending":
        return pending(Path(args.repo).resolve(), args.all)
    repo = gate.git_path(Path(args.repo).resolve(), "--show-toplevel")
    run = args.run_id
    command = args.command
    payload = None
    with transaction(repo) as db:
        binding = db.execute("SELECT * FROM tasks WHERE run_id=?", (run,)).fetchone()
        if binding is None:
            raise ValueError("未找到已绑定的运行")
        if command in ("claim", "submit", "adopt", "finish") and (binding["cancelled"] or binding["closed"]):
            raise ValueError("本次运行已取消或关闭")
        if command == "claim":
            return journal.claim(db, run, args.task, args.worker, str(repo), args.revision)
        if command == "finish":
            return journal.finish(db, run, args.task, args.worker, str(repo), args.event,
                                  args.revision, object_file(args.result))
        if command in ("submit", "adopt"):
            service = endpoint(args.service)
            doc = object_file(args.payload)
            scope = check_scope(binding, repo, args.item, doc)
            payload = json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
            # adopt 只查不发。旧记录里已有本单终局回执，正是要补登记的情形，不能据此拒绝。
            if command == "submit":
                check_prior_writes(db, binding, scope, doc["operationId"])
            register = journal.start if command == "submit" else journal.adopt
            record = register(db, run, args.task, args.worker, str(repo), args.revision, scope,
                              args.item, doc["operationId"], service, hashlib.sha256(payload).hexdigest())
            # adopt 从不许可发送，是否还要查单只看本地有没有回执。
            if (command == "submit" and not record["should_submit"]) or record["receipt"]:
                return dict(record, source="stored" if record["receipt"] else "journal", pending=record["receipt"] is None)
        else:
            record = (journal.task_state(db, run, args.task) if getattr(args, "task", None)
                      else journal.action(db, run, args.operation))
            if not record or str(repo) not in (record["worktree"], binding["repo"]):
                raise ValueError("在当前运行与工作树中未找到这条记录")
            if command == "status":
                return record
            if command == "hook-error":
                return journal.note_error(db, run, args.operation, "宿主回调 " + args.reason + "，可显式运行 recover")
            if record["receipt"] is not None:
                return dict(record, source="stored", pending=False, applied=False)
    method = "POST" if command == "submit" else "GET"
    try:
        receipt = exchange(record, method, payload, args.timeout)
    except (ValueError, OSError, http.client.HTTPException) as exc:
        with transaction(repo) as db:
            updated = journal.note_error(db, run, record["op_id"], f"{method}: {exc}")
    else:
        with transaction(repo) as db:
            updated = journal.resolve(db, run, record["op_id"], receipt)
    return dict(updated, source="submit" if command == "submit" else "lookup",
                should_submit=command == "submit", pending=updated["receipt"] is None)


def timeout_seconds(value):
    seconds = float(value)
    if not math.isfinite(seconds) or seconds <= 0:
        raise argparse.ArgumentTypeError("超时须是正的有限秒数")
    return seconds


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    verbs = parser.add_subparsers(dest="command", required=True)
    for name in ("claim", "submit", "adopt", "recover", "status", "finish", "hook-error", "pending"):
        cmd = verbs.add_parser(name)
        cmd.add_argument("--repo", default=".")
        if name != "pending":
            cmd.add_argument("--run-id", required=True)
        if name in ("claim", "submit", "adopt", "finish"):
            cmd.add_argument("--task", required=True)
            cmd.add_argument("--worker", required=True)
            cmd.add_argument("--revision", type=int, required=True)
        if name in ("submit", "adopt"):
            cmd.add_argument("--item", required=True)
            cmd.add_argument("--service", required=True)
            cmd.add_argument("--payload", type=Path, required=True)
        if name in ("submit", "adopt", "recover"):
            cmd.add_argument("--timeout", type=timeout_seconds, default=10)
        if name == "pending":
            cmd.add_argument("--all", action="store_true", help="连同同一仓库其他工作树的未决写入")
        if name in ("recover", "hook-error"):
            cmd.add_argument("--operation", required=True)
        if name == "hook-error":
            cmd.add_argument("--reason", choices=("missing", "timeout"), required=True)
        if name == "finish":
            cmd.add_argument("--event", required=True)
            cmd.add_argument("--result", type=Path, required=True)
        if name == "status":
            group = cmd.add_mutually_exclusive_group(required=True)
            group.add_argument("--operation")
            group.add_argument("--task")
    args = parser.parse_args()
    try:
        result = execute(args)
        code = 1 if result.get("pending") else 0
    except journal.Conflict as exc:
        result, code = dict(conflict=True, revision=exc.revision, error=str(exc)), 3
    except (ValueError, OSError, sqlite3.Error) as exc:
        result, code = dict(error=str(exc)), 2
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return code


if __name__ == "__main__":
    sys.exit(main())
