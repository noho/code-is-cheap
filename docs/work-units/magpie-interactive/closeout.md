# Interactive Magpie launchers

## Decisions

- `magpie_claude`, `magpie_codex` and `magpie_codex_app` use a running local Magpie gateway. Magpie manages its own upstream accounts. These entry points leave direct providers, the shim, runner allowlists and skills unchanged.
- The CLI and the App each use one stable home across Magpie models. Their histories remain separate. Codex rejects a change of provider on resume. Codex handles native `resume` and `/model` with the gateway's native catalog. The launcher does not migrate sessions across providers or edit history.
- A shared Codex config can supply a non-Magpie default even on resume. Launch with the requested model, then `MAGPIE_MODEL`, then the gateway preference. To continue on a specific model, pass `-m`. The launcher accepts model, effort and UI preferences that Codex writes back to its card.
- Remove the interactive `--resume` aliases and standalone history repair tool. The native `resume` subcommand and runner `--resume` remain available. Sync retires only an exact, independent copy of the old managed file.

## Controller verification

- All 19 default test files passed in disposable homes. Of 467 tests, 438 passed and 29 were skipped. All 15 Magpie tests passed. Source and test fingerprints were identical before and after the run. Nine separately enabled native guardian tests also passed on `da24069`.
- With local Magpie metadata and synthetic inference, Codex CLI 0.180.0 showed the gateway's picker and reasoning levels. Selecting another model with `/model` sent the previous user and assistant text on the new model. A separate native resume retained the thread ID, and interactive resume used both the gateway default and an explicit model. Relaunch succeeded after Codex saved its card preferences.
- Claude Code 2.1.357 reached a synthetic Anthropic endpoint with the default and explicit models. The pre-fix probe exposed stale synthetic settings headers. The final run used the local public marker and sent none of the synthetic key, saved token or custom header. Claude may report an estimated context window for unfamiliar models.
- Two App launches composed the requested models in the same isolated application home. The test captured the macOS open command without starting a graphical session.
- Temporary upgrades using the actual legacy file from `0499147` retired the unmodified copy. Modified files, symlinks and hardlinks survived two syncs. A clean install left no repair tool.
- No live deployment or provider inference was part of these launcher probes. Real upstream support for history, reasoning and tools varies by model.

## Review

Astra planned, implemented and fixed the changes. Business reported workspace credit exhaustion before it could review. DS Flash replaced that reviewer under the repository fallback rule while Kimi Flash continued independently.

Both reports describe `0499147...da24069`. I accepted all six findings and checked the corrections in `1569f66`.

[DS Flash](../../reviews/code-review-20261226-121043.md)

1. Exclude the retired tool when extracting old archives. Restoring a synthetic pre-change backup on macOS with bsdtar left the destination absent, modified or linked as appropriate. GNU tar was unavailable for a separate run.
2. Remove inherited CLI reasoning defaults only during initial App setup. The relaunch test preserves App effort and unrelated preferences while updating the chosen model and clearing stale catalog overrides.
3. Validate the complete managed Magpie provider before discovery in both Codex launchers. The tests include protocol, header and authentication mismatches.
4. Enforce API support for launcher-controlled selection, including hidden models. Codex owns validation of its explicit `-m` and `--model` values and aliases.

[Kimi Flash](../../reviews/code-review-20261226-122313.md)

1. Keep loopback requests off HTTP proxies in both CLI environments, the Claude settings overlay and the App launch arguments. Both native CLIs reached the synthetic gateway with unusable HTTP and ALL proxies. Tests also cover pre-existing exemptions, including a standalone wildcard.
2. Override the top-level Claude `apiKeyHelper` for this launch. With helpers in either user or trusted project settings, 18 new, resumed and continued invocations left the helper unused. A separate two-turn test for each mode also sent only the public marker on both requests.

The installed Magpie returned 23 Claude models and `has_more=false`, including with `limit=1`. The launcher reads a single list. Revisit pagination if Magpie begins splitting it. Use `-m` or `--model` to select a model since the injected launch default takes precedence over `-c model=...`.

## Deployment after merge

With user authorization, run both commands from a checkout containing the merged changes.

```bash
./scripts/sync-agent-tools.sh
./scripts/sync-codex-agent.sh
```

Run `source ~/.zshrc` in existing interactive shells or open a new shell. Start Magpie before using the launchers. No skill sync is needed.
