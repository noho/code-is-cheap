"""Tests for scripts/sync-skills.sh, including Antigravity (~/.gemini/config/skills) sync."""

import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SYNC_SKILLS = ROOT / "scripts/sync-skills.sh"
EXPECTED_SKILLS = sorted(
    p.name for p in (ROOT / "skills").iterdir() if p.is_dir()
)
REQUIRED_TOOLS = ("bash", "env", "dirname", "basename", "mkdir", "rm", "rsync")


def find_yaml_python() -> str:
    candidates = [
        os.environ.get("SKILL_VALIDATOR_PYTHON"),
        os.environ.get("PYTHON"),
        sys.executable,
        str(Path.home() / ".local/share/code-is-cheap-installer/venv/bin/python"),
        "python3",
        "/opt/homebrew/bin/python3",
        "/usr/local/bin/python3",
    ]
    for candidate in candidates:
        if not candidate:
            continue
        resolved = shutil.which(candidate)
        if not resolved:
            continue
        probe = subprocess.run(
            [resolved, "-c", "import yaml"],
            capture_output=True,
            text=True,
        )
        if probe.returncode == 0:
            return resolved
    raise RuntimeError("No Python interpreter with PyYAML available for skill sync tests")


def create_minimal_tool_bin(directory: Path) -> Path:
    tool_bin = directory / "tool-bin"
    tool_bin.mkdir()
    for tool in REQUIRED_TOOLS:
        resolved = shutil.which(tool)
        if not resolved:
            raise RuntimeError(f"Required test dependency not found on PATH: {tool}")
        (tool_bin / tool).symlink_to(resolved)
    return tool_bin


def write_executable(path: Path, body: str = "#!/bin/sh\nexit 0\n") -> Path:
    path.write_text(body)
    path.chmod(0o755)
    return path


class SyncSkillsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.yaml_python = find_yaml_python()
        cls.tool_temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tool_temp.cleanup)
        cls.tool_bin = create_minimal_tool_bin(Path(cls.tool_temp.name))
        assert shutil.which("agy", path=str(cls.tool_bin)) is None

    def make_path(self, extra_bins: list[Path] | None = None) -> str:
        parts = [str(p) for p in (extra_bins or [])]
        parts.append(str(self.tool_bin))
        return os.pathsep.join(parts)

    def run_sync(
        self,
        home: Path | str | None,
        extra_bins: list[Path] | None = None,
        extra_env: dict[str, str] | None = None,
        cwd: Path | None = None,
    ):
        env = {
            "PATH": self.make_path(extra_bins),
            "SKILL_VALIDATOR_PYTHON": self.yaml_python,
            "PYTHONUTF8": "1",
        }
        if home is not None:
            env["HOME"] = str(home)
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            [str(self.tool_bin / "bash"), str(SYNC_SKILLS)],
            env=env,
            cwd=str(cwd) if cwd is not None else None,
            capture_output=True,
            text=True,
        )

    def assert_all_skills_synced(self, target: Path):
        for skill in EXPECTED_SKILLS:
            src_skill = ROOT / "skills" / skill / "SKILL.md"
            dst_skill = target / skill / "SKILL.md"
            self.assertTrue(dst_skill.is_file(), f"missing synced skill: {dst_skill}")
            self.assertEqual(dst_skill.read_bytes(), src_skill.read_bytes())
        advanced_src = ROOT / "skills/sub-agents/references/advanced.md"
        advanced_dst = target / "sub-agents/references/advanced.md"
        self.assertEqual(advanced_dst.read_bytes(), advanced_src.read_bytes())

    def test_rejects_unset_empty_and_relative_home(self):
        cases = (None, "", "-n", "rel/home", "host:dir")
        for bad_home in cases:
            with self.subTest(home=bad_home), tempfile.TemporaryDirectory() as temp:
                workdir = Path(temp) / "cwd"
                workdir.mkdir()
                extra_bin = Path(temp) / "bin"
                extra_bin.mkdir()
                write_executable(extra_bin / "agy")

                result = self.run_sync(bad_home, extra_bins=[extra_bin], cwd=workdir)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("HOME must be set to an absolute path", result.stderr)
                self.assertEqual(list(workdir.iterdir()), [])

    def test_skips_antigravity_when_not_installed_or_only_bare_gemini_dir(self):
        for create_bare_gemini in (False, True):
            with self.subTest(bare_gemini=create_bare_gemini), tempfile.TemporaryDirectory() as temp:
                home = Path(temp)
                (home / ".codex/skills").mkdir(parents=True)
                (home / ".claude/skills").mkdir(parents=True)
                if create_bare_gemini:
                    (home / ".gemini").mkdir()

                result = self.run_sync(home)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assert_all_skills_synced(home / ".codex/skills")
                self.assert_all_skills_synced(home / ".claude/skills")
                if create_bare_gemini:
                    self.assertFalse((home / ".gemini/config").exists())
                else:
                    self.assertFalse((home / ".gemini").exists())
                self.assertIn(f"Skipping missing target: {home / '.gemini/config/skills'}", result.stdout)

    def test_auto_creates_and_syncs_for_each_antigravity_signal(self):
        signals = (
            "gemini_config_dir",
            "antigravity_cli_dir",
            "agy_on_path",
            "agy_symlink_on_path",
        )
        for signal in signals:
            with self.subTest(signal=signal), tempfile.TemporaryDirectory() as temp:
                home = Path(temp) / "home"
                home.mkdir()
                extra_bins = None
                if signal == "gemini_config_dir":
                    (home / ".gemini/config").mkdir(parents=True)
                elif signal == "antigravity_cli_dir":
                    (home / ".gemini/antigravity-cli").mkdir(parents=True)
                elif signal == "agy_on_path":
                    extra_bin = Path(temp) / "bin"
                    extra_bin.mkdir()
                    write_executable(extra_bin / "agy")
                    extra_bins = [extra_bin]
                elif signal == "agy_symlink_on_path":
                    real_bin = Path(temp) / "real-bin"
                    real_bin.mkdir()
                    target_agy = write_executable(real_bin / "agy-real")
                    extra_bin = Path(temp) / "bin"
                    extra_bin.mkdir()
                    (extra_bin / "agy").symlink_to(target_agy)
                    extra_bins = [extra_bin]

                result = self.run_sync(home, extra_bins=extra_bins)
                self.assertEqual(result.returncode, 0, result.stderr)
                agy_skills = home / ".gemini/config/skills"
                self.assertTrue(agy_skills.is_dir())
                self.assert_all_skills_synced(agy_skills)
                self.assertFalse((home / ".codex").exists())
                self.assertFalse((home / ".claude").exists())

    def test_shadowed_non_executable_or_directory_followed_by_executable_agy_triggers(self):
        for shadow_kind in ("non_executable_file", "directory"):
            with self.subTest(shadow_kind=shadow_kind), tempfile.TemporaryDirectory() as temp:
                home = Path(temp) / "home"
                home.mkdir()
                first_bin = Path(temp) / "bin1"
                second_bin = Path(temp) / "bin2"
                first_bin.mkdir()
                second_bin.mkdir()
                if shadow_kind == "non_executable_file":
                    shadow = first_bin / "agy"
                    shadow.write_text("#!/bin/sh\nexit 0\n")
                    shadow.chmod(0o644)
                else:
                    (first_bin / "agy").mkdir()
                write_executable(second_bin / "agy")

                result = self.run_sync(home, extra_bins=[first_bin, second_bin])
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assert_all_skills_synced(home / ".gemini/config/skills")

    def test_preserves_user_skills_removes_obsolete_and_deletes_stale_files(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            agy_skills = home / ".gemini/config/skills"
            (agy_skills / "init-agents").mkdir(parents=True)
            (agy_skills / "init-agents/SKILL.md").write_text("obsolete\n")
            (agy_skills / "custom-user-skill").mkdir(parents=True)
            (agy_skills / "custom-user-skill/SKILL.md").write_text("keep me\n")
            (agy_skills / "sub-agents").mkdir(parents=True)
            (agy_skills / "sub-agents/stale.txt").write_text("remove me\n")

            result = self.run_sync(home)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assert_all_skills_synced(agy_skills)
            self.assertFalse((agy_skills / "init-agents").exists())
            self.assertFalse((agy_skills / "sub-agents/stale.txt").exists())
            self.assertEqual((agy_skills / "custom-user-skill/SKILL.md").read_text(), "keep me\n")

    def test_syncs_through_existing_antigravity_skills_directory_symlink(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            linked = home / "linked-skills"
            linked.mkdir()
            (home / ".gemini/config").mkdir(parents=True)
            agy_skills = home / ".gemini/config/skills"
            agy_skills.symlink_to(linked)

            result = self.run_sync(home)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(agy_skills.is_symlink())
            self.assert_all_skills_synced(linked)

    def test_fails_closed_when_antigravity_target_is_file_or_dangling_symlink(self):
        for kind in ("regular_file", "dangling_symlink"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as temp:
                home = Path(temp)
                codex_skills = home / ".codex/skills"
                (codex_skills / "init-agents").mkdir(parents=True)
                (codex_skills / "init-agents/SKILL.md").write_text("untouched\n")
                (home / ".gemini/config").mkdir(parents=True)
                agy_skills = home / ".gemini/config/skills"
                if kind == "regular_file":
                    agy_skills.write_text("not a directory\n")
                else:
                    agy_skills.symlink_to(home / "does-not-exist")

                result = self.run_sync(home)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("not a directory", result.stderr)
                # Fails before mutating any other target.
                self.assertTrue((codex_skills / "init-agents/SKILL.md").is_file())
                self.assertFalse((codex_skills / "sub-agents").exists())
                if kind == "regular_file":
                    self.assertEqual(agy_skills.read_text(), "not a directory\n")
                else:
                    self.assertTrue(agy_skills.is_symlink())

    def test_fails_closed_when_gemini_config_is_file_and_agy_detected(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp) / "home"
            (home / ".gemini").mkdir(parents=True)
            config_file = home / ".gemini/config"
            config_file.write_text("not a directory\n")
            extra_bin = Path(temp) / "bin"
            extra_bin.mkdir()
            write_executable(extra_bin / "agy")

            result = self.run_sync(home, extra_bins=[extra_bin])
            self.assertNotEqual(result.returncode, 0)
            self.assertTrue(
                re.search(r"Not a directory|File exists", result.stderr),
                f"unexpected stderr: {result.stderr!r}",
            )
            self.assertEqual(config_file.read_text(), "not a directory\n")

    def test_validation_failure_does_not_mutate_any_target_or_create_antigravity_dir(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp) / "home"
            codex_obsolete = home / ".codex/skills/init-agents"
            codex_obsolete.mkdir(parents=True)
            (codex_obsolete / "SKILL.md").write_text("untouched\n")
            extra_bin = Path(temp) / "bin"
            extra_bin.mkdir()
            write_executable(extra_bin / "agy")
            bad_validator = Path(temp) / "fail-validator.py"
            bad_validator.write_text("import sys\nsys.exit('forced validation failure')\n")

            result = self.run_sync(
                home,
                extra_bins=[extra_bin],
                extra_env={"SKILL_VALIDATOR": str(bad_validator)},
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("forced validation failure", result.stderr)
            self.assertFalse((home / ".gemini").exists())
            self.assertTrue((codex_obsolete / "SKILL.md").is_file())
            self.assertFalse((home / ".codex/skills/sub-agents").exists())

    def test_invalid_agy_entries_on_path_do_not_trigger(self):
        for kind in ("non_executable_file", "directory", "broken_symlink"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as temp:
                home = Path(temp) / "home"
                home.mkdir()
                extra_bin = Path(temp) / "bin"
                extra_bin.mkdir()
                fake = extra_bin / "agy"
                if kind == "non_executable_file":
                    fake.write_text("#!/bin/sh\nexit 0\n")
                    fake.chmod(0o644)
                elif kind == "directory":
                    fake.mkdir()
                else:
                    fake.symlink_to(Path(temp) / "missing-agy-target")

                result = self.run_sync(home, extra_bins=[extra_bin])
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertFalse((home / ".gemini").exists())

    def test_home_with_spaces_syncs_to_antigravity(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp) / "home with spaces"
            home.mkdir()
            extra_bin = Path(temp) / "bin with spaces"
            extra_bin.mkdir()
            write_executable(extra_bin / "agy")

            result = self.run_sync(home, extra_bins=[extra_bin])
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assert_all_skills_synced(home / ".gemini/config/skills")


if __name__ == "__main__":
    unittest.main()
