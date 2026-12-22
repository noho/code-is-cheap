# Magnitude Claude tool search

Both `magnitude_claude` and `claude-agent-run --provider magnitude` default to `ENABLE_TOOL_SEARCH=false` when the variable is absent. The shared launch helper applies this to the child environment. This avoids the unsupported Anthropic `tool_reference` blocks seen on Magnitude 0.3.48. Preloading MCP tools can increase initial context use. The permission mode and effort are unchanged.

## Verification and review

- [DS Flash](../../reviews/code-review-20261222-142704.md) and [MiMo Flash](../../reviews/code-review-20261222-143523.md) independently reviewed `7105e07...3e0d7ff` in parallel. Both Claude runs exited 0 with no substantive findings. No fixes were required.
- All 19 default suites ran in isolated homes. Of 426 tests, 398 passed and 28 opt-in native or macOS sandbox tests skipped. The implementation and tests had matching fingerprints before and after the run.
- The controller staged the launchers in a temporary home and exercised Claude Code 2.1.346 in print mode with a loopback fixture and one synthetic MCP tool. Both entry points sent the tool definition directly and omitted ToolSearch and deferred tools by default. Setting the variable to `true` restored ToolSearch and deferred loading. Requests retained `max` effort. The fixture returned synthetic responses. No production inference or live deployment was performed.
- The reviewers flagged configuration precedence and empty values for verification. In the fixture, an explicit user settings file value took priority over the process environment. An explicitly exported empty string enabled search on this CLI version. Existing values are preserved deliberately. Unset the variable to use the launcher default. Sandbox and full-access variants share this environment construction and were not separately exercised with the native fixture.

## Deployment

After manual merge and authorization, run both scripts from the approved checkout to update the launcher helper and the copy installed alongside the Codex shim.

```bash
./scripts/sync-agent-tools.sh
./scripts/sync-codex-agent.sh
```

Open a fresh shell or run `source ~/.zshrc` for interactive launchers. Start a new Claude session. Installed runner callers on PATH need no shell reload.
