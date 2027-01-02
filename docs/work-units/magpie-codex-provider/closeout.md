# Magpie provider isolation for Codex

## What changed

A separately managed Codex profile can look unused to Magpie 0.1.8185. Its maintenance pass may change the provider of saved conversations to the main Codex provider. The original third-party model then reaches the wrong service on resume. The [upstream report](https://github.com/yetone/magpie/issues/12190) includes routing evidence and the [maintainer's confirmation](https://github.com/yetone/magpie/issues/12190#issuecomment-8294970705).

Use `mpgate` internally for the CLI and the dedicated desktop home. Preserve `magpie_codex`, `magpie_codex_app`, `-p magpie`, `magpie.config.toml`, the endpoint name, the actor header and all gateway model names. A recognized legacy card keeps its preferences. The desktop launcher upgrades its generated route when it next composes the dedicated home. The shared registry no longer supplies the old alias. Claude behavior stays unchanged.

## Controller verification

- With Codex 0.180.0 and a synthetic Responses server, changing a closed thread's provider in SQLite and its rollout reproduced the provider mismatch during explicit resume, including with a model override. Restoring the provider in the fixture recovered the route.
- Ran Magpie 0.1.8185 against three synthetic conversations in a disposable home. With no inline Magpie profile, only the `magpie` fixture moved to `openai` in both stores. The `openai` and `mpgate` controls retained their providers.
- Used the real Codex CLI to send a synthetic turn via the changed launcher, exited, started the isolated Magpie binary, then reopened Codex and selected the thread via `/resume`. The same loopback Responses handler received both turns in context. SQLite and the rollout header retained `mpgate`. No paid inference or production conversation was used for the probe.
- Repeated the sequence using the previous launcher first. After closing the test conversation and aging the rollout's modification time by one day, the real Magpie binary rewrote both provider fields to `openai`. An offline repair of this isolated thread to `mpgate` passed a second verification. The updated launcher resumed the original context and sent the follow-up to the same loopback handler.
- Rehearsed both sync scripts in a temporary home with service management stubbed. Two successive profile syncs preserved the saved preferences and unrelated settings. The legacy desktop route upgraded and re-composed successfully. The desktop GUI itself was not launched.
- The initial full repository run completed 500 tests with 29 skips and no failures. The four affected test modules passed separately on the implementation snapshot (161 tests).

## Review decisions

Astra handled planning, implementation and accepted fixes. The controller dispatched DeepSeek Flash and MiMo Flash in parallel. MiMo produced progress messages but no review findings or report after over 38 minutes. The controller stopped that run at the user's request and dispatched Kimi Flash as the independent second reviewer on the updated diff.

- [DeepSeek Flash](../../reviews/code-review-20270102-084636.md) found that restricting desktop config updates to managed provider tables left other shared providers missing or stale. I reproduced both cases against `main` and accepted the finding. Astra restored the shared provider updates while preserving App-only tables and protecting the reserved names. Both missing and outdated URL fixtures now match the baseline. Avoid concurrent config edits while cards are being replaced.
- [Kimi Flash](../../reviews/code-review-20270102-093335.md) found no further material issues. The reviewer passed 60 Magpie and registry tests and four conversion tests and exercised older generated desktop routes with and without keys. The controller reran the same 60 tests on the final tree. Shell syntax checks and `git diff --check` passed.

## After merge

Once authorized, run these commands in the merged checkout.

```sh
./scripts/sync-agent-tools.sh
./scripts/sync-codex-agent.sh
source ~/.zshrc
```

A new shell also loads the changed functions. Restart the dedicated desktop instance before using its updated route.

No sync script edits threads. Existing conversations with the old provider or an incorrect OpenAI label require separate offline repair. Close the affected sessions, verify their origin against gateway records, back up the matching rows and rollouts, and verify both stores after repair. Never infer ownership from a model name alone. Keep private repair manifests and history outside the repository.
