# Magpie Claude model discovery

## Behavior

Only `magpie_claude` sets `CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY` by default. The launch environment and the process-local Claude settings both receive `1`, or `0` when the caller specifies exactly `0`. This preserves the existing startup model selection. Claude owns menu discovery and search. No global settings, other providers, runners or Codex configuration changed.

## Verification

- All 19 default suites passed on `163a01e`. Of 469 tests, 440 passed and 29 were skipped. File fingerprints matched before and after the run.
- Staged `sync-agent-tools.sh` in a disposable home and compared the installed helper to the tracked file. Tested the native Claude Code 2.1.358 terminal with an isolated home and a loopback relay to the installed Magpie. The relay observed only the test session.
- With no discovery variable, the launcher read `/v1/models` and Claude requested `/v1/models?limit=1000`. Searching for Kimi showed K3.2 Flash and K3.1 Pro. Choosing K3.2 Flash for the current session sent the gateway alias from the discovery response. The streamed request returned HTTP 200 and `PONG`.
- With `CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY=0`, startup selection still queried the model list. The native discovery request and gateway picker entries were absent. Both the default and opt-out were also verified against conflicting values in a temporary Claude settings file.
- Menu behavior depends on the Claude Code version and the gateway's advertised models. These probes did not replace the installed launcher.

## Review

Astra planned and implemented the change. [Business](../../reviews/code-review-20261226-132407.md) and [Kimi Flash](../../reviews/code-review-20261226-132516.md) reviewed `d617e60...163a01e` independently. I checked both reports against the diff and found no material issues.

## Deployment

After merge and user authorization, run this command from the merged checkout.

```bash
./scripts/sync-agent-tools.sh
```

Run `source ~/.zshrc` or open a new shell. Start a new `magpie_claude` session. No Codex service or skills sync is needed.
