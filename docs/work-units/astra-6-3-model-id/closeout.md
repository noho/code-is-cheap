# Astra 6.3 closeout

[Draft PR #76](https://github.com/noho/code-is-cheap/pull/76) upgrades the three Astra model cards to `gpt-6.3-astra`. The model-card directories and public entry points retain `gpt-6-astra`, `gpt-6-astra-x`, and `gpt-6-astra-max`, with high, xhigh, and max effort respectively. Both READMEs, the sub-agents skill, and existing model expectations describe the new selection.

## Verification and review

Six isolated suites exercised model defaults, catalog generation, provider registry, installation and runner aliases, sandbox staging, app composition, and preflight. They reported 174 passes and 10 opt-in macOS kernel skips. All six skills passed `./scripts/validate-skills.sh`, and `git diff --check` passed. Commands, logs, and receipts pinned to the source diff are retained under `/private/tmp/astra-6-3-validation-y7x1d8rj/`.

The controller and both reviewers checked Codex CLI 0.177.3's bundled catalog for `gpt-6.3-astra` and all three configured effort levels. Actual account access remains a live rollout check owned by the deployment operator. The repository tests use local fixtures. No inference or live sync was performed for this change.

Independent [Claude DS review](../../reviews/code-review-20261212-152836.md) and [Claude MiMo review](../../reviews/code-review-20261212-153510.md) both completed successfully with no material findings. The controller checked their evidence and accepted both conclusions. No fixes were required. Reviewers noted that model-catalog metadata is checked manually and that old CLI versions may lack it. The rollout owner should use a CLI whose catalog recognizes the new model.

The reviewed source is `85e146af425365cb720a74a285bb4e7754204c95`, based on `98cca60f940d76572244cea72e49fb3af917e318`. Its active diff SHA-256 is `a4a111ef5e5b3f0d681d326c300779ac7e94b4e5547ba8fe6d790c62ae8b6b03`. The controller matched GitHub's full compare diff to Git at these OIDs, checked the draft title/body and pushed branch, and confirmed there are no required status checks for `main`. The subsequent commit adds only this closeout. Final delivery receipts are keyed by PR head under `/private/tmp/astra-6-3-delivery/`.

## Live sync after merge

The user merges #76 manually. After merge and deployment authorization, run these commands from the approved checkout:

```bash
./scripts/sync-skills.sh
./scripts/sync-codex-agent.sh
```

Reopen Agent sessions to load updated skills and model profiles, or use `/skills reload` for Antigravity skills. The next entry point is the authorized live sync and optional runner ping against the upgraded Astra profiles.
