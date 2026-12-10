#!/usr/bin/env python3
"""Launch a local Claude Code Flow session with task-scoped Stop settings."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from uuid import UUID, uuid4

# Isolated Python (-I) does not add the script directory to sys.path.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import stage5_gate as gate


SESSION_ENV = "FLOWKIT_CLAUDE_SESSION_ID"
REPO_ENV = "FLOWKIT_CLAUDE_REPO"
MANAGED_OPTIONS = {
    "-c", "-r", "--bare", "--continue", "--disable-slash-commands", "--fork-session",
    "--from-pr", "--remote", "--resume", "--session-id", "--settings", "--teleport",
}


def session_uuid(value):
    try:
        return str(UUID(value))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("会话标识须为 UUID") from exc


def launch(args, native_args):
    repo = gate.git_path(Path(args.repo).resolve(), "--show-toplevel")
    binary = shutil.which("claude")
    if binary is None:
        raise ValueError("找不到 Claude Code 命令 claude。可在当前宿主使用显式入口。")
    session = args.resume or args.session_id or str(uuid4())
    command = [binary, *native_args, "--resume" if args.resume else "--session-id", session]
    if args.task or not args.resume:
        prompt = f"/{args.skill}"
        if args.task:
            prompt += f" {args.task}"
        command.extend(["--", prompt])
    env = os.environ.copy()
    env.pop(SESSION_ENV, None)
    env.pop(REPO_ENV, None)
    if args.no_stop:
        return subprocess.run(command, cwd=repo, env=env).returncode

    settings = gate.execute(argparse.Namespace(command="settings", repo=repo))
    with tempfile.TemporaryDirectory(prefix="flowkit-claude-") as scratch:
        path = Path(scratch) / "stop-settings.json"
        path.write_text(json.dumps(settings, ensure_ascii=False) + "\n", encoding="utf-8")
        command[1:1] = ["--settings", str(path)]
        env.update({SESSION_ENV: session, REPO_ENV: str(repo)})
        return subprocess.run(command, cwd=repo, env=env).returncode


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="在 Git 工作树启动 Claude Code，按会话加载 Flow Kit Stop。",
        epilog="额外 Claude 参数放在 -- 之后。未注册 Stop 的新任务可用 --no-stop 走显式入口。",
        allow_abbrev=False,
    )
    parser.add_argument("--repo", default=".")
    parser.add_argument("--skill", choices=("flow", "flow-deep"), default="flow-deep")
    parser.add_argument("--no-stop", action="store_true", help="以显式入口启动新任务")
    session = parser.add_mutually_exclusive_group()
    session.add_argument("--session-id", type=session_uuid, help="为新 Claude 会话使用指定 UUID")
    session.add_argument("--resume", type=session_uuid, help="用同一 UUID 恢复既有 Claude 会话")
    parser.add_argument("task", nargs="?", help="发送给所选技能的任务文本")
    launch_args = sys.argv[1:] if argv is None else argv
    separator = launch_args.index("--") if "--" in launch_args else len(launch_args)
    args = parser.parse_args(launch_args[:separator])
    if args.no_stop and args.resume:
        parser.error("--no-stop 仅用于新会话，不能移除续接会话的 Stop 设置")
    native_args = launch_args[separator + 1:]
    for option in native_args:
        key = option.partition("=")[0]
        compact_session = option.startswith(("-r", "-c")) and not option.startswith("--")
        if option == "--" or key in MANAGED_OPTIONS or compact_session:
            parser.error(f"Claude 参数 {option} 与启动器的会话或设置参数冲突")
    try:
        return launch(args, native_args)
    except KeyboardInterrupt:
        return 130
    except (OSError, ValueError) as exc:
        print(f"Flow Kit: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
