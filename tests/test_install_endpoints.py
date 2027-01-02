"""Exercise private connections, model mapping and install with isolated homes."""

import copy
import gzip
import http.client
import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import tomllib
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import unittest
import zlib
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
GPT_PROFILES = (
    ("gpt-6-astra", "gpt-6.3-astra", "high"),
    ("gpt-6-astra-x", "gpt-6.3-astra", "xhigh"),
    ("gpt-6-astra-max", "gpt-6.3-astra", "max"),
    ("gpt-6-sol", "gpt-6.1-sol", "high"),
    ("gpt-6-sol-x", "gpt-6.1-sol", "xhigh"),
    ("gpt-6-sol-max", "gpt-6.1-sol", "max"),
)
BUSINESS_PROFILES = (
    ("business", "gpt-6.3-astra", "high"),
    ("business-x", "gpt-6.3-astra", "xhigh"),
    ("business-max", "gpt-6.3-astra", "max"),
)
loader = importlib.machinery.SourceFileLoader(
    "endpoint_shim", str(ROOT / "codex-agent/bin/codex-auto-review-shim")
)
spec = importlib.util.spec_from_loader(loader.name, loader)
shim = importlib.util.module_from_spec(spec)
loader.exec_module(shim)
FACTORY = json.loads((ROOT / "config/endpoints.example.json").read_text())
HELPER = ROOT / "scripts/agent-endpoint.py"


def fixture_env(**changes):
    # Reviews run under authenticated provider clients. Never copy those real
    # inherited credentials into fixture JSON or subprocess diagnostics.
    env = {
        k: v
        for k, v in os.environ.items()
        if not any(
            part in k.upper()
            for part in [
                "KEY",
                "TOKEN",
                "SECRET",
                "PASSWORD",
                "CREDENTIAL",
                "AUTHORIZATION",
            ]
        )
    }
    return env | changes


def private_doc(home, doc):
    path = Path(home) / ".config/agent-tools/endpoints.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc))
    path.chmod(0o600)
    return path


def conn(
    url="https://gateway.example/custom/v1", model="gateway/model", key="fake-json-key"
):
    return {"base_url": url, "upstream_model": model, "api_key": key}


def stage_helper(bins):
    bins.mkdir(parents=True, exist_ok=True)
    shutil.copy2(HELPER, bins / HELPER.name)
    shutil.copy2(ROOT / "scripts/magnitude_discovery.py", bins)
    shutil.copyfile(
        ROOT / "config/endpoints.example.json", bins / "agent-endpoints.defaults.json"
    )
    (bins / "python3").symlink_to(sys.executable)


class CodexGuardianTests(unittest.TestCase):
    parents = ("mimo", "glm", "qwen", "hy", "minimax", "kimi")
    url = "https://gateway.invalid/custom/v1"
    complete = b"event: response.completed\n"

    def setUp(self):
        self.home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {"HOME": self.home}, clear=True))
        routes = json.loads((ROOT / "codex-agent/shim-routes.json").read_text())
        self.routes = {r["endpoint_id"]: {"from": routes["from"], **r} for r in routes["routes"]}
        self.module = shim.endpoint_module()

    def send(self, provider, model="codex-auto-review", replies=None):
        handler = Mock(spec=shim.Handler)
        handler.route = self.routes[provider]
        handler.path = handler.route["request_prefix"] + "/responses"
        handler.command, handler._summary = "POST", shim.Handler._summary
        body = gzip.compress(json.dumps({
            "model": model, "input": [{"type": "additional_tools", "id": "at_native", "tools": []}],
            "text": {"format": {"type": "json_schema", "schema": {}}},
        }).encode())
        handler.headers = {"Content-Length": str(len(body)), "Content-Encoding": "gzip",
                           "Authorization": "WRONG", "X-Api-Key": "WRONG", "Api-Key": "WRONG"}
        handler.rfile, handler.wfile = io.BytesIO(body), io.BytesIO()
        responses = []
        for status, payload in replies or [(200, self.complete)]:
            response = Mock(status=status, headers={})
            response.read.return_value = payload
            response.read1.side_effect = [payload, b""]
            responses.append(response)
        with (patch.object(shim, "upstream_open", side_effect=responses) as opening,
              patch.object(self.module, "load_endpoints", wraps=self.module.load_endpoints) as load):
            shim.Handler._handle(handler)
            load.assert_called_once_with()
        requests = [call.args[0] for call in opening.call_args_list]
        for response in responses[:len(requests)]:
            if model == "codex-auto-review":
                response.read.assert_called_once()
                response.read1.assert_not_called()
            else:
                response.read.assert_not_called()
                self.assertEqual(response.read1.call_count, 2)
        return handler, requests

    def check_wire(self, request, selected, expected):
        self.assertEqual(request.full_url, selected["base_url"].rstrip("/") + "/responses")
        self.assertEqual(request.get_header("Authorization"), "Bearer " + selected["api_key"])
        self.assertIsNone(request.get_header("X-api-key"))
        self.assertIsNone(request.get_header("Api-key"))
        wire = json.loads(gzip.decompress(request.data))
        self.assertEqual(wire["model"], expected)
        return wire

    def test_exact_raw_pairs_and_ordinary_isolation(self):
        for provider in self.parents:
            sibling = provider + "-flash"
            for url in (self.url, self.url + "/", "https://other.invalid/v1"):
                with self.subTest(provider=provider, sibling_url=url):
                    selected = conn(self.url, provider + "/main", provider + "-key")
                    flash = conn(url, sibling + "/review", sibling + "-key")
                    private_doc(self.home, {"default": {}, "override": {
                        provider: {"codex": selected},
                        sibling: {"codex": flash, "claude": conn(self.url, "wrong[1m]", "claude-key")},
                    }})
                    expected = flash if url == self.url else selected
                    handler, (request,) = self.send(provider)
                    wire = self.check_wire(request, selected, expected["upstream_model"])
                    self.assertEqual(wire["text"]["format"]["type"],
                                     "json_object" if provider == "mimo" else "json_schema")
                    self.assertEqual(wire["input"][0]["id"], "msg_native" if provider == "qwen" else "at_native")
                    self.assertEqual(handler.wfile.getvalue(), self.complete)
                    for key in (selected["api_key"], flash["api_key"]):
                        self.assertNotIn(key, str(handler._log.call_args_list))
                    _, (ordinary,) = self.send(provider, self.routes[provider]["to"])
                    self.check_wire(ordinary, selected, selected["upstream_model"])

    def test_unmapped_routes_keep_selected_model_even_on_shared_url(self):
        entries = {p: {"codex": conn(self.url, p + "/model", p + "-key")} for p in self.routes}
        private_doc(self.home, {"default": entries})
        for provider in self.routes.keys() - set(self.parents):
            with self.subTest(provider=provider):
                _, (request,) = self.send(provider)
                self.check_wire(request, entries[provider]["codex"], provider + "/model")

    def test_managed_route_display_only_names_logical_models(self):
        route = self.routes["mimo"] | {"upstream": self.url}
        description = shim.route_description(route)
        self.assertIn("session=" + route["to"], description)
        self.assertIn("guardian=codex-auto-review", description)
        self.assertNotIn("->", description)
        self.assertNotIn(self.url, description)

    def test_keyless_factory_sibling_and_missing_sibling(self):
        selected = conn(FACTORY["default"]["kimi"]["codex"]["base_url"], "private-main", "selected-key")
        private_doc(self.home, {"default": {"kimi": {"codex": selected}}})
        _, (request,) = self.send("kimi")
        self.check_wire(request, selected, "k3.2-flash")
        factory = copy.deepcopy(FACTORY)
        del factory["default"]["kimi-flash"]
        with patch.object(self.module, "factory_document", return_value=factory):
            _, (request,) = self.send("kimi")
            self.check_wire(request, selected, "private-main")

    def test_selected_key_and_override_validation_still_required(self):
        for missing in ("glm", "glm-flash"):
            selected = conn(self.url, "main", "" if missing == "glm" else "selected-key")
            flash = conn(self.url, "review", "" if missing == "glm-flash" else "sibling-key")
            private_doc(self.home, {"default": {"glm": {"codex": selected}},
                                    "override": {"glm-flash": {"codex": flash}}})
            handler, requests = self.send("glm")
            self.assertEqual(requests, [])
            self.assertEqual(handler.send_error.call_args.args[0], 503)
            self.assertNotIn("-key", str(handler._log.call_args_list))

    def test_fresh_snapshot_between_requests_and_fixed_target_through_retries(self):
        for version in ("first", "second"):
            url = self.url + "/" + version + "/"
            selected = conn(url, "main", version + "-key")
            flash = conn(url, version + "/review", "")
            private_doc(self.home, {"default": {"hy-flash": {"codex": flash}},
                                    "override": {"hy": {"codex": selected}}})
            handler, requests = self.send("hy", replies=[(200, b"partial"), (200, self.complete)])
            self.assertEqual(len(requests), 2)
            self.assertEqual(handler.wfile.getvalue(), self.complete)
            for request in requests:
                self.check_wire(request, selected, version + "/review")
            handler, (request,) = self.send("hy", replies=[(400, b"model unavailable")])
            self.check_wire(request, selected, version + "/review")
            handler.send_response.assert_called_once_with(400)
            self.assertEqual(handler.wfile.getvalue(), b"model unavailable")


