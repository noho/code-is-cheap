# Sync repository skills to Antigravity (`agy`)

## Scope

- Branch `feat/sync-skills-agy` from `main` (`e07a267`).
- Add Antigravity's shared global skill directory (`$HOME/.gemini/config/skills`, used by Antigravity CLI `agy`, Antigravity App, and Antigravity IDE) to `scripts/sync-skills.sh`.
- Require `$HOME` to be set to an absolute path before mutating or syncing any target.
- Run `./scripts/validate-skills.sh` before mutating any target directory.
- Auto-create `$HOME/.gemini/config/skills` (`mkdir -p`) when missing and Antigravity is detected (`$HOME/.gemini/config` or `$HOME/.gemini/antigravity-cli` exists as a directory, or `type -P agy` resolves an executable regular file).
- Fail closed if `$HOME/.gemini/config/skills` already exists as a non-directory or dangling symlink (or if parent `$HOME/.gemini/config` blocks directory creation when Antigravity is detected).
- Skip `$HOME/.gemini/config/skills` without creating `$HOME/.gemini` when Antigravity is not detected.
- Keep `install.sh` free of a hard `agy` prerequisite (it already delegates to `scripts/sync-skills.sh`) and verify both `agy`-absent and `agy`-present install runs in `tests/test_install_endpoints.py`.
- Update `README.md`, `README.zh.md`, and `AGENTS.md` to document `~/.gemini/config/skills` syncing and Antigravity CLI `/skills reload`.
- Add isolated unit tests in `tests/test_sync_skills.py` covering all detection branches, `HOME` validation, obsolete skill cleanup, preservation of unrelated user skills, symlinks, non-directory fail-closed errors, validation-failure no-mutation guarantee, and spaces in `$HOME`.

## Non-goals

- Do not modify files under `skills/` or `scripts/backup/`.
- Do not modify or stage the three pre-existing untracked `docs/reviews/runner-handle-loss-20261023-*` files.
- Do not sync to the user's live `$HOME` before explicit deployment authorization.

## Verification

- `./scripts/validate-skills.sh`
- `python3 -m unittest discover -s tests`
- `git diff --check`
- Independent built-in subagent code review (`Model: "inherit"`) per user override of default review dispatch.
