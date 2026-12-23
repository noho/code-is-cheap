# Business Astra tiers

[Draft PR #81](https://github.com/noho/code-is-cheap/pull/81) uses the existing GPT-6.3 Astra high, xhigh and max cards for `business`, `business-x` and `business-max`. The CLI and runners share the Business account home. The high app retains its original home and history. Each new app tier initializes a private login from Business and then maintains it independently. Changing or signing out of the CLI account does not update those copies.

## Review and disposition

Two independent Claude reviews ran in parallel against `66c05b8...13a6716`.

- [DS Flash](../../reviews/code-review-20261223-114021.md) found that sandbox staging and preflight could accept linked configuration that the launcher rejected. The controller confirmed the differences and accepted this finding and the English app path clarification. Astra fixed both in `4994e03`. The controller checked the rejection paths for linked directories and files and the test for initial sync without authentication. Sync owns model configuration only and leaves login files alone.
- [MiMo Flash](../../reviews/code-review-20261223-120433.md) flagged inconsistent treatment of zero-byte login files and a potential mismatch between the computed and launched desktop home. The controller accepted both. Astra fixed them in `178601b`. The controller reviewed the launch checks and the failure tests for a mismatched path, missing or empty files, and login recovery. Explicit login may bootstrap a missing file or repair an empty regular file. Normal launches stop before starting Codex. File checks do not authenticate the account or verify token validity.

## Verification

- The controller ran all 19 default unittest suites in temporary homes at `178601b`. Of 441 tests, 413 passed and 28 opt-in native or macOS kernel tests were skipped. The scripts and tests diff against main matched before and after the run. All six skills passed validation. The branch passed `git diff --check`.
- Codex CLI 0.180.0 sent `gpt-6.3-astra` with high, xhigh and max to the Business loopback endpoint for both fresh and resumed sessions. The `biz` alias sent high. The fixture used synthetic homes and simulated responses. It left model discovery unsupported and the CLI used its bundled catalog. Desktop tests captured launch arguments with synthetic credentials and a stubbed application launcher.
- No real Business account access, desktop sign-in or live deployment was tested. The deployment operator should confirm model availability for the account and check app logins after account changes.

## Deployment

After manual merge and authorization, run these commands from the approved checkout. Prepare the separate `~/.codex-agent/business/config.toml` first if it is missing. Sync skips Business when that file is absent.

```bash
./scripts/sync-skills.sh
./scripts/sync-agent-tools.sh
./scripts/sync-codex-agent.sh
```

Run `source ~/.zshrc` or start a new shell for interactive launchers. Use `business_codex login` for initial Business sign-in if needed. Reopen agent sessions to load skills or use `/skills reload` in Antigravity. Installed runners on PATH need no shell reload.
