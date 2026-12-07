# `agy-agent-run` subagent runner closeout

[Draft PR #74](https://github.com/noho/code-is-cheap/pull/74) adds `agy-agent-run` and `*_agy` launchers so orchestrators (Codex CLI, Claude Code, or Antigravity CLI) can dispatch Antigravity (`agy`) models—including Gemini 4 Neon via the user's local Ultra/Pro subscription—under the repository's unified `pre-exec-error-v1` and schema-v2 subagent contract.

## What changed

- `scripts/agy-agent-run`: added non-interactive Antigravity runner supporting `--provider <neon|neon-x|carbon|hydrogen|hydrogen-x>` (plus full slug aliases), `--cwd`, prompt inputs (`--prompt`, `--prompt-file`, positional, stdin), `--output-format`, `--output`, `--stderr`, `--detail`, `--artifact`, `--canary-file`/`--canary-expected`, `--mode`, `--sandbox`, `--full-access`, `--print-timeout`, `--resume`, `--resume-last`, `--persist`/`--no-persist`, `--list-providers`, and `-- <agy flags>`. Passes prompts via `--print=<prompt>` ahead of passthrough flags, rejects empty `--resume`, enforces order-independent `--no-persist` conflict checks, and normalizes single/double-dash Go stdlib flags to reject prompt/input hijacking flags and leading positional/bare `--` passthrough.
- `scripts/agent-tools.zsh`: added `_agy_agent_title`, `_agy_agent_model`, `_agy_agent_launch`, and interactive/runner functions `neon_agy`, `neon-x_agy`, `carbon_agy`, `hydrogen_agy`, and `hydrogen-x_agy` with credential env scrubbing, `--title` (`AgyAgent-*`), `--full-access` (`--dangerously-skip-permissions`, Go `ParseBool`-aware `--sandbox` falsy passthrough and single/double-dash conflict rejection), and `pre-exec-error-v1` via `agent-endpoint.py --exec-native -- agy ...`.
- `scripts/agent-run-result.py`: extended `--runtime` with `agy` to parse `agy --output-format stream-json` NDJSON (`init`, `step_update`, `result`, `error`/`warning`) into schema-v2 reports (`final_answer` from unique `result.response`, `session_id` from consistent `conversation_id`, `terminal` from `result.status`, `usage`, `runtime_metrics` `duration_seconds`/`num_turns`, tool `ACTIVE`/`DONE` tracking, tool errors, bare `error`/`warning` fallback diagnostics, canary and artifact checks).
- `scripts/sub-agent-preflight`: extended `--runtime` to accept `agy` (emitting `--output-format stream-json`, omitting `--instance`/`--last-message`, and failing closed on `--deny-list`).
- `scripts/sync-agent-tools.sh`: installs `scripts/agy-agent-run` to `~/.local/bin/agy-agent-run` (mode `755`).
- `skills/sub-agents/SKILL.md`, `skills/sub-agents/references/advanced.md`, `README.md`, `README.zh.md`: documented `agy-agent-run`, `*_agy` launchers, schema-v2 mapping, `-- --disable-slash-commands`, optional `agy` prerequisite, and Codex/Claude-only scope of `agent-sandbox --deny-list`.
- `tests/test_agy_agent_run.py`: added 15 unit and boundary tests covering runner, launchers, collector, preflight, and `sync-agent-tools.sh`.

## Verification and review

- `./scripts/validate-skills.sh`: passed (all 6 skills valid).
- `python3 -m unittest discover -s tests -p 'test_agy_agent_run.py' -v`: 15/15 passed.
- `python3 -m unittest discover -s tests -p 'test_agent_run_results.py'`: 26/26 passed.
- `python3 -m unittest discover -s tests -p 'test_sub_agent_preflight.py'`: 14/14 passed.
- `python3 -m unittest discover -s tests -p 'test_install_endpoints.py'`: 38/38 passed.
- `zsh -n scripts/agy-agent-run`, `zsh -n scripts/agent-tools.zsh`, `bash -n scripts/sub-agent-preflight`, `git diff --check`: all clean.
- Bounded live smoke probes using repository `scripts/agy-agent-run --provider neon` + `scripts/agent-tools.zsh` (no live `$HOME` sync performed):
  - Standard prompt (`AGY_SMOKE_OK`): exit `0`, `terminal="SUCCESS"`, `final_answer="AGY_SMOKE_OK\n"`, `session_id="aa21a3db-368a-4a7f-93ab-09caf3cd08a6"`, `diagnostics=[]`, real `usage` and `runtime_metrics` captured.
  - Leading-slash prompt with `-- --disable-slash-commands` (`LITERAL_SLASH_OK`): exit `0`, `terminal="SUCCESS"`, `final_answer="LITERAL_SLASH_OK\n"`, `diagnostics=[]`.
- Parallel independent `$deepreview` and focused re-reviews via `claude-agent-run`:
  - `ds-flash`: [initial review](../../reviews/code-review-20261206-191213.md) → [re-review PASS](../../reviews/code-review-20261206-194724.md). Finding 1 (default `--disable-slash-commands`) was rejected by controller decision to preserve `/deepreview`/`/planreview` skill invocation parity with `claude-agent-run` and documented with `-- --disable-slash-commands`; Findings 2–4 were accepted and fixed.
  - `mimo-flash`: [initial review](../../reviews/code-review-20261206-193340.md) → [re-review](../../reviews/code-review-20261206-195652.md) → [closing re-review PASS](../../reviews/code-review-20261206-200848.md). All initial findings and both single-dash Go stdlib flag findings were accepted, fixed, and verified closed.
- Verified Draft PR #74 identity (`base=main` `f94f51ef26199845b693b300e94ac272079cfc4b`, `head=feat/agy-agent-run` `bc4177575241ac8e76e844b610187573fd8fce15`, `isDraft=true`, `state=OPEN`). The subsequent commit adds only this closeout record.

## Residual risks

- **Slash-command expansion default**: prompts starting with `/` trigger Antigravity slash commands/skills by default (matching `claude-agent-run` parity); callers sending literal `/...` text must pass `-- --disable-slash-commands` (owner: caller).
- **Non-DONE `step_update.state` vocabulary**: real `agy` smoke probes observed `ACTIVE` and `DONE`; if future `agy` tool steps terminate with another state (e.g. `ERROR`), the collector records `tool_info.error` and a pending-tool diagnostic without altering the native exit code (owner: repository maintainer).
- **Shape-based passthrough / launcher conflict scanning**: triple-dash forms (`---print`) fail closed in Go's `flag` parser as unknown flags rather than silently overriding prompts; value-bearing options taking `--` or `--sandbox` as a literal value remain a caller-trusted passthrough boundary (owner: repository maintainer).
- **`agent-sandbox --deny-list` not supported for `agy`**: explicitly rejected by `sub-agent-preflight` and `agent-sandbox` (deferred to a separate work unit if ever needed; owner: repository maintainer).

## Live sync after merge

PR #74 is merged manually by the user. After merge and explicit deployment authorization, run the applicable sync scripts from the approved repository checkout:

```bash
./scripts/sync-skills.sh
./scripts/sync-agent-tools.sh
```

`./scripts/sync-codex-agent.sh` is not needed for this change. After syncing, run `source ~/.zshrc` (or open a new shell) to load the `*_agy` interactive launchers, and reopen Agent sessions (or run `/skills reload` in Antigravity CLI) to load the updated `sub-agents` skill. Runner callers already finding `~/.local/bin` on `PATH` do not need to source `~/.zshrc`. No live deployment was performed in this work unit.
