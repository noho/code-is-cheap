"""Tests for agy-agent-run, *_agy launchers, agy schema-v2 collection, and preflight."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
AGY_RUNNER = ROOT / "scripts/agy-agent-run"
AGENT_TOOLS = ROOT / "scripts/agent-tools.zsh"
COLLECTOR = ROOT / "scripts/agent-run-result.py"
PREFLIGHT = ROOT / "scripts/sub-agent-preflight"
SYNC_TOOLS = ROOT / "scripts/sync-agent-tools.sh"

PROVIDERS = {
    "neon": "gemini-4-neon-high",
    "neon-x": "gemini-4-neon-xhigh",
    "carbon": "gemini-4-carbon-high",
    "hydrogen": "gemini-4-hydrogen-high",
    "hydrogen-x": "gemini-4-hydrogen-xhigh",
}


class AgyAgentRunTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir()
        self.bin = self.root / "bin"
        self.bin.mkdir()

        # Stage real agent-endpoint.py alongside fake agy executable.
        shutil.copy2(ROOT / "scripts/agent-endpoint.py", self.bin / "agent-endpoint.py")
        (self.bin / "agent-endpoint.py").chmod(0o755)
        shutil.copy2(ROOT / "config/endpoints.example.json", self.bin / "agent-endpoints.defaults.json")
        (self.bin / "python3").symlink_to(sys.executable)

        self.fake_agy = self.bin / "agy"
        self.fake_agy.write_text(
            f"#!{sys.executable}\n"
            "import json, os, sys, time\n"
            "from pathlib import Path\n"
            "args = sys.argv[1:]\n"
            "if os.environ.get('CAPTURE_ARGS'):\n"
            "    Path(os.environ['CAPTURE_ARGS']).write_text(json.dumps(args))\n"
            "if os.environ.get('CAPTURE_ENV'):\n"
            "    Path(os.environ['CAPTURE_ENV']).write_text(json.dumps(dict(os.environ)))\n"
            "time.sleep(float(os.environ.get('RUNTIME_DELAY', '0')))\n"
            "for path, content in json.loads(os.environ.get('ARTIFACT_CONTENTS', '{}')).items():\n"
            "    Path(path).write_text(content)\n"
            "if os.environ.get('FIXTURE'):\n"
            "    print(Path(os.environ['FIXTURE']).read_text(), end='')\n"
            "print(os.environ.get('ERR', ''), end='', file=sys.stderr)\n"
            "sys.exit(int(os.environ.get('RUNTIME_EXIT', '0')))\n",
            encoding="utf-8",
        )
        self.fake_agy.chmod(0o755)

        self.env = os.environ | {
            "HOME": str(self.home),
            "TMPDIR": str(self.root),
            "PATH": f"{self.bin}:/usr/bin:/bin:/usr/sbin:/sbin",
            "AGENT_TOOLS_FILE": str(AGENT_TOOLS),
        }
        self.canary = self.root / "proof.txt"
        self.canary.write_text("agy-canary-98765432", encoding="utf-8")
        self.expected = self.root / "expected.txt"
        self.expected.write_text("agy-canary-98765432", encoding="utf-8")

    def agy_events(
        self,
        text: str = "done",
        conversation_id: str = "conv-1234",
        status: str = "SUCCESS",
        usage: dict | None = None,
        duration_seconds: float | int = 1.25,
        num_turns: int = 1,
        extra_result: dict | None = None,
    ) -> list[dict]:
        result_payload = {
            "conversation_id": conversation_id,
            "status": status,
            "response": text,
            "duration_seconds": duration_seconds,
            "num_turns": num_turns,
            "usage": {
                "input_tokens": 100,
                "output_tokens": 20,
                "thinking_tokens": 10,
                "cache_read_tokens": 50,
                "total_tokens": 120,
            }
            if usage is None
            else usage,
        }
        if extra_result:
            result_payload.update(extra_result)
        return [
            {
                "event": "init",
                "conversation_id": conversation_id,
                "init": {"cwd": str(ROOT), "tools": ["run_command", "read_file"], "permission_mode": "auto"},
            },
            {
                "event": "step_update",
                "step_update": {
                    "conversation_id": conversation_id,
                    "step_index": 0,
                    "state": "DONE",
                    "step_type": "user_input",
                },
            },
            {
                "event": "step_update",
                "step_update": {
                    "conversation_id": conversation_id,
                    "step_index": 1,
                    "state": "DONE",
                    "step_type": "agent_response",
                    "text_delta": text,
                },
            },
            {"event": "result", "result": result_payload},
        ]

    def run_agy(
        self,
        events: list,
        *args: str,
        provider: str = "neon",
        exit_code: int = 0,
        err: str = "",
        prompt: str | None = "bounded test",
        runner_path: Path | None = None,
        extra_env: dict[str, str] | None = None,
        stdin_text: str | None = None,
    ):
        fixture = self.root / "events.jsonl"
        fixture.write_text(
            "\n".join(json.dumps(e) if isinstance(e, dict) else e for e in events) + "\n",
            encoding="utf-8",
        )
        env = self.env | {"FIXTURE": str(fixture), "RUNTIME_EXIT": str(exit_code), "ERR": err}
        if extra_env:
            env.update(extra_env)
        cmd = [str(runner_path or AGY_RUNNER), "--provider", provider, "--cwd", str(ROOT)]
        if prompt is not None:
            cmd.extend(["--prompt", prompt])
        cmd.extend(args)
        return subprocess.run(cmd, env=env, input=stdin_text, capture_output=True, text=True)

    def assert_report(self, result, native: int = 0, outer: int | None = None, final: str | None = "done", provider: str = "neon"):
        self.assertEqual(result.returncode, native if outer is None else outer, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(
            set(report),
            {
                "schema_version",
                "source",
                "runtime",
                "provider",
                "runtime_exit_code",
                "final_answer",
                "session_id",
                "terminal",
                "wall_clock_seconds",
                "usage",
                "runtime_metrics",
                "logs",
                "diagnostics",
                "checks",
            },
        )
        self.assertEqual(report["schema_version"], 2)
        self.assertEqual(report["source"], "subagent_report")
        self.assertEqual(report["runtime"], "agy")
        self.assertEqual(report["provider"], provider)
        self.assertEqual(report["runtime_exit_code"], native)
        self.assertEqual(report["final_answer"], final)
        return report

    def test_list_providers_and_model_mappings_plus_aliases(self):
        listed = subprocess.run([str(AGY_RUNNER), "--list-providers"], env=self.env, capture_output=True, text=True, check=True)
        self.assertEqual(listed.stdout.splitlines(), list(PROVIDERS.keys()))

        capture = self.root / "args.json"
        aliases = {
            "neon": ("neon", "gemini-4-neon-high"),
            "gemini-4-neon": ("neon", "gemini-4-neon-high"),
            "gemini-4-neon-high": ("neon", "gemini-4-neon-high"),
            "neon-x": ("neon-x", "gemini-4-neon-xhigh"),
            "gemini-4-neon-xhigh": ("neon-x", "gemini-4-neon-xhigh"),
            "carbon": ("carbon", "gemini-4-carbon-high"),
            "gemini-4-carbon": ("carbon", "gemini-4-carbon-high"),
            "gemini-4-carbon-high": ("carbon", "gemini-4-carbon-high"),
            "hydrogen": ("hydrogen", "gemini-4-hydrogen-high"),
            "gemini-4-hydrogen": ("hydrogen", "gemini-4-hydrogen-high"),
            "gemini-4-hydrogen-high": ("hydrogen", "gemini-4-hydrogen-high"),
            "hydrogen-x": ("hydrogen-x", "gemini-4-hydrogen-xhigh"),
            "gemini-4-hydrogen-xhigh": ("hydrogen-x", "gemini-4-hydrogen-xhigh"),
        }
        for name, (canonical, model_slug) in aliases.items():
            with self.subTest(provider=name):
                result = self.run_agy(
                    self.agy_events("ok"),
                    provider=name,
                    extra_env={"CAPTURE_ARGS": str(capture)},
                )
                report = self.assert_report(result, final="ok", provider=canonical)
                self.assertEqual(report["terminal"], "SUCCESS")
                self.assertEqual(report["session_id"], "conv-1234")
                self.assertEqual(report["runtime_metrics"], {"duration_seconds": 1.25, "num_turns": 1})
                self.assertEqual(report["diagnostics"], [])
                argv = json.loads(capture.read_text())
                self.assertEqual(argv[:2], ["--model", model_slug])
                self.assertIn("--output-format", argv)
                self.assertEqual(argv[argv.index("--output-format") + 1], "stream-json")
                self.assertEqual(argv[-1], "--print=bounded test")

    def test_scrubs_inherited_credentials_and_hides_internal_error_fd(self):
        capture_env = self.root / "env.json"
        result = self.run_agy(
            self.agy_events("clean"),
            extra_env={
                "CAPTURE_ENV": str(capture_env),
                "GEMINI_API_KEY": "leaked-gemini-key",
                "OPENAI_API_KEY": "leaked-openai-key",
                "ANTHROPIC_AUTH_TOKEN": "leaked-token",
                "SSH_AUTH_SOCK": "/tmp/fake-ssh.sock",
            },
        )
        self.assert_report(result, final="clean")
        child_env = json.loads(capture_env.read_text())
        for forbidden in ("GEMINI_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_AUTH_TOKEN", "SSH_AUTH_SOCK", "AGENT_RUN_ERROR_FD"):
            self.assertNotIn(forbidden, child_env)

    def test_prompt_inputs_leading_dash_unicode_and_passthrough(self):
        capture = self.root / "args.json"
        leading_dash = "- check leading dash\n--help\n你好 Ω 😀\n"
        prompt_file = self.root / "task.md"
        prompt_file.write_text(leading_dash, encoding="utf-8")

        for label, extra_args, prompt_arg, stdin_text in (
            ("prompt_flag", ["--", "--disable-slash-commands"], leading_dash, None),
            ("prompt_file", ["--prompt-file", str(prompt_file)], None, None),
            ("prompt_file_stdin", ["--prompt-file", "-"], None, leading_dash),
            ("stdin_implicit", [], None, leading_dash),
            ("positional", ["part1", "part2"], None, None),
        ):
            with self.subTest(source=label):
                result = self.run_agy(
                    self.agy_events(leading_dash),
                    *extra_args,
                    prompt=prompt_arg,
                    stdin_text=stdin_text,
                    extra_env={"CAPTURE_ARGS": str(capture)},
                )
                self.assert_report(result, final=leading_dash)
                argv = json.loads(capture.read_text())
                expected_prompt = "part1 part2" if label == "positional" else leading_dash
                self.assertIn(f"--print={expected_prompt}", argv)
                if label == "prompt_flag":
                    self.assertIn("--disable-slash-commands", argv)
                    self.assertLess(
                        argv.index(f"--print={expected_prompt}"),
                        argv.index("--disable-slash-commands"),
                    )

    def test_mode_sandbox_full_access_timeout_and_resume_flags(self):
        capture = self.root / "args.json"
        result = self.run_agy(
            self.agy_events(),
            "--mode", "auto",
            "--sandbox",
            "--print-timeout", "5m",
            "--resume", "conv-prev",
            extra_env={"CAPTURE_ARGS": str(capture)},
        )
        self.assert_report(result)
        argv = json.loads(capture.read_text())
        self.assertEqual(argv[argv.index("--mode") + 1], "auto")
        self.assertIn("--sandbox", argv)
        self.assertEqual(argv[argv.index("--print-timeout") + 1], "5m")
        self.assertEqual(argv[argv.index("--conversation") + 1], "conv-prev")

        result = self.run_agy(
            self.agy_events(),
            "--full-access",
            "--resume-last",
            extra_env={"CAPTURE_ARGS": str(capture)},
        )
        self.assert_report(result)
        argv = json.loads(capture.read_text())
        self.assertIn("--dangerously-skip-permissions", argv)
        self.assertIn("--continue", argv)

        # --no-persist and --persist accepted for fresh runs.
        result = self.run_agy(self.agy_events(), "--no-persist", extra_env={"CAPTURE_ARGS": str(capture)})
        self.assert_report(result)
        result = self.run_agy(self.agy_events(), "--persist", extra_env={"CAPTURE_ARGS": str(capture)})
        self.assert_report(result)

        # --full-access allows explicit Go false literals for single- or double-dash sandbox=... after --.
        for falsy in ("--sandbox=false", "--sandbox=0", "--sandbox=FALSE", "--sandbox=f", "-sandbox=false", "-sandbox=0"):
            with self.subTest(falsy=falsy):
                result = self.run_agy(
                    self.agy_events(),
                    "--full-access", "--", falsy,
                    extra_env={"CAPTURE_ARGS": str(capture)},
                )
                self.assert_report(result)
                argv = json.loads(capture.read_text())
                self.assertIn("--dangerously-skip-permissions", argv)
                self.assertIn(falsy, argv)

    def test_setup_conflicts_and_pre_exec_errors_exit_2_without_calling_runtime(self):
        capture = self.root / "called.json"
        bad_cases = [
            (["--full-access", "--mode", "auto"], "neon"),
            (["--full-access", "--sandbox"], "neon"),
            (["--mode", "invalid-mode"], "neon"),
            (["--resume", ""], "neon"),
            (["--resume", "   "], "neon"),
            (["--resume", "id-1", "--resume-last"], "neon"),
            (["--resume", "id-1", "--no-persist"], "neon"),
            (["--no-persist", "--resume", "id-1"], "neon"),
            (["--resume-last", "--no-persist"], "neon"),
            (["--no-persist", "--resume-last"], "neon"),
            (["--output-format", "text"], "neon"),
            (["--output-format", "json"], "neon"),
            (["--output", "-"], "neon"),
            (["--stderr", "-"], "neon"),
            (["--canary-file", str(self.canary)], "neon"),
            (["--canary-expected", str(self.expected)], "neon"),
            (["--", "models"], "neon"),
            (["--", "--"], "neon"),
            (["--", "-p"], "neon"),
            (["--", "--p"], "neon"),
            (["--", "--print=override"], "neon"),
            (["--", "-print=override"], "neon"),
            (["--", "-print", "override"], "neon"),
            (["--", "--prompt", "override"], "neon"),
            (["--", "-prompt", "override"], "neon"),
            (["--", "-i"], "neon"),
            (["--", "--prompt-interactive=hi"], "neon"),
            (["--", "-prompt-interactive=hi"], "neon"),
            (["--", "--input-format=stream-json"], "neon"),
            (["--", "-input-format", "stream-json"], "neon"),
            ([], "unknown-provider"),
        ]
        for args, provider in bad_cases:
            with self.subTest(args=args, provider=provider):
                result = self.run_agy(
                    self.agy_events(),
                    *args,
                    provider=provider,
                    extra_env={"CAPTURE_ARGS": str(capture)},
                )
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertFalse(capture.exists())

        # Whitespace-only prompts are rejected at setup.
        for blank in ("", " \t\n", "\u3000"):
            with self.subTest(blank=repr(blank)):
                result = self.run_agy(self.agy_events(), prompt=blank, extra_env={"CAPTURE_ARGS": str(capture)})
                self.assertEqual(result.returncode, 2)
                self.assertFalse(capture.exists())

        # Launcher-level --full-access conflicts when truthy sandbox or mode (single- or double-dash) is passed after --.
        for conflict in (
            ["--mode", "plan"],
            ["-mode", "plan"],
            ["-mode=auto"],
            ["--sandbox"],
            ["-sandbox"],
            ["--sandbox=true"],
            ["-sandbox=true"],
            ["--sandbox=1"],
            ["-sandbox=1"],
        ):
            with self.subTest(conflict=conflict):
                result = self.run_agy(
                    self.agy_events(),
                    "--full-access", "--", *conflict,
                    extra_env={"CAPTURE_ARGS": str(capture)},
                )
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("not executed", result.stderr)
                self.assertFalse(capture.exists())

        # Missing agy binary fails at setup with exit 2.
        self.fake_agy.unlink()
        result = self.run_agy(self.agy_events())
        self.assertEqual(result.returncode, 2)
        self.assertIn("agy command not found", result.stderr)

    def test_native_exit_codes_and_pre_exec_kernel_failure_distinction(self):
        for native in (0, 1, 2, 7, 126, 127):
            with self.subTest(native=native):
                report = self.assert_report(self.run_agy(self.agy_events("reply"), exit_code=native), native=native, final="reply")
                self.assertEqual(report["runtime_exit_code"], native)

        # Kernel exec failure (missing interpreter) must exit 2 with no forged report.
        self.fake_agy.write_text("#!/nonexistent/synthetic-interpreter\n", encoding="utf-8")
        result = self.run_agy(self.agy_events("never"))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertIn("not executed", result.stderr)

    def test_result_only_final_and_non_success_error_observations(self):
        # Partial agent_response delta never substitutes for missing or duplicate result.
        delta_only = self.agy_events("PARTIAL DELTA")[:-1]
        report = self.assert_report(self.run_agy(delta_only), final=None)
        self.assertIsNone(report["terminal"])
        self.assertIsNone(report["usage"])
        self.assertEqual(report["runtime_metrics"], {})
        self.assertTrue(any("missing runtime terminal" in d["message"] for d in report["diagnostics"]))

        dup_result = self.agy_events("first") + [self.agy_events("second")[-1]]
        report = self.assert_report(self.run_agy(dup_result), final=None)
        self.assertTrue(any("multiple runtime terminals" in d["message"] for d in report["diagnostics"]))

        # Real error result (mirrors actual agy invalid-model output) preserves zero metrics & error diagnostic.
        error_events = [
            {
                "event": "result",
                "result": {
                    "conversation_id": "",
                    "status": "ERROR",
                    "response": "",
                    "error": "invalid model selection",
                    "duration_seconds": 0,
                    "num_turns": 0,
                    "usage": {
                        "input_tokens": 0,
                        "output_tokens": 0,
                        "thinking_tokens": 0,
                        "cache_read_tokens": 0,
                        "total_tokens": 0,
                    },
                    "finished_reason": "error",
                },
            }
        ]
        report = self.assert_report(self.run_agy(error_events, exit_code=1), native=1, final="")
        self.assertIsNone(report["session_id"])
        self.assertEqual(report["terminal"], "ERROR")
        self.assertEqual(report["runtime_metrics"], {"duration_seconds": 0, "num_turns": 0})
        self.assertEqual(report["usage"]["total_tokens"], 0)
        self.assertTrue(any("invalid model selection" in d["message"] for d in report["diagnostics"]))
        self.assertTrue(any("status='ERROR'" in d["message"] for d in report["diagnostics"]))

    def test_bare_error_warning_and_malformed_payloads_produce_diagnostics(self):
        events = [
            {"event": "init", "conversation_id": "conv-diag", "init": "not-a-dict"},
            {"event": "step_update", "step_update": "not-a-dict"},
            {"event": "error"},
            {"event": "warning", "data": {"opaque": 1}},
            {"event": "error", "message": "explicit error text"},
            {
                "event": "result",
                "result": {
                    "conversation_id": "conv-diag",
                    "status": "SUCCESS",
                    "response": "ok",
                    "duration_seconds": 0.5,
                    "num_turns": 1,
                    "usage": {"total_tokens": 5},
                },
            },
        ]
        report = self.assert_report(self.run_agy(events), final="ok")
        messages = [d["message"] for d in report["diagnostics"]]
        self.assertIn("invalid init payload", messages)
        self.assertIn("invalid step_update payload", messages)
        self.assertIn("error event has no message", messages)
        self.assertIn("warning event has no message", messages)
        self.assertIn("explicit error text", messages)

        bad_result = [{"event": "result", "result": "not-a-dict"}]
        report = self.assert_report(self.run_agy(bad_result), final=None)
        self.assertTrue(any("invalid result payload" in d["message"] for d in report["diagnostics"]))

    def test_explicit_log_paths_and_collector_delivery_failure_exit_codes(self):
        out_path = self.root / "explicit.jsonl"
        err_path = self.root / "explicit.stderr"
        report = self.assert_report(
            self.run_agy(self.agy_events("explicit ok"), "--output", str(out_path), "--stderr", str(err_path), err="note\n"),
            final="explicit ok",
        )
        self.assertEqual(report["logs"]["output"], str(out_path))
        self.assertEqual(report["logs"]["stderr"], str(err_path))
        self.assertEqual(out_path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(err_path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(err_path.read_text(), "note\n")

        staged = self.root / "broken-collector"
        staged.mkdir()
        shutil.copy2(AGY_RUNNER, staged / "agy-agent-run")
        (staged / "agent-run-result.py").write_text("raise RuntimeError('collector crash')\n", encoding="utf-8")
        for native in (0, 7):
            with self.subTest(native=native):
                result = self.run_agy(
                    self.agy_events("ok"),
                    runner_path=staged / "agy-agent-run",
                    exit_code=native,
                )
                self.assertEqual(result.returncode, native or 1)
                self.assertIn("primary result delivery failed", result.stderr)
                self.assertIn(f"known native exit={native}", result.stderr)

    def test_tool_tracking_canary_artifacts_and_damaged_frames(self):
        artifact = self.root / "deliverable.md"
        events = [
            {"event": "init", "conversation_id": "conv-tool", "init": {"cwd": str(ROOT)}},
            "{damaged json frame",
            {
                "event": "step_update",
                "step_update": {
                    "conversation_id": "conv-tool",
                    "step_index": 1,
                    "state": "ACTIVE",
                    "step_type": "tool",
                    "tool_name": "read_file",
                },
            },
            {
                "event": "step_update",
                "step_update": {
                    "conversation_id": "conv-tool",
                    "step_index": 1,
                    "state": "DONE",
                    "step_type": "tool",
                    "tool_name": "read_file",
                    "tool_info": {
                        "name": "read_file",
                        "parameters": {"Path": str(self.canary)},
                        "output": self.canary.read_text(),
                    },
                },
            },
            {
                "event": "step_update",
                "step_update": {
                    "conversation_id": "conv-tool",
                    "step_index": 2,
                    "state": "DONE",
                    "step_type": "tool",
                    "tool_name": "run_command",
                    "tool_info": {
                        "name": "run_command",
                        "parameters": {"CommandLine": "false"},
                        "output": "HUGE OUTPUT" * 500,
                        "error": {"type": "exit", "message": "command exited 1"},
                    },
                },
            },
            {
                "event": "step_update",
                "step_update": {
                    "conversation_id": "conv-tool",
                    "step_index": 3,
                    "state": "ACTIVE",
                    "step_type": "tool",
                    "tool_name": "run_command",
                },
            },
            {
                "event": "result",
                "result": {
                    "conversation_id": "conv-tool",
                    "status": "SUCCESS",
                    "response": "CANARY=agy-canary-98765432\n",
                    "duration_seconds": 2.5,
                    "num_turns": 1,
                    "usage": {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
                },
            },
        ]
        result = self.run_agy(
            events,
            "--artifact", str(artifact),
            "--canary-file", str(self.canary),
            "--canary-expected", str(self.expected),
            extra_env={"ARTIFACT_CONTENTS": json.dumps({str(artifact): "report body\n"})},
        )
        report = self.assert_report(result, final="CANARY=agy-canary-98765432\n")
        self.assertEqual(report["session_id"], "conv-tool")
        self.assertEqual(
            report["checks"]["canary"],
            {"proof_observed": True, "proof_matches_expected": True, "read_candidate_observed": True},
        )
        self.assertEqual(
            report["checks"]["artifacts"],
            [{"path": str(artifact), "exists": True, "regular_file": True}],
        )
        messages = [d["message"] for d in report["diagnostics"]]
        self.assertTrue(any("invalid event" in m for m in messages))
        self.assertTrue(any("command exited 1" in m for m in messages))
        self.assertTrue(any("tool call without completion" in m for m in messages))
        self.assertNotIn("HUGE OUTPUT", json.dumps(report["diagnostics"]))

    def test_conflicting_conversation_ids_yield_null_session_id(self):
        events = self.agy_events("ok", conversation_id="conv-a")
        events[-1]["result"]["conversation_id"] = "conv-b"
        report = self.assert_report(self.run_agy(events), final="ok")
        self.assertIsNone(report["session_id"])
        self.assertTrue(any("conflicting runtime session" in d["message"] for d in report["diagnostics"]))

    def test_detail_mode_returns_raw_output_and_bypasses_checks(self):
        events = self.agy_events("raw text")
        raw = "\n".join(json.dumps(e) for e in events) + "\n"
        result = self.run_agy(
            events,
            "--detail",
            "--output-format", "stream-json",
            "--artifact", str(self.root / "missing-artifact"),
            exit_code=7,
            err="raw stderr\n",
        )
        self.assertEqual(result.returncode, 7)
        self.assertEqual(result.stdout, raw)
        self.assertEqual(result.stderr, "raw stderr\n")

    def test_interactive_launcher_forwards_model_and_args_without_internal_fd(self):
        capture_args = self.root / "interactive-args.json"
        capture_env = self.root / "interactive-env.json"
        env = self.env | {
            "CAPTURE_ARGS": str(capture_args),
            "CAPTURE_ENV": str(capture_env),
            "GEMINI_API_KEY": "should-be-scrubbed",
            "RUNTIME_EXIT": "3",
        }
        result = subprocess.run(
            ["zsh", "-f", "-c", 'source "$1"; neon-x_agy --full-access --continue', "_", str(AGENT_TOOLS)],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertEqual(
            json.loads(capture_args.read_text()),
            ["--model", "gemini-4-neon-xhigh", "--dangerously-skip-permissions", "--continue"],
        )
        self.assertNotIn("GEMINI_API_KEY", json.loads(capture_env.read_text()))

    def test_preflight_supports_agy_and_rejects_deny_list(self):
        (self.bin / "agy-agent-run").symlink_to(AGY_RUNNER)
        for provider in PROVIDERS:
            with self.subTest(provider=provider):
                result = subprocess.run(
                    [
                        "bash", str(PREFLIGHT),
                        "--runtime", "agy",
                        "--provider", provider,
                        "--cwd", str(ROOT),
                        "--task", "Inspect the parser for edge cases.",
                    ],
                    env=self.env,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                report = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
                self.assertEqual(report["setup_status"], "ok")
                self.assertEqual(report["runner"], "agy-agent-run")
                self.assertEqual(report["launcher"], f"{provider}_agy")
                self.assertEqual(report["profile_home"], "n/a")
                command = shlex.split(report["command"])
                self.assertEqual(command[0], "agy-agent-run")
                self.assertEqual(command[command.index("--output-format") + 1], "stream-json")
                self.assertNotIn("--instance", command)
                self.assertNotIn("--last-message", command)

        canary_full = subprocess.run(
            [
                "bash", str(PREFLIGHT),
                "--runtime", "agy",
                "--provider", "neon-x",
                "--cwd", str(ROOT),
                "--task", "Inspect the parser.",
                "--canary",
                "--full-access",
            ],
            env=self.env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(canary_full.returncode, 0, canary_full.stdout + canary_full.stderr)
        cf_report = dict(line.split("=", 1) for line in canary_full.stdout.splitlines() if "=" in line)
        cf_cmd = shlex.split(cf_report["command"])
        self.assertIn("--canary-file", cf_cmd)
        self.assertIn("--canary-expected", cf_cmd)
        self.assertIn("--full-access", cf_cmd)
        self.assertNotIn("--instance", cf_cmd)

        denied = self.root / "denied.json"
        denied.write_text("[]", encoding="utf-8")
        rejected = subprocess.run(
            [
                "bash", str(PREFLIGHT),
                "--runtime", "agy",
                "--provider", "neon",
                "--cwd", str(ROOT),
                "--task", "Inspect the parser.",
                "--deny-list", str(denied),
            ],
            env=self.env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(rejected.returncode, 1)
        report = dict(line.split("=", 1) for line in rejected.stdout.splitlines() if "=" in line)
        self.assertEqual(report["setup_status"], "fail")
        self.assertEqual(report["command"], "")
        self.assertIn("暂不支持 agy", rejected.stdout)

    def test_sync_agent_tools_installs_self_contained_agy_runner(self):
        installed_bin = self.root / "installed-bin"
        installed_tools = self.root / "installed-tools.zsh"
        env = self.env | {
            "AGENT_RUN_BIN_DIR": str(installed_bin),
            "AGENT_TOOLS_TARGET": str(installed_tools),
        }
        setup = subprocess.run(["bash", str(SYNC_TOOLS)], env=env, capture_output=True, text=True)
        self.assertEqual(setup.returncode, 0, setup.stderr)
        installed_runner = installed_bin / "agy-agent-run"
        self.assertTrue(installed_runner.is_file())
        self.assertEqual(installed_runner.stat().st_mode & 0o777, 0o755)
        report = self.assert_report(
            self.run_agy(
                self.agy_events("staged ok"),
                runner_path=installed_runner,
                extra_env={"AGENT_TOOLS_FILE": str(installed_tools)},
            ),
            final="staged ok",
        )
        self.assertEqual(report["terminal"], "SUCCESS")


if __name__ == "__main__":
    unittest.main()
