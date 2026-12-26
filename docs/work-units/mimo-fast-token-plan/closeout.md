# MiMo Fast and HY Token Plan defaults and Kimi standby settings

## Scope

The factory now uses the same Xiaomi Token Plan CN origin for all three MiMo providers. For MiMo, only the two `mimo-fast` URLs changed. The UltraSpeed IDs, empty factory keys, local shim port 8794, and classifier selection are unchanged. Both READMEs describe the key requirement and the higher precedence of private settings. Configuration layers do not determine billing.

The [MiMo Token Plan documentation](https://mimo.mi.com/docs/en-US/price/token-plan) lists UltraSpeed on Pro and Max. The [November 19 platform update](https://mimo.mi.com/docs/en-US/updates/feature/platform) described access as time-limited. The Plan model catalog listed the exact UltraSpeed slug at verification time. Check entitlement for the particular subscription. No live inference or billing verification was performed.

Both HY factory variants now use Tencent Token Plan. Existing private entries retain their precedence. The ordinary Tencent API and inactive Moonshot China examples in both READMEs use placeholders or empty key fields. The Kimi Coding defaults stay in place. [Kimi's Codex guide](https://platform.kimi.com/docs/guide/codex-kimi), [Claude Code guide](https://platform.kimi.com/docs/guide/claude-code-kimi) and [model reference](https://platform.kimi.com/docs/api/models-overview) document the ordinary API hosts and model IDs. No live HY or Kimi entitlement tests were part of this change.

## Verification

- All 19 default test files passed in isolated homes. On the run at `a4ae548` with 468 tests, 439 passed and 29 were skipped. Source and test fingerprints matched before and after the run.
- In disposable homes, both sync scripts deployed the updated defaults to the launcher and shim. A fresh home resolved the new factory entries. With an existing standard API configuration, sync preserved the private file byte-for-byte and both consumers retained the private connections.
- Comparing the base and head factory documents after substituting the two MiMo Fast and four HY URLs gave identical results. No private configuration or credentials are part of this PR.
- The English and Chinese examples parsed identically. With synthetic credentials, I checked HY ordinary API selection and Plan fallback, plus inactive and activated Kimi standbys. Both Codex routing and Flash model selection matched the selected connections.

## Independent review

Astra planned and implemented the change. [Business](../../reviews/code-review-20261226-124518.md) and [Kimi Flash](../../reviews/code-review-20261226-124557.md) independently reviewed `7540bb6...b5b847a`. I checked both reports against the diff and the installation tests. Neither review identified a material finding.

For the expanded scope, [Business](../../reviews/code-review-20261226-125631.md) and [Kimi Flash](../../reviews/code-review-20261226-125958.md) checked `7540bb6...a4ae548` independently. Business found no material issue. I accepted the Kimi Flash finding on upgrades. The READMEs now point to the complete HY Plan entries and explain how to replace legacy private settings. I reproduced the old URL precedence offline and checked both HY variants with an ordinary override enabled and after renaming that override. Plan access to `hy4-flash` is unverified and matters for automatic approval and classification when both variants use the same URL.

## Deployment

After merge and authorization, run both commands from the checkout containing the merged changes. Each distributes a separate copy of the factory resource.

```bash
./scripts/sync-agent-tools.sh
./scripts/sync-codex-agent.sh
```

Open a new shell or run `source ~/.zshrc` to refresh interactive functions. Existing private entries still take precedence. To migrate an older installation to Tencent Plan, copy the desired `hy` and `hy-flash` runtime entries from the factory into private `default`, set the corresponding Plan keys and disable any ordinary overrides for those runtimes. Keep the ordinary overrides active to continue using the standard API. No skill sync is required.
