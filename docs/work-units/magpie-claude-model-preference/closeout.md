# Magpie Claude model selection

## Behavior

On a normal launch, Claude Code can reuse the model it saved through `/model` if the configured Magpie gateway still offers it. The launcher checks the Claude Code catalog, validates older raw IDs against the ordinary catalog when needed, and supplies a visible fallback only when needed. Explicit `--model` and `MAGPIE_MODEL` keep their precedence. The launcher never writes the user's settings.

Claude Code continues to own context sizing and compaction. Unknown model IDs can still trigger the assumed 1M warning. That estimate can exceed the selected model's actual limit. The launcher neither assigns a shared limit nor appends a context suffix.

## Controller verification

- Reproduced the old failure using the installed Claude Code 2.1.358 client with a disposable home and a loopback gateway serving separate catalogs by user agent. The client saved the second model but the next session started on the first.
- Repeated the interactive sequence with the changed launcher. After selecting the second model via `/model`, exiting, and starting again, `/context` showed the second model. An unavailable selection and a launch excluding user settings both used the first visible model. The unknown-model warning remained as expected.
- Used the configured gateway's real read-only model list to check the saved alias and an explicit raw ID. Intercepted the launch before client execution. No production inference or deployment.
- The repository suite passed on the initial implementation. After the suffix fix, the isolated copy ran 490 tests, with 460 passing and 29 skipped. A detail-output assertion failed because the temporary copy lacked Git metadata and emitted a runner warning. After initializing a temporary repository, the same assertion passed without a source change.

## Review decisions

Astra planned and implemented the changes. The two independent reviews used the newly requested `ds-flash` and `mimo-flash` routes. `kimi-flash` serves as backup when only one reviewer is unavailable.

- [DeepSeek Flash](../../reviews/code-review-20270101-213336.md) found that Claude could save a numeric Magpie alias with a user-selected `[1m]` suffix that was absent from the catalog. I reproduced the unintended fallback, accepted the finding and had Astra fix it. An exact entry, including a disabled entry, takes precedence. The launcher can validate the supported base alias while preserving the original suffix. The same isolated client retained the suffixed selection after relaunch.
- [MiMo Flash](../../reviews/code-review-20270101-215920.md) found a secondary catalog failure could block an old raw ID. I kept the stop on a failed catalog request so a transient error cannot silently change providers. An unavailable catalog gets a specific diagnostic. A successfully queried catalog that lacks a saved ID permits fallback. Explicit invalid choices still fail.
- I also reproduced a project-level model overriding the verified user selection. Astra changed the launcher to pass the validated user selection via `--model`. With a conflicting project model, the client started on the saved alias, accepted a new `/model` selection and used that new alias on relaunch. Claude Code may still show its native reminder about a pinned project model.
- These reports cover the initial five-file diff. The controller verified fixes through all 36 final Magpie tests and the interactive checks above. A future Magpie change to user-agent detection or alias syntax may require revisiting the compatibility header.

## After merge

After authorization, run this from the checkout with the merged changes.

```sh
./scripts/sync-agent-tools.sh
```

Start a new `magpie_claude` session. The launcher function itself did not change. Existing shells that already have the launcher can use the updated helper without reloading. For a fresh install, open a new shell or run `source ~/.zshrc`. No Codex profile, shim, endpoint or skill deployment is required.
