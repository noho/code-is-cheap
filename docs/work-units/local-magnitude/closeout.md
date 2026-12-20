# Magnitude local runner rollout

## Result

Both local clients use Mistral 5 Flash 422B IQ3 through Magnitude with `max` reasoning, 262144 context tokens and a 229376 auto-compaction threshold. The clients choose output budgets. The launcher names, direct connection, saved-thread provider ID and security defaults are unchanged. The Codex runner no longer prints a helper path before its JSONL events.

The user changed the repository workflow during implementation. Sol planned and implemented the initial change. Astra took over subsequent work, including the instructions and documentation updates. Planning, implementation and accepted fixes now use `gpt-6-astra` through Codex. Both independent reviewer routes remain unchanged.

## Evidence

- At `90a0a9c`, the two Claude reviewers independently examined the branch against `f4e86d0`. The [DS review](../../reviews/code-review-20261220-232746.md) identified the missing executable bit on the staged desktop helper. Accepted and fixed. Its health-path question is resolved in both READMEs. The [MiMo review](../../reviews/code-review-20261220-234621.md) found no additional blockers. The clean-PATH failure was reproducible even though MiMo’s environment passed the test. Both reviewers encountered sandbox restrictions on other suites. The controller’s clean run below covers those cases.
- The controller compared the post-review edits with that snapshot. The isolated desktop fixture installs its composer with mode 0755 and verifies PATH resolution. Both READMEs document the exact health matching, 256K command, migration and output behavior. The two provider substitutions in AGENTS.md leave all other workflow instructions unchanged.
- The controller ran `python3 -B -m unittest discover -s tests -p <suite-file>` for each of 19 test files in an isolated Git checkout with temporary homes and a clean PATH. 357 passed and 28 opt-in tests were skipped. Logs and input fingerprints are in `/private/tmp/local-magnitude.uTFDr7yz/stable/`. The verified SHA-256 over scripts, tests, configuration and READMEs was `f138420b97aed499a21101f5a0353db943b7e77a1573201a413cdd4be3c385bd` before and after testing and on the integrated branch. A preliminary run exposed the fixture permission bug. A separate archive without Git metadata triggered the runner’s expected non-repository diagnostic. Both cases passed in the final checkout.
- Native Codex 0.179.0 and Claude Code 2.1.346 sent the full model ID and `max` to loopback test endpoints. Codex omitted `max_output_tokens`. Claude supplied its own `max_tokens` of 32000. The launcher set no output limit. See `/private/tmp/local-magnitude.uTFDr7yz/verified/wire.jsonl`.
- Temporary installations of both runners returned `PONG` from the real Magnitude service with no tool calls. The Claude probe preceded the final health-path refinement. Claude logged an unrecognized-model warning but completed successfully. The Codex probe used the corrected launcher and produced clean JSONL. See `/private/tmp/local-magnitude.uTFDr7yz/probes.json`. The backend was still set to 32K. These short probes do not verify 256K workloads, tool use or saved-thread resumption. The desktop test exercised composition without opening the GUI.

## Deployment after manual merge and authorization

From the approved checkout, set the Magnitude backend window once.

```bash
~/.magnitude/bin/magnitude models context 'hf:magnitudedev/NemoChonk-Flash-422B-A24B-Preview-GGUF/IQ3_XXS/NemoChonk-Flash-422B-A24B-Preview-IQ3_XXS.gguf' 256k
```

The existing private defaults on this machine still select Qwen on port 8080. Copy only `default.local` from `config/endpoints.example.json` to `override.local` in `~/.config/agent-tools/endpoints.json`, preserving all other settings and mode 0600. Then run both sync scripts.

```bash
./scripts/sync-agent-tools.sh
./scripts/sync-codex-agent.sh
```

Reload interactive launchers with `source ~/.zshrc` or a new shell. Reopen local sessions. Confirm that `/inference/v1/models` advertises the selected ID with 262144 context tokens, then verify both installed runners. No skills sync is needed. No live settings were changed during development.
