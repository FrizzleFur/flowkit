"""Task ownership and external write intents. Callers serialize writes with BEGIN IMMEDIATE."""
import json
import os


class Conflict(ValueError):
    def __init__(self, message, revision):
        self.revision = revision
        super().__init__(f"{message}（当前任务版本 {revision}）")


def ensure_schema(db):
    # executescript() would implicitly commit the caller's transaction.
    db.execute('''CREATE TABLE IF NOT EXISTS journal_tasks (
        run_id TEXT NOT NULL, task_id TEXT NOT NULL, worker TEXT NOT NULL, worktree TEXT NOT NULL,
        revision INTEGER NOT NULL, status TEXT NOT NULL, event_id TEXT, result_json TEXT,
        PRIMARY KEY (run_id, task_id), UNIQUE (run_id, event_id))''')
    db.execute('''CREATE TABLE IF NOT EXISTS journal_actions (
        run_id TEXT NOT NULL, task_id TEXT NOT NULL, item_id TEXT NOT NULL, op_id TEXT NOT NULL,
        service TEXT NOT NULL, environment TEXT NOT NULL, payload_hash TEXT NOT NULL,
        scope_json TEXT NOT NULL, receipt_json TEXT, last_error TEXT, revision INTEGER NOT NULL,
        adopted INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (run_id, op_id), UNIQUE (environment, service, op_id),
        FOREIGN KEY (run_id, task_id) REFERENCES journal_tasks (run_id, task_id))''')
    # 旧库没有补记标记这一列。读取旧库不依赖它；补列与调用方的写事务同进同退。
    if "adopted" not in {row[1] for row in db.execute("PRAGMA table_info(journal_actions)")}:
        db.execute("ALTER TABLE journal_actions ADD COLUMN adopted INTEGER NOT NULL DEFAULT 0")


