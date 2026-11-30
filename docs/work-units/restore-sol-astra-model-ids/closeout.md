# Sol 6.1 and Astra 6 rollback closeout

[Draft PR #72](https://github.com/noho/code-is-cheap/pull/72) restores the 16 active files changed by #71 to their exact contents at `6405b8a`. The new commit preserves the four historical records from #71 and keeps the Git history intact.

The Sol aliases select `gpt-6.1-sol`, the Astra aliases select `gpt-6-astra`, and `business` follows Sol high. The existing high, xhigh, and max profile names and settings are preserved. Both READMEs and the sub-agents skill describe the restored profiles.

## Verification and review

- Seven isolated suites exercised model defaults, catalog generation, provider registry, installer and launchers, sandbox, subagent preflight, and resume. They reported 182 passes and 10 opt-in macOS kernel skips. The commands and individual receipts are under `/private/tmp/restore-sol-astra-validation-3ni01rxa/`. All six skills passed `./scripts/validate-skills.sh`, and `git diff --check` passed.
- A controller probe migrated a synthetic business configuration from `gpt-6.2-sol` to `gpt-6.1-sol` at high, confirmed that its disabled GitHub MCP stayed disabled, and verified that a stale 6.2 card is rejected. Codex CLI 0.172.0's bundled catalog lists both restored IDs with all three configured effort tiers.
- Both independent reviewers exited successfully and found no material defects. The controller checked their evidence against the active diff. No fix was needed. [DS review](../../reviews/code-review-20261130-213524.md) · [MiMo review](../../reviews/code-review-20261130-213747.md)
- The reviewed active diff has SHA-256 `f7267ee02813b27903cfe988d0a82428e1b9ff7c64a860a67a21a71d835d79a2`. The controller verified the draft title and body, full GitHub compare diff, and pushed head `d2a6bfe19cad6deece2e056ac3baec35645ca83c` against base `9538d646a2d1448b5175edacaf0de023807c77b9`. GitHub requires no status checks for `main`. The subsequent commit adds only this record. Delivery receipts are keyed by PR head under `/private/tmp/restore-sol-astra-delivery/`.

## Live sync after merge

The user merges #72 manually. After merge and deployment authorization, run the applicable sync scripts from the approved checkout:

```bash
./scripts/sync-skills.sh
./scripts/sync-codex-agent.sh
```

Reopen Agent sessions to load the skill and profile changes. The deployment owner can then verify live account access and, if needed, resume a session created under 6.2. The repository tests verified configuration and resume forwarding with local fixtures. No live deployment was performed for this rollback.
