# Add `agy-agent-run` subagent runner for Antigravity CLI (`agy`)

## Scope

- Branch `feat/agy-agent-run` from `main` (`f94f51e`).
- Add Antigravity CLI (`agy`) launcher functions in `scripts/agent-tools.zsh`:
  - `neon_agy` (`gemini-4-neon-high`)
  - `neon-x_agy` (`gemini-4-neon-xhigh`)
  - `carbon_agy` (`gemini-4-carbon-high`)
  - `hydrogen_agy` (`gemini-4-hydrogen-high`)
  - `hydrogen-x_agy` (`gemini-4-hydrogen-xhigh`)
  - Implements credential env scrubbing, optional `--title` tmux pane naming (`AgyAgent-*`), `--full-access` (`--dangerously-skip-permissions`, conflicting with `--mode` and truthy `--sandbox`), and `pre-exec-error-v1` via `agent-endpoint.py --exec-native -- agy ...`.
- Add `scripts/agy-agent-run` implementing the unified runner CLI and schema v2 / `pre-exec-error-v1` contract (`--provider`, `--cwd`, `--prompt`/`--prompt-file`/positional/stdin, `--output-format`, `--output`, `--stderr`, `--detail`, `--artifact`, `--canary-file`/`--canary-expected`, `--mode`, `--sandbox`, `--full-access`, `--print-timeout`, `--resume`, `--resume-last`, `--persist`/`--no-persist`, `--list-providers`, `-- <agy args>`). Passes prompts via `--print=<prompt>` ahead of passthrough flags (rejecting leading positional subcommands and prompt/input hijacking flags), keeping slash command / skill expansion enabled by default (with `-- --disable-slash-commands` available for literal `/...` prompts).
- Extend `scripts/agent-run-result.py` to support `--runtime agy`, parsing `agy --output-format stream-json` NDJSON (`init`, `step_update`, `result`, `error`/`warning`) into schema v2 reports (`final_answer` from unique `result.response`, `session_id` from consistent `conversation_id`, `terminal` from `result.status`, `usage`, `runtime_metrics` `duration_seconds`/`num_turns`, tool `ACTIVE`/`DONE` tracking, tool errors, canary and artifact checks).
- Extend `scripts/sub-agent-preflight` to support `--runtime agy` and fail closed when `--deny-list` is requested with `agy`.
- Install `scripts/agy-agent-run` via `scripts/sync-agent-tools.sh`.
- Update `skills/sub-agents/SKILL.md`, `skills/sub-agents/references/advanced.md`, `README.md`, and `README.zh.md`.
- Add automated unit and boundary tests in `tests/test_agy_agent_run.py` (covering runner, launchers, collector, preflight, and `sync-agent-tools.sh`), and run regression checks against existing suites (`tests/test_agent_run_results.py`, `tests/test_sub_agent_preflight.py`, `tests/test_install_endpoints.py`).
- Run one bounded live smoke probe via `agy-agent-run --provider neon` to confirm real `agy` `stream-json` parsing before parallel independent reviews (`mimo-flash` and `ds-flash`).

## Non-goals

- Do not add `agy` support to `scripts/agent-sandbox` (macOS Seatbelt deny-list remains Codex/Claude only).
- Do not make `agy` a prerequisite of `install.sh`.
- Do not invent an ephemeral/no-persistence flag that `agy` does not support (`agy` starts a fresh conversation for each new run; `--no-persist` is accepted for CLI parity and documented honestly).
- Do not modify `scripts/backup/` or the three pre-existing untracked `docs/reviews/runner-handle-loss-20261023-*` files.
- Do not sync to live `$HOME` before explicit deployment authorization.
