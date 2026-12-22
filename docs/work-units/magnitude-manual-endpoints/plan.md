# Manual Magnitude endpoints

Base `main` at `56a682b`, work branch `feat/magnitude-manual-endpoints`.

## Implementation

The clarified scope replaces the earlier compatibility plan. Magnitude gets a dedicated namespace. Other inference servers are out of scope.

1. Use `magnitude` for both runner providers, launchers, preflight, sandbox, profile, provider registry, catalog and desktop home. Retire old launcher definitions on reload. Reject old provider selections and leave old sessions and unmanaged files alone.
2. Accept only canonical per-runtime HTTP(S) URLs under `default.magnitude` or `override.magnitude`. Ignore old private provider entries without inspecting their values or migrating them. Keep Claude’s keyless token `local` and direct Codex’s empty key.
3. Remove server management and legacy custom paths. Probe only the selected origin’s `/inference/v1/models`. Retain bounded discovery, exact selection, capabilities and optional local residency. Send a configured Claude bearer through stdin. Reject redirects and stale Codex routes.
4. Stage and verify the new registry, card and catalogs offline, including rollback. Leave old installed artifacts inert without removing unmanaged data. Update both READMEs and affected skill and runner documentation with the manual changeover.

## Verification and handoff

Use focused offline tests in temporary homes with fake curl, CLI and native clients. Cover accepted and rejected names, inert private entries, URL validation, manual-only failure, API-only loopback and LAN, HTTPS, authentication and redaction, malformed and ambiguous responses, selection, context, effort, runner dispatch, sandbox, desktop, sync and rollback. Check shell syntax and diff hygiene. No live probes, live sync, delegation or Git writes. The controller owns independent reviews, full suite, real probes and delivery.
