"""Checks for the independent business home's two managed model defaults."""

from __future__ import annotations

import importlib.util
import os
import shutil
import stat
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
GPT_PROFILES = (
    ("gpt-6-astra", "gpt-6.3-astra", "high"),
    ("gpt-6-astra-x", "gpt-6.3-astra", "xhigh"),
    ("gpt-6-astra-max", "gpt-6.3-astra", "max"),
    ("gpt-6-sol", "gpt-6.1-sol", "high"),
    ("gpt-6-sol-x", "gpt-6.1-sol", "xhigh"),
    ("gpt-6-sol-max", "gpt-6.1-sol", "max"),
)
SCRIPT = ROOT / "scripts/sync-codex-model-defaults.py"
PROFILES = ROOT / "codex-agent/profiles"
CARD = PROFILES / "gpt-6-astra/config.toml"
SPEC = importlib.util.spec_from_file_location("sync_codex_model_defaults", SCRIPT)
assert SPEC and SPEC.loader
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


class BusinessModelDefaultsTests(unittest.TestCase):
    def test_subscription_cards_have_requested_models_and_efforts(self) -> None:
        for profile, model, effort in (*GPT_PROFILES, ("gpt-6-luna", "gpt-6-luna", "max")):
            with self.subTest(profile=profile):
                card = tomllib.loads((ROOT / "codex-agent/profiles" / profile / "config.toml").read_text())
                self.assertEqual(card["model"], model)
                self.assertEqual(card["model_reasoning_effort"], effort)
                self.assertEqual(set(card), {"model", "model_reasoning_effort"})

    def test_updates_only_business_defaults_and_preserves_local_settings(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            config = Path(temp) / "config.toml"
            original = (
                'model = "gpt-5.4"\nmodel_reasoning_effort = "medium"\n'
                'notify = ["/private/path", "turn-ended"]\n\n'
                '[projects."/work"]\ntrust_level = "trusted"\n'
                '[profiles.personal]\nmodel = "keep"\nmodel_reasoning_effort = "max"\n'
            )
            config.write_text(original)
            config.chmod(0o600)
            self.assertTrue(module.sync(config, CARD))
            updated = tomllib.loads(config.read_text())
            self.assertEqual(updated["model"], "gpt-6.3-astra")
            self.assertEqual(updated["model_reasoning_effort"], "high")
            self.assertEqual({k: v for k, v in updated.items() if k not in module.KEYS},
                             {k: v for k, v in tomllib.loads(original).items() if k not in module.KEYS})
            self.assertEqual(updated["notify"], ["/private/path", "turn-ended"])
            self.assertEqual(updated["projects"], {"/work": {"trust_level": "trusted"}})
            self.assertEqual(stat.S_IMODE(config.stat().st_mode), 0o600)
            self.assertFalse(module.sync(config, CARD))

    def test_inserts_missing_defaults_before_tables(self) -> None:
        result = module.compose('[projects."/work"]\ntrust_level = "trusted"\n', CARD.read_text())
        self.assertEqual(tomllib.loads(result)["model"], "gpt-6.3-astra")
        self.assertEqual(tomllib.loads(result)["model_reasoning_effort"], "high")
        self.assertIn('[projects."/work"]\ntrust_level = "trusted"\n', result)

    def test_business_cards_and_defaults_fail_closed(self) -> None:
        for profile in ("gpt-6-sol", "gpt-6-astra-max"):
            with self.assertRaises(ValueError):
                module.compose("", (PROFILES / profile / "config.toml").read_text())
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            config = home / "config.toml"
            config.write_text('notify=["keep"]')
            linked = home / "business-max.config.toml"
            linked.symlink_to(config)
            with self.assertRaises(ValueError):
                module.sync_business(config, PROFILES)
            self.assertEqual(config.read_text(), 'notify=["keep"]')
            self.assertFalse((home / "business.config.toml").exists())
            linked.unlink()
            linked.write_text('notify=["keep"]')
            with self.assertRaisesRegex(ValueError, "unrelated settings"):
                module.sync_business(config, PROFILES)
            self.assertEqual(linked.read_text(), 'notify=["keep"]')
            linked.unlink()
            self.assertTrue(module.sync_business(config, PROFILES))
            self.assertFalse(module.sync_business(config, PROFILES))
            self.assertEqual(tomllib.loads(config.read_text())["notify"], ["keep"])

    def test_business_sync_rejects_shared_targets_before_writing(self) -> None:
        for case in (".codex-agent", "business", ".codex", "config.toml", "business-max.config.toml"):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, HOME=temp):
                home = Path(temp) / ".codex-agent/business"
                home.mkdir(parents=True)
                config = home / "config.toml"
                config.write_text('model = "old"')
                if case in (".codex-agent", "business"):
                    directory = home if case == "business" else home.parent
                    real = directory.rename(Path(temp) / "real")
                    directory.symlink_to(real)
                elif case == ".codex":
                    (Path(temp) / case).symlink_to(home)
                else:
                    (home / case).touch()
                    (Path(temp) / "other").hardlink_to(home / case)
                before = {p.name: (p.stat().st_ino, p.read_bytes()) for p in home.iterdir()}
                with self.assertRaises(ValueError):
                    module.sync_business(config, PROFILES)
                if case != "business-max.config.toml":
                    with self.assertRaises(ValueError):
                        module.sync(config, CARD)
                self.assertEqual({p.name: (p.stat().st_ino, p.read_bytes()) for p in home.iterdir()}, before)

    def test_business_sync_does_not_require_or_manage_auth(self) -> None:
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, HOME=temp):
            home = Path(temp) / ".codex-agent/business"
            home.mkdir(parents=True)
            config = home / "config.toml"
            config.write_text("")
            auth = home / "auth.json"
            self.assertTrue(module.sync_business(config, PROFILES))
            self.assertFalse(os.path.lexists(auth))
            other = Path(temp) / "other"
            other.write_text("synthetic")
            auth.hardlink_to(other)
            config.write_text("")
            self.assertTrue(module.sync_business(config, PROFILES))
            self.assertTrue(auth.samefile(other))
            self.assertEqual(auth.read_text(), "synthetic")

    def test_invalid_config_and_symlink_do_not_replace_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            config = Path(temp) / "config.toml"
            config.write_text('model = "one"\nmodel = "two"\n')
            with self.assertRaises(tomllib.TOMLDecodeError):
                module.sync(config, CARD)
            self.assertEqual(config.read_text(), 'model = "one"\nmodel = "two"\n')
            link = Path(temp) / "link.toml"
            link.symlink_to(config)
            with self.assertRaises(ValueError):
                module.sync(link, CARD)

    @unittest.skipUnless(shutil.which("codex"), "Codex CLI is required for catalog generation")
    def test_business_failure_does_not_interrupt_shared_sync(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            shared = root / "shared"
            shared.mkdir()
            target = root / "agent"
            business = target / "business"
            business.mkdir(parents=True)
            (business / "config.toml").symlink_to(root / "missing.toml")
            bin_dir = root / "bin"
            bin_dir.mkdir()
            launchctl = bin_dir / "launchctl"
            launchctl.write_text("#!/bin/sh\nexit 1\n")
            launchctl.chmod(0o755)
            endpoints = root / ".config/agent-tools/endpoints.json"
            endpoints.parent.mkdir(parents=True)
            shutil.copyfile(ROOT / "config/endpoints.example.json", endpoints)
            endpoints.chmod(0o600)
            env = os.environ | {
                "HOME": str(root),
                "CODEX_SHARED_HOME": str(shared),
                "CODEX_AGENT_TARGET": str(target),
                "PATH": f"{bin_dir}:{os.environ['PATH']}",
            }
            done = subprocess.run(
                ["bash", str(ROOT / "scripts/sync-codex-agent.sh")],
                env=env, capture_output=True, text=True,
            )
            self.assertNotEqual(done.returncode, 0)
            self.assertIn("config must be an existing regular file", done.stderr)
            self.assertTrue((shared / "gpt-6-sol.config.toml").is_file())
            self.assertTrue((target / "bin/codex-auto-review-shim").is_file())
            self.assertTrue((target / "shim-routes.json").is_file())


if __name__ == "__main__":
    unittest.main()
