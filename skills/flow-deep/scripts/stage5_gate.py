#!/usr/bin/env python3
"""Bind one Stage 5 continuation owner. Consume existing evidence; never execute a check or business operation."""
import argparse
import contextlib
import json
import os
from pathlib import Path
import shlex
import socket
import sqlite3
import subprocess
import sys
import tempfile

# Isolated Python (-I) does not put the entry script's directory on sys.path.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify_stage5 as verifier
from verify_stage5 import git_path


def connect(repo, create=False):
    db = verifier.open_run_store(repo, create=create)
    if create:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS tasks (
                run_id TEXT PRIMARY KEY, repo TEXT NOT NULL, plan TEXT NOT NULL,
                environment TEXT NOT NULL, owner TEXT NOT NULL, session_id TEXT,
                budget INTEGER NOT NULL, signers TEXT NOT NULL,
                cancelled INTEGER NOT NULL DEFAULT 0, stop_seen INTEGER NOT NULL DEFAULT 0,
                last_result TEXT, closed INTEGER NOT NULL DEFAULT 0);
            CREATE UNIQUE INDEX IF NOT EXISTS active_session ON tasks(session_id) WHERE closed=0;
            CREATE TABLE IF NOT EXISTS grants (
                run_id TEXT NOT NULL, check_id TEXT NOT NULL, result TEXT NOT NULL,
                PRIMARY KEY (run_id, check_id));
            CREATE TABLE IF NOT EXISTS approvals (
                run_id TEXT NOT NULL, check_id TEXT NOT NULL, item TEXT NOT NULL,
                acceptor TEXT NOT NULL, signature TEXT NOT NULL,
                PRIMARY KEY (run_id, check_id, item));
        """)
    return db


def ralph_active(repo, session):
    path = repo / ".claude" / "ralph-loop.local.md"
    if not path.is_file():
        return False
    # The plugin accepts older state files without a session identifier.
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("session_id:"):
            owner = line.partition(":")[2].strip().strip("\"'")
            return not owner or not session or session == owner
    return True


def bind(db, args, repo):
    if args.owner == "stop" and not args.session_id:
        raise ValueError("Stop 入口需要 --session-id 绑定具体宿主会话")
    plan = Path(args.plan).resolve(strict=True)
    if not plan.is_dir() or not verifier.find_contract(plan)[0]:
        raise ValueError("计划目录中缺少契约")
    if ralph_active(repo, args.session_id):
        raise ValueError("本会话已有 Ralph 续跑入口")
    signers = args.allowed_signers.read_text(encoding="utf-8") if args.allowed_signers else ""
    config = (args.run_id, str(repo), str(plan), args.env, args.owner, args.session_id, args.max_attempts, signers)
    existing = db.execute("SELECT run_id,repo,plan,environment,owner,session_id,budget,signers FROM tasks "
                          "WHERE run_id=?", (args.run_id,)).fetchone()
    if existing and db.execute("SELECT closed FROM tasks WHERE run_id=?", (args.run_id,)).fetchone()[0]:
        raise ValueError("本次任务已结束，新的任务需单独绑定")
    if existing and tuple(existing) != config:
        raise ValueError("本次任务已绑定其他配置，不能更换续跑入口、会话或预算")
    if not existing:
        db.execute("INSERT INTO tasks (run_id,repo,plan,environment,owner,session_id,budget,signers) "
                   "VALUES(?,?,?,?,?,?,?,?)", config)
    return {"run_id": args.run_id, "owner": args.owner, "session_id": args.session_id,
            "max_attempts": args.max_attempts, "repo": str(repo), "environment": args.env}


def task_actions(db, task):
    scope = {"runId": task["run_id"], "environment": task["environment"]}
    return verifier.journal_actions(task["repo"], scope, db=db)


def inspection(task, record, actions):
    plan = Path(task["plan"])
    _, text = verifier.find_contract(plan)
    if not text:
        return None, [], "缺少当前契约"
    checks, problems = verifier.parse_checks(text)
    if problems:
        return None, [], "契约无效：" + "、".join(problems)
    latest = next((r for r in reversed(record["runs"]) if r["run_id"] == task["run_id"]), None)
    if not latest:
        return None, [], "需要运行本次任务的 Stage 5 检查"
    scope = latest["scope"]
    current = {"contractRevision": verifier.contract_revision(text), "runId": task["run_id"],
               "snapshot": verifier.snapshot(task["repo"], plan)["id"], "environment": task["environment"]}
    if (current["snapshot"] == "no-git" or record.get("contract_revision") != current["contractRevision"]
            or not verifier.same_scope(scope, current)):
        return None, [], "当前契约、代码或环境与最近一次复验不符"
    if (latest.get("journal_versions", {}) != verifier.journal_versions(actions)
            or (actions and latest.get("worktree") != task["repo"])):
        return None, [], "运行存储已变化或工作树不符，请对当前工作树重新运行 Stage 5"
    return latest, checks, ""


def human_request(task, run, item):
    msg = dict(run["scope"], check_id=run["check_id"], item=item["id"], acceptor=item["acceptor"],
               criterion=item["criterion"], statement=item["command"], approval="pass")
    return (json.dumps(msg, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()


def approval(db, task, args):
    record = verifier.load_record(Path(task["plan"]) / "acceptance.json")
    run, checks, note = inspection(task, record, task_actions(db, task))
    if not run:
        raise ValueError(note)
    item = next((c for c in checks if c["id"] == args.item and c["mode"] == "human" and c["required"]), None)
    if not item or not task["signers"]:
        raise ValueError("需要必验人工项，以及绑定任务时登记的验收人公钥")
    payload = human_request(task, run, item)
    if args.command == "challenge":
        return payload.decode()
    signature = args.signature.read_text(encoding="ascii")
    # Verification uses the public keys frozen at bind. The signer keeps the private key.
    with tempfile.TemporaryDirectory() as temp:
        keys = Path(temp) / "allowed_signers"
        sig = Path(temp) / "signature"
        keys.write_text(task["signers"], encoding="utf-8")
        sig.write_text(signature, encoding="ascii")
        result = subprocess.run(["ssh-keygen", "-Y", "verify", "-f", str(keys), "-I", item["acceptor"],
                                 "-n", "flowkit-stage5", "-s", str(sig)], input=payload, capture_output=True)
    if result.returncode:
        raise ValueError("签名不属于本次检查的指定验收人")
    db.execute("INSERT OR REPLACE INTO approvals VALUES(?,?,?,?,?)",
               (task["run_id"], run["check_id"], item["id"], item["acceptor"], signature))
    return {"approved": item["id"], "acceptor": item["acceptor"], "check_id": run["check_id"]}


def accepted_receipt(task, run, item, related, ref):
    action = verifier.matching_action(item, run["scope"], task["repo"], related)
    if not action or not action["receipt"] or not ref:
        return False
    try:
        with (Path(task["plan"]).parent / ref).open(encoding="utf-8") as log:
            archived = json.load(log)
    except (OSError, ValueError):
        return False
    receipt = action["receipt"]
    return (archived == action and receipt["operationId"] == item["operation_id"]
            and receipt["status"] == "pass" and bool(receipt["reference"])
            and any(obs.get("checkId") == item["id"] and obs.get("operationId") == receipt["operationId"]
                    and obs.get("receiptReference") == receipt["reference"] and obs.get("reference") == ref
                    and obs.get("journalRevision") == action["revision"] and obs.get("outcome") == "pass"
                    and verifier.same_scope(obs, run["scope"]) for obs in run["evidence"]))


def policy_inputs(db, task, run, checks, attempts, actions):
    flags = dict(cancelled=bool(task["cancelled"]), unknown_side_effect=False, required_checks_passed=False,
                 waiting_for_input=False, attempts=attempts, max_attempts=task["budget"], has_safe_repair=False)
    failures = []
    if not run:
        return flags, failures
    flags.update(cancelled=flags["cancelled"] or run["inputs"]["cancelled"],
                 unknown_side_effect=run["inputs"]["unknown_side_effect"],
                 waiting_for_input=run["inputs"]["waiting_for_input"])
    signed = {row[0] for row in db.execute("SELECT item FROM approvals WHERE run_id=? AND check_id=?",
                                            (task["run_id"], run["check_id"]))}
    statuses = {c["id"]: c["status"] for c in run["checks"]}
    passed = []
    missing = set()
    for item in checks:
        if not item["required"]:
            continue
        cid = item["id"]
        if item["mode"] == "human":
            ok = cid in signed
            passed.append(ok)
            if not ok:
                missing.add(cid)
            continue
        detail = run["details"][cid]
        ref = detail.get("reference")
        has_log = bool(ref and (Path(task["plan"]).parent / ref).is_file())
        related = verifier.related_actions(item, actions)
        # 外部项只认运行存储里登记的本单回执；只凭查到的回执和证据日志不能算过。
        proof = has_log and (item["mode"] != "external" or accepted_receipt(task, run, item, related, ref))
        passed.append(statuses.get(cid) == "pass" and proof)
        if item["mode"] == "external" and (statuses.get(cid) == "missing" or not has_log):
            missing.add(cid)
        if statuses.get(cid) == "fail" and item["mode"] == "command" and has_log:
            failures.append({"item": cid, "evidence": ref})
    # A signed human approval can satisfy a previously explicit wait. External waits remain open.
    old_waits = run["reason_checks"] if run["decision"]["reason"] == "missing-input" else []
    waits = set(run.get("waiting_for", old_waits))
    flags.update(required_checks_passed=bool(passed) and all(passed),
                 waiting_for_input=bool(missing & waits),
                 has_safe_repair=bool(failures) and not verifier.failed_required_write(
                     checks, run["scope"], task["repo"], actions))
    return flags, failures


def decide(db, task, entry):
    record = verifier.load_record(Path(task["plan"]) / "acceptance.json")
    actions = task_actions(db, task)
    run, checks, note = inspection(task, record, actions)
    rid = task["run_id"]
    attempts = db.execute("SELECT count(*) FROM grants WHERE run_id=?", (rid,)).fetchone()[0]
    check_id = run["check_id"] if run else None
    flags, failures = policy_inputs(db, task, run, checks, attempts, actions)
    scope = {"runId": rid, "environment": task["environment"]}
    resolved = {a["op_id"] for a in actions if a["receipt"] is not None}
    flags["unknown_side_effect"] |= bool(verifier.unfinished_writes(record, scope) - resolved)
    journal_pending = [a["op_id"] for a in actions if a["receipt"] is None]
    flags["unknown_side_effect"] |= bool(journal_pending)
    if journal_pending:
        note = "写入结果未知，使用 run_store.py recover 只查本单"

    decision = verifier.decide(flags)
    if flags["cancelled"]:
        db.execute("UPDATE tasks SET cancelled=1 WHERE run_id=?", (rid,))
    elif flags["unknown_side_effect"]:
        pass  # Reconciliation takes precedence even when the inspection is stale.
    elif ralph_active(Path(task["repo"]), task["session_id"]):
        decision = dict(status="BLOCKED", action="wait", reason="other-continuation-owner")
    elif not run:
        decision = dict(status="PARTIAL", action="finish", reason="missing-evidence")
    else:
        prior = db.execute("SELECT result FROM grants WHERE run_id=? AND check_id=?", (rid, check_id)).fetchone()
        if prior:
            # A replay can read the original policy decision but never redeliver the continuation.
            original = json.loads(prior[0])
            original.update(should_dispatch=False, attempts_used=attempts)
            return original
    output = dict(decision, owner=task["owner"], run_id=rid, check_id=check_id, should_dispatch=False,
                  attempts_used=attempts, max_attempts=task["budget"], failures=failures)
    if journal_pending:
        output["unresolved_writes"] = sorted(journal_pending)
    if note:
        output["note"] = note
    if entry == task["owner"] and decision["action"] == "continue":
        output.update(should_dispatch=True, attempts_used=attempts + 1)
        db.execute("INSERT INTO grants VALUES(?,?,?)", (rid, check_id, json.dumps(output, ensure_ascii=False)))
    if entry == task["owner"]:
        db.execute("UPDATE tasks SET last_result=? WHERE run_id=?", (json.dumps(output, ensure_ascii=False), rid))
    return output


def execute(args):
    repo = git_path(Path(args.repo).resolve(), "--show-toplevel")
    if args.command == "probe":
        # A CLI on PATH or an environment variable cannot prove that this session receives Stop.
        db = connect(repo)
        owner, observed = None, False
        if db is not None:
            with contextlib.closing(db):
                row = db.execute("SELECT owner,stop_seen FROM tasks WHERE session_id=? AND repo=? AND closed=0",
                                 (args.session_id, str(repo))).fetchone()
                if row:
                    owner, observed = row["owner"], bool(row["stop_seen"])
        return {"repo": str(repo), "machine": socket.gethostname(), "explicit_available": True,
                "ci_environment": bool(os.environ.get("CI")), "bound_owner": owner,
                "matching_stop_observed": observed}
    if args.command == "settings":
        cmd = shlex.join([sys.executable, "-I", "-B", str(Path(__file__).resolve()), "stop", "--repo", str(repo)])
        return {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": cmd}]}]}}
    hook = args.command == "stop"
    if hook:
        event = json.load(sys.stdin)
        if (not isinstance(event, dict) or event.get("hook_event_name") != "Stop"
                or not isinstance(event.get("session_id"), str) or not isinstance(event.get("cwd"), str)
                or git_path(Path(event["cwd"]).resolve(), "--show-toplevel") != repo):
            return None
    db = connect(repo, create=args.command == "bind")
    if db is None:
        if hook:
            return None
        raise ValueError("本工作树尚未绑定宿主策略")
    # Serialize only admission and its budget. Business actions and checks run outside this transaction.
    with contextlib.closing(db), db:
        db.execute("BEGIN IMMEDIATE")
        if args.command == "bind":
            return bind(db, args, repo)
        if hook:
            task = db.execute("SELECT * FROM tasks WHERE session_id=? AND repo=? AND closed=0",
                              (event["session_id"], str(repo))).fetchone()
            if task is None:
                return None
            db.execute("UPDATE tasks SET stop_seen=1 WHERE run_id=?", (task["run_id"],))
            result = decide(db, task, "stop")
            if not result["should_dispatch"]:
                return None
            evidence = "、".join(f["item"] + " " + f["evidence"] for f in result["failures"])
            return {"decision": "block", "reason": "本次准入一次修复。核对 " + evidence + "，完成后重新运行 Stage 5。"}
        task = db.execute("SELECT * FROM tasks WHERE run_id=? AND repo=?", (args.run_id, str(repo))).fetchone()
        if task is None:
            raise ValueError("当前工作树没有此任务的绑定")
        if task["closed"]:
            if args.command == "inspect":
                return {"run_id": task["run_id"], "closed": True, "owner": task["owner"],
                        "should_dispatch": False, "last_owner_result": json.loads(task["last_result"] or "null")}
            raise ValueError("本次任务的宿主入口已关闭")
        if args.command == "close":
            actions = task_actions(db, task)
            if any(a["receipt"] is None for a in actions):
                raise ValueError("写入结果未知，关闭前请用 run_store.py recover 只查本单")
            db.execute("UPDATE tasks SET closed=1 WHERE run_id=?", (args.run_id,))
            return {"run_id": args.run_id, "closed": True}
        if args.command in ("approve", "challenge"):
            return approval(db, task, args)
        if args.command == "cancel":
            db.execute("UPDATE tasks SET cancelled=1 WHERE run_id=?", (args.run_id,))
            return {"run_id": args.run_id, "cancelled": True}
        if args.command == "inspect":
            return dict(decide(db, task, None), stop_event_seen=bool(task["stop_seen"]),
                        environment=task["environment"], repo=task["repo"],
                        last_owner_result=json.loads(task["last_result"] or "null"))
        return decide(db, task, args.entry)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    for name in ("bind", "probe", "inspect", "apply", "cancel", "close", "settings", "stop", "challenge", "approve"):
        sub = subs.add_parser(name)
        sub.add_argument("--repo", default=".")
        if name == "probe":
            sub.add_argument("--session-id", type=verifier.nonempty)
        if name not in ("probe", "stop", "settings"):
            sub.add_argument("--run-id", required=True, type=verifier.nonempty)
        if name == "bind":
            sub.add_argument("plan")
            sub.add_argument("--owner", choices=("explicit", "ci", "stop"), default="explicit")
            sub.add_argument("--env", default=verifier.environment(None), type=verifier.nonempty)
            sub.add_argument("--max-attempts", default=3, type=verifier.count)
            sub.add_argument("--session-id", type=verifier.nonempty)
            sub.add_argument("--allowed-signers", type=Path)
        if name == "apply":
            sub.add_argument("--entry", choices=("explicit", "ci"), default="explicit")
        if name in ("challenge", "approve"):
            sub.add_argument("--item", required=True)
        if name == "approve":
            sub.add_argument("--signature", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = execute(args)
        if isinstance(result, str):
            sys.stdout.write(result)
        elif result is not None:
            print(json.dumps(result, ensure_ascii=False))
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as error:
        print("Stage 5: " + str(error), file=sys.stderr)
        # Hook failures must not ask Claude to retry blindly. CLI errors are visible to the caller.
        return 0 if args.command == "stop" else 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
