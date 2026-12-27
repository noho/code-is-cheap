"""The launchd shim must use Python from the destination machine."""

import os
import json
from pathlib import Path
import plistlib
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest


SERVICE = Path(__file__).resolve().parents[1] / "codex-agent/bin/codex-auto-review-shim-service"
WRAPPER = SERVICE.parents[1] / "launchd/Codex 第三方模型代理"
LABEL = "com.leo.codex-auto-review-shim"


class ShimServiceTests(unittest.TestCase):
    def test_restart_waits_for_all_routes_and_running_job(self):
        with tempfile.TemporaryDirectory() as temp:
            home, _, env = self._fixture(Path(temp))
            (home / "loaded").touch()
            result = subprocess.run([str(SERVICE), "restart"], env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((home / "events").read_text().splitlines(), ["kickstart"])
            self.assertIn("state = running", result.stdout)

    def test_restart_rejects_missing_route_or_exiting_job_or_foreign_listener(self):
        for settings in ({"MISSING_PORT": "8794"}, {"EXIT_AFTER_SAMPLE": "1"},
                         {"LISTENER_PID": "99999"}):
            with self.subTest(settings=settings), tempfile.TemporaryDirectory() as temp:
                home, _, env = self._fixture(Path(temp))
                (home / "loaded").touch()
                result = subprocess.run([str(SERVICE), "restart"], env=env | settings,
                                        capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("未在所有路由端口稳定启动", result.stderr)
                self.assertIn(str(home / ".codex-agent/shim.log"), result.stderr)
                self.assertIn("8794", result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertTrue((home / "loaded").exists())
                self.assertEqual((home / "events").read_text().splitlines(), ["kickstart"])

    def test_real_loopback_bind_conflict_exits_shim(self):
        with tempfile.TemporaryDirectory() as temp, socket.socket() as conflict:
            conflict.bind(("127.0.0.1", 0))
            conflict.listen()
            conflict_port = conflict.getsockname()[1]
            # Retain the conflicting listener through process exit; no upstream
            # connection or production service is involved.
            routes = Path(temp) / "routes.json"
            routes.write_text(json.dumps({"routes": [{"port": conflict_port,
                "upstream": "http://127.0.0.1:1", "from": "test", "to": "test"}]}))
            result = subprocess.run([sys.executable, str(SERVICE.with_name("codex-auto-review-shim"))],
                env=os.environ | {"HOME": temp, "SHIM_ROUTES": str(routes)},
                capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn(f"cannot bind 127.0.0.1:{conflict_port}", result.stderr)

    def test_print_plist_uses_available_python(self):
        with tempfile.TemporaryDirectory() as temp:
            home, bin_dir, env = self._fixture(Path(temp))
            result = subprocess.run(
                [str(SERVICE), "print-plist"], env=env, capture_output=True, text=True
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            agent = home / ".codex-agent"
            self.assertEqual(plistlib.loads(result.stdout.encode()), {
                "Label": LABEL,
                "ProgramArguments": [str(agent / "launchd" / WRAPPER.name),
                                     self._python_executable(bin_dir),
                                     str(agent / "bin/codex-auto-review-shim")],
                "EnvironmentVariables": {"SHIM_ROUTES": str(agent / "shim-routes.json")},
                "RunAtLoad": True,
                "KeepAlive": True,
                "StandardOutPath": str(agent / "shim.log"),
                "StandardErrorPath": str(agent / "shim.log"),
            })
            self.assertFalse((home / "Library/LaunchAgents").exists())

    def test_wrapper_requires_a_command(self):
        with tempfile.TemporaryDirectory() as temp:
            _, _, env = self._fixture(Path(temp))
            result = subprocess.run([str(WRAPPER)], env=env, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Usage", result.stderr)

    def test_install_checks_executables_before_unloading(self):
        for relative in (Path("launchd") / WRAPPER.name, Path("bin/codex-auto-review-shim")):
            for missing in (False, True):
                with self.subTest(path=relative, missing=missing), tempfile.TemporaryDirectory() as temp:
                    home, _, env = self._fixture(Path(temp))
                    plist = self._loaded_plist(home)
                    original = plist.read_bytes()
                    path = home / ".codex-agent" / relative
                    if missing:
                        path.unlink()
                    else:
                        path.chmod(0o644)
                    result = subprocess.run([str(SERVICE), "install"], env=env,
                                            capture_output=True, text=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(str(path), result.stderr)
                    self.assertFalse((home / "events").exists())
                    self.assertEqual(plist.read_bytes(), original)

    def test_install_replaces_loaded_plist_from_another_machine(self):
        with tempfile.TemporaryDirectory() as temp:
            home, bin_dir, env = self._fixture(Path(temp))
            plist = self._loaded_plist(home)
            result = subprocess.run(
                [str(SERVICE), "install"], env=env, capture_output=True, text=True
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(plistlib.loads(plist.read_bytes())["ProgramArguments"], [
                str(home / ".codex-agent/launchd" / WRAPPER.name), self._python_executable(bin_dir),
                str(home / ".codex-agent/bin/codex-auto-review-shim"),
            ])
            self.assertEqual((home / "events").read_text().splitlines(), ["bootout", "bootstrap"])

    def test_install_detects_every_configured_port_before_writing(self):
        with tempfile.TemporaryDirectory() as temp:
            home, _, env = self._fixture(Path(temp))
            env["CONFLICT_PORT"] = "8794"
            result = subprocess.run(
                [str(SERVICE), "install"], env=env, capture_output=True, text=True
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("8794", result.stderr)
            self.assertFalse((home / "events").exists())
            self.assertFalse((home / "Library/LaunchAgents/com.leo.codex-auto-review-shim.plist").exists())

    def test_failed_reinstall_restores_previous_plist_and_service(self):
        with tempfile.TemporaryDirectory() as temp:
            home, _, env = self._fixture(Path(temp))
            plist = self._loaded_plist(home)
            original = plist.read_bytes()
            (home / "fail_bootstrap_once").touch()
            result = subprocess.run(
                [str(SERVICE), "install"], env=env, capture_output=True, text=True
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(plist.read_bytes(), original)
            self.assertTrue((home / "loaded").exists())
            self.assertEqual((home / "events").read_text().splitlines(),
                             ["bootout", "bootstrap_failed", "bootout", "bootstrap"])

    def test_conflict_after_bootout_restores_previous_service(self):
        with tempfile.TemporaryDirectory() as temp:
            home, _, env = self._fixture(Path(temp))
            (home / "loaded").touch()
            env["CONFLICT_PORT"] = "8794"
            plist = home / "Library/LaunchAgents/com.leo.codex-auto-review-shim.plist"
            plist.parent.mkdir(parents=True)
            plist.write_text("old plist\n")
            result = subprocess.run(
                [str(SERVICE), "install"], env=env, capture_output=True, text=True
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("8794", result.stderr)
            self.assertEqual(plist.read_text(), "old plist\n")
            self.assertTrue((home / "loaded").exists())
            self.assertEqual((home / "events").read_text().splitlines(), ["bootout", "bootout", "bootstrap"])

    def test_missing_listeners_fail_and_roll_back(self):
        with tempfile.TemporaryDirectory() as temp:
            home, _, env = self._fixture(Path(temp))
            (home / "loaded").touch()
            env["NO_LISTEN"] = "1"
            plist = home / "Library/LaunchAgents/com.leo.codex-auto-review-shim.plist"
            plist.parent.mkdir(parents=True)
            plist.write_text("old plist\n")
            result = subprocess.run(
                [str(SERVICE), "install"], env=env, capture_output=True, text=True
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("未在所有路由端口启动", result.stderr)
            self.assertEqual(plist.read_text(), "old plist\n")
            self.assertTrue((home / "loaded").exists())

    def test_installed_wrapper_execs_python_with_escaped_paths_and_arguments(self):
        with tempfile.TemporaryDirectory() as temp:
            home, _, env = self._fixture(Path(temp), home_name="destination & home")
            result = subprocess.run(
                [str(SERVICE), "install"], env=env, capture_output=True, text=True
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            plist = home / "Library/LaunchAgents/com.leo.codex-auto-review-shim.plist"
            with plist.open("rb") as stream:
                data = plistlib.load(stream)
            self.assertIn("&amp;", plist.read_text())
            shim = home / ".codex-agent/bin/codex-auto-review-shim"
            shim.write_text('import json, os, sys\n'
                            'print(json.dumps([os.getpid(), sys.argv, os.environ["SHIM_ROUTES"]]))\n'
                            'sys.exit(23)\n')
            args = ["two words", "", "*"]
            with subprocess.Popen(data["ProgramArguments"] + args, env=env | data["EnvironmentVariables"],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as process:
                stdout, stderr = process.communicate(timeout=10)
                self.assertEqual(process.returncode, 23, stderr)
                self.assertEqual(json.loads(stdout), [process.pid, [str(shim), *args],
                                                     str(home / ".codex-agent/shim-routes.json")])

    def test_optimized_python_does_not_admit_old_system_python(self):
        system_python = Path("/usr/bin/python3")
        if not system_python.exists():
            self.skipTest("no macOS system Python")
        version = json.loads(subprocess.check_output(
            [str(system_python), "-c", "import json,sys; print(json.dumps(sys.version_info[:2]))"],
            text=True,
        ))
        if tuple(version) >= (3, 11):
            self.skipTest("system Python is already 3.11+")
        with tempfile.TemporaryDirectory() as temp:
            _, bin_dir, env = self._fixture(Path(temp))
            (bin_dir / "python3").unlink()
            (bin_dir / "python3").symlink_to(system_python)
            env["PYTHONOPTIMIZE"] = "1"
            result = subprocess.run(
                [str(SERVICE), "print-plist"], env=env, capture_output=True, text=True
            )
            if result.returncode == 0:
                selected = plistlib.loads(result.stdout.encode())["ProgramArguments"][1]
                selected_version = json.loads(subprocess.check_output(
                    [selected, "-c", "import json,sys; print(json.dumps(sys.version_info[:2]))"],
                    text=True,
                ))
                self.assertGreaterEqual(tuple(selected_version), (3, 11))
            else:
                self.assertIn("找不到可用的 Python 3.11+", result.stderr)

    @staticmethod
    def _loaded_plist(home):
        (home / "loaded").touch()
        plist = home / f"Library/LaunchAgents/{LABEL}.plist"
        plist.parent.mkdir(parents=True)
        plist.write_bytes(plistlib.dumps({
            "Label": LABEL,
            "ProgramArguments": ["/old-machine/python3", str(home / ".codex-agent/bin/codex-auto-review-shim")],
        }))
        return plist

    @staticmethod
    def _python_executable(bin_dir):
        return subprocess.check_output(
            [str(bin_dir / "python3"), "-I", "-S", "-c", "import os,sys;print(os.path.abspath(sys.executable))"],
            text=True,
        ).strip()

    @staticmethod
    def _fixture(root, home_name="destination home"):
        home = root / home_name
        bin_dir = root / "tools with spaces"
        bin_dir.mkdir()
        (bin_dir / "python3").symlink_to(sys.executable)
        for name, body in {
            "launchctl": """#!/bin/sh
case "$1" in
  print)
    test -f "$HOME/loaded" || exit 1
    if [ -f "$HOME/exited" ]; then
      echo 'state = waiting'; echo 'last exit code = 1'
    else
      echo 'state = running'; echo 'pid = 34567'; echo 'state = active'
    fi ;;
  kickstart) echo kickstart >> "$HOME/events" ;;
  bootout) rm "$HOME/loaded"; echo bootout >> "$HOME/events" ;;
  bootstrap)
    if [ -f "$HOME/fail_bootstrap_once" ]; then
      rm "$HOME/fail_bootstrap_once"
      echo bootstrap_failed >> "$HOME/events"
      exit 1
    fi
    touch "$HOME/loaded"; echo bootstrap >> "$HOME/events" ;;
esac
""",
            "lsof": """#!/bin/sh
for arg in "$@"; do
  if [ "$arg" = "-iTCP:$CONFLICT_PORT" ]; then exit 0; fi
  if [ "$arg" = "-iTCP:$MISSING_PORT" ]; then exit 1; fi
done
while [ "$#" -gt 0 ]; do
  if [ "$1" = "-p" ] && [ "$2" != "${LISTENER_PID:-34567}" ]; then exit 1; fi
  shift
done
if [ "$NO_LISTEN" = "1" ]; then exit 1; fi
if [ -f "$HOME/exited" ]; then exit 1; fi
test -f "$HOME/loaded"
""",
            "sleep": '#!/bin/sh\n[ "$EXIT_AFTER_SAMPLE" = "1" ] && touch "$HOME/exited"\nexit 0\n',
        }.items():
            path = bin_dir / name
            path.write_text(body)
            path.chmod(0o755)
        shim = home / ".codex-agent/bin/codex-auto-review-shim"
        shim.parent.mkdir(parents=True)
        shim.write_text("#!/bin/sh\n")
        shim.chmod(0o755)
        wrapper = home / ".codex-agent/launchd" / WRAPPER.name
        wrapper.parent.mkdir()
        shutil.copy(WRAPPER, wrapper)
        (home / ".codex-agent/shim-routes.json").write_text(
            '{"routes":[{"port":8788},{"port":8794}]}\n'
        )
        env = {"HOME": str(home), "PATH": f"{bin_dir}:/usr/bin:/bin"}
        return home, bin_dir, env


if __name__ == "__main__":
    unittest.main()
