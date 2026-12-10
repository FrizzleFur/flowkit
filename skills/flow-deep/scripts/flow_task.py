#!/usr/bin/env python3
"""Prepare an approved Flow Kit task, or verify it and write its handoff."""
import argparse
from contextlib import closing, contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import uuid

sys.dont_write_bytecode = True
SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))

import flow_state
import stage5_gate as gate
import verify_stage5 as verifier


@contextmanager
def locked_plan(repo, plan):
    # The verifier writes a plan-local JSON file. Serialize the shared entry points without
    # holding a SQLite writer lock while subprocesses collect evidence.
    location = gate.git_path(repo, "--git-common-dir") / "flowkit"
    location.mkdir(mode=0o700, exist_ok=True)
    key = hashlib.sha256(os.fsencode(plan)).hexdigest()
    with (location / ("plan-" + key + ".lock")).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def launched_session(repo):
    session = os.environ.get("FLOWKIT_CLAUDE_SESSION_ID")
    directory = os.environ.get("FLOWKIT_CLAUDE_REPO")
    if session and directory and Path(directory).resolve() == repo:
        return str(uuid.UUID(session))
    return None


def select_task(db, repo, plan, run_id):
    sql = "SELECT * FROM tasks WHERE repo=? AND plan=? AND closed=0"
    params = [str(repo), str(plan)]
    if run_id:
        sql += " AND run_id=?"
        params.append(run_id)
    rows = db.execute(sql, params).fetchall()
    if len(rows) > 1:
        raise ValueError("同一计划存在多个运行，请用 --run-id 指定本次运行")
    if not rows:
        return None
    return dict(rows[0])


def begin(db, repo, plan, args, record):
    task = select_task(db, repo, plan, args.run_id)
    if task:
        if ((args.env and args.env != task["environment"])
                or (args.owner and args.owner != task["owner"])
                or (args.max_attempts is not None and args.max_attempts != task["budget"])
                or (args.allowed_signers and args.allowed_signers.read_text(encoding="utf-8") != task["signers"])):
            raise ValueError("本次运行已绑定，不能修改环境、续跑入口、预算或验收公钥")
        session = launched_session(repo)
        if session and task["owner"] == "stop" and session != task["session_id"]:
            raise ValueError("本次运行已绑定另一个 Claude 会话，请用原会话 UUID 恢复")
        return task

    if db.execute("SELECT 1 FROM tasks WHERE repo=? AND plan=? AND closed=0", (str(repo), str(plan))).fetchone():
        raise ValueError("计划已有活跃运行，请沿用原运行号，或核对后关闭它")

    # Reuse a single legacy shadow run if present. A closed run keeps its history.
    environment = verifier.environment(args.env)
    historical = {r["run_id"] for r in record["runs"] + record.get("baselines", [])
                  if r["scope"]["environment"] == environment}
    existing = {row[0] for row in db.execute("SELECT run_id FROM tasks")}
    candidates = historical - existing
    if not args.run_id and len(candidates) > 1:
        raise ValueError("计划已有多份未绑定的影子记录，请用 --run-id 选择")
    rid = args.run_id or next(iter(candidates), uuid.uuid4().hex)
    session = launched_session(repo) if args.owner is None else None
    config = argparse.Namespace(plan=plan, run_id=rid, env=environment, owner=args.owner or ("stop" if session else "explicit"),
                                session_id=session, max_attempts=args.max_attempts if args.max_attempts is not None else 3,
                                allowed_signers=args.allowed_signers)
    gate.bind(db, config, repo)
    return select_task(db, repo, plan, rid)


def run_verifier(repo, task, command, args):
    argv = [sys.executable, "-I", "-B", str(SCRIPTS / "verify_stage5.py"), command, task["plan"],
            "--repo", str(repo), "--run-id", task["run_id"], "--env", task["environment"]]
    if command == "run":
        argv.extend(["--max-attempts", str(task["budget"])])
        for name in ("waiting_for", "unknown_write"):
            for item in getattr(args, name) or []:
                argv.extend(["--" + name.replace("_", "-"), item])
    result = subprocess.run(argv, capture_output=True, text=True, cwd=repo)
    if result.returncode not in (0, 1):
        raise ValueError((result.stderr or result.stdout).strip())
    return result.stdout


def unfinished(db, task, record):
    actions = gate.task_actions(db, task)
    scope = {"runId": task["run_id"], "environment": task["environment"]}
    known = {a["op_id"] for a in actions if a["receipt"] is not None}
    return bool((verifier.unfinished_writes(record, scope) - known) or any(a["receipt"] is None for a in actions))


def state_inputs(db, task, run, checks, decision):
    waiting_on = None
    if decision["reason"] in ("reconcile-external-state", "other-continuation-owner"):
        waiting_on = "external" if decision["reason"] == "reconcile-external-state" else "user"
    elif decision["reason"] == "missing-input":
        waiting = set(run.get("waiting_for", [])) if run else set()
        statuses = {c["id"]: c["status"] for c in run["checks"]}
        evidence_root = Path(task["plan"]).parent
        pending_external = []
        for item in checks:
            cid = item["id"]
            if cid in waiting and item["mode"] == "external":
                reference = run["details"][cid].get("reference")
                if statuses.get(cid) == "missing" or not reference or not (evidence_root / reference).is_file():
                    pending_external.append(cid)
        waiting_on = "external" if pending_external else "user"
    tasks = []
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='journal_tasks'").fetchone():
        tasks = [dict(row) for row in db.execute(
            "SELECT task_id,worker,revision,status FROM journal_tasks WHERE run_id=? ORDER BY task_id", (task["run_id"],))]
    return waiting_on, tasks