def _has_table(db, name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _check_owner_fields(run_id, task_id, worker, worktree, revision):
    if not all(_text(v) for v in (run_id, task_id, worker, worktree)):
        raise ValueError("运行、任务、执行者和工作树均须填写")
    if type(revision) is not int or revision < 0:
        raise ValueError("任务版本须为非负整数")
    return os.path.realpath(worktree)


def _write(db):
    if not db.in_transaction:
        raise ValueError("更新记录前须开启写事务")


def task_state(db, run_id, task_id):
    if not _has_table(db, "journal_tasks"):
        return None
    row = db.execute("SELECT * FROM journal_tasks WHERE run_id=? AND task_id=?", (run_id, task_id)).fetchone()
    if row is None:
        return None
    task = dict(row)
    result = task.pop("result_json")
    task["result"] = json.loads(result) if result is not None else None
    return task


_SELECT_ACTION = '''SELECT a.*, t.worker, t.worktree FROM journal_actions a
                    JOIN journal_tasks t USING (run_id, task_id)'''


def _unpack_action(row):
    record = dict(row)
    # 只有事后补登记的记录带 adopted 键，其余记录的形状与补列之前一致。
    if record.pop("adopted", 0):
        record["adopted"] = True
    record["scope"] = json.loads(record.pop("scope_json"))
    receipt = record.pop("receipt_json")
    record["receipt"] = json.loads(receipt) if receipt is not None else None
    return record


def action(db, run_id, op_id):
    if not _has_table(db, "journal_actions"):
        return None
    row = db.execute(_SELECT_ACTION + " WHERE a.run_id=? AND a.op_id=?", (run_id, op_id)).fetchone()
    return _unpack_action(row) if row is not None else None


def actions_for_run(db, run_id):
    if not _has_table(db, "journal_actions"):
        return []
    rows = db.execute(_SELECT_ACTION + " WHERE a.run_id=? ORDER BY a.task_id, a.op_id", (run_id,))
    return [_unpack_action(row) for row in rows]


def unresolved(db):
    """所有运行里还没有终局回执的写入意图。恢复任务时不必先知道运行号或操作号。"""
    if not _has_table(db, "journal_actions"):
        return []
    rows = db.execute(_SELECT_ACTION + " WHERE a.receipt_json IS NULL ORDER BY a.run_id, a.op_id")
    return [_unpack_action(row) for row in rows]


def _owned(task, worker, worktree):
    if task is None:
        raise Conflict("任务尚未领取", 0)
    if task["worker"] != worker or task["worktree"] != worktree:
        raise Conflict("任务已分配给其他执行者或工作树", task["revision"])


def _require_active_revision(task, expected_revision):
    if task["revision"] != expected_revision:
        raise Conflict("任务版本已变更，请重读", task["revision"])
    if task["status"] == "finished":
        raise Conflict("任务已有结果", task["revision"])


def claim(db, run_id, task_id, worker, worktree, expected_revision):
    _write(db)
    worktree = _check_owner_fields(run_id, task_id, worker, worktree, expected_revision)
    task = task_state(db, run_id, task_id)
    if task is not None:
        _owned(task, worker, worktree)
        if expected_revision not in (0, task["revision"]):
            raise Conflict("领取版本与任务记录不符", task["revision"])
        return dict(task, claimed=False)
    if expected_revision != 0:
        raise Conflict("新任务的起始版本须为 0", 0)
    db.execute("INSERT INTO journal_tasks (run_id,task_id,worker,worktree,revision,status) VALUES (?,?,?,?,1,'claimed')",
               (run_id, task_id, worker, worktree))
    return dict(task_state(db, run_id, task_id), claimed=True)


def start(db, run_id, task_id, worker, worktree, expected_revision, scope, item_id, op_id, service, payload_hash):
    _write(db)
    worktree = _check_owner_fields(run_id, task_id, worker, worktree, expected_revision)
    task = task_state(db, run_id, task_id)
    _owned(task, worker, worktree)
    if not all(_text(v) for v in (item_id, op_id, service, payload_hash)):
        raise ValueError("必验项、业务操作号、接收服务和请求摘要均须填写")
    fields = ("runId", "contractRevision", "snapshot", "environment")
    if not isinstance(scope, dict) or not all(_text(scope.get(k)) for k in fields) or scope["runId"] != run_id:
        raise ValueError("操作作用域必须对应本次运行、契约、快照和环境")
    intent = dict(task_id=task_id, item_id=item_id, service=service, scope=scope, payload_hash=payload_hash)
    existing = action(db, run_id, op_id)
    if existing:
        if any(existing[k] != v for k, v in intent.items()):
            raise Conflict("已有操作记录与本次请求不符", task["revision"])
        return dict(existing, should_submit=False)
    _require_active_revision(task, expected_revision)
    pending = db.execute("SELECT op_id FROM journal_actions WHERE run_id=? AND item_id=? AND receipt_json IS NULL",
                         (run_id, item_id)).fetchone()
    if pending:
        raise Conflict(f"该必验项仍须核对操作 {pending['op_id']} 的回执", task["revision"])
    used = db.execute("SELECT 1 FROM journal_actions WHERE environment=? AND service=? AND op_id=?",
                      (scope["environment"], service, op_id)).fetchone()
    if used:
        raise Conflict("该接收服务已有同操作号的写入记录", task["revision"])
    revision = expected_revision + 1
    db.execute('''INSERT INTO journal_actions (run_id,task_id,item_id,op_id,service,environment,payload_hash,scope_json,revision)
                  VALUES (?,?,?,?,?,?,?,?,?)''',
               (run_id, task_id, item_id, op_id, service, scope["environment"], payload_hash, _encode(scope), revision))
    db.execute("UPDATE journal_tasks SET revision=? WHERE run_id=? AND task_id=?", (revision, run_id, task_id))
    return dict(action(db, run_id, op_id), should_submit=True)


def adopt(db, run_id, task_id, worker, worktree, expected_revision, scope, item_id, op_id, service, payload_hash):
    """登记一笔未经登记就已发出的写入并留下补记标记。任何情况下都不给出许可发送。"""
    record = start(db, run_id, task_id, worker, worktree, expected_revision, scope, item_id, op_id, service, payload_hash)
    if not record["should_submit"]:
        return dict(record, should_submit=False)
    db.execute("UPDATE journal_actions SET adopted=1 WHERE run_id=? AND op_id=?", (run_id, op_id))
    return dict(action(db, run_id, op_id), should_submit=False)


def resolve(db, run_id, op_id, receipt):
    _write(db)
    record = action(db, run_id, op_id)
    if record is None:
        raise ValueError("未找到本次操作的写入记录")
    if (not isinstance(receipt, dict) or receipt.get("operationId") != op_id
            or receipt.get("status") not in ("pass", "fail") or not _text(receipt.get("reference"))):
        raise ValueError("回执须含本次操作号、明确成功或失败结果及可核对的出处")
    receipt = {key: receipt[key] for key in ("operationId", "status", "reference")}
    task_id = record["task_id"]
    task = task_state(db, run_id, task_id)
    if record["receipt"] is not None:
        if record["receipt"] != receipt:
            raise Conflict("本次操作已登记不同的终局回执", task["revision"])
        return dict(record, applied=False)
    revision = task["revision"] + 1
    db.execute("UPDATE journal_actions SET receipt_json=?,last_error=NULL,revision=? WHERE run_id=? AND op_id=?",
               (_encode(receipt), revision, run_id, op_id))
    db.execute("UPDATE journal_tasks SET revision=? WHERE run_id=? AND task_id=?", (revision, run_id, task_id))
    return dict(action(db, run_id, op_id), applied=True)


def note_error(db, run_id, op_id, message):
    _write(db)
    if not _text(message):
        raise ValueError("最近一次错误须有说明")
    if action(db, run_id, op_id) is None:
        raise ValueError("未找到本次操作的写入记录")
    db.execute("UPDATE journal_actions SET last_error=? WHERE run_id=? AND op_id=? AND receipt_json IS NULL",
               (message, run_id, op_id))
    return action(db, run_id, op_id)


def finish(db, run_id, task_id, worker, worktree, event_id, expected_revision, result):
    _write(db)
    worktree = _check_owner_fields(run_id, task_id, worker, worktree, expected_revision)
    task = task_state(db, run_id, task_id)
    _owned(task, worker, worktree)
    if not _text(event_id):
        raise ValueError("交付结果须有事件号")
    encoded = _encode(result)
    if task["event_id"] == event_id and _encode(task["result"]) == encoded:
        return dict(task, applied=False)
    _require_active_revision(task, expected_revision)
    used = db.execute("SELECT 1 FROM journal_tasks WHERE run_id=? AND event_id=?", (run_id, event_id)).fetchone()
    if used:
        raise Conflict("此结果事件已属于其他任务", task["revision"])
    pending = db.execute("SELECT 1 FROM journal_actions WHERE run_id=? AND task_id=? AND receipt_json IS NULL LIMIT 1",
                         (run_id, task_id)).fetchone()
    if pending:
        raise Conflict("仍有待查回执的写入", task["revision"])
    db.execute("UPDATE journal_tasks SET revision=revision+1,status='finished',event_id=?,result_json=? WHERE run_id=? AND task_id=?",
               (event_id, encoded, run_id, task_id))
    return dict(task_state(db, run_id, task_id), applied=True)
