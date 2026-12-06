# Independent Review & Adjudication — `feat/sync-skills-agy`

Reviewed on 2026-12-06 by two independent built-in Antigravity `research` subagents (`Model: inherit`, per explicit user instruction taking precedence over default external runner review routes in `AGENTS.md`).

## Initial Reviews

1. **Correctness & Edge-Case Reviewer** — Verdict: `PASS WITH MINOR NOTES`
   - Finding 1 [Low]: `scripts/sync-skills.sh` did not reject empty or relative `HOME` values upfront (`HOME=""` resolves to `/.gemini/config/skills`; relative `HOME="-n"` / `HOME="host:dir"` mutates cwd or trips `openrsync`).
   - Verified: Bash 3.2 `type -P agy` + `-f && -x` handling, filesystem/symlink/non-directory fail-closed paths, validation-before-mutation ordering, `install.sh` interaction, and `rsync` safety.
2. **Tests & Docs Parity Reviewer** — Verdict: `CHANGES REQUESTED`
   - Finding 1 [Medium]: `tests/test_sync_skills.py` hardcoded `PATH=/usr/bin:/bin` and only checked `shutil.which("agy") is None` when `extra_bin is None`.
   - Finding 2 [Medium]: `InstallTests` in `tests/test_install_endpoints.py` leaked host `PATH` (including host `agy`) into `install.sh`, leaving `agy`-absent vs `agy`-present install paths untested deterministically.
   - Finding 3 [Low]: Negative tests for validation failure and `gemini/config` being a file did not assert stderr diagnostics or untouched sibling targets.
   - Finding 4 [Low]: `find_yaml_python()` omitted `PYTHON` and used `os.access` instead of `shutil.which`.
   - Finding 5 [Low]: Missing subtests for shadowed non-executable/directory before executable `agy`, valid/broken `agy` symlinks, bare `~/.gemini` dir without `config/` or `antigravity-cli/`, and untouched sibling targets on fail-closed `$agy_target`.
   - Verified: `README.md`, `README.zh.md`, and `AGENTS.md` have no parity defects.

## Adjudication & Fixes Applied

All 6 findings were accepted and fixed in the same slice:

- Added upfront `if [[ "${HOME:-}" != /* ]]` guard in `scripts/sync-skills.sh` before validation or any mutation.
- Refactored `tests/test_sync_skills.py` to build a synthetic `tool_bin` via `shutil.which`, set `PYTHONUTF8=1`, resolve `SKILL_VALIDATOR_PYTHON`/`PYTHON` via `shutil.which`, strengthen stderr/no-mutation assertions, and add all missing edge-case tests (`11/11` passing).
- Hardened `InstallTests` in `tests/test_install_endpoints.py` to filter host `~/.local/bin` and any host `PATH` entry containing `agy`, asserting no `.gemini` after initial install and synced `.gemini/config/skills/sub-agents/SKILL.md` after placing executable `home/.local/bin/agy` before reinstall (`38/38` passing).
- Aligned `docs/work-units/sync-skills-agy/plan.md`.

## Re-Review Verdicts

- **Correctness & Edge-Case Reviewer**: `PASS` — no remaining material findings.
- **Tests & Docs Parity Reviewer**: `PASS` — no remaining material findings.

## Residual Risks (Non-Blocking)

- Manually symlinked managed skill directories inside `~/.gemini/config/skills/<managed-skill>` follow existing `rsync -a --delete` symlink-traversal semantics (same as `~/.codex/skills` and `~/.claude/skills`).
- Obsolete skill cleanup checks `[[ -d "$obsolete_path" ]]`, leaving dangling symlinks named `init-agents` untouched across all targets (pre-existing behavior).
- An unlaunched `agy` installed outside `PATH` (when neither `~/.gemini/config` nor `~/.gemini/antigravity-cli` exists) is skipped by standalone `./scripts/sync-skills.sh` as documented (`install.sh` prepends `$HOME/.local/bin` to `PATH`).
