"""Regression checks for shared-provider resume configuration."""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
GPT_PROFILES = (
    ("gpt-6-astra", "gpt-6.3-astra", "high"),
    ("gpt-6-astra-x", "gpt-6.3-astra", "xhigh"),
    ("gpt-6-astra-max", "gpt-6.3-astra", "max"),
    ("gpt-6-sol", "gpt-6.1-sol", "high"),
    ("gpt-6-sol-x", "gpt-6.1-sol", "xhigh"),
    ("gpt-6-sol-max", "gpt-6.1-sol", "max"),
)
REGISTRY = ROOT / "codex-agent/model-providers.toml"
SYNC = ROOT / "scripts/sync-codex-providers.py"
COMPOSE = ROOT / "scripts/compose-codex-app-config.py"

spec = importlib.util.spec_from_file_location("sync_providers", SYNC)
assert spec and spec.loader
sync_providers = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync_providers)


class ProviderRegistryTests(unittest.TestCase):
    def test_magpie_profile_has_distinct_six_byte_provider_and_no_alias(self):
        providers = tomllib.loads(REGISTRY.read_text())["model_providers"]
        card = tomllib.loads((ROOT / "codex-agent/profiles/magpie/config.toml").read_text())
        self.assertEqual(card, {"model_provider": "mpgate"})
        self.assertEqual(len(card["model_provider"].encode("ascii")), 6)
        self.assertNotIn("magpie", providers)
        self.assertEqual(providers["mpgate"]["http_headers"], {"x-openai-actor-authorization": "magpie"})
        foreign = '[model_providers.magpie]\nname = "foreign"\n'
        upgraded = sync_providers.compose(foreign, REGISTRY.read_text())
        self.assertTrue(upgraded.startswith(foreign))
        self.assertEqual(tomllib.loads(upgraded)["model_providers"], providers | {"magpie": {"name": "foreign"}})
        with self.assertRaisesRegex(ValueError, "already owned"):
            sync_providers.compose(foreign.replace("magpie", "mpgate"), REGISTRY.read_text())

    def test_every_card_resolves_to_one_shared_gateway(self) -> None:
        providers = tomllib.loads(REGISTRY.read_text())["model_providers"]
        for card in (ROOT / "codex-agent/profiles").glob("*/config.toml"):
            with self.subTest(card=card.parent.name):
                data = tomllib.loads(card.read_text())
                self.assertNotIn("model_providers", data)
                self.assertIn(data.get("model_provider", "openai"), providers.keys() | {"openai"})
        self.assertNotEqual(providers["mimo"]["base_url"], providers["mimo_fast"]["base_url"])
        self.assertNotEqual(providers["mimo"]["base_url"], providers["mimo_flash"]["base_url"])
        self.assertNotEqual(providers["glm"]["base_url"], providers["glm_flash"]["base_url"])

    def test_registry_and_shim_route_ports_are_unique_and_contiguous(self) -> None:
        providers = tomllib.loads(REGISTRY.read_text())["model_providers"]
        routes = json.loads((ROOT / "codex-agent/shim-routes.json").read_text())["routes"]
        expected = list(range(8788, 8802))
        registry_ports = [
            urlsplit(provider["base_url"]).port
            for provider_id, provider in providers.items()
            if provider_id not in {"magnitude", "mpgate"}
        ]
        route_ports = [route["port"] for route in routes]
        self.assertEqual(len(providers), 16)
        self.assertEqual(len(registry_ports), len(set(registry_ports)))
        self.assertEqual(sorted(registry_ports), expected)
        self.assertEqual(len(route_ports), len(set(route_ports)))
        self.assertEqual(sorted(route_ports), expected)

    def test_minimax_profile_registry_route_and_compact_contract(self) -> None:
        card = tomllib.loads((ROOT / "codex-agent/profiles/minimax/config.toml").read_text())
        providers = tomllib.loads(REGISTRY.read_text())["model_providers"]
        self.assertEqual(card["model"], "MiniMax-M4")
        self.assertEqual(card["model_provider"], "minimax")
        self.assertEqual(card["model_reasoning_effort"], "max")
        self.assertEqual(card["model_context_window"], 524288)
        self.assertEqual(card["model_auto_compact_token_limit"], 393216)
        self.assertEqual(card["model_catalog_json"], "@HOME@/.codex/model-catalogs/minimax.json")
        self.assertEqual(providers["minimax"]["base_url"], "http://127.0.0.1:8797/v1")
        route = next(
            route for route in json.loads((ROOT / "codex-agent/shim-routes.json").read_text())["routes"]
            if route["endpoint_id"] == "minimax"
        )
        self.assertEqual((route["port"], route["to"], route["request_prefix"]), (8797, "MiniMax-M4", "/v1"))
        self.assertEqual(
            {key: route[key] for key in (
                "agent_message_fix", "id_fix", "json_fmt_fix", "drop_tools_item",
                "native_agent_request_flatten", "native_agent_response_restore",
            )},
            {
                "agent_message_fix": True, "id_fix": False, "json_fmt_fix": False,
                "drop_tools_item": False, "native_agent_request_flatten": False,
                "native_agent_response_restore": False,
            },
        )
        if shutil.which("zsh"):
            done = subprocess.run(
                ["zsh", "-c", 'source "$1"; _claude_agent_compact_window "$2"', "_",
                 str(ROOT / "scripts/agent-tools.zsh"), "minimax"],
                check=True, capture_output=True, text=True,
            )
            self.assertEqual(done.stdout.strip(), "524288")

    def test_flash_profiles_registry_routes_and_compact_contracts(self) -> None:
        providers = tomllib.loads(REGISTRY.read_text())["model_providers"]
        routes = {
            route["endpoint_id"]: route
            for route in json.loads((ROOT / "codex-agent/shim-routes.json").read_text())["routes"]
        }
        default_flags = {
            "agent_message_fix": True,
            "id_fix": False,
            "json_fmt_fix": False,
            "drop_tools_item": False,
            "native_agent_request_flatten": False,
            "native_agent_response_restore": False,
        }
        cases = (
            (
                "minimax-flash", "minimax_flash", "MiniMax-M3.1-Flash", "max",
                524288, 393216, 8798, "/v1", default_flags, "524288",
                "ClaudeAgent-MiniMax-Flash", "CodexAgent-MiniMax-Flash",
            ),
            (
                "qwen-flash", "qwen_flash", "qwen3.8-flash", "max",
                983616, 737712, 8799, "/compatible-mode/v1",
                default_flags | {"id_fix": True}, "737712",
                "ClaudeAgent-Qwen-Flash", "CodexAgent-Qwen-Flash",
            ),
            (
                "hy-flash", "hy_flash", "hy4-flash", "high",
                1048576, 786432, 8800, "/v1", default_flags, "786432",
                "ClaudeAgent-HY-Flash", "CodexAgent-HY-Flash",
            ),
            (
                "kimi-flash", "kimi_flash", "k3.2-flash", "max",
                1048576, 786432, 8801, "/coding/v1",
                default_flags | {"native_agent_request_flatten": True, "native_agent_response_restore": True},
                "786432", "ClaudeAgent-Kimi-Flash", "CodexAgent-Kimi-Flash",
            ),
        )
        for (
            profile, provider_id, model, effort, context, compact, port, prefix,
            flags, claude_compact, claude_title, codex_title,
        ) in cases:
            with self.subTest(profile=profile):
                card = tomllib.loads(
                    (ROOT / f"codex-agent/profiles/{profile}/config.toml").read_text()
                )
                self.assertEqual(
                    card,
                    {
                        "model": model,
                        "model_provider": provider_id,
                        "model_reasoning_effort": effort,
                        "model_context_window": context,
                        "model_auto_compact_token_limit": compact,
                        "model_catalog_json": f"@HOME@/.codex/model-catalogs/{profile}.json",
                        "web_search": "disabled",
                    },
                )
                self.assertEqual(providers[provider_id]["base_url"], f"http://127.0.0.1:{port}{prefix}")
                route = routes[profile]
                self.assertEqual(
                    (route["port"], route["to"], route["request_prefix"], route["endpoint_id"]),
                    (port, model, prefix, profile),
                )
                self.assertEqual(
                    {key: route[key] for key in flags},
                    flags,
                )
                if shutil.which("zsh"):
                    done = subprocess.run(
                        [
                            "zsh", "-fc",
                            'source "$1"; '
                            '(( $+functions[$2] && $+functions[$3] && $+functions[$4] )) || exit 1; '
                            '_claude_agent_title "$5"; _codex_agent_title "$5"',
                            "_", str(ROOT / "scripts/agent-tools.zsh"),
                            f"{profile}_claude", f"{profile}_codex", f"{profile}_codex_app",
                            profile,
                        ],
                        check=True, capture_output=True, text=True,
                    )
                    self.assertEqual(done.stdout.splitlines(), [claude_title, codex_title])
                    compact_done = subprocess.run(
                        [
                            "zsh", "-fc",
                            'source "$1"; _claude_agent_compact_window "$2"',
                            "_", str(ROOT / "scripts/agent-tools.zsh"), profile,
                        ],
                        check=True, capture_output=True, text=True,
                    )
                    self.assertEqual(compact_done.stdout.strip(), claude_compact)
                    max_context = subprocess.run(
                        [
                            "zsh", "-fc",
                            'source "$1"; _claude_agent_max_context "$2"',
                            "_", str(ROOT / "scripts/agent-tools.zsh"), profile,
                        ],
                        check=True, capture_output=True, text=True,
                    )
                    self.assertEqual(max_context.stdout.strip(), "")

    def test_claude_compact_windows_match_provider_contracts(self) -> None:
        if not shutil.which("zsh"):
            self.skipTest("zsh is required")
        expected = {
            "ds-flash": "786432",
            "glm": "786432",
            "glm-flash": "786432",
            "hy": "786432",
            "hy-flash": "786432",
            "kimi": "786432",
            "kimi-flash": "786432",
            "magnitude": "229376",
            "mimo": "786432",
            "mimo-fast": "786432",
            "mimo-flash": "786432",
            "minimax": "524288",
            "minimax-flash": "524288",
            "qwen": "737712",
            "qwen-flash": "737712",
        }
        script = (
            'source "$1"; shift; '
            'for provider in "$@"; do '
            'print -r -- "$provider=$(_claude_agent_compact_window "$provider")"; '
            'done'
        )
        done = subprocess.run(
            [
                "zsh", "-fc", script, "_", str(ROOT / "scripts/agent-tools.zsh"),
                *expected,
            ],
            check=True, capture_output=True, text=True,
        )
        self.assertEqual(
            done.stdout.splitlines(),
            [f"{provider}={window}" for provider, window in expected.items()],
        )

    def test_upgraded_glm_kimi_and_qwen_models_flow_to_cards_and_routes(self) -> None:
        providers = tomllib.loads(REGISTRY.read_text())["model_providers"]
        routes = {
            route["endpoint_id"]: route
            for route in json.loads((ROOT / "codex-agent/shim-routes.json").read_text())["routes"]
        }
        for profile, provider_id, model, port, prefix in (
            ("glm", "glm", "glm-5.4", 8789, "/api/v1"),
            ("glm-flash", "glm_flash", "glm-5.3-flash", 8795, "/api/v1"),
            ("kimi", "kimi", "k3.1-pro", 8790, "/coding/v1"),
            ("qwen", "qwen", "qwen4-max", 8792, "/compatible-mode/v1"),
        ):
            with self.subTest(profile=profile):
                card = tomllib.loads(
                    (ROOT / f"codex-agent/profiles/{profile}/config.toml").read_text()
                )
                self.assertEqual((card["model"], card["model_provider"]), (model, provider_id))
                self.assertEqual(providers[provider_id]["base_url"], f"http://127.0.0.1:{port}{prefix}")
                self.assertEqual(
                    (routes[profile]["port"], routes[profile]["to"], routes[profile]["request_prefix"]),
                    (port, model, prefix),
                )

    def test_registry_matches_shim_routes_without_client_credentials(self) -> None:
        providers = tomllib.loads(REGISTRY.read_text())["model_providers"]
        routes = {route["port"]: route for route in json.loads((ROOT / "codex-agent/shim-routes.json").read_text())["routes"]}
        for card in (ROOT / "codex-agent/profiles").glob("*/config.toml"):
            data = tomllib.loads(card.read_text())
            provider_id = data.get("model_provider", "openai")
            if provider_id in {"openai", "magnitude", "mpgate"}:
                continue
            with self.subTest(card=card.parent.name):
                provider = providers[provider_id]
                port = urlsplit(provider["base_url"]).port
                self.assertIn(port, routes)
                self.assertEqual(routes[port]["to"], data["model"])
                self.assertEqual(routes[port]["request_prefix"], urlsplit(provider["base_url"]).path)
                if shutil.which("zsh"):
                    script = 'source "$1"; _codex_agent_shim_port "$2"'
                    done = subprocess.run(["zsh", "-c", script, "_", str(ROOT / "scripts/agent-tools.zsh"), card.parent.name], check=True, capture_output=True, text=True)
                    actual_port = done.stdout.strip()
                    self.assertEqual(int(actual_port), port)
                    self.assertNotIn("env_key", provider)

    def test_sync_preserves_local_config_and_is_idempotent(self) -> None:
        base = 'model = "gpt-6-sol"\n\n[projects."/work"]\ntrust_level = "trusted"\n'
        registry = REGISTRY.read_text()
        first = sync_providers.compose(base, registry)
        self.assertEqual(first, sync_providers.compose(first, registry))
        data = tomllib.loads(first)
        self.assertEqual(data["projects"]["/work"]["trust_level"], "trusted")
        self.assertIn("kimi", data["model_providers"])

    def test_magnitude_url_override_handles_comments_and_preserves_base_on_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            base = root / "config.toml"
            registry = root / "registry.toml"
            registry.write_text(REGISTRY.read_text().replace('[model_providers.magnitude]', '[model_providers.magnitude]\n# see [docs]'))
            command = [sys.executable, str(SYNC), '--base', str(base), '--registry', str(registry), '--magnitude-base-url', 'http://127.0.0.1:9999/inference/v1']
            first = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertEqual(tomllib.loads(base.read_text())['model_providers']['magnitude']['base_url'], 'http://127.0.0.1:9999/inference/v1')
            snapshot = base.read_bytes()
            for invalid in ('', 'http://host/custom/v1', 'https://secret@host/inference/v1'):
                bad = subprocess.run(command[:-1]+[invalid], capture_output=True, text=True)
                self.assertNotEqual(bad.returncode, 0)
                self.assertNotIn('secret', bad.stderr)
                self.assertEqual(base.read_bytes(), snapshot)
            self.assertEqual(subprocess.run(command, capture_output=True).returncode, 0)
            self.assertEqual(base.read_bytes(), snapshot)
            registry.write_text('[model_providers.other]\nname="Other"\n')
            bad = subprocess.run(command, capture_output=True, text=True)
            self.assertNotEqual(bad.returncode, 0)
            self.assertIn('expected one single-line setting', bad.stderr)
            self.assertEqual(base.read_bytes(), snapshot)

    def test_sync_refuses_unowned_conflict(self) -> None:
        base = '[model_providers.kimi]\nbase_url = "https://custom.example"\n'
        with self.assertRaisesRegex(ValueError, "already owned"):
            sync_providers.compose(base, REGISTRY.read_text())

    def test_sync_creates_missing_base_privately_and_refuses_malformed_registry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base = root / "config.toml"
            cmd = [sys.executable, str(SYNC), "--base", str(base), "--registry", str(REGISTRY)]
            subprocess.run(cmd, check=True, capture_output=True)
            self.assertEqual(base.stat().st_mode & 0o777, 0o600)
            self.assertIn("kimi", tomllib.loads(base.read_text())["model_providers"])
            first = base.read_bytes()
            subprocess.run(cmd, check=True, capture_output=True)
            self.assertEqual(base.read_bytes(), first)

            malformed = root / "malformed.toml"
            malformed.write_text("[model_providers]\noops = 1\n")
            bad = subprocess.run(cmd[:-1] + [str(malformed)], capture_output=True)
            self.assertNotEqual(bad.returncode, 0)
            self.assertEqual(base.read_bytes(), first)

            malformed.write_text("[model_providers.kimi]\n")
            self.assertNotEqual(subprocess.run(cmd[:-1] + [str(malformed)], capture_output=True).returncode, 0)
            self.assertEqual(base.read_bytes(), first)

            base.write_text("model_providers = 5\n")
            bad = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(bad.returncode, 2)
            self.assertIn("base model_providers must be a table", bad.stderr)
            self.assertNotIn("Traceback", bad.stderr)

    def test_sync_rejects_symlink_and_damaged_block_without_writes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "real.toml"
            link = root / "config.toml"
            target.write_text('model = "gpt-6-sol"\n')
            link.symlink_to(target)
            cmd = [sys.executable, str(SYNC), "--base", str(link), "--registry", str(REGISTRY)]
            self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            self.assertTrue(link.is_symlink())
            self.assertEqual(target.read_text(), 'model = "gpt-6-sol"\n')

            link.unlink()
            broken = '# BEGIN code-is-cheap managed model providers\n[model_providers.kimi]\nname = "Kimi"\n'
            link.write_text(broken)
            self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            self.assertEqual(link.read_text(), broken)

            inverted = '# END code-is-cheap managed model providers\n# BEGIN code-is-cheap managed model providers\n'
            link.write_text(inverted)
            bad = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(bad.returncode, 2)
            self.assertIn("end precedes start", bad.stderr)
            self.assertEqual(link.read_text(), inverted)

    def test_other_app_leaves_private_routes_and_refuses_mpgate_collision(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base, out = root / "base.toml", root / "app.toml"
            private = '[model_providers.magpie]\nname = "local"\n[model_providers.other]\nname = "mine"\n'
            shared = '[model_providers.magpie]\nname = "shared"\n'
            base.write_text(sync_providers.compose(shared, REGISTRY.read_text()))
            cmd = [sys.executable, str(COMPOSE), "--base", str(base), "--card",
                   str(ROOT / "codex-agent/profiles/gpt-6-sol/config.toml"), "--out", str(out)]
            out.write_text(private)
            subprocess.run(cmd, check=True, capture_output=True)
            providers = tomllib.loads(out.read_text())["model_providers"]
            self.assertEqual(providers["magpie"], {"name": "local"})
            self.assertEqual(providers["other"], {"name": "mine"})
            self.assertIn("mpgate", providers)
            conflict = private + '[model_providers.mpgate]\nname = "user"\n'
            out.write_text(conflict)
            self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            self.assertEqual(out.read_text(), conflict)

    def test_existing_app_home_gets_new_provider_registry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base = root / "base.toml"
            card = root / "hy.config.toml"
            out = root / "app.toml"
            card.write_text('model = "hy4"\nmodel_provider = "hy"\n')
            out.write_text('model = "old"\n\n[desktop]\nstate = "keep"\n')
            cmd = [sys.executable, str(COMPOSE), "--base", str(base), "--card", str(card), "--out", str(out)]
            for url in ("https://old.invalid/v1", "https://new.invalid/v1"):
                shared = f'model = "gpt-6-sol"\n[model_providers.corp]\nbase_url = "{url}"\n'
                base.write_text(sync_providers.compose(shared, REGISTRY.read_text()))
                subprocess.run(cmd, check=True, capture_output=True)
                data = tomllib.loads(out.read_text())
                self.assertEqual(data["model"], "hy4")
                self.assertEqual(data["desktop"]["state"], "keep")
                self.assertIn("hy", data["model_providers"])
                self.assertEqual(data["model_providers"]["corp"]["base_url"], url)

    def test_subscription_app_composition_preserves_policy_state_and_providers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base, out = root / "base.toml", root / "app.toml"
            base.write_text(sync_providers.compose(
                'model = "gpt-6.1-sol"\nmodel_reasoning_effort = "medium"\n'
                'sandbox_mode = "workspace-write"\napproval_policy = "on-request"\n'
                '[projects."/work"]\ntrust_level = "trusted"\n', REGISTRY.read_text()))
            out.write_text(base.read_text().replace('model = "gpt-6.1-sol"', 'model = "old"') + '\n[desktop]\nstate = "keep"\n')
            for profile, model, effort in GPT_PROFILES:
                with self.subTest(profile=profile):
                    command = [sys.executable, str(COMPOSE), "--base", str(base), "--card",
                               str(ROOT / f"codex-agent/profiles/{profile}/config.toml"), "--out", str(out)]
                    subprocess.run(command, check=True, capture_output=True)
                    first = out.read_bytes()
                    data = tomllib.loads(first.decode())
                    self.assertEqual((data["model"], data["model_reasoning_effort"]), (model, effort))
                    self.assertEqual(data["sandbox_mode"], "workspace-write")
                    self.assertEqual(data["approval_policy"], "on-request")
                    self.assertEqual(data["projects"], {"/work": {"trust_level": "trusted"}})
                    self.assertEqual(data["desktop"], {"state": "keep"})
                    self.assertEqual(data["model_providers"], tomllib.loads(REGISTRY.read_text())["model_providers"])
                    subprocess.run(command, check=True, capture_output=True)
                    self.assertEqual(out.read_bytes(), first)

    def test_legacy_card_keeps_its_gateway_during_upgrade(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base = root / "base.toml"
            card = root / "mimo-fast.config.toml"
            out = root / "app.toml"
            base.write_text(sync_providers.compose('model = "gpt-6-sol"\n', REGISTRY.read_text()))
            card.write_text('model = "mimo-v2.6-pro-ultraspeed"\nmodel_provider = "mimo"\n\n[model_providers.mimo]\nbase_url = "http://127.0.0.1:8794/v1"\n')
            done = subprocess.run([sys.executable, str(COMPOSE), "--base", str(base), "--card", str(card), "--out", str(out)], check=True, capture_output=True, text=True)
            self.assertIn("legacy provider table", done.stderr)
            self.assertEqual(tomllib.loads(out.read_text())["model_providers"]["mimo"]["base_url"], "http://127.0.0.1:8794/v1")

    def test_composer_reports_missing_shared_base_without_traceback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            card = root / "kimi.config.toml"
            out = root / "app.toml"
            card.write_text('model = "kimi-k3"\nmodel_provider = "kimi"\n')
            out.write_text('model = "old"\n')
            done = subprocess.run([sys.executable, str(COMPOSE), "--base", str(root / "missing.toml"), "--card", str(card), "--out", str(out)], capture_output=True, text=True)
            self.assertEqual(done.returncode, 2)
            self.assertIn("run sync-codex-agent.sh", done.stderr)
            self.assertNotIn("Traceback", done.stderr)
            self.assertEqual(out.read_text(), 'model = "old"\n')


if __name__ == "__main__":
    unittest.main()
