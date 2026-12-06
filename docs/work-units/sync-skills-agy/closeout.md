# Antigravity (`agy`) skill sync closeout

[Draft PR #73](https://github.com/noho/code-is-cheap/pull/73) extends `scripts/sync-skills.sh` so repository skills under `skills/*` also sync to Antigravity's shared global skill directory (`~/.gemini/config/skills`, used by Antigravity CLI `agy`, Antigravity App, and Antigravity IDE).

## What changed

- `scripts/sync-skills.sh`: added `$HOME/.gemini/config/skills` as a sync target, added an upfront absolute-path guard for `$HOME`, and auto-creates `$HOME/.gemini/config/skills` after skill validation when Antigravity is detected (`$HOME/.gemini/config`, `$HOME/.gemini/antigravity-cli`, or an executable `agy` resolved via `type -P agy`). Fails closed if `$HOME/.gemini/config/skills` exists as a non-directory or dangling symlink, and skips cleanly without creating `$HOME/.gemini` when Antigravity is absent.
- `tests/test_sync_skills.py`: added 11 isolated tests using a synthetic `tool_bin` `PATH`, covering all Antigravity detection signals, `HOME` validation, obsolete skill removal, preservation of unrelated user skills, symlinked targets, fail-closed errors, validation-before-mutation guarantees, and spaces in `$HOME`.
- `tests/test_install_endpoints.py`: filtered host `agy` out of `InstallTests` `PATH` to deterministically verify `install.sh` creates no `~/.gemini` when `agy` is absent and syncs `~/.gemini/config/skills` when executable `~/.local/bin/agy` is present.
- `README.md`, `README.zh.md`, `AGENTS.md`: updated skill sync target and Antigravity CLI `/skills reload` guidance.
- `docs/work-units/sync-skills-agy/plan.md`, `docs/work-units/sync-skills-agy/reviews.md`: recorded scope, review findings, adjudication, and re-review verdicts.

## Verification and review

- `./scripts/validate-skills.sh`: passed (all 6 skills valid).
- `python3 -m unittest discover -s tests -p 'test_sync_skills.py' -v`: 11/11 passed.
- `python3 -m unittest discover -s tests -p 'test_install_endpoints.py'`: 38/38 passed.
- `git diff --check`: clean.
- Two independent built-in Antigravity `research` subagent reviews (`Model: inherit`, per explicit user instruction overriding default external runner review routes) ran in parallel. All 6 initial findings were accepted and fixed; both focused re-reviews returned `PASS` with no remaining material findings ([reviews.md](./reviews.md)).
- Verified draft PR #73 identity (`base=main` `e07a267a50fb2ee08e7413c54cf8f5dd5e69b4fd`, `head=feat/sync-skills-agy` `d44d214dc9a7619192fac49f9c7cc9640f07b5d1`, `isDraft=true`, `state=OPEN`). The subsequent commit adds only this closeout record.

## Residual risks

- Manually symlinked managed skill directories inside `~/.gemini/config/skills/<managed-skill>` follow existing `rsync -a --delete` traversal semantics (same as `~/.codex/skills` and `~/.claude/skills`; owner: repository maintainer).
- Obsolete skill cleanup checks `[[ -d "$obsolete_path" ]]`, leaving dangling symlinks named `init-agents` untouched across all targets (pre-existing behavior; owner: repository maintainer).
- An unlaunched `agy` installed outside `PATH` (with neither `~/.gemini/config` nor `~/.gemini/antigravity-cli` present) is skipped by standalone `./scripts/sync-skills.sh` until `agy` is on `PATH` or initialized (`install.sh` prepends `$HOME/.local/bin` to `PATH`; owner: user environment).

## Live sync after merge

PR #73 is merged manually by the user. After merge and explicit deployment authorization, run the applicable sync script from the approved repository checkout:

```bash
./scripts/sync-skills.sh
```

`./scripts/sync-agent-tools.sh` and `./scripts/sync-codex-agent.sh` are not needed for this change. After syncing, run `/skills reload` in Antigravity CLI (or reopen Agent sessions) to load the synced skills. No live deployment was performed in this work unit.
