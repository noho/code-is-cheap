# Astra 6.3 model ID plan

- Source owner: `codex-agent/profiles/gpt-6-astra{,-x,-max}/config.toml` model cards.
- Work branch: `chore/astra-6-3-model-id`; base: `98cca60f940d76572244cea72e49fb3af917e318`.
- Set only the three Astra card model values to `gpt-6.3-astra`.
- Preserve provider/profile/launcher aliases and high/xhigh/max efforts.
- Update Astra model elements in the existing `GPT_PROFILES` matrices in
  `test_agent_sandbox.py`, `test_codex_model_defaults.py`, `test_install_endpoints.py`,
  `test_model_catalog_generation.py`, and `test_provider_registry.py`.
- Update the explicit `astra` runner alias model expectation in `test_install_endpoints.py`.
- Update upstream prose/table values in both READMEs and `skills/sub-agents/SKILL.md`.
- Preserve Sol, business, Luna, historical sessions, and obsolete-card fixtures.
- Validate business-default and provider-registry suites with temporary homes; run `git diff --check` and inspect the diff.
- Controller owns broader validation, independent review, fixes adjudication, commits, push, and PR.
- Rollout boundary: no live inference, auth changes, or sync against real HOME; controller owns authorized deployment.
