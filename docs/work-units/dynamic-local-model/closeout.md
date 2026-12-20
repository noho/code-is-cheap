# Dynamic local model selection

The local launchers now ask Magnitude for the model and its capabilities at startup. The provider stays `local_llama`. Existing sessions keep their launch settings. A bare `codex -p local` can only use a safe, explicit model ID installed at sync time. Use `local_codex` for discovery.

## Independent reviews

Both reviewers used the Claude runtime and examined `4a57384` against `c491da0`. Astra implemented the accepted fixes in `0c1ec69`.

- [DS Flash](../../reviews/code-review-20261221-004706.md) found omissions in backup, relocation, CA settings and the source lists. Both backup paths now include the module, and local sandbox checks require it for Magnitude. Desktop selection directories survive home relocation. The existing tar exclusions already skipped nested Chromium locks and version markers in a macOS fixture and were retained. Discovery curl preserves the three explicit CA path variables. Both READMEs list the new module.
- [MiMo Flash](../../reviews/code-review-20261221-011025.md) found that bare Codex sent the placeholder ID. The controller reproduced this on a loopback server. Offline sync now renders the explicitly configured ID in the card and catalog when safe. A repeat native request used that ID. With the same stale default, the launchers used the new model from the server.

## Verification

- Ran all 19 test modules against the post-review source in isolated homes. Of 402 tests, 374 passed and 28 opt-in native or macOS sandbox tests were skipped. The source fingerprint matched before and after. Whitespace checks passed.
- On a loopback fixture the real Codex and Claude clients followed model changes and selected `max` or `medium` according to metadata. With reasoning disabled, Claude omitted thinking and effort and Codex neutralized an inherited high effort with `none`. Desktop tests covered composition without opening the GUI.
- An isolated installation used the actual Magnitude service and retained a stale default. The CLI reported `Unloaded`, `Loading` and `Ready` during the check. Nano MXFP4 was selected with 1,048,576 context tokens, a 917,504 compaction threshold and `max`. Both runners returned exactly `PONG`. The server reported MTP on both requests. The two weight shards and vision projector matched the publisher's SHA-256 digests. Image inference and a multi-model hardware switch were outside this check.
- The separately requested model replacement changed the two private local model IDs. Both previously installed runners also returned `PONG`. The older Codex installation used fallback model metadata, and Claude Code reported an unfamiliar third-party ID. The new Codex catalog resolved the metadata warning in the staged run. The initial inventory error cleared after restarting Magnitude. A further restart confirmed the installation persisted. The service was stopped after verification.

## Deployment after manual merge and authorization

From the checkout containing the approved changes, sync the launchers and profiles together.

```bash
./scripts/sync-agent-tools.sh
./scripts/sync-codex-agent.sh
source ~/.zshrc
```

A new shell also reloads the launchers. No skills sync is needed. Start Magnitude with `~/.magnitude/bin/magnitude serve` and open fresh sessions. For later switches, load one model in Magnitude and invoke the launcher again. When several models are idle, set an exact private default or load the desired model first. Verify both installed runners after deployment.
