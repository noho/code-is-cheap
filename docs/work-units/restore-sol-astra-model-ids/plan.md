# Restore Sol and Astra model IDs

## Scope

- Start from `9538d64` on `chore/restore-sol-astra-model-ids`.
- Restore the 16 paths marked `M` in that commit from parent `6405b8a` in the working tree.
- Restore `gpt-6.1-sol` and `gpt-6-astra` across the six profile cards and restore the matching business guard, documentation, skill, and tests.
- Preserve aliases, effort tiers, Luna, the four historical documents, the three untracked runner-handle-loss files, and the index.

## Verification and handoff

- Compare all 16 restored files byte-for-byte with the parent and run `git diff --check`.
- Run the existing business-default and provider-registry suites with temporary homes and local fixtures.
- The controller owns broader regression checks, review, commit, push, and PR delivery.
- Live sync requires separate authorization. The rollback affects `./scripts/sync-skills.sh` and `./scripts/sync-codex-agent.sh`.
