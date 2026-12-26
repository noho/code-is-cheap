# Codex Flash auto-review closeout

## Scope

The shim resolves the reviewer for managed Codex guardian requests from the same effective endpoint snapshot as the session model. MiMo, GLM, Qwen, HY, MiniMax and Kimi use their Flash sibling's Codex model only when the raw Codex base URLs match exactly. The selected provider still supplies the URL, credentials and transport settings. The Codex catalog, approval policy and ordinary session routing are unchanged. Claude shares the lookup and keeps its existing behavior.

## Review

Astra planned and implemented the change. Independent Codex reviews covered `f0485e9...a6b6c7f`. Business stopped with a workspace credit exhaustion error before completing its report. DS Flash took that review slot while Kimi Flash continued independently under the repository's fallback rule.

- [Kimi Flash](../../reviews/code-review-20261226-101814.md) found no material issues.
- [DS Flash](../../reviews/code-review-20261226-101649.md) found no material issues.

I checked both reports against the implementation and the independent native probes below. There are no unresolved findings. The probes cover the shared-URL denial and error cases beyond the committed MiMo approval fixture.

## Verification

- The default suite ran 461 tests across 19 files with isolated homes. 432 passed and 29 skipped. Source and test fingerprints matched before and after the run. Using the physical `/private/tmp` path avoided a symlink guard in the Business tests.
- The opt-in official catalog suite passed 16 of 17 cases, including all nine guardian cases. The macOS kernel boundary case requires a separate opt-in and was skipped. This run used temporary homes outside the enclosing sandbox after nested sandbox denials in the file tests. Counts overlap the default suite.
- A separate Codex CLI 0.180.0 loopback probe checked all six shared-URL pairs, a trailing-slash difference, a different URL and an upstream HTTP 400. It checked the main model before and after review, the guardian model, selected key, request path, reasoning settings and response format. The rejected review did not execute the action or switch models.
- These tests used synthetic upstreams. Each real gateway must allow the selected key to use the configured Flash model and support the provider's review format. An upstream rejection propagates without switching models.

## Deployment after merge

No live installation or private endpoint settings were changed. After user authorization, run both commands from a checkout containing the merged change.

```bash
./scripts/sync-agent-tools.sh
./scripts/sync-codex-agent.sh
```

The second command restarts a loaded shim service. Restart the shim separately if it was launched manually. Reload interactive functions with `source ~/.zshrc` or open a new shell. Installed runners on `PATH` need no shell reload.
