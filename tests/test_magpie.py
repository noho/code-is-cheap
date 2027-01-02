"""Offline tests for interactive Magpie. No running gateway, login or desktop required."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "http://127.0.0.1:3425"
REMOTE = "https://studio.lan:8443"
KEY = "gateway-private-fixture"
LAUNCHERS = ("magpie_claude", "magpie_codex", "magpie_codex_app")
MODEL = "local/owner/model/v2"
PREFERRED = "group/preferred"
ALIAS = "anthropic/magpie-27"
DEFAULT_ALIAS = "anthropic/magpie-91"


def app_key_name(root):
    return "MAGPIE_API_KEY_" + hashlib.sha256(root.encode()).hexdigest()


class MagpieTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.shared = self.home / ".codex"
        self.shared.mkdir()
        self.base = self.shared / "config.toml"
        self.base.write_text('model = "personal"\nsandbox_mode = "workspace-write"\n'
                             '# BEGIN code-is-cheap managed model providers\n' +
                             (ROOT / "codex-agent/model-providers.toml").read_text() +
                             '# END code-is-cheap managed model providers\n')
        shutil.copyfile(ROOT / "codex-agent/profiles/magpie/config.toml", self.shared / "magpie.config.toml")
        self.bins = self.home / ".local/bin"
        self.env = dict(HOME=str(self.home), PATH=f"{self.bins}:/usr/bin:/bin",
                        ANTHROPIC_API_KEY="fixture-secret",
                        OPENAI_API_KEY="fixture-secret", ANTHROPIC_AUTH_TOKEN="fixture-secret",
                        ANTHROPIC_CUSTOM_HEADERS="fixture-secret", CLAUDE_CODE_USE_BEDROCK="1",
                        CLAUDE_CODE_USE_VERTEX="1", ANTHROPIC_MODEL="wrong", HTTP_PROXY="http://invalid")
        subprocess.run(["bash", str(ROOT / "scripts/sync-agent-tools.sh")], env=self.env, check=True,
                       capture_output=True)
        (self.bins / "python3").symlink_to(sys.executable)
        (self.bins / "jq").symlink_to(shutil.which("jq"))
        self.private = self.home / ".config/agent-tools/endpoints.json"
        self.private.parent.mkdir()
        self.configure(ORIGIN, "")
        self.env.update(MAGPIE_API_KEY="fixture-secret", MAGPIE_BASE_URL="http://ignored.invalid")
        # Stub only OS App discovery/open. Use the installed composer and launchers.
        app = self.home / "ChatGPT.app"
        app.mkdir()
        self.launcher = self.home / ".config/zsh/agent-tools.zsh"
        self.launcher.write_text(self.launcher.read_text().replace("/Applications/ChatGPT.app", str(app))
                                 .replace("/usr/bin/open", str(self.bins / "fake-open")))
        self.trace = self.bins / "trace"
        self.response = self.bins / "response"
        self.response.write_text(json.dumps({"models": [
            dict(slug="hidden", priority=0, visibility="hide"),
            dict(slug="disabled", priority=0, visibility="list", supported_in_api=False),
            dict(slug=MODEL, priority=42, visibility="list"),
            dict(slug=PREFERRED, priority=1, visibility="list"),
            dict(slug="auto", priority=1, visibility="list"),
        ]}) + "200")
        self.stub("curl", '''
root = Path(__file__).parent
headers = sys.stdin.read().replace("gateway-private-fixture", "<gateway>")
assert not any(k.startswith("MAGPIE_API_KEY") for k in os.environ)
assert "HTTP_PROXY" not in os.environ
assert sys.argv[1] == "-q" and "--noproxy" in sys.argv and "--max-time" in sys.argv
assert "-L" not in sys.argv and "--location" not in sys.argv
(root/"trace").write_text(json.dumps([sys.argv[1:], headers]))
claude = "User-Agent: claude-cli/2.1.358 (external, cli)" in headers
if (root/"claude-response").exists():
    with (root/"requests").open("a") as log:
        print("claude" if claude else "raw", file=log)
    assert sys.argv[-1].endswith("/v1/models")
    assert "anthropic-version: 2023-06-01" in headers
    assert "Authorization: Bearer <gateway>" in headers
    assert "gateway-private-fixture" not in str(sys.argv)
    if claude:
        sys.stdout.write((root/"claude-response").read_text())
        sys.exit()
sys.stdout.write((root/"response").read_text())
''')
        for client in ("codex", "claude", "fake-open"):
            self.stub(client, '''
env = dict(os.environ)
for name, value in env.items():
    if name == "ANTHROPIC_AUTH_TOKEN" or name.startswith("MAGPIE_API_KEY"):
        env[name] = value.replace("gateway-private-fixture", "<gateway>")
print(json.dumps(dict(args=sys.argv[1:], env=env)))
''')

    def configure(self, url, key, **sections):
        doc = {"default": {"magpie": {"base_url": url, "api_key": key}}, **sections}
        self.private.write_text(json.dumps(doc))
        self.private.chmod(0o600)

    def stub(self, name, code):
        path = self.bins / name
        path.write_text(f"#!{sys.executable}\nimport os,sys,json\nfrom pathlib import Path\n" + code)
        path.chmod(0o755)

    def launch(self, command, *args, default="", fail=False):
        run = subprocess.run(["zsh", "-f", "-c", 'source "$1"; shift; "$@"',
                              "_", str(self.launcher), command, *args],
                             cwd=self.home, env=self.env | {"MAGPIE_MODEL": default},
                             capture_output=True, text=True, timeout=10)
        self.assertNotIn("fixture-secret", run.stdout + run.stderr)
        self.assertNotIn(KEY, run.stdout + run.stderr)
        if fail:
            self.assertNotEqual(run.returncode, 0)
            self.assertEqual(run.stdout, "")
            return run.stderr
        self.assertEqual(run.returncode, 0, run.stderr)
        native = json.loads(run.stdout.splitlines()[-1])
        # Check public route overrides separately from the native argument order.
        if command == "magpie_codex" and "-p" in native["args"] and "--help" not in args:
            argv = native["args"]
            pos = argv.index("-p")
            route = {}
            while pos >= 2 and argv[pos-2] == "-c":
                self.assertTrue(argv[pos-1].startswith("model_providers.mpgate."))
                field, value = argv[pos-1].removeprefix("model_providers.mpgate.").split("=", 1)
                route[field] = json.loads(value)
                del argv[pos-2:pos]
                pos -= 2
            native["route"] = route
        return native

    def codex_with_error_fd(self):
        # Reserve stdout for the error pipe, separate from native output.
        return subprocess.run(["zsh", "-f", "-c",
                               'source "$1"; AGENT_RUN_ERROR_FD=3 magpie_codex 3>&1 >native',
                               "_", str(self.launcher)], cwd=self.home, env=self.env,
                              capture_output=True, text=True, timeout=10)

    def test_codex_pre_exec_errors_report_to_error_fd(self):
        def check_failure(cause):
            run = self.codex_with_error_fd()
            self.assertEqual(run.returncode, 1, run.stderr)
            self.assertIn(cause, run.stderr)
            self.assertIn("before native exec", run.stdout)
            self.assertNotIn(KEY, run.stdout)
            self.assertNotRegex(run.stdout, r"(?i)api_key|authorization")

        self.private.unlink()
        check_failure("endpoints.json")
        self.configure(REMOTE, KEY)
        self.private.chmod(0o644)
        check_failure("mode 600")
        self.configure(REMOTE, "")
        check_failure("Gateway Key")
        self.configure(REMOTE, KEY)
        self.stub("curl", "sys.exit(7)")
        check_failure("Magpie is running")

    def test_codex_exec_closes_empty_error_fd(self):
        self.stub("codex", '''
import errno
assert "AGENT_RUN_ERROR_FD" not in os.environ
try:
    os.fstat(3)
except OSError as error:
    assert error.errno == errno.EBADF
else:
    sys.exit("inherited error fd")
print("started")
''')
        run = self.codex_with_error_fd()
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual((self.home / "native").read_text(), "started\n")
        self.assertEqual(run.stdout, "")

    def test_private_connection_required_before_any_request(self):
        self.private.unlink()
        for command in LAUNCHERS:
            self.assertIn("endpoints.json", self.launch(command, fail=True))
        self.assertFalse(self.private.exists())
        self.configure(ORIGIN, "")
        self.private.chmod(0o644)
        self.assertIn("mode 600", self.launch("magpie_codex", fail=True))
        for bad in (None, {}, {"shared": {"base_url": REMOTE, "api_key": KEY}},
                    {"base_url": REMOTE}, {"base_url": REMOTE, "api_key": ""},
                    {"base_url": ORIGIN, "api_key": KEY, "upstream_model": MODEL}):
            self.configure(ORIGIN, KEY, override={"magpie": bad})
            before = self.private.read_bytes()
            for command in LAUNCHERS:
                self.assertIn("endpoints.json", self.launch(command, fail=True))
            self.assertEqual(self.private.read_bytes(), before)
        self.assertFalse(self.trace.exists())

    def test_bad_origins_and_unsafe_keys_are_redacted(self):
        for url in ("file://host", "http://host:0", "http://host:65536", "http://host:",
                    "http://host/v1", "https://host//", "http://host?", "http://host#",
                    "http://host\\evil", "http://host,other", "http://[::1]evil",
                    f"https://{KEY}@host", f"http://host?secret={KEY}", "https://host\n"):
            self.configure(url, KEY)
            self.assertIn("Magpie", self.launch("magpie_claude", fail=True))
        for bad in (1, None, " ", "a b", KEY + "\r\nX: injected", KEY + "\x00", KEY + "中文"):
            self.configure(ORIGIN, bad)
            self.assertIn("Magpie", self.launch("magpie_codex", fail=True))
        for host in ("localhost.example", "127.0.0.1.example", "192.168.1.10", "[::2]"):
            self.configure(f"http://{host}:3425", "")
            self.assertIn("Gateway Key", self.launch("magpie_codex", fail=True))
        self.assertFalse(self.trace.exists())

    def test_shared_remote_route_auth_and_relaunch_without_key(self):
        self.response.write_text(json.dumps({"models": [{"slug": MODEL, "visibility": "list"}],
                                             "data": [{"id": MODEL}]}) + "200")
        self.env.update(NO_PROXY="internal", no_proxy="host")
        app = self.home / ".codex-agent/app-data/magpie/home/config.toml"
        self.configure(ORIGIN, "fixture-secret", override={"magpie": {"base_url": REMOTE + "/", "api_key": KEY}})
        original = self.private.read_bytes()
        for command in LAUNCHERS:
            claude = command == "magpie_claude"
            args = ["resume", "saved", "-m", MODEL] if command == "magpie_codex" else []
            native = self.launch(command, *args)
            curl, headers = json.loads(self.trace.read_text())
            self.assertNotIn(KEY, str(curl))
            self.assertEqual(curl[-1], REMOTE + ("/v1/models" if claude else "/v1/codex/models"))
            self.assertIn("Authorization: Bearer <gateway>", headers)
            self.assertEqual(native["env"]["NO_PROXY"], "internal,studio.lan")
            self.assertEqual(native["env"]["no_proxy"], "host,studio.lan")
            if claude:
                self.assertEqual(native["env"]["ANTHROPIC_BASE_URL"], REMOTE)
                self.assertEqual(native["env"]["ANTHROPIC_AUTH_TOKEN"], "<gateway>")
                self.assertNotIn("MAGPIE_API_KEY", native["env"])
                self.assertNotIn("ANTHROPIC_AUTH_TOKEN", native["args"][1])
                self.assertNotIn("--setting-sources", native["args"])
                continue
            self.assertIn("x-openai-actor-authorization: magpie", headers)
            if command == "magpie_codex_app":
                key_name = app_key_name(REMOTE)
                self.assertNotIn("MAGPIE_API_KEY", native["env"])
                argv = " ".join(native["args"])
                self.assertNotIn("MAGPIE_API_KEY", argv)
                self.assertNotIn(KEY, argv)
                flags = list(zip(native["args"], native["args"][1:]))
                for name in ("CODEX_HOME", "CODEX_SQLITE_HOME", "NO_PROXY", "no_proxy"):
                    self.assertIn(("--env", f"{name}={native['env'][name]}"), flags)
                self.assertNotIn(KEY, app.read_text())
                route = tomllib.loads(app.read_text())["model_providers"]["mpgate"]
                self.assertEqual(route["http_headers"], {"x-openai-actor-authorization": "magpie"})
            else:
                key_name = "MAGPIE_API_KEY"
                route = native["route"]
            self.assertEqual(route["env_key"], key_name)
            self.assertEqual(native["env"][key_name], "<gateway>")
            self.assertEqual(route["base_url"], REMOTE + "/v1")
            self.assertEqual(route["model_catalog_url"], REMOTE + "/v1/codex/models")
        self.assertEqual(self.private.read_bytes(), original)
        self.assertNotIn(REMOTE, self.base.read_text())
        self.assertNotIn(ORIGIN, self.base.read_text())
        for host in ("localhost", "[::1]", "127.0.0.2"):
            url = f"http://{host}:3425"
            self.configure(REMOTE, KEY, override={"magpie": {"base_url": url, "api_key": ""}})
            native = self.launch("magpie_codex_app")
            self.assertFalse(any(k.startswith("MAGPIE_API_KEY") for k in native["env"]))
            self.assertNotIn("MAGPIE_API_KEY", " ".join(native["args"]))
            self.assertNotIn("Authorization:", json.loads(self.trace.read_text())[1])
            route = tomllib.loads(app.read_text())["model_providers"]["mpgate"]
            self.assertNotIn("env_key", route)
            self.assertEqual(route["base_url"], url + "/v1")
            self.assertNotIn(REMOTE, app.read_text())

    def test_delayed_app_read_cannot_pair_another_gateway_with_its_key(self):
        second = "https://second.invalid"
        self.env.update({app_key_name(url): "fixture-secret" for url in (REMOTE, second)})

        def start(root, key):
            self.configure(root, key)
            return self.launch("magpie_codex_app")["env"]

        def read_route(env):
            config = Path(env["CODEX_HOME"]) / "config.toml"
            self.assertNotIn(KEY, config.read_text())
            route = tomllib.loads(config.read_text())["model_providers"]["mpgate"]
            return route["base_url"], env.get(route.get("env_key"))

        # Keep each open process's environment, deferring its config read until the next publish.
        first = start(REMOTE, KEY)
        other = start(second, KEY + "-2")
        self.assertEqual(read_route(other), (second + "/v1", "<gateway>-2"))
        self.assertEqual(read_route(first), (second + "/v1", None))
        local = start(ORIGIN, "")
        self.assertEqual(read_route(other), (ORIGIN + "/v1", None))
        self.assertFalse(any(k.startswith("MAGPIE_API_KEY") for k in local))
        again = start(REMOTE, KEY + "-rotated")
        self.assertEqual(read_route(again), (REMOTE + "/v1", "<gateway>-rotated"))
        self.assertEqual(again[app_key_name(REMOTE)], "<gateway>-rotated")
        for env in (other, local):
            self.assertEqual(read_route(env), (REMOTE + "/v1", None))

    def test_one_connection_snapshot_even_if_file_changes_during_discovery(self):
        self.stub("curl", '''
assert sys.argv[-1].startswith("https://studio.lan:8443/v1/")
assert "Bearer gateway-private-fixture" in sys.stdin.read()
# curl gets PATH only. Locate the fixture through the stub, never the OS home.
private = Path(__file__).resolve().parents[2] / ".config/agent-tools/endpoints.json"
assert private.is_file()
private.write_text("{}")
print('{"models":[{"slug":"auto","visibility":"list"}],"data":[{"id":"auto"}]}200', end="")
''')
        for command in LAUNCHERS:
            self.configure(REMOTE, KEY)
            native = self.launch(command)
            if command == "magpie_claude":
                self.assertEqual(native["env"]["ANTHROPIC_AUTH_TOKEN"], "<gateway>")
                self.assertEqual(native["env"]["ANTHROPIC_BASE_URL"], REMOTE)
            else:
                if command == "magpie_codex_app":
                    app = Path(native["env"]["CODEX_HOME"]) / "config.toml"
                    route = tomllib.loads(app.read_text())["model_providers"]["mpgate"]
                else:
                    route = native["route"]
                self.assertEqual(native["env"][route["env_key"]], "<gateway>")
                self.assertEqual(route["base_url"], REMOTE + "/v1")

    def test_gateway_key_echo_stops_discovery_before_composition_or_launch(self):
        self.configure(REMOTE, KEY)
        self.launch("magpie_codex_app")
        app = self.home / ".codex-agent/app-data/magpie/home/config.toml"
        before = app.read_bytes()
        self.stub("compose-codex-app-config.py", 'Path.home().joinpath("composed").touch()')
        echoed = f"diagnostic/{KEY}/model"
        self.response.write_text(json.dumps({"data": [{"id": echoed}],
                                             "models": [{"slug": echoed, "visibility": "list"}]}) + "200")
        for command in LAUNCHERS:
            for args in ([], ["--model", echoed]):
                with self.subTest(command=command, explicit=bool(args)):
                    error = self.launch(command, *args, fail=True)
                    self.assertIn("Gateway Key", error)
                    self.assertNotIn("diagnostic", error)
                    self.assertNotIn("Traceback", error)
        self.assertFalse((self.home / "composed").exists())
        self.assertEqual(app.read_bytes(), before)

    def test_claude_marker_is_public_only_on_keyless_loopback(self):
        name = "local/magpie-claude"
        self.response.write_text(json.dumps({"data": [{"id": name}]}) + "200")
        self.assertEqual(self.launch("magpie_claude")["args"][2:], ["--model", name])
        self.configure(ORIGIN, "magpie-claude")
        error = self.launch("magpie_claude", fail=True)
        self.assertIn("Gateway Key", error)
        self.assertNotIn("magpie-claude", error)

    def test_cli_cannot_redirect_gateway_or_catalog(self):
        self.configure(REMOTE, KEY)
        for args in (["-c", 'model_providers.mpgate.base_url="https://other.invalid"'],
                     ["--config=model_catalog_json=other"], ["-cmodel_provider=other"]):
            self.assertIn("manages provider", self.launch("magpie_codex", *args, fail=True))
        self.assertFalse(self.trace.exists())
        self.launch("magpie_codex", "-c", 'model_reasoning_effort="high"', "--", "-cmodel_provider=literal")

    def test_codex_priority_and_native_passthrough(self):
        original = self.base.read_bytes()
        folder = self.shared / "sessions"
        folder.mkdir()
        (folder / "saved.jsonl").write_text("synthetic")
        native = self.launch("magpie_codex")
        self.assertEqual(native["args"], ["--model", PREFERRED, "-p", "magpie"])
        self.assertEqual(native["route"], {"base_url": ORIGIN + "/v1", "model_catalog_url": ORIGIN + "/v1/codex/models"})
        self.assertNotIn("MAGPIE_API_KEY", native["env"])
        args, _ = json.loads(self.trace.read_text())
        self.assertEqual(args[-1], ORIGIN + "/v1/codex/models")
        self.assertEqual(self.launch("magpie_codex", default=MODEL)["args"][1], MODEL)
        for args in (["-m", MODEL], ["--model=auto"], ["resume", "saved", "-m", MODEL],
                     ["resume", "--last", "--model", MODEL], ["exec", "resume", "saved", "--model=auto"]):
            native = self.launch("magpie_codex", *args, default="missing")
            pos = int(args[0] in ("resume", "exec"))
            self.assertEqual(native["args"], [*args[:pos], "-p", "magpie", *args[pos:]])
            for key in ("CODEX_HOME", "CODEX_SQLITE_HOME"):
                self.assertEqual(native["env"][key], str(self.shared))
        for args in (["resume"], ["resume", "--last"], ["resume", "saved", "--", "-m", "继续", ""],
                     ["exec", "resume", "saved"], ["fork", "saved"], ["exec", "fork"]):
            for default in ("", MODEL):
                native = self.launch("magpie_codex", *args, default=default)
                pos = int(args[0] in ("resume", "exec"))
                self.assertEqual(native["args"], [*args[:pos], "--model", default or PREFERRED,
                                                  "-p", "magpie", *args[pos:]])
        self.assertEqual(self.base.read_bytes(), original)
        self.assertEqual([f.read_text() for f in folder.iterdir()], ["synthetic"])
        self.assertFalse((self.shared / "model-catalogs").exists())

    def test_relaunch_after_codex_saves_native_preferences(self):
        card = self.shared / "magpie.config.toml"
        base = self.base.read_bytes()
        app = self.home / ".codex-agent/app-data/magpie/home/config.toml"
        app.parent.mkdir(parents=True)
        app.write_text('[tui]\nkeep = true\n')
        for saved in ("", 'model = "auto/gpt-6-luna"\nmodel_reasoning_effort = "high"\n'):
            state = 'model_provider = "mpgate"\n' + saved + '[tui]\nscreen_reader_detection_done = true\n'
            card.write_text(state)
            self.assertEqual(self.launch("magpie_codex")["args"], ["--model", PREFERRED, "-p", "magpie"])
            self.assertEqual(self.launch("magpie_codex", "resume", "id", default=MODEL)["args"],
                             ["resume", "--model", MODEL, "-p", "magpie", "id"])
            self.assertEqual(self.launch("magpie_codex", "-m", MODEL, default=PREFERRED)["args"],
                             ["-p", "magpie", "-m", MODEL])
            self.launch("magpie_codex_app", "--model", MODEL)
            config = tomllib.loads(app.read_text())
            self.assertEqual((config["model_provider"], config["model"]), ("mpgate", MODEL))
            self.assertEqual(config["tui"], {"keep": True})
            self.assertNotIn("model_reasoning_effort", config)
            self.assertEqual(card.read_text(), state)
            self.assertEqual(self.base.read_bytes(), base)

    def test_shadowing_cards_rejected_before_discovery_or_composition(self):
        card = self.shared / "magpie.config.toml"
        out = self.home / ".codex-agent/app-data/magpie/home/config.toml"
        out.parent.mkdir(parents=True)
        out.write_text('model = "keep"\n')
        provider = 'model_provider = "mpgate"\n'
        route = tomllib.loads(self.base.read_text())["model_providers"]["mpgate"]
        route.update(base_url=ORIGIN + "/v1", model_catalog_url=ORIGIN + "/v1/codex/models")
        for text in ('model_provider = "other"\n', 'model_provider = "magpie"\n',
                     provider + 'model_catalog_json = "/stale"\n',
                     provider + 'model_catalog_url = "http://other.invalid"\n',
                     provider + '[model_providers.mpgate]\nbase_url = "http://other.invalid"\n'):
            card.write_text(text)
            for launcher in ("magpie_codex", "magpie_codex_app"):
                self.assertIn("Magpie profile", self.launch(launcher, fail=True))
            done = subprocess.run([self.bins / "compose-codex-app-config.py", "--base", self.base,
                                   "--card", card, "--out", out, "--magpie-model", MODEL,
                                   "--magpie-route", json.dumps(route)],
                                  env=self.env, capture_output=True, text=True)
            self.assertNotEqual(done.returncode, 0)
            self.assertEqual(out.read_text(), 'model = "keep"\n')
        self.assertFalse(self.trace.exists())

    def test_stale_or_mixed_install_fails_before_discovery(self):
        card = self.shared / "magpie.config.toml"
        current = self.base.read_text()
        old = current.replace("model_providers.mpgate", "model_providers.magpie")
        mixed = current.replace("# END", '[model_providers.magpie]\nname = "stale"\n# END')
        for registry, provider in ((old, "magpie"), (old, "mpgate"), (current, "magpie"), (mixed, "mpgate")):
            self.base.write_text(registry)
            card.write_text(f'model_provider = "{provider}"\n')
            for launcher in ("magpie_codex", "magpie_codex_app"):
                error = self.launch(launcher, fail=True)
                self.assertIn("sync-agent-tools.sh", error)
                self.assertIn("sync-codex-agent.sh", error)
        self.assertFalse(self.trace.exists())

    def test_missing_components_have_sync_guidance_before_discovery(self):
        (self.bins / "compose-codex-app-config.py").unlink()
        app_error = self.launch("magpie_codex_app", fail=True)
        (self.shared / "magpie.config.toml").unlink()
        for error in (app_error, self.launch("magpie_codex", fail=True)):
            self.assertIn("sync-agent-tools.sh", error)
            self.assertIn("sync-codex-agent.sh", error)
        self.assertFalse(self.trace.exists())

    def test_incompatible_provider_rejected_before_discovery(self):
        prefix, route = self.base.read_text().split("[model_providers.mpgate]", 1)
        actor = 'http_headers = { x-openai-actor-authorization = "magpie" }'
        for key, replacement in (
            ('wire_api = "responses"', 'wire_api = "chat"'),
            ('supports_websockets = false', 'supports_websockets = true'),
            ('supports_websockets = false', 'supports_websockets = 0'),
            ('requires_openai_auth = false', 'requires_openai_auth = true'),
            (actor, ''), (actor, actor.replace('"magpie"', '"other"')),
            (actor, actor + '\nenv_key = "OPENAI_API_KEY"'),
            (actor, actor + '\nquery_params = { extra = "value" }'),
        ):
            with self.subTest(replacement=replacement):
                bad = prefix + "[model_providers.mpgate]" + route.replace(key, replacement, 1)
                self.base.write_text(bad)
                for launcher in ("magpie_codex", "magpie_codex_app"):
                    self.assertIn("Magpie profile", self.launch(launcher, fail=True))
                self.assertEqual(self.base.read_text(), bad)
        self.assertFalse(self.trace.exists())

    def test_launch_defaults_are_local_and_help_needs_no_gateway(self):
        result = self.launch("magpie_codex", "--full-access", "prompt", "--", "--model", "literal")
        self.assertEqual(result["args"], ["--dangerously-bypass-approvals-and-sandbox",
                                          "--model", PREFERRED, "-p", "magpie",
                                          "prompt", "--", "--model", "literal"])
        self.launch("magpie_codex", "app", default=MODEL)
        config = self.home / ".codex-agent/app-data/magpie/home/config.toml"
        self.assertEqual(tomllib.loads(config.read_text())["model"], MODEL)
        self.trace.unlink()
        self.private.unlink()
        self.launch("magpie_codex", "resume", "--help")
        self.launch("magpie_claude", "--help")
        self.assertFalse(self.trace.exists())

    def test_app_single_home_and_fresh_workspace(self):
        self.base.write_text('model_catalog_json = "/stale"\nmodel_context_window = 1000\n'
                             'model_reasoning_effort = "max"\n' + self.base.read_text())
        before = self.base.read_bytes()
        (self.shared / "auth.json").write_text("fixture-secret")
        app = self.home / ".codex-agent/app-data/magpie/home"
        workspace = self.home / "new work"
        workspace.mkdir()
        for args, model in (([], PREFERRED), (["-m", MODEL], MODEL), (["--model=auto"], "auto")):
            result = self.launch("magpie_codex_app", *args, str(workspace), default="missing" if args else "")
            self.assertIn(f"CODEX_HOME={app}", result["args"])
            self.assertIn(f"CODEX_SQLITE_HOME={app}", result["args"])
            self.assertIn(f"--user-data-dir={app.parent}", result["args"])
            self.assertTrue(any(arg.endswith("new%20work") for arg in result["args"]))
            config = app / "config.toml"
            doc = tomllib.loads(config.read_text())
            self.assertEqual((doc["model_provider"], doc["model"]), ("mpgate", model))
            self.assertEqual(doc["sandbox_mode"], "workspace-write")
            self.assertTrue({"model_catalog_json", "model_catalog_url", "model_context_window"}.isdisjoint(doc))
            route = doc["model_providers"]["mpgate"]
            self.assertEqual(route["model_catalog_url"], ORIGIN + "/v1/codex/models")
            self.assertEqual(route["base_url"], ORIGIN + "/v1")
            self.assertFalse(route["requires_openai_auth"])
            self.assertFalse(route["supports_websockets"])
            self.assertEqual(route["http_headers"], {"x-openai-actor-authorization": "magpie"})
            self.assertFalse((app / "auth.json").exists())
            if not args:
                self.assertNotIn("model_reasoning_effort", doc)
                saved = config.read_text().replace(ORIGIN, "http://localhost:1122")
                config.write_text('model_reasoning_effort = "high"\nmodel_catalog_json = "/stale"\n'
                                  'model_catalog_url = "http://stale.invalid"\n' + saved + '\n[desktop]\nkeep = true\n')
            else:
                self.assertEqual(doc["model_reasoning_effort"], "high")
                self.assertTrue(doc["desktop"]["keep"])
        self.assertEqual(before, self.base.read_bytes())
        self.assertIn("model_catalog_json", self.launch("magpie_codex", fail=True))

    def test_app_upgrades_only_generated_legacy_route_preserving_private_preferences(self):
        app = self.home / ".codex-agent/app-data/magpie/home/config.toml"
        self.configure(REMOTE, KEY)
        self.launch("magpie_codex_app")
        legacy = app.read_text().replace("mpgate", "magpie")
        legacy += '\n[model_providers.private]\nname = "app"\n'
        app.write_text('model_reasoning_effort = "high"\n' + legacy +
                       '\n[desktop]\nkeep = true\n[tui]\ntheme = "magpie"\n')
        self.configure(ORIGIN, "")
        self.launch("magpie_codex_app")
        current = tomllib.loads(app.read_text())
        self.assertEqual(current["model_provider"], "mpgate")
        self.assertNotIn("magpie", current["model_providers"])
        self.assertNotIn(REMOTE, app.read_text())
        self.assertNotIn("env_key", current["model_providers"]["mpgate"])
        self.assertEqual(current["model_providers"]["private"], {"name": "app"})
        self.assertEqual(current["model_reasoning_effort"], "high")
        self.assertTrue(current["desktop"]["keep"])
        self.assertEqual(current["tui"], {"theme": "magpie"})
        self.launch("magpie_codex_app")
        self.assertEqual(tomllib.loads(app.read_text()), current)

    def test_existing_app_adds_and_refreshes_shared_custom_provider(self):
        self.launch("magpie_codex_app")
        app = self.home / ".codex-agent/app-data/magpie/home/config.toml"
        shared = self.base.read_text()
        for url in ("https://old.invalid/v1", "https://new.invalid/v1"):
            self.base.write_text(shared + f'\n[model_providers.corp]\nbase_url = "{url}"\n')
            self.launch("magpie_codex_app")
            routes = tomllib.loads(app.read_text())["model_providers"]
            self.assertEqual(routes["corp"]["base_url"], url)
            self.assertEqual(routes["mpgate"]["base_url"], ORIGIN + "/v1")

    def test_foreign_magpie_table_is_not_a_managed_alias(self):
        foreign = '\n[model_providers.magpie]\nname = "personal"\n'
        self.base.write_text(self.base.read_text() + foreign)
        self.launch("magpie_codex", "resume", "saved")
        self.launch("magpie_codex_app")
        config = self.home / ".codex-agent/app-data/magpie/home/config.toml"
        config.write_text(config.read_text().replace('name = "personal"', 'name = "app"'))
        self.launch("magpie_codex_app")
        data = tomllib.loads(config.read_text())
        self.assertEqual(data["model_provider"], "mpgate")
        self.assertEqual(data["model_providers"]["magpie"], {"name": "app"})
        self.assertTrue(self.base.read_text().endswith(foreign))

    def test_app_ambiguous_legacy_or_current_route_never_replaced(self):
        self.configure(REMOTE, KEY)
        self.launch("magpie_codex_app")
        app = self.home / ".codex-agent/app-data/magpie/home/config.toml"
        current = app.read_text()
        legacy = current.replace("mpgate", "magpie")
        for bad in (
            legacy.replace('name = "Magpie"', 'name = "foreign"'),
            legacy.replace('authorization = "magpie"', 'authorization = "other"'),
            legacy.replace("requires_openai_auth = false", "requires_openai_auth = 0"),
            legacy.replace("supports_websockets = false", "supports_websockets = true"),
            legacy.replace(app_key_name(REMOTE), "OPENAI_API_KEY"),
            legacy.replace("/codex/models", "/unexpected"),
            legacy.replace('model_provider = "magpie"', 'model_provider = "other"'),
            legacy + '\n[model_providers.magpie.extra]\nkey = "fixture-secret"\n',
            legacy + '\n[model_providers.mpgate]\nname = "collision"\n',
            current.replace('name = "Magpie"', 'name = "other"'),
            current.replace('model_provider = "mpgate"', 'model_provider = "other"'),
        ):
            self.assertNotEqual(bad, legacy)
            app.write_text(bad)
            self.assertIn("Cannot compose Magpie", self.launch("magpie_codex_app", fail=True))
            self.assertEqual(app.read_text(), bad)

    def test_app_rejects_stale_toml_without_replacing_preferences(self):
        self.configure(REMOTE, KEY)
        self.launch("magpie_codex_app")
        config = self.home / ".codex-agent/app-data/magpie/home/config.toml"
        saved = config.read_text() + '\n[desktop]\nkeep = true\n'
        self.configure(ORIGIN, "")
        for header, extra in (
            ('"model_catalog_json" = "/fixture-secret"\n', ""),
            ("'model_catalog_url' = 'https://fixture-secret'\n", ""),
            ('"model_context_window" = 1234\n', ""),
            ("", '[model_providers.mpgate.query_params]\ntenant = "old"\n'),
            ("", '[model_providers."mpgate".query_params]\ntenant = "fixture-secret"\n'),
            ("", '[model_providers.mpgate.env_http_headers] # old\nX = "fixture-secret"\n'),
        ):
            with self.subTest(header=header, extra=extra):
                original = header + saved + extra
                self.assertTrue(tomllib.loads(original)["desktop"]["keep"])
                config.write_text(original)
                self.assertIn("Cannot compose Magpie", self.launch("magpie_codex_app", fail=True))
                self.assertEqual(config.read_bytes(), original.encode())

        config.write_text(saved)
        self.launch("magpie_codex_app")
        doc = tomllib.loads(config.read_text())
        expected = tomllib.loads(self.base.read_text())["model_providers"]["mpgate"]
        expected.update(base_url=ORIGIN + "/v1", model_catalog_url=ORIGIN + "/v1/codex/models")
        self.assertEqual(doc["model_providers"]["mpgate"], expected)
        self.assertTrue(doc["desktop"]["keep"])

    def test_app_checks_against_the_template_validated_before_discovery(self):
        self.launch("magpie_codex_app")
        config = self.home / ".codex-agent/app-data/magpie/home/config.toml"
        before = config.read_bytes()
        self.stub("curl", r'''
base = Path(__file__).resolve().parents[2] / ".codex/config.toml"
section = "[model_providers.mpgate]"
base.write_text(base.read_text().replace(section, section + '\nquery_params = { tenant = "fixture-secret" }'))
print('{"models":[{"slug":"auto","visibility":"list"}]}200', end="")
''')
        self.configure(REMOTE, KEY)
        self.assertIn("Cannot compose Magpie", self.launch("magpie_codex_app", fail=True))
        self.assertEqual(config.read_bytes(), before)

    def test_app_refuses_to_compose_into_shared_home(self):
        before = self.base.read_bytes()
        app = self.home / ".codex-agent/app-data/magpie"
        app.mkdir(parents=True)
        (app / "home").symlink_to(self.shared)
        self.assertIn("symlinks", self.launch("magpie_codex_app", fail=True))
        self.assertEqual(self.base.read_bytes(), before)

    def test_claude_uses_its_own_list_and_process_settings(self):
        settings = self.home / ".claude/settings.json"
        settings.parent.mkdir()
        overrides = {"ANTHROPIC_AUTH_TOKEN": "magpie-claude", "ANTHROPIC_API_KEY": "",
                     "ANTHROPIC_CUSTOM_HEADERS": "", "CLAUDE_CODE_USE_BEDROCK": "0",
                     "CLAUDE_CODE_USE_VERTEX": "0", "CLAUDE_CODE_USE_FOUNDRY": "0"}
        stale = {key: "1" if key.startswith("CLAUDE_") else "fixture-secret" for key in overrides}
        original = json.dumps({"keep": True, "apiKeyHelper": "fixture-secret", "env": stale})
        settings.write_text(original)
        self.response.write_text(json.dumps({"data": [dict(id="auto"), dict(id=MODEL)]}) + "200")
        for args, default, chosen in (([], "", "auto"), ([], MODEL, MODEL),
                                      (["-c"], "", "auto"), (["--full-access", "--resume", "saved"], MODEL, MODEL),
                                      (["--model", MODEL], "missing", MODEL), (["--model=auto"], MODEL, "auto")):
            native = self.launch("magpie_claude", *args, default=default)
            curl, headers = json.loads(self.trace.read_text())
            self.assertEqual(curl[-1], ORIGIN + "/v1/models")
            self.assertIn("Bearer magpie-claude", headers)
            self.assertIn("anthropic-version: 2023-06-01", headers)
            self.assertIn("User-Agent: claude-cli/", headers)
            self.assertEqual(native["args"][0], "--settings")
            document = json.loads(native["args"][1])
            self.assertEqual(document["apiKeyHelper"], "")
            if "--full-access" in args:
                self.assertEqual(document["sandbox"], {"enabled": False})
                self.assertTrue(document["skipDangerousModePermissionPrompt"])
                self.assertEqual(native["args"][2:], ["--permission-mode", "bypassPermissions", "--resume", "saved"])
            elif default or "--model" in args:
                self.assertEqual(native["args"][2:], args)
            else:
                self.assertEqual(native["args"][2:], ["--model", chosen, *args])
                chosen = None
            supplied = document["env"]
            self.assertNotIn("ANTHROPIC_AUTH_TOKEN", supplied)
            self.assertEqual(native["env"]["ANTHROPIC_AUTH_TOKEN"], "magpie-claude")
            self.assertEqual(native["env"]["CLAUDE_CODE_PROVIDER_MANAGED_BY_HOST"], "1")
            for key, value in overrides.items():
                if key == "ANTHROPIC_AUTH_TOKEN":
                    continue
                self.assertEqual(supplied[key], value)
                self.assertEqual(native["env"][key], value)
            self.assertEqual(native["env"]["ANTHROPIC_BASE_URL"], ORIGIN)
            for env in (supplied, native["env"]):
                if chosen is None:
                    self.assertNotIn("ANTHROPIC_MODEL", env)
                else:
                    self.assertEqual(env["ANTHROPIC_MODEL"], chosen)
        self.assertEqual(self.launch("magpie_claude", "--", "--settings")["args"][-2:], ["--", "--settings"])
        self.trace.unlink()
        for args in (["--settings", "fixture-secret"], ["--settings=fixture-secret"]):
            self.assertIn("--settings", self.launch("magpie_claude", *args, fail=True))
        self.assertFalse(self.trace.exists())
        self.assertEqual(settings.read_text(), original)

    def claude_catalogs(self):
        self.configure(REMOTE, KEY)
        # Different ordering and display names must never imply an ID mapping.
        (self.bins / "claude-response").write_text(json.dumps({"data": [
            dict(id=ALIAS, display_name="Astra", priority=9),
            dict(id="anthropic/magpie-4", supported_in_api=False, priority=0),
            dict(id="anthropic/magpie-5", visibility="hide", priority=0),
            dict(id=DEFAULT_ALIAS, display_name="Cheap", priority=1),
            dict(id="anthropic/magpie-3", priority=1),
        ]}) + "200")
        self.response.write_text(json.dumps({"data": [
            dict(id="group/cheap", display_name="Group"),
            dict(id="codex/gpt-6.3-astra", display_name="Codex"),
        ]}) + "200")
        settings = self.home / ".claude/settings.json"
        settings.parent.mkdir()
        return settings

    def assert_claude_selection(self, args, expected, requests, default=""):
        log = self.bins / "requests"
        log.write_text("")
        native = self.launch("magpie_claude", *args, default=default)
        self.assertEqual(log.read_text().splitlines(), requests)
        self.assertEqual(native["args"][2:], expected)
        document = json.loads(native["args"][1])
        self.assertNotIn("model", document)
        self.assertEqual(document["apiKeyHelper"], "")
        self.assertEqual(native["env"]["ANTHROPIC_AUTH_TOKEN"], "<gateway>")
        for env in (native["env"], document["env"]):
            self.assertNotIn("CLAUDE_CODE_MAX_CONTEXT_TOKENS", env)
            self.assertNotIn("CLAUDE_CODE_AUTO_COMPACT_WINDOW", env)
            if not default:
                self.assertNotIn("ANTHROPIC_MODEL", env)
        return native

    def test_claude_saved_model_relaunch_and_config_dir(self):
        settings = self.claude_catalogs()
        self.assert_claude_selection([], ["--model", DEFAULT_ALIAS], ["claude"])
        self.assertFalse(settings.exists())
        original = json.dumps({"model": ALIAS, "env": {"ANTHROPIC_API_KEY": "fixture-secret"}})
        settings.write_text(original)
        self.response.write_text("bad response500")
        for args in ([], ["--resume", "saved"], ["-c"], ["--", "--model", "literal"],
                     ["--setting-sources=user,project"]):
            self.assert_claude_selection(args, ["--model", ALIAS, *args], ["claude"])
        for args in (["--setting-sources", ""], ["--setting-sources=project,local"]):
            self.assert_claude_selection(args, ["--model", DEFAULT_ALIAS, *args], ["claude"])
        self.env.update(CLAUDE_CONFIG_DIR=str(self.home / "custom config"),
                        CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY="0")
        custom = Path(self.env["CLAUDE_CONFIG_DIR"]) / "settings.json"
        custom.parent.mkdir()
        custom.write_text('{"model":"anthropic/magpie-999"}')
        self.assert_claude_selection(["-c"], ["--model", DEFAULT_ALIAS, "-c"], ["claude"])
        custom.write_text('{"model":"anthropic/magpie-5"}')
        native = self.assert_claude_selection([], ["--model", "anthropic/magpie-5"], ["claude"])
        self.assertEqual(native["env"]["CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY"], "0")
        self.assertEqual(settings.read_text(), original)

    def test_claude_saved_model_precedes_project_model(self):
        # launch() runs in self.home, so its .claude/settings.json is project-local here.
        project = self.claude_catalogs()
        project.write_text('{"model":"project-missing-model"}')
        user = self.home / "user-config/settings.json"
        user.parent.mkdir()
        self.env["CLAUDE_CONFIG_DIR"] = str(user.parent)
        user.write_text(json.dumps({"model": ALIAS + "[1M]"}))
        self.assert_claude_selection([], ["--model", ALIAS + "[1M]"], ["claude"])
        args = ["--setting-sources", "project"]
        self.assert_claude_selection(args, ["--model", DEFAULT_ALIAS, *args], ["claude"])
        self.assertEqual(project.read_text(), '{"model":"project-missing-model"}')

    def test_claude_saved_model_with_context_suffix(self):
        settings = self.claude_catalogs()
        original = json.dumps({"model": ALIAS + "[1m]"})
        settings.write_text(original)
        self.assert_claude_selection([], ["--model", ALIAS + "[1m]"], ["claude"])
        self.assertEqual(settings.read_text(), original)
        for model in ("anthropic/magpie-4[1M]", "anthropic/magpie-999[1m]"):
            settings.write_text(json.dumps({"model": model}))
            self.assert_claude_selection([], ["--model", DEFAULT_ALIAS], ["claude"])

    def test_claude_context_suffix_requires_supported_alias(self):
        self.claude_catalogs()
        for model, error in (
            ("anthropic/magpie-4[1m]", "Unsupported"),
            ("anthropic/magpie-999[1m]", "Unknown"),
            (ALIAS + "[1m][1m]", "Unknown"),
            ("group/cheap[1m]", "Unknown"),
        ):
            with self.subTest(model=model):
                self.assertIn(error + " Magpie", self.launch("magpie_claude", "--model", model, fail=True))
        self.assertIn("Unsupported Magpie", self.launch("magpie_claude", default="anthropic/magpie-4[1M]", fail=True))

    def test_claude_exact_context_id_takes_precedence(self):
        self.response.write_text(json.dumps({"data": [
            dict(id=ALIAS), dict(id=ALIAS + "[1m]", supported_in_api=False),
            dict(id=DEFAULT_ALIAS, supported_in_api=False), dict(id=DEFAULT_ALIAS + "[1m]"),
        ]}) + "200")
        self.assertIn("Unsupported Magpie", self.launch("magpie_claude", default=ALIAS + "[1m]", fail=True))
        native = self.launch("magpie_claude", default=DEFAULT_ALIAS + "[1m]")
        self.assertEqual(native["env"]["ANTHROPIC_MODEL"], DEFAULT_ALIAS + "[1m]")

    def test_claude_invalid_saved_model_and_legacy_ids(self):
        settings = self.claude_catalogs()
        for value in ("{", "[]", '{"model":42}', '{"env":{"ANTHROPIC_MODEL":"group/cheap"}}',
                      '{"model":"anthropic/magpie-4"}'):
            settings.write_text(value)
            self.assert_claude_selection([], ["--model", DEFAULT_ALIAS], ["claude"])
            self.assertEqual(settings.read_text(), value)
        settings.write_text('{"model":"other/stale"}')
        for args in (["mcp", "list"], ["--resume", "saved"], ["--", "--model", "literal"]):
            self.assert_claude_selection(args, ["--model", DEFAULT_ALIAS, *args], ["claude", "raw"])
        settings.write_text('{"model":"codex/gpt-6.3-astra"}')
        self.assert_claude_selection([], ["--model", "codex/gpt-6.3-astra"], ["claude", "raw"])
        self.response.write_text(json.dumps({"data": [{"id": KEY}]}) + "200")
        self.assertIn("Gateway Key", self.launch("magpie_claude", fail=True))

    def test_claude_raw_catalog_failure_stops_launch(self):
        settings = self.claude_catalogs()
        log = self.bins / "requests"
        for source, args, default in (
            ("settings", [], ""),
            ("--model", ["--model", "group/cheap"], ""),
            ("MAGPIE_MODEL", [], "group/cheap"),
        ):
            settings.write_text(json.dumps({"model": "group/cheap" if source == "settings" else ALIAS}))
            for response in ("bad response500", "invalid json200"):
                with self.subTest(source=source, response=response):
                    self.response.write_text(response)
                    log.write_text("")
                    error = self.launch("magpie_claude", *args, default=default, fail=True)
                    self.assertEqual(log.read_text().splitlines(), ["claude", "raw"])
                    self.assertIn("Cannot verify the legacy raw model ID", error)
                    self.assertIn("Refusing to switch models automatically", error)

    def test_claude_explicit_model_precedence_across_catalogs(self):
        settings = self.claude_catalogs()
        settings.write_text('{"model":"group/cheap"}')
        for args, default, chosen, requests in (
            (["--model", ALIAS], "missing", ALIAS, ["claude"]),
            (["--model", ALIAS + "[1M]"], "missing", ALIAS + "[1M]", ["claude"]),
            ([], ALIAS + "[1m]", ALIAS + "[1m]", ["claude"]),
            (["--model=codex/gpt-6.3-astra"], ALIAS, "codex/gpt-6.3-astra", ["claude", "raw"]),
            ([], ALIAS, ALIAS, ["claude"]),
            ([], "codex/gpt-6.3-astra", "codex/gpt-6.3-astra", ["claude", "raw"]),
        ):
            native = self.assert_claude_selection(args, args, requests, default)
            for env in (native["env"], json.loads(native["args"][1])["env"]):
                self.assertEqual(env["ANTHROPIC_MODEL"], chosen)
        for args in (["--model"], ["--model="], ["--model", "Astra"], ["--model=anthropic/magpie-4"]):
            self.assertIn("Magpie model", self.launch("magpie_claude", *args, default=ALIAS, fail=True))
        self.assertIn("Unknown Magpie", self.launch("magpie_claude", default="missing", fail=True))

    def test_claude_gateway_model_discovery(self):
        key = "CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY"
        self.response.write_text(json.dumps({"data": [{"id": MODEL}]}) + "200")
        for value, expected in ((None, "1"), ("0", "0"), ("", "1"), ("fixture-secret", "1")):
            with self.subTest(value=value):
                if value is not None:
                    self.env[key] = value
                native = self.launch("magpie_claude")
                self.assertEqual(native["env"][key], expected)
                self.assertEqual(json.loads(native["args"][1])["env"][key], expected)

    def test_magpie_clients_bypass_loopback_without_publishing_proxy_urls(self):
        proxies = {"HTTP_PROXY": "http://user:proxy-pass@proxy.invalid",
                   "all_proxy": "socks5://user:proxy-pass@other.invalid"}
        self.env.update(proxies)
        self.response.write_text(json.dumps({"models": [{"slug": MODEL, "visibility": "list"}],
                                             "data": [{"id": MODEL}]}) + "200")
        for upper, lower, expected_upper, expected_lower in (
            ("", "", "127.0.0.1", "127.0.0.1"),
            ("*", "*", "*", "*"),
            ("one,two", "three", "one,two,127.0.0.1", "three,127.0.0.1"),
            ("", "one,127.0.0.1", "one,127.0.0.1", "one,127.0.0.1"),
        ):
            self.env.update(NO_PROXY=upper, no_proxy=lower)
            for launcher in ("magpie_codex", "magpie_codex_app", "magpie_claude"):
                with self.subTest(launcher=launcher, upper=upper, lower=lower):
                    native = self.launch(launcher)
                    args = native["args"]
                    self.assertNotIn("proxy-pass", str(args))
                    for key, value in proxies.items():
                        self.assertEqual(native["env"][key], value)
                    for key, value in (("NO_PROXY", expected_upper), ("no_proxy", expected_lower)):
                        self.assertEqual(native["env"][key], value)
                        if launcher == "magpie_codex_app":
                            self.assertIn(("--env", f"{key}={value}"), zip(args, args[1:]))
                        elif launcher == "magpie_claude":
                            self.assertEqual(json.loads(args[1])["env"][key], value)

    def test_other_claude_providers_leave_api_key_helper_alone(self):
        private = self.home / ".config/agent-tools/endpoints.json"
        connection = {"base_url": "https://example.invalid", "upstream_model": MODEL, "api_key": "stub"}
        private.write_text(json.dumps({"default": {"mimo": {"claude": connection}, "magpie": "invalid"}}))
        private.chmod(0o600)
        for args in ([], ["--full-access"]):
            native = self.launch("mimo_claude", *args)
            self.assertEqual(native["args"][0], "--settings")
            self.assertNotIn("apiKeyHelper", json.loads(native["args"][1]))
            for key in ("NO_PROXY", "no_proxy", "CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY"):
                self.assertNotIn(key, native["env"])
                self.assertNotIn(key, json.loads(native["args"][1])["env"])

    def test_model_support_is_independent_of_visibility(self):
        for launcher in ("magpie_codex", "magpie_codex_app", "magpie_claude"):
            claude = launcher == "magpie_claude"
            key = "id" if claude else "slug"
            rows = [{key: "disabled", "visibility": "list", "supported_in_api": False},
                    {key: "hidden", "visibility": "hide", "supported_in_api": True}]
            self.response.write_text(json.dumps({"data" if claude else "models": rows}) + "200")
            with self.subTest(launcher=launcher):
                self.assertIn("No visible", self.launch(launcher, fail=True))
                self.assertIn("Unsupported Magpie", self.launch(launcher, default="disabled", fail=True))
                self.launch(launcher, default="hidden")
                if launcher == "magpie_codex":
                    args = self.launch(launcher, "-m", "native-alias", default="disabled")["args"]
                    self.assertEqual(args, ["-p", "magpie", "-m", "native-alias"])
                else:
                    self.assertIn("Unsupported Magpie", self.launch(launcher, "--model=disabled", fail=True))
                    self.launch(launcher, "--model", "hidden", default="disabled")

    def test_discovery_optional_priority_and_malformed_rows(self):
        good = dict(slug=MODEL, visibility="list", priority=2)
        other = dict(slug="auto", visibility="list")
        self.response.write_text(json.dumps({"models": [other, good]}) + "200")
        self.assertEqual(self.launch("magpie_codex")["args"][1], MODEL)
        bad = [other | {"priority": p} for p in ("1", True, None, [], {})]
        bad += [other | {"slug": "bad\nmodel"}, other | {"bad\x00key": 1}, {"slug": []}]
        for row in bad:
            self.response.write_text(json.dumps({"models": [good, row]}) + "200")
            error = self.launch("magpie_codex", fail=True)
            self.assertIn("Cannot read the Magpie model list", error)
            self.assertNotIn("Traceback", error)

    def test_sync_retires_only_unlinked_matching_file(self):
        # Exercise the real sync in a fixture checkout without needing Git history.
        repo = self.home / "repo"
        shutil.copytree(ROOT / "scripts", repo / "scripts")
        shutil.copytree(ROOT / "config", repo / "config")
        sync = repo / "scripts/sync-agent-tools.sh"
        managed = b"x" * 8946
        old_digest = "706b6c9da1574feb6aa843e83ccfca790af82f0df97c9f54df623f1ec1af73e5"
        sync.write_text(sync.read_text().replace(old_digest, hashlib.sha256(managed).hexdigest()))
        tool = self.bins / "repair-codex-reasoning-history.py"
        other = self.home / "other"
        other.write_bytes(managed)
        for kind in ("modified", "symlink", "hardlink", "managed"):
            if kind == "symlink":
                tool.symlink_to(other)
            elif kind == "hardlink":
                tool.hardlink_to(other)
            else:
                tool.write_bytes(managed if kind == "managed" else b"y" * len(managed))
            before = tool.lstat()
            subprocess.run(["bash", sync], env=self.env, capture_output=True, check=True)
            if kind == "managed":
                self.assertFalse(tool.exists())
            else:
                self.assertEqual(tool.lstat().st_ino, before.st_ino)
                self.assertEqual(tool.read_bytes(), b"y" * len(managed) if kind == "modified" else managed)
                tool.unlink()
            self.assertEqual(other.read_bytes(), managed)

    def test_unavailable_gateway_and_bad_lists(self):
        self.assertIn("Unknown Magpie", self.launch("magpie_codex_app", "--model", "missing", fail=True))
        self.response.write_text('{"models":[{"slug":"hidden","visibility":"hide"}]}200')
        self.assertIn("No visible Magpie", self.launch("magpie_codex", fail=True))
        for data in ("{}302", "fixture-secret200", '{"models":[]}200', '{"models":[{"slug":"a"},{"slug":"a"}]}200'):
            self.response.write_text(data)
            self.assertIn("Magpie", self.launch("magpie_codex", "resume", "id", fail=True))
        self.stub("curl", "sys.exit(7)")
        for entry in ("magpie_codex", "magpie_codex_app", "magpie_claude"):
            self.assertIn("Magpie is running", self.launch(entry, fail=True))

    def test_interactive_only(self):
        for runtime in ("codex", "claude"):
            runner = self.bins / f"{runtime}-agent-run"
            listed = subprocess.run([runner, "--list-providers"], env=self.env, capture_output=True, text=True, check=True)
            self.assertNotIn("magpie", listed.stdout.splitlines())
            denied = subprocess.run([runner, "--provider", "magpie", "--prompt", "offline"],
                                    env=self.env, capture_output=True, text=True)
            self.assertNotEqual(denied.returncode, 0)
        self.assertFalse(self.trace.exists())
