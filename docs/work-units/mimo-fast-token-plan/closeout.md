# MiMo Fast Token Plan defaults

## Scope

The factory now uses the same Xiaomi Token Plan CN origin for all three MiMo providers. Only the two `mimo-fast` URLs changed. The UltraSpeed IDs, empty factory keys, local shim port 8794, and classifier selection are unchanged. Both READMEs describe the key requirement and the higher precedence of private settings. Configuration layers do not determine billing.

The [MiMo Token Plan documentation](https://mimo.mi.com/docs/en-US/price/token-plan) lists UltraSpeed on Pro and Max. The [November 19 platform update](https://mimo.mi.com/docs/en-US/updates/feature/platform) described access as time-limited. The Plan model catalog listed the exact UltraSpeed slug at verification time. Check entitlement for the particular subscription. No live inference or billing verification was performed.

## Verification

- All 19 default test files passed in isolated homes. Of 467 tests, 438 passed and 29 were skipped. Source and test fingerprints matched before and after the run.
- In disposable homes, both sync scripts deployed the updated defaults to the launcher and shim. A fresh home resolved both factory URLs. With an existing standard API configuration, sync preserved the private file byte-for-byte and both consumers retained the private connections.
- Comparing the base and head factory documents after substituting just the two expected URLs gave identical results. No private configuration or credentials are part of this PR.

## Independent review

Astra planned and implemented the change. [Business](../../reviews/code-review-20261226-124518.md) and [Kimi Flash](../../reviews/code-review-20261226-124557.md) independently reviewed `7540bb6...b5b847a`. I checked both reports against the diff and the installation tests. Neither review identified a material finding.

## Deployment

After merge and authorization, run both commands from the checkout containing the merged changes. Each distributes a separate copy of the factory resource.

```bash
./scripts/sync-agent-tools.sh
./scripts/sync-codex-agent.sh
```

Open a new shell or run `source ~/.zshrc` to refresh interactive functions. Existing private entries still take precedence. No skill sync is required.
