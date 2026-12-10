"""Regression tests for per-session Claude Stop startup."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import uuid


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
LAUNCHER = SCRIPTS / "claude_flow.py"


class ClaudeFlowTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.repo = self.root / "repository with spaces"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=self.repo, check=True)
        self.child_log = self.root / "child.json"
        app = self.root / "claude"
        app.write_text(
            f"#!{sys.executable}\n"
            "import json, os, pathlib, sys\n"
            "argv = sys.argv[1:]\n"
            "settings = pathlib.Path(argv[argv.index('--settings') + 1]) if '--settings' in argv else None\n"
            "pathlib.Path(os.environ['FLOWKIT_TEST_LOG']).write_text(json.dumps({"
            "'argv': argv, 'cwd': str(pathlib.Path.cwd()), 'settings_path': str(settings) if settings else None, "
            "'settings': json.loads(settings.read_text()) if settings else None, "
            "'session': os.getenv('FLOWKIT_CLAUDE_SESSION_ID'), 'repo': os.getenv('FLOWKIT_CLAUDE_REPO')}))\n"
            "sys.exit(int(os.getenv('FLOWKIT_TEST_EXIT', '0')))\n",
            encoding="utf-8",
        )
        app.chmod(0o700)
        self.env = dict(os.environ, PATH=str(self.root) + os.pathsep + os.environ.get("PATH", ""),
                        FLOWKIT_TEST_LOG=str(self.child_log))

    def launch(self, *args, expected=0):
        result = subprocess.run([sys.executable, "-I", "-B", str(LAUNCHER), "--repo", str(self.repo), *args],
                                cwd=self.root, env=self.env, capture_output=True, text=True, timeout=10)
        self.assertEqual(expected, result.returncode, result.stderr)
        return result

    def test_new_session_uses_generated_settings_and_shares_uuid(self):
        self.launch("--skill", "flow", "整理报表", "--", "-p")
        call = json.loads(self.child_log.read_text())
        self.assertEqual(call["cwd"], str(self.repo))
        self.assertEqual(call["repo"], str(self.repo))
        self.assertEqual(call["session"], str(uuid.UUID(call["session"])))
        argv = call["argv"]
        self.assertEqual(argv[argv.index("--session-id") + 1], call["session"])
        self.assertIn("-p", argv)
        self.assertEqual(argv[-2:], ["--", "/flow 整理报表"])
        original = subprocess.check_output([sys.executable, "-I", "-B", str(SCRIPTS / "stage5_gate.py"),
                                            "settings", "--repo", str(self.repo)], text=True)
        self.assertEqual(call["settings"], json.loads(original))
        self.assertFalse(Path(call["settings_path"]).exists())
        self.assertFalse((self.repo / ".claude").exists())

    def test_resume_reuses_uuid_and_propagates_failure(self):
        session = str(uuid.uuid4())
        self.env["FLOWKIT_TEST_EXIT"] = "7"
        self.launch("--resume", session, expected=7)
        call = json.loads(self.child_log.read_text())
        self.assertEqual(call["session"], session)
        self.assertEqual(call["argv"][-2:], ["--resume", session])
        self.assertFalse(Path(call["settings_path"]).exists())

    def test_explicit_mode_clears_inherited_stop_context(self):
        self.env.update(FLOWKIT_CLAUDE_SESSION_ID=str(uuid.uuid4()), FLOWKIT_CLAUDE_REPO=str(self.repo))
        self.launch("--no-stop", "同一份业务要求")
        call = json.loads(self.child_log.read_text())
        self.assertEqual(call["argv"][-2:], ["--", "/flow-deep 同一份业务要求"])
        self.assertIsNone(call["session"])
        self.assertIsNone(call["repo"])
        self.assertIsNone(call["settings"])

    def test_resume_cannot_drop_a_previous_stop_registration(self):
        result = self.launch("--no-stop", "--resume", str(uuid.uuid4()), expected=2)
        self.assertIn("--no-stop", result.stderr)
        self.assertFalse(self.child_log.exists())

    def test_native_overrides_cannot_shadow_generated_settings_or_session(self):
        for option in ("--settings=other", "--session-id=other", "--resume", "--bare", "-c",
                       "--disable-slash-commands", "--fork-session"):
            with self.subTest(option=option):
                command = self.launch("业务", "--", option, expected=2)
                self.assertIn(option, command.stderr)
                self.assertFalse(self.child_log.exists())

    def test_paths_inside_worktree_resolve_to_the_same_root(self):
        child = self.repo / "child"
        child.mkdir()
        session = str(uuid.uuid4())
        command = subprocess.run([sys.executable, "-I", "-B", str(LAUNCHER), "--repo", str(child),
                                  "--session-id", session], cwd=self.root, env=self.env,
                                 timeout=10, capture_output=True, text=True)
        self.assertEqual(command.returncode, 0, command.stderr)
        call = json.loads(self.child_log.read_text())
        self.assertEqual(call["cwd"], str(self.repo))
        self.assertEqual(call["repo"], str(self.repo))
        self.assertEqual(call["session"], session)