class EndpointTests(unittest.TestCase):
    def run_helper(self, home, *args):
        return subprocess.run(
            [sys.executable, str(HELPER), *args],
            env=fixture_env(HOME=str(home)),
            capture_output=True,
            text=True,
        )

    def test_hy_factory_override_mapping_and_old_schema_ordering(self):
        module = shim.endpoint_module()
        old = copy.deepcopy(FACTORY['default'])
        del old['hy']['codex']
        plan = FACTORY['default']['hy']['codex'] | {'api_key':'fake-plan-key'}
        direct = conn('https://tokenhub.tencentmaas.com/v1','hy4','fake-direct-key')
        doc = {'default':{'hy':{'codex':plan}}, 'override':{'hy':{'codex':direct}}}
        self.assertEqual(module.validate_document(doc, old)['override'], {'hy': {}})
        self.assertEqual(module.validate_document(doc, FACTORY['default'])['override'], doc['override'])
        # A private default entry for a runtime this helper predates is inert.
        self.assertEqual(
            module.validate_document({'default': {'hy': {'codex': plan}}}, old),
            {'default': {'hy': {}}, 'override': {}},
        )
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {'HOME':temp}):
            path = private_doc(temp, {'default':doc['default']})
            selected = module.connection('hy','codex',require_key=True)
            route = next(r for r in json.loads((ROOT/'codex-agent/shim-routes.json').read_text())['routes'] if r['endpoint_id']=='hy')
            self.assertEqual(shim.route_url(route,'/v1/responses',selected), plan['base_url']+'/responses')
            path.write_text(json.dumps(doc))
            self.assertEqual(module.connection('hy','codex',require_key=True),direct)
            self.assertEqual(shim.route_url(route,'/v1/responses',direct),direct['base_url']+'/responses')
            self.assertEqual(selected['api_key'],'fake-plan-key')
            for bins in (Path(temp)/'.local/bin',Path(temp)/'.codex-agent/bin'):
                stage_helper(bins)
                done = subprocess.run([sys.executable,str(bins/'agent-endpoint.py'),'--check'],env=fixture_env(HOME=temp),capture_output=True,text=True)
                self.assertEqual(done.returncode,0,done.stderr)
                self.assertEqual((bins/'agent-endpoints.defaults.json').read_bytes(),(ROOT/'config/endpoints.example.json').read_bytes())

    def test_kimi_api_standbys_require_exact_names_and_own_keys(self):
        module = shim.endpoint_module()
        for provider, model in (("kimi", "kimi-k3.1-pro"), ("kimi-flash", "kimi-k3.2-flash")):
            with self.subTest(provider=provider):
                standby = {
                    "codex": conn("https://api.moonshot.cn/v1", model, ""),
                    "claude": conn("https://api.moonshot.cn/anthropic", model + "[1m]", ""),
                }
                doc = {"default": {}, "override": {provider + "-api": standby}}
                self.assertEqual(module.validate_document(doc, FACTORY["default"])["override"], {})
                doc["override"] = {provider: standby}
                with self.assertRaises(ValueError):
                    module.validate_document(doc, FACTORY["default"])
                for entry in standby.values():
                    entry["api_key"] = "fake-moonshot-key"
                self.assertEqual(module.validate_document(doc, FACTORY["default"])["override"], doc["override"])

    def test_minimax_factory_connections_are_installed_without_keys(self):
        module = shim.endpoint_module()
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {"HOME": temp}):
            self.assertEqual(module.endpoint("minimax", "codex"), "https://api.minimax.cn/v1")
            self.assertEqual(module.endpoint("minimax", "claude"), "https://api.minimax.cn/anthropic")
            self.assertEqual(
                module.connection("minimax", "codex")["upstream_model"], "MiniMax-M4"
            )
            self.assertEqual(
                module.connection("minimax", "claude")["upstream_model"], "MiniMax-M4[1m]"
            )
            with self.assertRaises(ValueError):
                module.connection("minimax", "codex", require_key=True)

    def test_flash_factory_connections_and_model_upgrades_are_installed_without_keys(self):
        module = shim.endpoint_module()
        expected = {
            "kimi": {
                "codex": ("https://api.kimi.com/coding/v1", "k3.1-pro"),
                "claude": ("https://api.kimi.com/coding/", "k3.1-pro[1m]"),
            },
            "kimi-flash": {
                "codex": ("https://api.kimi.com/coding/v1", "k3.2-flash"),
                "claude": ("https://api.kimi.com/coding/", "k3.2-flash[1m]"),
            },
            "mimo-fast": {
                "codex": ("https://token-plan-cn.xiaomimimo.com/v1", "mimo-v2.6-pro-ultraspeed"),
                "claude": ("https://token-plan-cn.xiaomimimo.com/anthropic", "mimo-v2.6-pro-ultraspeed[1m]"),
            },
            "minimax-flash": {
                "codex": ("https://api.minimax.cn/v1", "MiniMax-M3.1-Flash"),
                "claude": ("https://api.minimax.cn/anthropic", "MiniMax-M3.1-Flash[1m]"),
            },
            "qwen-flash": {
                "codex": ("https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen3.8-flash"),
                "claude": ("https://dashscope.aliyuncs.com/apps/anthropic", "qwen3.8-flash[1m]"),
            },
            "hy": {
                "codex": ("https://tokenhub.tencentmaas.com/plan/v3", "hy4"),
                "claude": ("https://tokenhub.tencentmaas.com/plan/anthropic", "hy4"),
            },
            "hy-flash": {
                "codex": ("https://tokenhub.tencentmaas.com/plan/v3", "hy4-flash"),
                "claude": ("https://tokenhub.tencentmaas.com/plan/anthropic", "hy4-flash"),
            },
        }
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {"HOME": temp}):
            for provider, runtimes in expected.items():
                for runtime, (base_url, model) in runtimes.items():
                    with self.subTest(provider=provider, runtime=runtime):
                        self.assertEqual(
                            module.connection(provider, runtime),
                            {"base_url": base_url, "upstream_model": model, "api_key": ""},
                        )
                        with self.assertRaises(ValueError):
                            module.connection(provider, runtime, require_key=True)
            for parent, sibling in (
                ("kimi", "kimi-flash"), ("minimax", "minimax-flash"),
                ("mimo", "mimo-fast"), ("mimo-fast", "mimo-flash"),
                ("qwen", "qwen-flash"), ("hy", "hy-flash"),
            ):
                for runtime in ("codex", "claude"):
                    with self.subTest(parent=parent, sibling=sibling, runtime=runtime):
                        self.assertEqual(module.endpoint(parent, runtime), module.endpoint(sibling, runtime))
            for runtime in ("codex", "claude"):
                self.assertEqual(module.connection("glm", runtime)["upstream_model"], "glm-5.4")
            self.assertEqual(module.connection("qwen", "codex")["upstream_model"], "qwen4-max")
            self.assertEqual(module.connection("qwen", "claude")["upstream_model"], "qwen4-max[1m]")
            self.assertEqual(module.connection("glm-flash", "codex")["upstream_model"], "glm-5.3-flash")

    def test_legacy_private_defaults_shadow_factory_model_upgrades_until_removed(self):
        module = shim.endpoint_module()
        models = (
            ("kimi", "codex", "kimi-k3", "k3.1-pro"),
            ("kimi", "claude", "kimi-k3[1m]", "k3.1-pro[1m]"),
            ("glm", "codex", "glm-5.3", "glm-5.4"),
            ("glm", "claude", "glm-5.3", "glm-5.4"),
            ("qwen", "codex", "qwen3.8-max", "qwen4-max"),
            ("qwen", "claude", "qwen3.8-max[1m]", "qwen4-max[1m]"),
        )
        legacy = copy.deepcopy(FACTORY)
        for provider, runtime, old_model, _ in models:
            legacy["default"][provider][runtime]["upstream_model"] = old_model
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {"HOME": temp}):
            path = private_doc(temp, legacy)
            active = module.load_endpoints()
            for provider, runtime, old_model, _ in models:
                with self.subTest(provider=provider, runtime=runtime, source="private"):
                    self.assertEqual(
                        module.connection(provider, runtime, active)["upstream_model"],
                        old_model,
                    )
            del legacy["default"]["kimi"]
            del legacy["default"]["glm"]
            del legacy["default"]["qwen"]
            path.write_text(json.dumps(legacy))
            inherited = module.load_endpoints()
            for provider, runtime, _, factory_model in models:
                with self.subTest(provider=provider, runtime=runtime, source="factory"):
                    self.assertEqual(
                        module.connection(provider, runtime, inherited)["upstream_model"],
                        factory_model,
                    )

    def test_whole_runtime_override_revert_and_single_snapshot(self):
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.dict(os.environ, {"HOME": temp}),
        ):
            doc = copy.deepcopy(FACTORY)
            doc["default"]["ds-flash"]["codex"]["api_key"] = "factory-local-key"
            path = private_doc(temp, doc)
            before = shim.endpoint_module().load_endpoints()
            doc["override"] = {"ds-flash": {"codex": conn()}}
            path.write_text(json.dumps(doc))
            module = shim.endpoint_module()
            selected = module.connection("ds-flash", "codex", require_key=True)
            self.assertEqual(selected, conn())
            self.assertEqual(
                module.connection("ds-flash", "claude")["base_url"],
                FACTORY["default"]["ds-flash"]["claude"]["base_url"],
            )
            self.assertEqual(
                module.connection("mimo", "codex"), FACTORY["default"]["mimo"]["codex"]
            )
            route = {"endpoint_id": "ds-flash", "request_prefix": "/v1"}
            self.assertEqual(
                shim.route_url(route, "/v1/responses?stream=true"),
                "https://gateway.example/custom/v1/responses?stream=true",
            )
            doc["override"] = {}
            path.write_text(json.dumps(doc))
            self.assertEqual(
                module.connection("ds-flash", "codex"), before["ds-flash"]["codex"]
            )
            self.assertEqual(
                shim.route_url(route, "/v1/responses", selected),
                "https://gateway.example/custom/v1/responses",
            )
            with self.assertRaises(ValueError):
                shim.route_url(route, "/wrong/responses")

    def test_missing_file_uses_defaults_without_creating_or_loading_env_keys(self):
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.dict(
                os.environ, {"HOME": temp, "DEEPSEEK_API_KEY": "inherited-secret"}
            ),
        ):
            module = shim.endpoint_module()
            self.assertEqual(
                module.endpoint("ds-flash", "claude"),
                FACTORY["default"]["ds-flash"]["claude"]["base_url"],
            )
            with self.assertRaises(ValueError):
                module.connection("ds-flash", "codex", require_key=True)
            self.assertFalse(
                (Path(temp) / ".config/agent-tools/endpoints.json").exists()
            )

    def test_rename_disable_restore_uses_whole_defaults_without_writes(self):
        module = shim.endpoint_module()
        defaults = {
            "ds-flash": {
                runtime: conn(f"https://default.example/{runtime}", f"default/{runtime}",
                              f"fake-default-{runtime}")
                for runtime in ("codex", "claude")
            },
            "mimo": {"codex": conn(key="fake-mimo-default")},
        }
        overrides = {
            provider: {
                runtime: conn(f"https://override.example/{provider}/{runtime}",
                              f"{provider}/{runtime}", f"fake-{provider}-{runtime}")
                for runtime in ("codex", "claude")
            }
            for provider in ("ds-flash", "mimo")
        }
        for backup in ("ds-flash-bak", "overrideds-flash-bak", "overridexxx"):
            with self.subTest(backup=backup), tempfile.TemporaryDirectory() as temp, \
                 patch.dict(os.environ, {"HOME": temp}):
                doc = {"default": defaults, "override": copy.deepcopy(overrides)}
                path = private_doc(temp, doc)
                snapshot = module.load_endpoints()
                selected = module.connection("ds-flash", "codex", snapshot, require_key=True)
                if backup == "overridexxx":
                    doc[backup] = doc.pop("override")
                else:
                    doc["override"][backup] = doc["override"].pop("ds-flash")
                path.write_text(json.dumps(doc, indent=3) + "\n")
                before = path.read_bytes(), path.stat().st_mode
                original = copy.deepcopy(doc)
                module.validate_document(doc, FACTORY["default"])
                self.assertEqual(doc, original)
                disabled = module.load_endpoints()
                expected = copy.deepcopy(FACTORY["default"])
                for provider, runtimes in defaults.items():
                    expected[provider].update(runtimes)
                if backup != "overridexxx":
                    expected["mimo"].update(overrides["mimo"])
                self.assertEqual(disabled, expected)
                for args in (("--check",), ("--initialize",)):
                    result = self.run_helper(temp, *args)
                    self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual((path.read_bytes(), path.stat().st_mode), before)
                if backup == "overridexxx":
                    doc["override"] = doc.pop(backup)
                else:
                    doc["override"]["ds-flash"] = doc["override"].pop(backup)
                path.write_text(json.dumps(doc))
                restored = module.load_endpoints()
                for provider in overrides:
                    self.assertEqual(restored[provider], overrides[provider])
                    self.assertEqual(snapshot[provider], overrides[provider])
                self.assertEqual(selected, overrides["ds-flash"]["codex"])
                self.assertEqual(disabled, expected)

    def test_runtime_rename_restore_preserves_siblings_snapshots_and_private_file(self):
        module = shim.endpoint_module()
        overrides = {
            provider: {
                runtime: conn(f"https://override.example/{provider}/{runtime}",
                              f"{provider}/{runtime}", f"fake-{provider}-{runtime}")
                for runtime in ("codex", "claude")
            }
            for provider in ("ds-flash", "mimo")
        }
        for runtime in ("codex", "claude"):
            for backup in (f"{runtime}-bak", "saved connection"):
                for use_private_default in (False, True):
                    with self.subTest(runtime=runtime, backup=backup, private=use_private_default), \
                         tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {"HOME": temp}):
                        defaults = {"ds-flash": {runtime: conn(
                            f"https://default.example/{runtime}", f"default/{runtime}",
                            "fake-default-key")}} if use_private_default else {}
                        doc = {"default": defaults, "override": copy.deepcopy(overrides)}
                        path = private_doc(temp, doc)
                        snapshot = module.load_endpoints()
                        selected = module.connection("ds-flash", runtime, snapshot, require_key=True)
                        saved = doc["override"]["ds-flash"].pop(runtime)
                        doc["override"]["ds-flash"][backup] = saved
                        path.write_text(json.dumps(doc, indent=3) + "\n")
                        before = path.read_bytes(), path.stat().st_mode
                        original = copy.deepcopy(doc)
                        active = module.validate_document(doc, FACTORY["default"])
                        self.assertEqual(doc, original)
                        self.assertNotIn(backup, active["override"]["ds-flash"])
                        expected = copy.deepcopy(snapshot)
                        expected["ds-flash"][runtime] = (
                            defaults["ds-flash"][runtime] if use_private_default else
                            FACTORY["default"]["ds-flash"][runtime]
                        )
                        disabled = module.load_endpoints()
                        self.assertEqual(disabled, expected)
                        for args in (("--check",), ("--initialize",)):
                            done = self.run_helper(temp, *args)
                            self.assertEqual(done.returncode, 0, done.stderr)
                        self.assertEqual((path.read_bytes(), path.stat().st_mode), before)
                        doc["override"]["ds-flash"][runtime] = doc["override"]["ds-flash"].pop(backup)
                        path.write_text(json.dumps(doc))
                        restored_bytes = path.read_bytes(), path.stat().st_mode
                        self.assertEqual(module.load_endpoints(), snapshot)
                        self.assertEqual(snapshot["ds-flash"], overrides["ds-flash"])
                        self.assertEqual(selected, saved)
                        self.assertEqual(disabled, expected)
                        self.assertEqual((path.read_bytes(), path.stat().st_mode), restored_bytes)

    def test_empty_and_all_disabled_runtime_maps_contribute_no_overrides(self):
        module = shim.endpoint_module()
        for runtimes in ({}, {"codex-bak": conn()},
                         {"codex-bak": conn(), "arbitrary": conn()},
                         {"codex-bak": None, "claude-bak": []}):
            with self.subTest(runtimes=runtimes), tempfile.TemporaryDirectory() as temp, \
                 patch.dict(os.environ, {"HOME": temp}):
                defaults = {"ds-flash": {"codex": conn(key="fake-default")}}
                doc = {"default": defaults, "override": {"ds-flash": runtimes}}
                original = copy.deepcopy(doc)
                path = private_doc(temp, doc)
                before = path.read_bytes(), path.stat().st_mode
                active = module.validate_document(doc, FACTORY["default"])
                self.assertEqual(active["override"], {"ds-flash": {}})
                self.assertEqual(doc, original)
                expected = copy.deepcopy(FACTORY["default"])
                expected["ds-flash"].update(defaults["ds-flash"])
                self.assertEqual(module.load_endpoints(), expected)
                for args in (("--check",), ("--initialize",)):
                    done = self.run_helper(temp, *args)
                    self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual((path.read_bytes(), path.stat().st_mode), before)

    def test_unknown_runtime_values_are_inert_until_exact_name_restoration(self):
        module = shim.endpoint_module()
        invalid = [
            None, 17, "saved", [], {}, {"base_url": "https://partial.example"},
            conn() | {"api_key_bak": "fake-extra"},
            {"base_url_bak": conn()["base_url"], "upstream_model": "model", "api_key": "fake"},
            conn(url="file:///invalid"), conn(model="invalid model"),
            conn(model=None), conn(key=17), conn(key="fake\ninvalid"), conn(key=""), conn(key=" "),
        ]
        for runtime, sibling in (("codex", "claude"), ("claude", "codex")):
            for value in invalid:
                with self.subTest(runtime=runtime, value=value), tempfile.TemporaryDirectory() as temp, \
                     patch.dict(os.environ, {"HOME": temp}):
                    runtimes = {"anything": value, sibling: conn(key="fake-sibling")}
                    doc = {"default": {}, "override": {"ds-flash": runtimes}}
                    path = private_doc(temp, doc)
                    before = path.read_bytes(), path.stat().st_mode
                    original = copy.deepcopy(doc)
                    active = module.validate_document(doc, FACTORY["default"])
                    self.assertEqual(active["override"], {"ds-flash": {sibling: conn(key="fake-sibling")}})
                    self.assertEqual(doc, original)
                    effective = module.load_endpoints()
                    self.assertNotIn("anything", effective["ds-flash"])
                    self.assertEqual(effective["ds-flash"][runtime], FACTORY["default"]["ds-flash"][runtime])
                    self.assertEqual(effective["ds-flash"][sibling], runtimes[sibling])
                    done = self.run_helper(temp, "--check")
                    self.assertEqual(done.returncode, 0, done.stderr)
                    self.assertEqual((path.read_bytes(), path.stat().st_mode), before)
                    runtimes[runtime] = runtimes.pop("anything")
                    # Ignored siblings cannot shelter malformed active data.
                    runtimes["still disabled"] = None
                    path.write_text(json.dumps(doc))
                    before = path.read_bytes(), path.stat().st_mode
                    with self.assertRaises(ValueError):
                        module.connection("mimo", "claude")
                    for args in (("--check",), ("--initialize",)):
                        done = self.run_helper(temp, *args)
                        self.assertNotEqual(done.returncode, 0)
                        self.assertNotIn("fake", done.stderr)
                        self.assertNotIn("Traceback", done.stderr)
                    self.assertEqual((path.read_bytes(), path.stat().st_mode), before)

    def test_malformed_backups_are_inert_until_exact_name_restoration(self):
        module = shim.endpoint_module()
        cases = [
            ("root", None), ("root", 17), ("root", []),
            ("root", {"ds-flash": None}),
            ("provider", None), ("provider", "backup"), ("provider", 17), ("provider", []),
            ("provider", {"codex": {"base_url": "https://partial.example"}}),
            ("provider", {"codex": conn() | {"api_key_bak": "fake-extra"}}),
            ("provider", {"codex": conn(key=" ")}),
            ("provider", {"codex": conn(url="file:///invalid")}),
            ("provider", {"claude": conn(model="invalid model")}),
            ("provider", {"codex": conn(key="fake\ninvalid")}),
        ]
        for scope, value in cases:
            with self.subTest(scope=scope, value=value), tempfile.TemporaryDirectory() as temp, \
                 patch.dict(os.environ, {"HOME": temp}):
                active = value if scope == "root" else {"ds-flash": value}
                disabled = ({"overridexxx": value} if scope == "root" else
                            {"override": {"overrideds-flash-bak": value}})
                path = private_doc(temp, {"default": {}} | disabled)
                self.assertEqual(module.load_endpoints(), FACTORY["default"])
                result = self.run_helper(temp, "--check")
                self.assertEqual(result.returncode, 0, result.stderr)
                path.write_text(json.dumps({"default": {}, "override": active}))
                # Every active entry is validated, even for an unrelated query.
                with self.assertRaises(ValueError):
                    module.connection("mimo", "claude")
                result = self.run_helper(temp, "--check")
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("fake", result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_backup_selection_keeps_default_factory_and_json_validation_strict(self):
        module = shim.endpoint_module()
        for value in (None, "backup", 17, [], {}, {"codex": {"api_key": "fake"}}):
            doc = {"default": {}, "extra-root": value, "override": {"extra-provider": value}}
            with self.subTest(value=value):
                module.validate_document(doc, FACTORY["default"])
                with self.assertRaises(ValueError):
                    module.validate_document(doc)  # Factory roots stay strict.
        for default in ({"ds-flash": {}}, {"unknown": {"codex": conn()}},
                        {"ds-flash": {"codex-bak": conn()}}):
            with self.subTest(default=default):
                expected = {} if set(default) == {"unknown"} else {"ds-flash": {}}
                self.assertEqual(
                    module.validate_document(
                        {"default": default, "override": {"ds-flash": {"codex": conn()}}},
                        FACTORY["default"],
                    ),
                    {"default": expected, "override": {"ds-flash": {"codex": conn()}}},
                )
        for default in (None, {"ds-flash": {"codex": {"api_key": "fake-partial"}}}):
            with self.subTest(default=default), self.assertRaises(ValueError):
                module.validate_document(
                    {"default": default, "override": {"ds-flash": {"codex": conn()}}},
                    FACTORY["default"],
                )
        with self.assertRaises(ValueError):
            module.validate_document(
                {"default": {}, "override": {"magnitude": {"codex": conn()}}},
                FACTORY["default"],
            )
        self.assertEqual(module.validate_document(
            {"default": {}, "override": {"magnitude": {"saved": conn()}}},
            FACTORY["default"],
        )["override"], {"magnitude": {}})
        for section in ("default", "override"):
            for runtimes in ({}, {"codex-bak": conn(key="")}):
                with self.subTest(factory_section=section, runtimes=runtimes), \
                     self.assertRaises(ValueError):
                    module.validate_document({"default": {}, section: {"ds-flash": runtimes}})
        invalid_json = [
            '{"default":{},"overridexxx":{"x":1,"x":2}}',
            '{"default":{},"override":{"ds-flash-bak":{"codex":{"api_key":"a","api_key":"b"}}}}',
            '{"default":{},"override":{"ds-flash":{"saved":{"api_key":"a","api_key":"b"}}}}',
            '{"default":{},"override":{"ds-flash":{"saved":1,"saved":2}}}',
            '{"default":{},"overridexxx":',
            '{"default":{},"override":{"ds-flash-bak":}}',
            '{"default":{},"override":{"ds-flash":{"saved":}}}',
        ]
        for content in invalid_json:
            with self.subTest(content=content), tempfile.TemporaryDirectory() as temp:
                path = private_doc(temp, {"default": {}})
                path.write_text(content)
                self.assertNotEqual(self.run_helper(temp, "--check").returncode, 0)
                self.assertEqual(path.read_text(), content)

    def test_private_unknown_entries_are_inert_and_known_entries_still_apply(self):
        module = shim.endpoint_module()
        direct = FACTORY["default"]["ds-flash"]["codex"] | {"api_key": "fake-known-key"}
        unknown = conn("https://unknown.example/v1", "unknown/model", "fake-unknown-key")
        doc = {
            "default": {
                "future-provider": {"codex": unknown},
                "future-malformed": None,
                "ds-flash": {"codex": direct, "future-runtime": conn()},
            },
            "override": {"future-provider": {"claude": unknown}, "future-malformed": 17},
        }
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {"HOME": temp}):
            path = private_doc(temp, doc)
            before = path.read_bytes(), path.stat().st_mode
            active = module.validate_document(doc, FACTORY["default"])
            self.assertEqual(active["default"], {"ds-flash": {"codex": direct}})
            self.assertEqual(active["override"], {})
            effective = module.load_endpoints()
            self.assertNotIn("future-provider", effective)
            self.assertEqual(effective["ds-flash"]["codex"], direct)
            self.assertEqual(effective["mimo"], FACTORY["default"]["mimo"])
            done = self.run_helper(temp, "--check")
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual((path.read_bytes(), path.stat().st_mode), before)

    def test_mimo_native_launch_with_disabled_overrides_and_no_backup_key_fallback(self):
        for backup in ("overrideds-flash-bak", "overridexxx", "runtime names"):
            with self.subTest(backup=backup), tempfile.TemporaryDirectory() as temp:
                home = Path(temp)
                bins = home / "bin"
                stage_helper(bins)
                capture = home / "claude.json"
                stub = bins / "claude"
                stub.write_text(
                    "#!" + sys.executable + "\nimport os,json,sys\nfrom pathlib import Path\nPath("
                    + repr(str(capture))
                    + ').write_text(json.dumps({"keys":{k:v for k,v in os.environ.items() if k.endswith(("KEY","TOKEN"))},"argv":sys.argv[1:]}))\n'
                )
                stub.chmod(0o755)
                mimo = conn("https://mimo-default.example/anthropic", "mimo/default", "fake-mimo-key")
                ds = {runtime: conn(key="fake-backup-key") for runtime in ("codex", "claude")}
                if backup == "runtime names":
                    disabled = {"override": {"ds-flash": {
                        "codex-bak": ds["codex"], "saved claude": ds["claude"],
                    }}}
                elif backup == "overridexxx":
                    disabled = {"overridexxx": {"ds-flash": ds}}
                else:
                    disabled = {"override": {backup: ds}}
                path = private_doc(home, {"default": {"mimo": {"claude": mimo}}} | disabled)
                before = path.read_bytes(), path.stat().st_mode
                env = fixture_env(
                    HOME=temp, PATH=str(bins) + ":/usr/bin:/bin",
                    DEEPSEEK_API_KEY="fake-inherited-key", ANTHROPIC_AUTH_TOKEN="fake-inherited-token",
                )
                command = ["zsh", "-f", "-c", 'source "$1"; "${2}_claude" -p ping',
                           "_", str(ROOT / "scripts/agent-tools.zsh")]
                result = subprocess.run(command + ["mimo"], env=env, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                captured = json.loads(capture.read_text())
                self.assertEqual(captured["keys"], {"ANTHROPIC_AUTH_TOKEN": mimo["api_key"]})
                settings = json.loads(captured["argv"][1])["env"]
                self.assertEqual(settings["ANTHROPIC_BASE_URL"], mimo["base_url"])
                self.assertEqual(settings["ANTHROPIC_MODEL"], mimo["upstream_model"])
                self.assertEqual(captured["argv"][-2:], ["-p", "ping"])
                self.assertNotIn(mimo["api_key"], json.dumps(captured["argv"]))
                self.assertNotIn("fake-backup-key", json.dumps(captured))
                capture.unlink()
                # Factory cloud keys are empty: neither backups nor env may fill them.
                result = subprocess.run(command + ["ds-flash"], env=env, capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(capture.exists())
                for runtime in ("codex", "claude"):
                    result = subprocess.run(
                        [sys.executable, str(HELPER), "--check", "--require-key",
                         "--provider", "ds-flash", "--runtime", runtime],
                        env=env, capture_output=True, text=True,
                    )
                    self.assertNotEqual(result.returncode, 0)
                    self.assertNotIn("fake-", result.stderr)
                result = self.run_helper(temp, "--check")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual((path.read_bytes(), path.stat().st_mode), before)

    def test_invalid_config_and_partial_override_fail_closed_without_secret_echo(self):
        invalid = [
            [],
            {},
            {"defaut": {}},
            {
                "default": {},
                "override": {
                    "ds-flash": {"codex": {"base_url": "https://other.example/v1"}}
                },
            },
            {"default": {}, "override": {"ds-flash": {"codex": conn(key="")}}},
            {"default": {}, "override": None},
        ]
        for doc in invalid:
            with self.subTest(doc=doc), tempfile.TemporaryDirectory() as temp:
                private_doc(temp, doc)
                result = self.run_helper(temp, "--check")
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("fake-json-key", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
        for url in [
            "https://user:SENSITIVE_SENTINEL@example.com/v1",
            "https://example.com/v1?key=SENSITIVE_SENTINEL",
            "file:///tmp/SENSITIVE_SENTINEL",
            "https://example.com:SENSITIVE_SENTINEL/v1",
        ]:
            with self.subTest(url=url), tempfile.TemporaryDirectory() as temp:
                private_doc(
                    temp,
                    {"default": {}, "override": {"ds-flash": {"codex": conn(url=url)}}},
                )
                result = self.run_helper(temp, "--check")
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("SENSITIVE_SENTINEL", result.stderr)

    def test_duplicate_fields_permissions_symlinks_and_factory_keys_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            path = private_doc(temp, FACTORY)
            path.write_text('{"default":{},"default":{}}')
            self.assertNotEqual(self.run_helper(temp, "--check").returncode, 0)
            path.write_text(json.dumps(FACTORY))
            for mode in [0o400, 0o700, 0o644, 0o600]:
                with self.subTest(mode=oct(mode)):
                    path.chmod(mode)
                    self.assertEqual(
                        self.run_helper(temp, "--check").returncode == 0, mode == 0o600
                    )
            real = path.with_name("real.json")
            path.rename(real)
            real.chmod(0o600)
            path.symlink_to(real)
            self.assertNotEqual(self.run_helper(temp, "--check").returncode, 0)
            path.unlink()
            bins = Path(temp) / "bin"
            stage_helper(bins)
            doc = copy.deepcopy(FACTORY)
            doc["default"]["ds-flash"]["codex"]["api_key"] = "BAD_FACTORY_KEY"
            (bins / "agent-endpoints.defaults.json").write_text(json.dumps(doc))
            result = subprocess.run(
                [sys.executable, str(bins / "agent-endpoint.py"), "--check"],
                env=os.environ | {"HOME": temp},
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("BAD_FACTORY_KEY", result.stderr)

    def test_initialization_is_exclusive_and_reinstall_never_overwrites_overrides(self):
        with tempfile.TemporaryDirectory() as temp:
            result = self.run_helper(temp, "--initialize")
            self.assertEqual(result.returncode, 0, result.stderr)
            path = Path(temp) / ".config/agent-tools/endpoints.json"
            doc = json.loads(path.read_text())
            self.assertEqual(doc, FACTORY)
            doc["override"] = {"ds-flash": {"codex": conn()}}
            path.write_text(json.dumps(doc))
            before = path.read_bytes()
            self.assertEqual(self.run_helper(temp, "--initialize").returncode, 0)
            self.assertEqual(path.read_bytes(), before)
            self.assertFalse(
                (Path(temp) / ".config/zsh/agent-tools.local.zsh").exists()
            )

    def check_claude_launch(self, provider, doc, expected_classifier):
        module = shim.endpoint_module()
        inherited = {
            "CLAUDE_CODE_AUTO_MODE_MODEL": "stale-classifier",
            "ANTHROPIC_AUTH_TOKEN": "stale-token",
            "ANTHROPIC_API_KEY": "stale-key",
        }
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.dict(os.environ, inherited | {"HOME": temp}, clear=True),
            patch.object(module, "load_endpoints", wraps=module.load_endpoints) as load,
            patch.object(module, "exec_native") as execute,
        ):
            private_doc(temp, doc)
            module.launch_claude(provider, ["ping"], "786432", "1048576", "60000")
            load.assert_called_once_with()
            execute.assert_called_once()
            argv, env = execute.call_args.args
            self.assertEqual(env, {"HOME": temp, "ANTHROPIC_AUTH_TOKEN": "selected-key"})
        self.assertEqual(argv[:2], ["claude", "--settings"])
        self.assertEqual(argv[3:], ["ping"])
        self.assertNotIn("selected-key", argv[2])
        self.assertNotIn("sibling-key", argv[2])
        settings = json.loads(argv[2])["env"]
        selected = doc["override"][provider]["claude"]
        self.assertEqual(settings["ANTHROPIC_BASE_URL"], selected["base_url"])
        self.assertEqual(settings["CLAUDE_CODE_AUTO_MODE_MODEL"], expected_classifier)
        for name in (
            "ANTHROPIC_MODEL", "ANTHROPIC_SMALL_FAST_MODEL",
            "ANTHROPIC_DEFAULT_SONNET_MODEL", "ANTHROPIC_DEFAULT_OPUS_MODEL",
            "ANTHROPIC_DEFAULT_HAIKU_MODEL", "ANTHROPIC_DEFAULT_FABLE_MODEL",
            "CLAUDE_CODE_SUBAGENT_MODEL",
        ):
            self.assertEqual(settings[name], selected["upstream_model"], name)
        for name in (
            "CLAUDE_CODE_SUBAGENT_MODEL_FORCE", "CLAUDE_CODE_ENABLE_TODO_TOOLS",
            "CLAUDE_CODE_DISABLE_AUTO_TITLE", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC",
            "CLAUDE_CODE_DISABLE_SESSIONMETADATA", "CLAUDE_CODE_DISABLE_QUOTA_CHECK",
            "DISABLE_NON_ESSENTIAL_MODEL_CALLS",
        ):
            self.assertEqual(settings[name], "1", name)
        self.assertEqual(settings["CLAUDE_CODE_EFFORT_LEVEL"], "max")
        self.assertEqual(settings["CLAUDE_CODE_AUTO_COMPACT_WINDOW"], "786432")
        self.assertEqual(settings["CLAUDE_CODE_MAX_CONTEXT_TOKENS"], "1048576")
        self.assertEqual(settings["API_TIMEOUT_MS"], "60000")

    def test_claude_auto_mode_cloud_models(self):
        classifiers = {
            "ds-flash": "deepseek-flash[1m]",
            "glm": "glm-5.3-flash",
            "glm-flash": "glm-5.3-flash",
            "hy": "hy4-flash",
            "hy-flash": "hy4-flash",
            "kimi": "k3.2-flash[1m]",
            "kimi-flash": "k3.2-flash[1m]",
            "minimax": "MiniMax-M3.1-Flash[1m]",
            "minimax-flash": "MiniMax-M3.1-Flash[1m]",
            "mimo": "mimo-v2.6-flash[1m]",
            "mimo-fast": "mimo-v2.6-pro-ultraspeed[1m]",
            "mimo-flash": "mimo-v2.6-flash[1m]",
            "qwen": "qwen3.8-flash[1m]",
            "qwen-flash": "qwen3.8-flash[1m]",
        }
        self.assertEqual(set(classifiers), set(FACTORY["default"]) - {"magnitude"})
        for provider, classifier in classifiers.items():
            with self.subTest(provider=provider):
                selected = FACTORY["default"][provider]["claude"] | {"api_key": "selected-key"}
                doc = {"default": {}, "override": {provider: {"claude": selected}}}
                self.check_claude_launch(provider, doc, classifier)

    def test_claude_auto_mode_uses_flash_model_only_on_exact_url_match(self):
        url = "https://gateway.example/anthropic"
        mapped = (
            ("mimo", "mimo-flash"),
            ("glm", "glm-flash"),
            ("kimi", "kimi-flash"),
            ("qwen", "qwen-flash"),
            ("hy", "hy-flash"),
            ("minimax", "minimax-flash"),
        )
        unmapped = (
            ("mimo-fast", "mimo-flash"),
            ("qwen-flash", "qwen"),
            ("hy-flash", "hy"),
            ("kimi-flash", "kimi"),
        )
        mapped_providers = dict(mapped)
        for provider, sibling in mapped + unmapped:
            for sibling_url in (url, url + "/", "https://other.example/anthropic"):
                with self.subTest(provider=provider, sibling_url=sibling_url):
                    selected = conn(url, "custom/main", "selected-key")
                    candidate = conn(sibling_url, "custom/flash[1m]", "sibling-key")
                    doc = {"default": {}, "override": {
                        provider: {"claude": selected}, sibling: {"claude": candidate},
                    }}
                    expected = candidate if provider in mapped_providers and sibling_url == url else selected
                    self.check_claude_launch(provider, doc, expected["upstream_model"])

    def test_claude_auto_mode_reads_keyless_sibling_without_using_sibling_credentials(self):
        url = "https://gateway.example/anthropic"
        for provider, sibling in (
            ("mimo", "mimo-flash"),
            ("glm", "glm-flash"),
            ("kimi", "kimi-flash"),
            ("qwen", "qwen-flash"),
            ("hy", "hy-flash"),
            ("minimax", "minimax-flash"),
        ):
            with self.subTest(provider=provider):
                doc = {
                    "default": {sibling: {"claude": conn(url, f"{sibling}-classifier", "")}},
                    "override": {provider: {"claude": conn(url, "selected-model", "selected-key")}},
                }
                self.check_claude_launch(provider, doc, f"{sibling}-classifier")

    def test_claude_auto_mode_missing_sibling_falls_back_to_selected_model(self):
        module = shim.endpoint_module()
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.dict(os.environ, {"HOME": temp}, clear=True),
            patch.object(module, "exec_native") as execute,
        ):
            for provider in ("mimo", "glm", "kimi", "qwen", "hy", "minimax"):
                with self.subTest(provider=provider):
                    selected = conn(
                        "https://gateway.example/anthropic", f"selected-{provider}", "selected-key"
                    )
                    snapshot = {provider: {"claude": selected}}
                    with patch.object(module, "load_endpoints", return_value=snapshot):
                        module.launch_claude(provider, ["ping"], "786432", "", "")
                    argv, env = execute.call_args.args
                    settings = json.loads(argv[2])["env"]
                    self.assertEqual(settings["ANTHROPIC_MODEL"], f"selected-{provider}")
                    self.assertEqual(
                        settings["CLAUDE_CODE_AUTO_MODE_MODEL"], f"selected-{provider}"
                    )
                    self.assertEqual(env, {"HOME": temp, "ANTHROPIC_AUTH_TOKEN": "selected-key"})

    def test_claude_auto_mode_preserves_key_validation(self):
        module = shim.endpoint_module()
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.dict(os.environ, {"HOME": temp}),
            patch.object(module, "exec_native") as execute,
        ):
            for missing in ("mimo", "mimo-flash"):
                with self.subTest(missing=missing):
                    doc = {
                        "default": {"mimo": {"claude": conn(key="selected-key")}},
                        "override": {"mimo-flash": {"claude": conn(key="sibling-key")}},
                    }
                    section = "default" if missing == "mimo" else "override"
                    doc[section][missing]["claude"]["api_key"] = ""
                    private_doc(temp, doc)
                    with self.assertRaises(ValueError):
                        module.launch_claude("mimo", [], "786432", "", "")
            execute.assert_not_called()

    def test_claude_gets_one_connection_no_key_in_argv_and_clean_inherited_environment(
        self,
    ):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            bins = home / "bin"
            stage_helper(bins)
            helper_log = home / "helper-env.json"
            claude_log = home / "claude.json"
            wrapper = bins / "agent-endpoint.py"
            wrapper.write_text(
                "import os,json,sys\nfrom pathlib import Path\nPath("
                + repr(str(helper_log))
                + ').write_text(json.dumps({k:v for k,v in os.environ.items() if k.endswith(("KEY","TOKEN"))}))\nos.execv(sys.executable,[sys.executable,'
                + repr(str(HELPER))
                + ",*sys.argv[1:]])\n"
            )
            stub = bins / "claude"
            stub.write_text(
                "#!"
                + sys.executable
                + "\nimport os,json,sys\nfrom pathlib import Path\nPath("
                + repr(str(claude_log))
                + ').write_text(json.dumps({"keys":{k:v for k,v in os.environ.items() if k.endswith(("KEY","TOKEN"))},"argv":sys.argv[1:]}))\n'
            )
            stub.chmod(0o755)
            private_doc(
                home,
                {
                    "default": {},
                    "override": {
                        "ds-flash": {
                            "claude": conn(
                                url="https://gateway.example",
                                model="gateway/deepseek",
                                key="SELECTED_FAKE_KEY",
                            )
                        }
                    },
                },
            )
            env = os.environ | {
                "HOME": str(home),
                "PATH": str(bins) + ":/usr/bin:/bin",
                "DEEPSEEK_API_KEY": "old-inherited",
                "OTHER_API_KEY": "unrelated",
                "ANTHROPIC_AUTH_TOKEN": "old-token",
            }
            result = subprocess.run(
                [
                    "zsh",
                    "-f",
                    "-c",
                    'source "$1"; ds-flash_claude -p ping',
                    "_",
                    str(ROOT / "scripts/agent-tools.zsh"),
                ],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(helper_log.read_text()), {})
            captured = json.loads(claude_log.read_text())
            self.assertEqual(
                captured["keys"], {"ANTHROPIC_AUTH_TOKEN": "SELECTED_FAKE_KEY"}
            )
            self.assertNotIn("SELECTED_FAKE_KEY", json.dumps(captured["argv"]))
            settings = json.loads(captured["argv"][1])["env"]
            self.assertEqual(settings["ANTHROPIC_MODEL"], "gateway/deepseek")
            self.assertEqual(settings["CLAUDE_CODE_AUTO_MODE_MODEL"], "gateway/deepseek")
            self.assertEqual(settings["ANTHROPIC_BASE_URL"], "https://gateway.example")
            self.assertEqual(settings["CLAUDE_CODE_SUBAGENT_MODEL"], "gateway/deepseek")
            self.assertEqual(captured["argv"][-2:], ["-p", "ping"])
            # The installed helper's direct CLI entry must enforce the same
            # auth boundary without relying on the zsh caller.
            env["ANTHROPIC_API_KEY"] = "OTHER_FAKE_AUTH"
            direct = subprocess.run(
                [
                    sys.executable,
                    str(HELPER),
                    "--launch-claude",
                    "ds-flash",
                    "--",
                    "-p",
                    "ping",
                ],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(direct.returncode, 0, direct.stderr)
            direct_capture = json.loads(claude_log.read_text())
            self.assertEqual(
                direct_capture["keys"], {"ANTHROPIC_AUTH_TOKEN": "SELECTED_FAKE_KEY"}
            )
            self.assertNotIn("SELECTED_FAKE_KEY", json.dumps(direct_capture["argv"]))

    def test_guardian_read_failures_retry_and_exhaust_as_controlled_gateway_error(self):
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.dict(os.environ, {"HOME": temp}),
        ):
            private_doc(
                temp, {"default": {}, "override": {"ds-flash": {"codex": conn()}}}
            )
            for success in [True, False]:
                with self.subTest(success=success):
                    handler = Mock(spec=shim.Handler)
                    handler.route = {
                        "endpoint_id": "ds-flash",
                        "request_prefix": "/v1",
                        "from": "codex-auto-review",
                        "to": "deepseek-flash",
                        "port": 8788,
                    }
                    body = b'{"model":"codex-auto-review"}'
                    handler.headers = {"Content-Length": str(len(body))}
                    handler.rfile, handler.wfile = io.BytesIO(body), io.BytesIO()
                    handler.path, handler.command = "/v1/responses", "POST"
                    handler._summary = shim.Handler._summary
                    responses = [Mock(status=200, headers={}) for _ in range(3)]
                    for response in responses:
                        response.read.side_effect = http.client.IncompleteRead(
                            b"partial"
                        )
                    if success:
                        responses[-1].read.side_effect = None
                        responses[-1].read.return_value = b"event: response.completed\n"
                    with patch.object(
                        shim, "upstream_open", side_effect=responses
                    ) as opening:
                        shim.Handler._handle(handler)
                    self.assertEqual(opening.call_count, 3)
                    handler.send_response.assert_called_once_with(
                        200 if success else 502
                    )
                    for response in responses[: 2 if success else 3]:
                        response.close.assert_called_once()
                    self.assertEqual(
                        handler.wfile.getvalue(),
                        b"event: response.completed\n" if success else b"",
                    )

    def test_all_request_transforms_apply_before_restoring_gzip_and_deflate(self):
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.dict(os.environ, {"HOME": temp}),
        ):
            private_doc(
                temp, {"default": {}, "override": {"ds-flash": {"codex": conn()}}}
            )
            original = {
                "model": "deepseek-flash",
                "input": [
                    {"id": "at_123", "type": "message"},
                    {"type": "additional_tools"},
                ],
                "text": {"format": {"type": "json_schema", "schema": {}}},
            }
            plain = json.dumps(original, separators=(",", ":")).encode()
            for codec, encode, decode in [
                ("", lambda x: x, lambda x: x),
                ("gzip", gzip.compress, gzip.decompress),
                ("deflate", zlib.compress, zlib.decompress),
            ]:
                with self.subTest(codec=codec):
                    body = encode(plain)
                    handler = Mock(spec=shim.Handler)
                    handler.route = {
                        "endpoint_id": "ds-flash",
                        "request_prefix": "/v1",
                        "from": "codex-auto-review",
                        "to": "deepseek-flash",
                        "port": 8788,
                        "id_fix": True,
                        "json_fmt_fix": True,
                        "drop_tools_item": True,
                    }
                    handler.headers = {
                        "Content-Length": str(len(body)),
                        "Content-Encoding": codec,
                    }
                    handler.rfile, handler.wfile = io.BytesIO(body), io.BytesIO()
                    handler.path, handler.command = "/v1/responses", "POST"
                    handler._summary = shim.Handler._summary
                    response = Mock(status=200, headers={})
                    response.read1.side_effect = [b"event: response.completed\n", b""]
                    with patch.object(
                        shim, "upstream_open", return_value=response
                    ) as opening:
                        shim.Handler._handle(handler)
                    request = opening.call_args.args[0]
                    result = json.loads(decode(request.data))
                    self.assertEqual(result["model"], "gateway/model")
                    self.assertEqual(
                        result["input"], [{"id": "msg_123", "type": "message"}]
                    )
                    self.assertEqual(result["text"]["format"], {"type": "json_object"})
                    self.assertEqual(request.get_header("Content-encoding"), codec)
                    response.read.assert_not_called()

    def test_claude_not_started_when_config_key_or_helper_is_invalid(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            bins = home / "bin"
            bins.mkdir()
            (bins / "python3").symlink_to(sys.executable)
            marker = home / "called"
            stub = bins / "claude"
            stub.write_text("#!/bin/sh\ntouch " + shlex.quote(str(marker)) + "\n")
            stub.chmod(0o755)
            env = os.environ | {"HOME": temp, "PATH": str(bins) + ":/usr/bin:/bin"}
            command = [
                "zsh",
                "-f",
                "-c",
                'source "$1"; ds-flash_claude -p ping',
                "_",
                str(ROOT / "scripts/agent-tools.zsh"),
            ]
            self.assertNotEqual(
                subprocess.run(command, env=env, capture_output=True).returncode, 0
            )
            self.assertFalse(marker.exists())
            shutil.copy2(HELPER, bins / HELPER.name)
            shutil.copyfile(
                ROOT / "config/endpoints.example.json",
                bins / "agent-endpoints.defaults.json",
            )
            self.assertNotEqual(
                subprocess.run(command, env=env, capture_output=True).returncode, 0
            )
            self.assertFalse(marker.exists())
            path = private_doc(
                home, {"default": {}, "override": {"ds-flash": {"claude": conn()}}}
            )
            healthy = subprocess.run(command, env=env, capture_output=True, text=True)
            self.assertEqual(healthy.returncode, 0, healthy.stderr)
            self.assertTrue(marker.exists())
            marker.unlink()
            path.write_text("{broken")
            self.assertNotEqual(
                subprocess.run(command, env=env, capture_output=True).returncode, 0
            )
            self.assertFalse(marker.exists())

    def test_codex_client_gets_no_cloud_key_but_selected_connection_is_required(self):
        for provider in ("ds-flash", "hy"):
            with tempfile.TemporaryDirectory() as temp:
                home = Path(temp)
                bins = home / "bin"
                stage_helper(bins)
                capture = home / "codex.json"
                stub = bins / "codex"
                stub.write_text(
                    "#!"
                    + sys.executable
                    + "\nimport os,json,sys\nfrom pathlib import Path\nPath("
                    + repr(str(capture))
                    + ').write_text(json.dumps({"keys":{k:v for k,v in os.environ.items() if k.endswith(("KEY","TOKEN"))},"argv":sys.argv[1:]}))\n'
                )
                stub.chmod(0o755)
                card = home / f".codex/{provider}.config.toml"
                card.parent.mkdir()
                card.write_text('model="deepseek-flash"\n')
                private_doc(
                    home, {"default": {}, "override": {provider: {"codex": conn()}}}
                )
                env = os.environ | {
                    "HOME": temp,
                    "PATH": str(bins) + ":" + os.environ["PATH"],
                    "DEEPSEEK_API_KEY": "old-key",
                }
                command = [
                    "zsh",
                    "-f",
                    "-c",
                    'source "$1"; _codex_agent_require_shim() { return 0; }; "${2}_codex" exec ping',
                    "_",
                    str(ROOT / "scripts/agent-tools.zsh"), provider,
                ]
                result = subprocess.run(command, env=env, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                captured = json.loads(capture.read_text())
                self.assertEqual(captured["keys"], {})
                self.assertEqual(captured["argv"], ["exec", "-p", provider, "ping"])
                capture.unlink()
                private_doc(home, {"default": {}})
                self.assertNotEqual(
                    subprocess.run(command, env=env, capture_output=True).returncode, 0
                )
                self.assertFalse(capture.exists())

    def test_shim_maps_normal_and_guardian_models_without_buffering_normal_requests(
        self,
    ):
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.dict(os.environ, {"HOME": temp}),
        ):
            path = private_doc(
                temp, {"default": {}, "override": {"ds-flash": {"codex": conn()}}}
            )
            route = {
                "endpoint_id": "ds-flash",
                "request_prefix": "/v1",
                "from": "codex-auto-review",
                "to": "deepseek-flash",
                "port": 8788,
            }
            for model, guardian, complete in [
                ("deepseek-flash", False, True),
                ("codex-auto-review", True, True),
                ("deepseek-flash", False, False),
            ]:
                handler = Mock(spec=shim.Handler)
                handler.route = route
                body = json.dumps(
                    {"model": model, "input": [{"model": "deepseek-flash"}]}
                ).encode()
                handler.headers = {
                    "Content-Length": str(len(body)),
                    "Authorization": "Bearer WRONG_INHERITED",
                    "x-api-key": "WRONG_OTHER",
                }
                handler.rfile = io.BytesIO(body)
                handler.wfile = io.BytesIO()
                handler.path = "/v1/responses"
                handler.command = "POST"
                handler._summary = shim.Handler._summary
                response = Mock()
                response.status = 200
                response.headers = {}
                payload = (
                    b"event: response.completed\n"
                    if complete
                    else b"event: response.created\n"
                )
                response.read.return_value = payload
                response.read1.side_effect = [payload, b""]
                with patch.object(
                    shim, "upstream_open", return_value=response
                ) as opening:
                    shim.Handler._handle(handler)
                request = opening.call_args.args[0]
                self.assertEqual(
                    request.full_url, "https://gateway.example/custom/v1/responses"
                )
                self.assertEqual(
                    request.get_header("Authorization"), "Bearer fake-json-key"
                )
                self.assertIsNone(request.get_header("X-api-key"))
                doc = json.loads(request.data)
                self.assertEqual(doc["model"], "gateway/model")
                self.assertEqual(doc["input"][0]["model"], "deepseek-flash")
                if guardian:
                    response.read.assert_called_once()
                else:
                    response.read.assert_not_called()
                    self.assertEqual(response.read1.call_count, 2)
                self.assertNotIn("fake-json-key", str(handler._log.call_args_list))
                if complete:
                    handler._dump.assert_not_called()
                else:
                    self.assertEqual(handler._dump.call_count, 2)
                    self.assertEqual(
                        handler._dump.call_args_list[0].args[1], "nostream"
                    )
            path.write_text(
                json.dumps(
                    {
                        "default": {},
                        "override": {
                            "ds-flash": {
                                "codex": conn(
                                    url="https://new.example/v1",
                                    model="next/model",
                                    key="NEXT_FAKE_KEY",
                                )
                            }
                        },
                    }
                )
            )
            self.assertEqual(
                shim.endpoint_module().connection(
                    "ds-flash", "codex", require_key=True
                ),
                conn(
                    url="https://new.example/v1",
                    model="next/model",
                    key="NEXT_FAKE_KEY",
                ),
            )

    def test_mimo_ordinary_format_downgrade_preserves_lite_and_snapshot_auth(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {"HOME":temp}):
            private_doc(temp, {"default":{}, "override":{"mimo":{"codex":conn()}}})
            route=next(r for r in json.loads((ROOT/"codex-agent/shim-routes.json").read_text())["routes"] if r["endpoint_id"]=="mimo") | {"from":"codex-auto-review"}
            original={"model":route["to"],"reasoning":{"effort":"max","context":"all_turns"},
                      "input":[{"type":"additional_tools","tools":[{"type":"custom","name":"exec"}]}],
                      "instructions":"Synthetic configuration marker",
                      "text":{"format":{"type":"json_schema","schema":{"type":"object"}}}}
            for encoding in ("", "gzip", "deflate"):
                plain=json.dumps(original).encode()
                raw={"":lambda b:b,"gzip":gzip.compress,"deflate":zlib.compress}[encoding](plain)
                handler=Mock(spec=shim.Handler); handler.route=route
                handler.headers={"Content-Length":str(len(raw)),"Content-Encoding":encoding,
                                 "Authorization":"Bearer WRONG_INBOUND", "x-openai-internal-codex-responses-lite":"true"}
                handler.rfile=io.BytesIO(raw); handler.wfile=io.BytesIO()
                handler.path="/v1/responses"; handler.command="POST"; handler._summary=shim.Handler._summary
                response=Mock(); response.status=200; response.headers={}
                response.read1.side_effect=[b"event: response.completed\n",b""]
                with patch.object(shim,"upstream_open",return_value=response) as opening:
                    shim.Handler._handle(handler)
                req=opening.call_args.args[0]
                decoded={"":lambda b:b,"gzip":gzip.decompress,"deflate":zlib.decompress}[encoding](req.data)
                forwarded=json.loads(decoded)
                self.assertEqual(forwarded,original | {"model":"gateway/model","text":{"format":{"type":"json_object"}}})
                self.assertEqual(req.get_header("Authorization"),"Bearer fake-json-key")
                self.assertEqual(req.get_header("X-openai-internal-codex-responses-lite"),"true")
                self.assertEqual(req.full_url,"https://gateway.example/custom/v1/responses")
                response.read.assert_not_called() # ordinary session stays streaming

    def test_shim_missing_key_or_bad_json_fails_before_upstream_and_logs_sanitized_error(
        self,
    ):
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.dict(os.environ, {"HOME": temp}),
        ):
            for doc in [FACTORY, {"defaut": {"api_key": "SENSITIVE_SENTINEL"}}]:
                private_doc(temp, doc)
                handler = Mock(spec=shim.Handler)
                handler.route = {
                    "endpoint_id": "ds-flash",
                    "request_prefix": "/v1",
                    "from": "codex-auto-review",
                    "to": "deepseek-flash",
                }
                handler.headers = {}
                handler.rfile = io.BytesIO()
                handler.path = "/v1/responses"
                with patch.object(shim, "upstream_open") as opening:
                    shim.Handler._handle(handler)
                opening.assert_not_called()
                self.assertEqual(handler.send_error.call_args.args[0], 503)
                self.assertNotIn("SENSITIVE_SENTINEL", str(handler._log.call_args_list))

    def test_redirect_does_not_forward_gateway_key(self):
        received = []

        class Destination(BaseHTTPRequestHandler):
            def do_POST(self):
                received.append(self.headers.get("Authorization"))
                self.send_response(200)
                self.end_headers()

            def log_message(self, *args):
                pass

        target = ThreadingHTTPServer(("127.0.0.1", 0), Destination)

        class Redirect(BaseHTTPRequestHandler):
            def do_POST(self):
                self.send_response(302)
                self.send_header(
                    "Location", f"http://127.0.0.1:{target.server_port}/responses"
                )
                self.end_headers()

            def log_message(self, *args):
                pass

        source = ThreadingHTTPServer(("127.0.0.1", 0), Redirect)
        threads = [
            threading.Thread(target=server.serve_forever, daemon=True)
            for server in [source, target]
        ]
        for thread in threads:
            thread.start()
        try:
            request = urllib.request.Request(
                f"http://127.0.0.1:{source.server_port}/responses",
                data=b"{}",
                headers={"Authorization": "Bearer FAKE_REDIRECT_KEY"},
            )
            with self.assertRaises(urllib.error.HTTPError) as caught:
                shim.upstream_open(request, timeout=2)
            self.assertEqual(caught.exception.code, 302)
            self.assertEqual(received, [])
        finally:
            for server in [source, target]:
                server.shutdown()
                server.server_close()
            for thread in threads:
                thread.join()

    def test_manual_skill_sync_reuses_installed_validator_environment(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            interpreter = home / ".local/share/code-is-cheap-installer/venv/bin/python"
            interpreter.parent.mkdir(parents=True)
            marker = home / "validator-used"
            interpreter.write_text(
                "#!/bin/sh\necho used >> "
                + shlex.quote(str(marker))
                + "\nexec "
                + shlex.quote(sys.executable)
                + ' "$@"\n'
            )
            interpreter.chmod(0o755)
            env = os.environ | {"HOME": temp}
            for name in ["SKILL_VALIDATOR_PYTHON", "PYTHON", "SKILL_VALIDATOR"]:
                env.pop(name, None)
            result = subprocess.run(
                ["bash", str(ROOT / "scripts/validate-skills.sh")],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(marker.exists())

    def test_malformed_route_shapes_exit_without_traceback(self):
        for doc in [
            [],
            {"routes": 42},
            {"routes": [42]},
            {"routes": ["bad"]},
            {"routes": [None]},
        ]:
            with self.subTest(doc=doc), tempfile.TemporaryDirectory() as temp:
                routes = Path(temp) / "routes.json"
                routes.write_text(json.dumps(doc))
                result = subprocess.run(
                    [
                        sys.executable,
                        str(ROOT / "codex-agent/bin/codex-auto-review-shim"),
                        "--routes",
                    ],
                    env=os.environ | {"HOME": temp, "SHIM_ROUTES": str(routes)},
                    capture_output=True,
                    text=True,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(len(result.stderr.strip().splitlines()), 1)


@unittest.skipUnless(
    sys.platform == "darwin" and shutil.which("codex"), "macOS and Codex required"
)
class InstallTests(unittest.TestCase):
    def test_downloaded_bootstrap_reinstall_and_sync_preserve_local_state(self):
        # Use the installed Codex only to read its bundled catalog, never a model API.
        with tempfile.TemporaryDirectory() as codex_home:
            catalog = subprocess.check_output(
                ["codex", "debug", "models", "--bundled"],
                env=fixture_env(HOME=codex_home, CODEX_HOME=codex_home, CODEX_SQLITE_HOME=codex_home),
                text=True,
            )
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            home = root / "home with spaces"
            home.mkdir()
            bins = root / "bin"
            bins.mkdir()
            catalog_file = root / "catalog.json"
            catalog_file.write_text(catalog)
            downloaded = root / "downloaded.sh"
            shutil.copyfile(ROOT / "install.sh", downloaded)
            scripts = {
                "codex": f'''#!{sys.executable}
import json,os,sys
from pathlib import Path
if '--bundled' in sys.argv:
    print(Path(os.environ['TEST_CATALOG']).read_text())
else:
    value=sys.argv[sys.argv.index('-c')+1].split('=',1)[1]
    doc=json.loads(Path(json.loads(value)).read_text())
    assert doc['models'] and len({{m['slug'] for m in doc['models']}})==len(doc['models'])
    print(json.dumps(doc))
''',
                "claude": "#!/bin/sh\nexit 0\n",
                "launchctl": "#!/bin/sh\nexit 1\n",
                "uv": """#!/bin/sh
if [ "$1" = venv ]; then
  for arg in "$@"; do target="$arg"; done
  mkdir -p "$target/bin"
  ln -sf "$TEST_PYTHON" "$target/bin/python"
fi
exit 0
""",
                "git": """#!/bin/sh
if [ "$1" = clone ]; then
  for arg in "$@"; do target="$arg"; done
  "$TEST_PYTHON" - "$TEST_REPO" "$target" <<'PY'
import sys,shutil
from pathlib import Path
shutil.copytree(sys.argv[1], sys.argv[2], ignore=shutil.ignore_patterns('.git','__pycache__'))
(Path(sys.argv[2]) / '.git').mkdir()
PY
elif [ "$3" = remote ]; then
  echo https://github.com/noho/code-is-cheap.git
elif [ "$3" = branch ]; then
  echo main
elif [ "$3" = pull ]; then
  echo pull >> "$HOME/git-events"
fi
""",
            }
            for name, body in scripts.items():
                file = bins / name
                file.write_text(body)
                file.chmod(0o755)
            host_local_bin = Path.home() / ".local/bin"
            host_path_entries = []
            for idx, entry in enumerate(os.environ["PATH"].split(os.pathsep)):
                if not entry:
                    continue
                entry_path = Path(entry)
                if entry_path == host_local_bin:
                    continue
                if shutil.which("agy", path=entry):
                    filtered = root / f"filtered-bin-{idx}"
                    filtered.mkdir()
                    for child in entry_path.iterdir():
                        if child.name == "agy":
                            continue
                        (filtered / child.name).symlink_to(child)
                    host_path_entries.append(str(filtered))
                else:
                    host_path_entries.append(entry)
            clean_path = os.pathsep.join([str(bins), *host_path_entries])
            self.assertIsNone(shutil.which("agy", path=clean_path))
            env = fixture_env(
                HOME=str(home),
                PATH=clean_path,
                TEST_CATALOG=str(catalog_file),
                TEST_PYTHON=sys.executable,
                TEST_REPO=str(ROOT),
            )
            command = ["bash", str(downloaded), "--no-service"]
            def assert_profiles_installed():
                magpie = home / ".codex/magpie.config.toml"
                self.assertEqual(tomllib.loads(magpie.read_text()), {"model_provider": "mpgate"})
                providers = tomllib.loads((home / ".codex/config.toml").read_text())["model_providers"]
                self.assertNotIn("magpie", providers)
                self.assertEqual(providers["mpgate"]["http_headers"], {"x-openai-actor-authorization": "magpie"})
                self.assertFalse((home / ".codex/model-catalogs/magpie.json").exists())
                for profile, model, effort in GPT_PROFILES:
                    card = home / f".codex/{profile}.config.toml"
                    self.assertEqual(tomllib.loads(card.read_text()), {"model": model, "model_reasoning_effort": effort})
                    self.assertEqual(card.stat().st_mode & 0o777, 0o600)
                catalog = subprocess.run([str(home / ".local/bin/codex-agent-run"), "--list-providers"],
                                         env=env, capture_output=True, text=True, check=True).stdout.splitlines()
                self.assertNotIn("gpt-6-astra-xhigh", catalog)
                self.assertNotIn("magpie", catalog)
                self.assertNotIn("mpgate", catalog)
                for profile, _, _ in GPT_PROFILES:
                    self.assertEqual(catalog.count(profile), 1)
                    discovery = subprocess.run(["zsh", "-f", "-c",
                        'source "$HOME/.config/zsh/agent-tools.zsh"; '
                        '(( $+functions[$1] && $+functions[$2] ))', "_", f"{profile}_codex", f"{profile}_codex_app"],
                        env=env, capture_output=True, text=True)
                    self.assertEqual(discovery.returncode, 0, discovery.stderr)
            first = subprocess.run(command, env=env, capture_output=True, text=True)
            self.assertEqual(first.returncode, 0, first.stderr)
            assert_profiles_installed()
            self.assertFalse((home / ".gemini").exists())
            endpoint = home / ".config/agent-tools/endpoints.json"
            keys = home / ".config/zsh/agent-tools.local.zsh"
            self.assertEqual(endpoint.stat().st_mode & 0o777, 0o600)
            doc = json.loads(endpoint.read_text())
            doc["override"]["ds-flash"] = {
                "codex": {
                    "base_url": "https://custom.example/opencode/v1",
                    "upstream_model": "gateway/model",
                    "api_key": "fake-json-key",
                }
            }
            endpoint.write_text(json.dumps(doc))
            keys.write_text('# user key setting\nexport DEEPSEEK_API_KEY="fake-key"\n')
            config = home / ".codex/config.toml"
            config.write_text(
                config.read_text() + '\n[projects."/local"]\ntrust_level="trusted"\n'
            )
            before = (
                endpoint.read_bytes(),
                keys.read_bytes(),
                (home / ".zshrc").read_bytes(),
            )
            agy_bin = home / ".local/bin/agy"
            agy_bin.write_text("#!/bin/sh\nexit 0\n")
            agy_bin.chmod(0o755)
            second = subprocess.run(command, env=env, capture_output=True, text=True)
            self.assertEqual(second.returncode, 0, second.stderr)
            assert_profiles_installed()
            self.assertEqual(
                before,
                (
                    endpoint.read_bytes(),
                    keys.read_bytes(),
                    (home / ".zshrc").read_bytes(),
                ),
            )
            self.assertIn('trust_level="trusted"', config.read_text())
            self.assertEqual((home / "git-events").read_text(), "pull\n")
            self.assertTrue((home / ".local/bin/codex-agent-run").is_file())
            self.assertEqual((home / ".local/bin/agent-sandbox-launch.mjs").read_bytes(), (ROOT / "scripts/agent-sandbox-launch.mjs").read_bytes())
            self.assertTrue((home / ".claude/skills/sub-agents/SKILL.md").is_file())
            self.assertTrue((home / ".gemini/config/skills/sub-agents/SKILL.md").is_file())
            self.assertTrue((home / ".codex/gpt-6-sol.config.toml").is_file())
            endpoint.unlink()
            direct = subprocess.run(
                [
                    "bash",
                    str(
                        home / ".local/share/code-is-cheap/scripts/sync-codex-agent.sh"
                    ),
                ],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(direct.returncode, 0, direct.stderr)
            assert_profiles_installed()
            self.assertFalse(endpoint.exists())
            self.assertEqual(keys.read_bytes(), before[1])

class RunnerNativeBoundaryTests(unittest.TestCase):
    """Real launcher/functions/helper, private configuration, fake native processes."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name).resolve()
        self.bins = self.home/'bin'
        stage_helper(self.bins)
        (self.home/'.codex').mkdir()
        (self.home/'.codex/gpt-6-sol.config.toml').write_text('model="fake"\n')
        self.config = private_doc(self.home, {'default':{},'override':{'ds-flash':{'claude':conn()}}})
        (self.bins/'jq').symlink_to(shutil.which('jq'))
        self.marker = self.home/'entered'
        self.env = fixture_env(HOME=str(self.home),PATH=str(self.bins)+':/usr/bin:/bin',
            AGENT_TOOLS_FILE=str(ROOT/'scripts/agent-tools.zsh'),TMPDIR=str(self.home),NATIVE_MARKER=str(self.marker))
        for runtime in ('codex','claude'):
            native=self.bins/runtime
            native.write_text('#!'+sys.executable+'''\nimport os,sys,json
from pathlib import Path
assert 'AGENT_RUN_ERROR_FD' not in os.environ
for fd in range(3, 256):
 try: os.fstat(fd)
 except OSError: pass
 else: raise AssertionError('internal descriptor leaked: '+str(fd))
Path(os.environ['NATIVE_MARKER']).write_text(json.dumps(sys.argv[1:]))
# Deliberately no native protocol frames: exit attribution cannot depend on events.
sys.exit(int(os.environ.get('NATIVE_EXIT','0')))
''')
            native.chmod(0o755)

    def run_runner(self,runtime,*args,env=None,provider=None):
        return subprocess.run([str(ROOT/f'scripts/{runtime}-agent-run'),'--provider',
            provider or ('gpt-6-sol' if runtime=='codex' else 'ds-flash'),'--cwd',str(self.home),'--prompt','fake only',*args],
            env=env or self.env,capture_output=True,text=True)

    def stage_subscription_profiles(self):
        for profile, _, _ in GPT_PROFILES:
            shutil.copyfile(ROOT / f"codex-agent/profiles/{profile}/config.toml",
                            self.home / f".codex/{profile}.config.toml")
        (self.home / ".codex/config.toml").write_text('model="gpt-6.1-sol"\nmodel_reasoning_effort="medium"\nsandbox_mode="workspace-write"\n')
        self.config.unlink()
        self.selection = self.home / "selection.json"
        self.helper_calls = self.home / "helper-calls.jsonl"
        self.env.update(NATIVE_SELECTION=str(self.selection), HELPER_CALLS=str(self.helper_calls))
        for key in ("AGENT_SANDBOX_CODEX_HOME", "AGENT_SANDBOX_ENDPOINT_HELPER"):
            self.env.pop(key, None)
        # Permit the real helper's contract and terminal exec, but fail any connection/key lookup.
        (self.bins / "agent-endpoint.py").write_text(
            'import json,os,runpy,sys\nfrom pathlib import Path\n'
            'with open(os.environ["HELPER_CALLS"], "a") as f: f.write(json.dumps(sys.argv[1:])+"\\n")\n'
            'assert sys.argv[1] in ("--runner-error-contract", "--exec-native"), "unexpected connection query"\n'
            f'runpy.run_path({str(HELPER)!r}, run_name="__main__")\n')
        native = self.bins / "codex"
        native.write_text('#!' + sys.executable + '\n' +
            'import json,os,sys,tomllib\nfrom pathlib import Path\n'
            'args=sys.argv[1:]\nprofile=args[args.index("-p")+1] if "-p" in args else None\n'
            'home=Path(os.environ["CODEX_HOME"])\n'
            'Path(os.environ["NATIVE_SELECTION"]).write_text(json.dumps(dict(argv=args, '
            'home=str(home), sqlite=os.environ["CODEX_SQLITE_HOME"], '
            'card=tomllib.loads((home/(profile+".config.toml" if profile else "config.toml")).read_text()))))\n'
            'assert "AGENT_RUN_ERROR_FD" not in os.environ\n'
            'print(json.dumps({"type":"turn.completed"}))\n')

    def stage_business_profiles(self):
        home = self.home / ".codex-agent/business"
        home.mkdir(parents=True)
        (home / "config.toml").write_text('model="gpt-6.3-astra"\nmodel_reasoning_effort="high"\nnotify=["keep"]\n')
        (home / "auth.json").write_text("synthetic business")
        (self.home / ".codex/auth.json").write_text("synthetic personal")
        for provider, _, _ in BUSINESS_PROFILES:
            profile = provider.replace("business", "gpt-6-astra")
            shutil.copyfile(ROOT / f"codex-agent/profiles/{profile}/config.toml", home / f"{provider}.config.toml")
        return home

    def test_subscription_runner_selection_aliases_and_resume_use_no_connections(self):
        self.stage_subscription_profiles()
        business = self.stage_business_profiles()
        original = {p: p.read_bytes() for p in business.iterdir()}
        selections = [(p, p, m, e) for p, m, e in GPT_PROFILES + BUSINESS_PROFILES]
        selections.append(("biz", "business", "gpt-6.3-astra", "high"))
        selections += [("astra", "gpt-6-astra", "gpt-6.3-astra", "high"),
                       ("sol", "gpt-6-sol", "gpt-6.1-sol", "high")]
        for provider, selected, model, effort in selections:
            for args in ((), ("--resume", "01a0d626-0a68-7913-8394-a73c79d0f977")):
                with self.subTest(provider=provider, args=args):
                    done = self.run_runner("codex", *args, provider=provider)
                    self.assertEqual(done.returncode, 0, done.stderr)
                    self.assertEqual(json.loads(done.stdout)["provider"], selected)
                    native = json.loads(self.selection.read_text())
                    self.assertEqual(native["argv"][:3], ["exec", "-p", selected])
                    if args:
                        self.assertIn("resume", native["argv"])
                        self.assertIn(args[1], native["argv"])
                    self.assertEqual(native["argv"].count("-p"), 1)
                    home = business if selected.startswith("business") else self.home / ".codex"
                    self.assertEqual(native["home"], str(home))
                    self.assertEqual(native["sqlite"], native["home"])
                    self.assertEqual(native["card"], {"model": model, "model_reasoning_effort": effort})
        self.assertEqual(original, {p: p.read_bytes() for p in business.iterdir()})
        calls = [json.loads(line) for line in self.helper_calls.read_text().splitlines()]
        self.assertEqual({call[0] for call in calls}, {"--runner-error-contract", "--exec-native"})
        self.assertFalse(self.config.exists())

    def test_subscription_interactive_title_resume_and_missing_card(self):
        self.stage_subscription_profiles()
        tmux = self.bins / "tmux"
        tmux.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$TMUX_CAPTURE"\n')
        tmux.chmod(0o755)
        capture = self.home / "tmux-args"
        session = "01a0d626-0a68-7913-8394-a73c79d0f977"
        folder = self.home / ".codex/sessions"; folder.mkdir()
        rollout = folder / f"rollout-synthetic-{session}.jsonl"
        for provider, model, effort in GPT_PROFILES:
            rollout.write_text(json.dumps({"type": "turn_context", "payload": {"model": model}}) + "\n")
            original = rollout.read_bytes()
            for tail, expected in (([], ["-p", provider]),
                    (["--title"], ["-p", provider]),
                    (["resume", "--help"], ["resume", "-p", provider, "--help"]),
                    (["resume", session], ["resume", "-p", provider, session]),
                    (["resume", session, "continue"], ["resume", "-p", provider, session, "continue"])):
                with self.subTest(provider=provider, tail=tail):
                    done = subprocess.run(["zsh", "-f", "-c", 'source "$1"; launcher="$2"; shift 2; "$launcher" "$@"',
                        "_", str(ROOT / "scripts/agent-tools.zsh"), f"{provider}_codex", *tail],
                        env=self.env | {"TMUX": "synthetic", "TMUX_CAPTURE": str(capture)}, capture_output=True, text=True)
                    self.assertEqual(done.returncode, 0, done.stderr)
                    native = json.loads(self.selection.read_text())
                    self.assertEqual(native["argv"], expected)
                    self.assertEqual(native["card"], {"model": model, "model_reasoning_effort": effort})
                    if tail == ["--title"]:
                        title = "CodexAgent-GPT-6-" + provider.removeprefix("gpt-6-").title()
                        self.assertEqual(capture.read_text().splitlines(), ["select-pane", "-T", title])
            if provider == "gpt-6-sol":
                alias = subprocess.run(["zsh", "-f", "-c", 'source "$1"; gpt_codex resume "$2" continue',
                    "_", str(ROOT / "scripts/agent-tools.zsh"), session], env=self.env, capture_output=True, text=True)
                self.assertEqual(alias.returncode, 0, alias.stderr)
                native = json.loads(self.selection.read_text())
                self.assertEqual(native["argv"], ["resume", "-p", provider, session, "continue"])
                self.assertEqual(native["card"], {"model": model, "model_reasoning_effort": "high"})
            self.assertEqual(rollout.read_bytes(), original)
            self.selection.unlink()
            (self.home / f".codex/{provider}.config.toml").unlink()
            done = self.run_runner("codex", provider=provider)
            self.assertEqual(done.returncode, 2, done.stderr)
            self.assertIn("not executed", done.stderr)
            self.assertFalse(self.selection.exists())
        self.assertEqual(list(folder.glob("*.backup-*")), [])

    def test_interactive_resume_keeps_third_party_and_business_home_selection(self):
        self.stage_subscription_profiles()
        # Real connection validation with fake credentials; no live shim or model call.
        shutil.copy2(HELPER, self.bins / HELPER.name)
        private_doc(self.home, {"default": {}, "override": {"ds-flash": {"codex": conn()}}})
        shutil.copyfile(ROOT / "codex-agent/profiles/ds-flash/config.toml",
                        self.home / ".codex/ds-flash.config.toml")
        business_home = self.stage_business_profiles()
        for provider, model, effort in (("ds-flash", "deepseek-flash", None), *BUSINESS_PROFILES):
            home = business_home if provider.startswith("business") else self.home / ".codex"
            folder = home / "sessions"
            folder.mkdir(exist_ok=True)
            rollout = folder / "rollout-synthetic-missing-id.jsonl"
            original = (json.dumps({"type": "session_meta", "payload": {"model_provider": "openai"}}) + "\n" +
                        json.dumps({"type": "turn_context", "payload": {"model": "gpt-6.1-sol"}}) + "\n" +
                        json.dumps({"type": "response_item", "payload": {"type": "reasoning", "encrypted_content": "saved"}}) + "\n").encode()
            rollout.write_bytes(original)
            for supplied in (["resume", "--last", "--all"], ["resume", "named session", "continue\n继续"],
                             ["resume"], ["resume", ""], ["resume", "--help"],
                             ["resume", "id", "--model", "other", "--", "prompt 🌱", ""],
                             ["exec", "resume", "id", "--", "prompt"]):
                with self.subTest(provider=provider, supplied=supplied):
                    done = subprocess.run(["zsh", "-f", "-c", 'source "$1"; '
                        '_codex_agent_require_shim() { return 0; }; launcher="$2"; shift 2; "$launcher" "$@"',
                        "_", str(ROOT / "scripts/agent-tools.zsh"), f"{provider}_codex", *supplied],
                        env=self.env, capture_output=True, text=True)
                    self.assertEqual(done.returncode, 0, done.stderr)
                    native = json.loads(self.selection.read_text())
                    expected = [supplied[0], "-p", provider, *supplied[1:]]
                    self.assertEqual(native["argv"], expected)
                    self.assertEqual(native["home"], str(home))
                    self.assertEqual(native["sqlite"], str(home))
                    self.assertEqual(native["card"]["model"], model)
                    if effort:
                        self.assertEqual(native["card"]["model_reasoning_effort"], effort)
                    self.assertEqual(rollout.read_bytes(), original)
                    self.assertEqual(list(folder.iterdir()), [rollout])

    def test_native_resume_forwards_diagnostics_and_exit_status(self):
        self.stage_subscription_profiles()
        (self.bins / "codex").write_text(
            '#!/bin/sh\nprintf "%s\\n" "$@"\necho "native diagnostic" >&2\nexit 23\n')
        for args in (["resume", "missing"], ["--resume", "id"], ["--resume=id"],
                     ["--", "--resume=literal", ""]):
            done = subprocess.run(["zsh", "-f", "-c", 'source "$1"; shift; gpt_codex "$@"',
                                   "_", str(ROOT / "scripts/agent-tools.zsh"), *args],
                                  env=self.env, capture_output=True, text=True)
            profile = ["-p", "gpt-6-sol"]
            expected = ["resume", *profile, *args[1:]] if args[0] == "resume" else [*profile, *args]
            self.assertEqual(done.stdout.splitlines(), expected)
            self.assertEqual(done.stderr, "native diagnostic\n")
            self.assertEqual(done.returncode, 23)

    def test_business_never_falls_back_to_personal_home(self):
        self.stage_subscription_profiles()
        business = self.stage_business_profiles()
        personal = self.home / ".codex"
        for provider, _, _ in BUSINESS_PROFILES:
            card = business / f"{provider}.config.toml"
            shutil.copyfile(card, personal / card.name)
            for path in (card, business / "config.toml", business / "auth.json"):
                with self.subTest(provider=provider, path=path):
                    saved = path.read_bytes()
                    path.unlink()
                    done = self.run_runner("codex", provider=provider)
                    self.assertEqual(done.returncode, 2, done.stderr)
                    self.assertIn("not executed", done.stderr)
                    self.assertFalse(self.selection.exists())
                    path.write_bytes(saved)
        done = self.run_runner("codex", provider="biz", env=self.env | {"AGENT_SANDBOX_CODEX_HOME": str(personal)})
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertFalse(self.selection.exists())
        auth = business / "auth.json"
        auth.unlink()
        for link in (auth.symlink_to, auth.hardlink_to):
            link(personal / "auth.json")
            done = self.run_runner("codex", provider="business-max")
            self.assertEqual(done.returncode, 2, done.stderr)
            self.assertFalse(self.selection.exists())
            auth.unlink()

    def test_business_login_allows_missing_or_empty_independent_auth(self):
        self.stage_subscription_profiles()
        business = self.stage_business_profiles()
        auth = business / "auth.json"
        auth.unlink()
        personal = self.home / ".codex/auth.json"

        def login():
            return subprocess.run(["zsh", "-f", "-c", 'source "$1"; business_codex login',
                "_", str(ROOT / "scripts/agent-tools.zsh")], env=self.env, capture_output=True, text=True)

        done = login()
        self.assertEqual(done.returncode, 0, done.stderr)
        native = json.loads(self.selection.read_text())
        self.assertEqual(native["argv"], ["-p", "business", "login"])
        self.assertEqual(native["home"], str(business))
        self.assertEqual(native["sqlite"], str(business))
        self.selection.unlink()
        self.assertEqual(self.run_runner("codex", provider="business").returncode, 2)
        auth.touch()
        done = login()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(self.selection.read_text()), native)
        self.selection.unlink()
        empty = auth.rename(self.home / "empty")
        auth.hardlink_to(empty)
        self.assertNotEqual(login().returncode, 0)
        auth.unlink()
        for target in (personal, personal.with_name("absent"), empty):
            auth.symlink_to(target)
            self.assertNotEqual(login().returncode, 0)
            auth.unlink()
        self.assertFalse(self.selection.exists())
        self.assertEqual(personal.read_text(), "synthetic personal")

    def stage_business_app(self):
        self.stage_subscription_profiles()
        business = self.stage_business_profiles()
        # Give the personal home conflicting cards, settings and credentials.
        for provider, _, _ in BUSINESS_PROFILES:
            (self.home / f".codex/{provider}.config.toml").write_text('model="personal"\n')
        app = self.home / "ChatGPT.app"
        app.mkdir()
        self.launchers = self.home / "launchers.zsh"
        self.launchers.write_text((ROOT / "scripts/agent-tools.zsh").read_text()
                                  .replace("/Applications/ChatGPT.app", str(app)))
        composer = self.bins / "compose-codex-app-config.py"
        shutil.copy2(ROOT / "scripts" / composer.name, composer)
        composer.chmod(0o755)
        self.capture = self.home / "open-args"
        self.app_data = self.home / ".codex-agent/app-data"
        return business

    def run_business_app(self, launch, **env):
        self.capture.unlink(missing_ok=True)
        return subprocess.run(["zsh", "-f", "-c", 'source "$1"; '
            'function /usr/bin/open() { print -rl -- "$@" > "$APP_OPEN_CAPTURE"; }; ' + launch + ' "$2"',
            "_", str(self.launchers), str(self.home)], capture_output=True, text=True,
            env=self.env | {"APP_OPEN_CAPTURE": str(self.capture)} | env)

    def test_business_empty_auth_stops_cli_runner_and_high_app(self):
        business = self.stage_business_app()
        (business / "auth.json").write_bytes(b"")
        for provider, _, _ in BUSINESS_PROFILES:
            with self.subTest(provider=provider):
                cli = subprocess.run(["zsh", "-f", "-c", 'source "$1"; "$2"', "_",
                    str(self.launchers), f"{provider}_codex"], env=self.env, capture_output=True, text=True)
                self.assertEqual(cli.returncode, 1, cli.stderr)
                self.assertIn("business_codex login", cli.stderr)
                runner = self.run_runner("codex", provider=provider)
                self.assertEqual(runner.returncode, 2, runner.stderr)
                self.assertIn("not executed", runner.stderr)
                self.assertFalse(self.selection.exists())
        done = self.run_business_app("business_codex app")
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("business_codex login", done.stderr)
        self.assertFalse(self.capture.exists())

    def test_business_app_checks_composed_home_and_files_before_open(self):
        self.stage_business_app()
        composer = self.bins / "compose-codex-app-config.py"
        outside = self.home / "config.toml"
        done = subprocess.run([str(composer), "--business-tier", "business-x", "--out", str(outside)],
                              env=self.env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertFalse(outside.exists())
        self.assertFalse(self.app_data.exists())
        composer.write_text('#!/bin/sh\nprintf "%s\\n" "$REPORTED_HOME"\n')
        for tier in ("business-x", "business-max"):
            home = self.app_data / tier / "home"
            home.mkdir(parents=True)
            files = (home / "config.toml", home / "auth.json")
            for path in files:
                path.write_text("stale")
            # Even a complete old home must not mask a successful compose elsewhere.
            done = self.run_business_app(f"{tier}_codex_app", REPORTED_HOME=str(home.parent / "other"))
            self.assertEqual(done.returncode, 1, done.stderr)
            self.assertFalse(self.capture.exists())
            for path in files:
                for state in ("missing", "empty"):
                    with self.subTest(path=path, state=state):
                        if state == "missing":
                            path.unlink()
                        else:
                            path.write_bytes(b"")
                        done = self.run_business_app(f"{tier}_codex_app", REPORTED_HOME=str(home))
                        self.assertEqual(done.returncode, 1, done.stderr)
                        self.assertFalse(self.capture.exists())
                        path.write_text("stale")

    def test_business_app_both_forms_preserve_high_and_isolate_tier_logins(self):
        business = self.stage_business_app()
        personal = self.home / ".codex"
        (business / "history.jsonl").write_text("high history")
        high_data = self.app_data / "business"
        high_data.mkdir(parents=True)
        (high_data / "state").write_text("high state")
        original = {p: p.read_bytes() for d in (personal, business) for p in d.iterdir()}
        for provider, model, effort in BUSINESS_PROFILES:
            user_data = self.app_data / provider
            home = business if provider == "business" else user_data / "home"
            auth = home / "auth.json"
            for launch in (f"{provider}_codex app", f"{provider}_codex_app"):
                with self.subTest(launch=launch):
                    done = self.run_business_app(launch)
                    self.assertEqual(done.returncode, 0, done.stderr)
                    args = self.capture.read_text().splitlines()
                    for key in ("CODEX_HOME", "CODEX_SQLITE_HOME"):
                        self.assertIn(f"{key}={home}", args)
                    self.assertIn(f"CODEX_ELECTRON_USER_DATA_PATH={user_data}", args)
                    self.assertIn(f"--user-data-dir={user_data}", args)
                    config = tomllib.loads((home / "config.toml").read_text())
                    self.assertEqual((config["model"], config["model_reasoning_effort"]), (model, effort))
                    self.assertEqual(config["notify"], ["keep"])
                    self.assertNotIn("sandbox_mode", config)
                    if provider == "business":
                        self.assertFalse((user_data / "home").exists())
                        continue
                    self.assertEqual(auth.stat().st_mode & 0o777, 0o600)
                    self.assertEqual(auth.stat().st_nlink, 1)
                    self.assertFalse(auth.is_symlink())
                    history = home / "history.jsonl"
                    if launch.endswith(" app"):
                        self.assertEqual(auth.read_text(), "synthetic business")
                        auth.write_text(f"refreshed {provider}")
                        history.write_text(provider)
                        with (home / "config.toml").open("a") as f:
                            f.write('\n[desktop]\nstate="keep"\n')
                    else:
                        self.assertEqual(auth.read_text(), f"refreshed {provider}")
                        self.assertEqual(history.read_text(), provider)
                        self.assertEqual(config["desktop"], {"state": "keep"})
        self.assertEqual((high_data / "state").read_text(), "high state")
        self.assertEqual(original, {p: p.read_bytes() for d in (personal, business) for p in d.iterdir()})
        self.assertFalse(self.helper_calls.exists())
        (business / "config.toml").write_text('model="old"')
        done = self.run_business_app("business_codex_app")
        self.assertEqual(done.returncode, 1)
        self.assertIn("sync-codex-agent.sh", done.stderr)
        self.assertFalse(self.capture.exists())

    def test_business_app_reseeds_only_a_missing_copy_without_personal_home(self):
        business = self.stage_business_app()
        (self.home / ".codex").rename(self.home / "unused-personal-home")
        auth = self.app_data / "business-x/home/auth.json"
        for source, expected in (("original", "original"), ("rotated", "original"), ("latest", "latest")):
            (business / "auth.json").write_text(source)
            if source == "latest":
                auth.unlink()
            done = self.run_business_app("business-x_codex_app")
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(auth.read_text(), expected)
        self.assertFalse((self.home / ".codex").exists())

    def test_business_app_rejects_unsafe_sources_and_destinations(self):
        business = self.stage_business_app()
        personal = self.home / ".codex"
        home = self.app_data / "business-x/home"
        original = {p: p.read_bytes() for p in personal.iterdir()}

        def rejected(**env):
            done = self.run_business_app("business-x_codex app", **env)
            self.assertNotEqual(done.returncode, 0, done.stderr)
            self.assertFalse(self.capture.exists())

        rejected(AGENT_SANDBOX_CODEX_HOME=str(personal), AGENT_SANDBOX_CODEX_PROVIDER="business-x")
        for name in ("config.toml", "business-x.config.toml", "auth.json"):
            path = business / name
            data = path.read_bytes()
            path.unlink()
            rejected()
            path.symlink_to(personal / name)
            rejected()
            path.unlink()
            path.write_bytes(data)
        for path in (self.app_data, home.parent, home):
            with self.subTest(path=path):
                path.symlink_to(personal, target_is_directory=True)
                rejected()
                path.unlink()
                path.mkdir()
        for name in ("config.toml", "auth.json"):
            path = home / name
            for link in (path.symlink_to, path.hardlink_to):
                with self.subTest(name=name, link=link):
                    link(personal / name)
                    rejected()
                    path.unlink()
            path.symlink_to(personal / "absent")
            rejected()
            path.unlink()
        (business / "auth.json").write_bytes(b"")
        rejected()
        self.assertFalse((home / "auth.json").exists())
        self.assertEqual(original, {p: p.read_bytes() for p in personal.iterdir()})

    def test_business_app_auth_publish_failure_never_opens_or_overwrites(self):
        business = self.stage_business_app()
        home = self.app_data / "business-max/home"
        # Simulate another login winning the race after the private copy was written.
        composer = self.bins / "compose-codex-app-config.py"
        composer.write_text('#!' + sys.executable + '\n' +
            'import os,runpy\nfrom pathlib import Path\n'
            'link = os.link\n'
            'def race(src, dst, **kwargs):\n'
            f'    Path({str(home / "auth.json")!r}).write_text("concurrent login")\n'
            '    link(src, dst, **kwargs)\n'
            'os.link = race\n'
            f'runpy.run_path({str(ROOT / "scripts" / composer.name)!r}, run_name="__main__")\n')
        done = self.run_business_app("business-max_codex_app")
        self.assertNotEqual(done.returncode, 0)
        self.assertFalse(self.capture.exists())
        self.assertEqual((home / "auth.json").read_text(), "concurrent login")
        self.assertEqual((business / "auth.json").read_text(), "synthetic business")
        self.assertFalse(list(home.glob(".auth.json.*")))

    def test_renamed_runner_provider_is_rejected_even_with_retained_card(self):
        self.stage_subscription_profiles()
        shutil.copyfile(self.home / ".codex/gpt-6-astra-x.config.toml",
                        self.home / ".codex/gpt-6-astra-xhigh.config.toml")
        for option in ("--help", "--list-providers"):
            done = subprocess.run([str(ROOT / "scripts/codex-agent-run"), option],
                                  env=self.env, capture_output=True, text=True, check=True)
            self.assertNotIn("gpt-6-astra-xhigh", done.stdout)
            for provider, _, _ in GPT_PROFILES:
                self.assertIn(provider, done.stdout)
        done = self.run_runner("codex", provider="gpt-6-astra-xhigh")
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("unsupported provider: gpt-6-astra-xhigh", done.stderr)
        self.assertFalse(self.selection.exists())
        done = subprocess.run(["zsh", "-f", "-c", 'source "$1"; '
            '(( ! $+functions[gpt-6-astra-xhigh_codex] && ! $+functions[gpt-6-astra-xhigh_codex_app] ))',
            "_", str(ROOT / "scripts/agent-tools.zsh")], env=self.env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_subscription_both_public_app_forms_dispatch(self):
        for provider, _, _ in GPT_PROFILES + BUSINESS_PROFILES:
            for launch in (f"{provider}_codex app", f"{provider}_codex_app"):
                with self.subTest(launch=launch):
                    done = subprocess.run(["zsh", "-f", "-c", 'source "$1"; '
                        '_codex_agent_app() { print -rl -- "$@"; }; ' + launch + ' "$2"',
                        "_", str(ROOT / "scripts/agent-tools.zsh"), str(self.home)],
                        env=self.env, capture_output=True, text=True)
                    self.assertEqual(done.returncode, 0, done.stderr)
                    self.assertEqual(done.stdout.splitlines(), [provider, str(self.home)])

    @unittest.skipUnless(sys.platform == "darwin" and Path("/Applications/ChatGPT.app").is_dir(), "macOS ChatGPT app prerequisite")
    def test_subscription_app_launch_composes_private_home_without_opening_app(self):
        self.stage_subscription_profiles()
        shutil.copy2(ROOT / "scripts/compose-codex-app-config.py", self.bins / "compose-codex-app-config.py")
        (self.bins / "compose-codex-app-config.py").chmod(0o755)
        auth = self.home / ".codex/auth.json"
        auth.write_text('{"synthetic":"login"}\n'); auth.chmod(0o600)
        capture = self.home / "open-args"
        workspace = self.home / "workspace with spaces"; workspace.mkdir()
        old_data = self.home / ".codex-agent/app-data/gpt-6-astra-xhigh"
        old_data.mkdir(parents=True)
        old_session = old_data / "old-session"; old_session.write_text("keep")
        for provider, model, effort in GPT_PROFILES:
            for launch in (f"{provider}_codex app", f"{provider}_codex_app"):
                with self.subTest(launch=launch):
                    done = subprocess.run(["zsh", "-f", "-c", 'source "$1"; '
                        'function /usr/bin/open() { print -rl -- "$@" > "$APP_OPEN_CAPTURE"; }; '
                        + launch + ' "$2"', "_", str(ROOT / "scripts/agent-tools.zsh"), str(workspace)],
                        env=self.env | {"APP_OPEN_CAPTURE": str(capture)}, capture_output=True, text=True)
                    self.assertEqual(done.returncode, 0, done.stderr)
                    user_data = self.home / f".codex-agent/app-data/{provider}"
                    app_home = user_data / "home"
                    config = tomllib.loads((app_home / "config.toml").read_text())
                    self.assertEqual((config["model"], config["model_reasoning_effort"]), (model, effort))
                    self.assertEqual(config["sandbox_mode"], "workspace-write")
                    self.assertEqual((app_home / "auth.json").read_bytes(), auth.read_bytes())
                    self.assertEqual((app_home / "auth.json").stat().st_mode & 0o777, 0o600)
                    session = app_home / "sessions/keep.jsonl"
                    if session.exists():
                        self.assertEqual(session.read_text(), "keep session")
                        self.assertEqual(config["desktop"], {"state": "keep"})
                    else:
                        session.parent.mkdir(); session.write_text("keep session")
                        with (app_home / "config.toml").open("a") as f:
                            f.write('\n[desktop]\nstate="keep"\n')
                    args = capture.read_text().splitlines()
                    from urllib.parse import quote
                    self.assertEqual(args, ["-n", "--env", f"CODEX_HOME={app_home}", "--env", f"CODEX_SQLITE_HOME={app_home}",
                        "--env", f"CODEX_ELECTRON_USER_DATA_PATH={user_data}", "-a", "/Applications/ChatGPT.app",
                        "codex://threads/new?path=" + quote(str(workspace), safe=""), "--args", f"--user-data-dir={user_data}"])
        self.assertEqual(old_session.read_text(), "keep")
        self.assertFalse(self.helper_calls.exists())

    def test_real_native_1_2_126_127_and_no_protocol_are_exact(self):
        for runtime in ('codex','claude'):
            for detail in (False,True):
                for code in (0,1,2,7,126,127):
                    self.marker.unlink(missing_ok=True)
                    done=self.run_runner(runtime,*(['--detail'] if detail else []),env=self.env|{'NATIVE_EXIT':str(code)})
                    self.assertTrue(self.marker.exists(),done.stderr)
                    self.assertEqual(done.returncode,code,done.stderr)
                    if not detail:
                        report=json.loads(done.stdout)
                        self.assertEqual(report['runtime_exit_code'],code)
                        self.assertIsNone(report['final_answer'])
                    else:self.assertEqual(done.stdout,'')

    def test_cloud_codex_setup_queries_do_not_signal_terminal_exec_failure(self):
        (self.home/'.codex/ds-flash.config.toml').write_text('model="fake"\n')
        private_doc(self.home, {'default':{},'override':{'ds-flash':{'codex':conn(),'claude':conn()}}})
        # Exercise the existing sandbox route's shim-check bypass; no socket or model.
        env=self.env|{'AGENT_SANDBOX_CODEX_HOME':str(self.home/'.codex')}
        done=self.run_runner('codex',env=env,provider='ds-flash')
        self.assertTrue(self.marker.exists(),done.stderr)
        self.assertEqual(done.returncode,0,done.stderr)
        self.assertEqual(json.loads(done.stdout)['runtime_exit_code'],0)

    def test_flash_runner_providers_dispatch_to_canonical_launchers(self):
        providers = ("qwen-flash", "hy-flash", "minimax-flash", "kimi-flash")
        tools = self.home / "flash-launchers.zsh"
        lines = ["_agent_tools_runner_contract() { print -r -- pre-exec-error-v1; }"]
        lines += [
            f'{provider}_claude() {{ print -r -- "launcher={provider}_claude"; }}'
            for provider in providers
        ]
        lines += [
            f'{provider}_codex() {{ cat >/dev/null; print -r -- "launcher={provider}_codex"; }}'
            for provider in providers
        ]
        tools.write_text("\n".join(lines) + "\n")
        env = self.env | {"AGENT_TOOLS_FILE": str(tools)}
        for provider in providers:
            with self.subTest(runtime="claude", provider=provider):
                done = subprocess.run(
                    [
                        str(ROOT / "scripts/claude-agent-run"), "--provider", provider,
                        "--cwd", str(self.home), "--prompt", "fake only", "--detail",
                    ],
                    env=env, capture_output=True, text=True,
                )
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(done.stdout.strip(), f"launcher={provider}_claude")
            with self.subTest(runtime="codex", provider=provider):
                done = subprocess.run(
                    [
                        str(ROOT / "scripts/codex-agent-run"), "--provider", provider,
                        "--cwd", str(self.home), "--prompt", "fake only",
                        "--skip-git-repo-check", "--detail",
                    ],
                    env=env, capture_output=True, text=True,
                )
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(done.stdout.strip(), f"launcher={provider}_codex")

    def test_same_numeric_setup_returns_are_not_native_and_exec_failure_has_cause(self):
        for runtime in ('codex','claude'):
            # Real launcher setup failure before terminal exec, despite native code 1 being valid.
            target=self.home/'.codex/gpt-6-sol.config.toml' if runtime=='codex' else self.config
            data=target.read_text();target.write_text('{invalid') if runtime=='claude' else target.unlink()
            done=self.run_runner(runtime)
            self.assertEqual(done.returncode,2,done.stderr);self.assertEqual(done.stdout,'')
            self.assertFalse(self.marker.exists());self.assertIn('not executed',done.stderr)
            target.write_text(data);target.chmod(0o600)
            # Executable exists, but kernel cannot exec its missing interpreter.
            native=self.bins/runtime;native.write_text('#!/nonexistent/synthetic-interpreter\n')
            done=self.run_runner(runtime)
            self.assertEqual(done.returncode,2,done.stderr);self.assertEqual(done.stdout,'')
            self.assertFalse(self.marker.exists());self.assertIn('not executed',done.stderr)
            log_path=done.stderr.split('stderr=')[-1].strip()
            self.assertIn('cannot exec '+runtime,Path(log_path).read_text())
            self.assertIn('No such file',Path(log_path).read_text())

    def test_custom_and_stale_launchers_are_detected_before_entry(self):
        tools=self.home/'custom.zsh'
        for contract in ('', '_agent_tools_runner_contract() { print -r -- stale; }\n',
                         '_agent_tools_runner_contract() { print -r -- pre-exec-error-v1; return 1; }\n'):
            tools.write_text(contract+'gpt-6-sol_codex() { touch "$NATIVE_MARKER"; return 127; }\n')
            done=self.run_runner('codex',env=self.env|{'AGENT_TOOLS_FILE':str(tools)})
            self.assertEqual(done.returncode,2);self.assertFalse(self.marker.exists())
            self.assertEqual(done.stdout,'');self.assertIn('contract' if contract else 'support',done.stderr)
        tools.write_text('_agent_tools_runner_contract() { print -r -- pre-exec-error-v1; }\n'
            'gpt-6-sol_codex() { print -r -u${AGENT_RUN_ERROR_FD} -- "custom setup failure"; return 127; }\n')
        done=self.run_runner('codex',env=self.env|{'AGENT_TOOLS_FILE':str(tools)})
        self.assertEqual(done.returncode,2);self.assertFalse(self.marker.exists())
        self.assertEqual(done.stdout,'');self.assertIn('custom setup failure',done.stderr)
        tools.write_text('_agent_tools_runner_contract() { print -r -- pre-exec-error-v1; }\n'
            'gpt-6-sol_codex() { exec python3 "'+str(HELPER)+'" --exec-native -- codex "$@"; }\n')
        done=self.run_runner('codex',env=self.env|{'AGENT_TOOLS_FILE':str(tools),'NATIVE_EXIT':'127'})
        self.assertTrue(self.marker.exists());self.assertEqual(done.returncode,127,done.stderr)
        self.assertEqual(json.loads(done.stdout)['runtime_exit_code'],127)
        self.marker.unlink()
        # Installed helper/launcher version skew must fail during capability check.
        (self.bins/'agent-endpoint.py').write_text('import sys\nsys.exit(1)\n')
        done=self.run_runner('codex')
        self.assertEqual(done.returncode,2);self.assertFalse(self.marker.exists());self.assertEqual(done.stdout,'')

    def test_ordinary_interactive_launchers_keep_returns_args_and_no_internal_fd(self):
        for runtime in ('codex','claude'):
            for code in (0,2,126,127):
                launcher='gpt-6-sol_codex' if runtime=='codex' else 'ds-flash_claude'
                done=subprocess.run(['zsh','-f','-c','source "$1"; '+launcher+' -- literal-arg','_',
                    str(ROOT/'scripts/agent-tools.zsh')],env=self.env|{'NATIVE_EXIT':str(code)},capture_output=True,text=True)
                self.assertEqual(done.returncode,code,done.stderr)
                self.assertIn('literal-arg',json.loads(self.marker.read_text()))


if __name__ == "__main__":
    unittest.main()
