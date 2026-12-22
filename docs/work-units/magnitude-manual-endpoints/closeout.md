# Magnitude manual endpoints

The change replaces the former local provider with `magnitude`. A server operator starts and stops Magnitude. Clients use the configured HTTP(S) endpoints for discovery and inference. No other inference server was added.

## Review and decisions

Both Claude reviewers independently reviewed `56a682b...ca5571a` in parallel. Neither found a blocking defect.

- [DS Flash](../../reviews/code-review-20261222-103043.md) completed with exit 0. The catalog source README still used the old name. The correction is in `159b9f1`.
- [MiMo Flash](../../reviews/code-review-20261222-105338.md) delivered its report and conclusion. Claude marked the run as an error and exited 1 after auto mode declined a shell experiment with partially defined old functions. The controller verified the pinned diff hash and independently loaded the actual launcher file in clean zsh with partial and complete legacy function sets. The old functions disappeared and the new functions loaded. The trailing slash concern was addressed for Magnitude Claude in `159b9f1`.
- The controller reproduced HTTP 421 from a hostname rejected by Magnitude. Both runtimes now suggest the server IP or checking the trusted host list. Focused review of the follow-up diff confirmed the error excludes response content and the slash normalization preserves other Claude providers.
- Keep the documented HTTP and proxy caveat. Direct Codex needs a keyless endpoint. Use a trusted network, verified HTTPS or a trusted tunnel. No server settings changed.

## Verification

- All 19 default Python suites ran in isolated homes on the final implementation. Of 425 tests, 397 passed and 28 opt-in native or kernel tests skipped. File fingerprints matched before and after. Shell syntax and Git whitespace checks passed.
- An initial parallel run exposed a timing-sensitive fixture. The two timeout cases now exercise two complete polls using a fixture clock and check the reason and absence of a client launch. Twelve parallel repetitions passed.
- An isolated upgrade from the base preserved private JSON and archived the old managed card byte for byte. Old settings were ignored. Both provider lists, launcher reload and offline sync worked. All three launchers refused an unavailable endpoint with manual startup guidance.
- Native Codex and Claude runners returned `PONG` from Nano MXFP4 over loopback and the host's LAN IP from isolated client homes without a Magnitude installation. The final LAN run included a trailing slash on the Claude URL. Claude emitted a third-party model recognition warning and returned success. Codex selected context 1048576 and effort `max`. Both sandbox setup checks passed.
- Actual curl against a loopback fixture verified 302 rejection, 401/403 diagnostics and 503 recovery. Both discovery paths produced the expected diagnostic for a real 421. The real desktop GUI, a second physical computer, remote firewall rules and end-to-end TLS were not exercised.

## Deployment after manual merge

Live deployment requires authorization. Use the approved checkout on each client. Configure the two full URLs under `override.magnitude` in the private endpoints file when using another machine, following the bilingual README example. Existing `local` entries stay inert.

```bash
./scripts/sync-skills.sh
./scripts/sync-agent-tools.sh
./scripts/sync-codex-agent.sh
source ~/.zshrc
```

A fresh shell also loads the launchers. Reopen agent sessions or use `/skills reload` in Antigravity. Runners already on PATH need no reload. After changing the Codex URL, repeat the Codex sync and reopen its desktop instance. Use `magnitude_claude`, `magnitude_codex`, `magnitude_codex_app` or either runner with `--provider magnitude`.