def publish(db, plan, task, record, *, ready=False, dispatch=False, verification=None):
    db.execute("BEGIN IMMEDIATE")
    # Stop, cancellation and external recovery can update the store between verification and publication.
    task = select_task(db, Path(task["repo"]), plan, task["run_id"])
    if not task:
        raise ValueError("本次绑定已关闭")
    run, checks, _ = gate.inspection(task, record, gate.task_actions(db, task))
    decision = gate.decide(db, task, None)
    if ready and (task["cancelled"] or run or decision["status"] == "BLOCKED"):
        ready = False
    waiting_on, tasks = state_inputs(db, task, run, checks, decision)
    flow_state.write(plan, task["run_id"], None if ready else decision, waiting_on=waiting_on, tasks=tasks)
    if dispatch and task["owner"] != "stop":
        decision = gate.decide(db, task, task["owner"])
    output = dict(decision, run_id=task["run_id"], owner=task["owner"], session_id=task["session_id"],
                  environment=task["environment"], ready=ready)
    if verification is not None:
        output["verification"] = verification
    return output


def run(args):
    repo = gate.git_path(Path(args.repo).resolve(), "--show-toplevel")
    plan = args.plan.resolve(strict=True)
    preparing = args.command == "prepare"
    finalizing = args.command == "finalize"
    with locked_plan(repo, plan):
        _, text = verifier.find_contract(plan)
        _, errors = verifier.parse_checks(text)
        if errors:
            raise ValueError("必验项表未通过：" + "、".join(errors))
        conn = gate.connect(repo, create=preparing)
        if conn is None:
            raise ValueError("本任务尚未绑定，请先运行 prepare")
        with closing(conn) as db:
            path = plan / "acceptance.json"
            record = verifier.load_record(path)
            with db:
                db.execute("BEGIN IMMEDIATE")
                task = begin(db, repo, plan, args, record) if preparing else select_task(db, repo, plan, args.run_id)
                if not task:
                    raise ValueError("未找到本计划的运行，请先运行 prepare")
            pending = unfinished(db, task, record)
            baseline = verifier.current_baseline(record, {"runId": task["run_id"], "environment": task["environment"],
                                                         "contractRevision": verifier.contract_revision(text)})
            detail = None
            if preparing and not pending and not task["cancelled"] and not baseline:
                detail = run_verifier(repo, task, "baseline", args)
            if finalizing and not pending and not task["cancelled"]:
                if not baseline:
                    raise ValueError("当前契约缺少本轮基线，请确认后重新运行 prepare")
                previous, _, _ = gate.inspection(task, record, gate.task_actions(db, task))
                flags_changed = (previous and args.waiting_for is not None
                                 and set(previous.get("waiting_for", [])) != set(args.waiting_for))
                if not previous or args.refresh or flags_changed or args.unknown_write:
                    if args.waiting_for is None:
                        scope = baseline["scope"]
                        prior = next((r for r in reversed(record["runs"])
                                      if all(r["scope"][k] == scope[k] for k in ("runId", "environment", "contractRevision"))), {})
                        args.waiting_for = prior.get("waiting_for", [])
                    detail = run_verifier(repo, task, "run", args)
            record = verifier.load_record(path)
            with db:
                return publish(db, plan, task, record, ready=not finalizing and not pending,
                               dispatch=finalizing, verification=detail)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for verb in ("prepare", "checkpoint", "finalize"):
        cmd = commands.add_parser(verb)
        cmd.add_argument("plan", type=Path)
        cmd.add_argument("--repo", default=".")
        cmd.add_argument("--run-id", type=verifier.nonempty)
        if verb == "prepare":
            cmd.add_argument("--env", type=verifier.nonempty)
            cmd.add_argument("--owner", choices=("explicit", "ci"))
            cmd.add_argument("--max-attempts", type=verifier.count)
            cmd.add_argument("--allowed-signers", type=Path)
        elif verb == "finalize":
            cmd.add_argument("--refresh", action="store_true", help="已修复或有新增事实，重新取证")
            waiting = cmd.add_mutually_exclusive_group()
            waiting.add_argument("--waiting-for", action="append", metavar="C编号")
            waiting.add_argument("--clear-waiting", dest="waiting_for", action="store_const", const=[])
            cmd.add_argument("--unknown-write", action="append", default=[], metavar="C编号")
    args = parser.parse_args()
    try:
        result = run(args)
    except (OSError, ValueError, sqlite3.Error) as error:
        print("Flow Kit: " + str(error), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False))
    if args.command == "checkpoint":
        return 0
    return 0 if (result["status"] == "DONE" if args.command == "finalize" else result["ready"]) else 1


if __name__ == "__main__":
    sys.exit(main())
