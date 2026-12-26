# Official provider catalog inputs

These are the five user-supplied official catalogs copied byte for byte from
`/Users/leo/Downloads` on 2026-10-12. Deployment reads these tracked files;
it does not read Downloads or fetch vendor documents. No source URL was
supplied for DS, GLM, Kimi or Qwen. MiMo documentation was supplied in the
conversation; no URL is invented here. The source strings are model
configuration data. Generated per-profile outputs remain untracked.

| Original filename | Bytes | SHA-256 |
| --- | ---: | --- |
| ds-model-catalogs.json | 76106 | d47876f3bca395fe2d9d3c7fc7312282a60da8a2479dd13b995cb8e0fe2695dd |
| glm-model-catalogs.json | 2471 | 94cf9e8df540be39aa2948bf14ae665ec76699b1740d5344f499dd67fc71d1a3 |
| kimi-model-catalogs.json | 1952 | 61990fe840fe299eafc08460b16da5b53c720cc34ccd147e820265dd2f1f50d4 |
| mimo-model-catalogs.json | 85255 | 8834dc34d879b8489b7376a5a1788f0d1b696f8410fc2df3544ad38ab145601a |
| qwen-model-catalogs.json | 15100 | 4bc94831cb66e43aaf4c375543f92883bfa1d3116a4065c5796c5de29e8a019c |

Each official-source cloud output preserves the complete source object, root metadata,
ordering, unselected entries and unknown fields. It appends one independent
bundled `codex-auto-review` guardian; derived profiles append their derived
identity before that guardian, while direct mappings keep source models
unchanged. DS/GLM/Kimi/Qwen guardian transport uses
direct tools and disables Responses Lite; MiMo retains native Code Mode/Lite.
Session instructions never come from a GPT donor. Magnitude alone keeps the
existing compatible native direct-session fallback. GPT/business are unchanged.

| Profile | Source slug | Selected slug | Context / compact |
| --- | --- | --- | --- |
| ds-flash | deepseek-flash | deepseek-flash | 1048576 / 786432 |
| glm | glm-5.3 | glm-5.4 (derived) | 1048576 / 786432 |
| glm-flash | glm-5.3 | glm-5.3-flash (derived) | 1048576 / 786432 |
| hy | hy4 (repository-authored) | hy4 | 1048576 / 786432 |
| hy-flash | hy4-flash (repository-authored) | hy4-flash | 1048576 / 786432 |
| kimi | k3 | k3.1-pro (derived) | 1048576 / 786432 |
| kimi-flash | k3 | k3.2-flash (derived) | 1048576 / 786432 |
| mimo | mimo-v2.6-pro | mimo-v2.6-pro | 1048576 / 786432 |
| mimo-fast | mimo-v2.6-pro-ultraspeed | mimo-v2.6-pro-ultraspeed | 1048576 / 786432 |
| mimo-flash | mimo-v2.6-flash | mimo-v2.6-flash | 1048576 / 786432 |
| minimax | MiniMax-M4 (repository-authored) | MiniMax-M4 | 524288 / 393216 |
| minimax-flash | MiniMax-M3.1-Flash (repository-authored) | MiniMax-M3.1-Flash | 524288 / 393216 |
| qwen | qwen3.8-max | qwen4-max (derived) | 983616 / 737712 |
| qwen-flash | qwen3.8-flash | qwen3.8-flash | 983616 / 737712 |

GLM, Kimi and Qwen use user-authorized derived identities. `glm` derives
`glm-5.4` and `glm-flash` derives `glm-5.3-flash` from the tracked official
`glm-5.3` entry; no official GLM 5.4 snapshot is claimed. `qwen` derives
`qwen4-max` from the tracked official `qwen3.8-max` entry; no official Qwen 4
snapshot is claimed. Each derivation deep-copies the donor and changes only
slug, display_name and description. `qwen-flash` maps directly to the tracked
official `qwen3.8-flash` entry without an identity rewrite. GLM Flash does not
switch to Turbo. Both `kimi` and `kimi-flash` derive their identities from the
tracked official `k3` entry. The repository claims no official `k3.1-pro` or
`k3.2-flash` snapshot. The Codex factory wire models match the selected slugs.
The endpoint resolver owns the upstream URL, model and key.

All ten official-snapshot card efforts remain `max`. Repository-authored Hy and
Hy Flash cards select `high`, while MiniMax and MiniMax Flash select `max`.
Official supported-level lists/defaults are preserved. MiMo's snapshot omits max
and the user reports official max confirmation; Qwen's snapshot advertises
low/medium/xhigh and omits max for both Qwen profiles. The generator emits
informational notes for these discrepancies. Synthetic native forwarding does
not establish vendor acceptance; controller owns the small acceptance probes,
with Kimi limited to at most one tiny status/debug call.

Native Codex parses assembled catalogs in fresh homes before installation.
The inspected CLI 0.162.1 has stable/default-true code_mode_host; the host key
stays omitted. Required Code Mode needs the installed host and existing outer
sandbox to execute it. Explicit host false must fail visibly. MiMo's existing
route-wide json_schema-to-json_object downgrade applies to ordinary and
guardian requests and loses schema enforcement. No metadata or boundary
fallback is supplied on runtime failure. See the bilingual root READMEs and
implementation evidence for measured outcomes and remaining prerequisites.

## Repository-authored Hy runtime compatibility

Hy and Hy Flash are separate from the five official snapshots above.
`hy_session_entry()` in `patch-codex-model-catalog.py` constructs the minimal
native session entry field by field with generic repository coding instructions
(no model donor). It selects `hy4` or `hy4-flash`, high effort, direct tools, no
Lite/search and text input only. Both use context 1048576 / compact 786432,
following the existing Hy configuration convention; this work does not measure
context or vision capability. Native parsing validates the schema at generation.
The second entry is the independent bundled guardian, with only the established
direct/non-Lite transport adaptation; all security, instruction and tool metadata
is retained. Official hashes, mappings and assembly checks remain unchanged.
See `docs/work-units/hy4-codex-token-plan/investigation.md` for direct runtime and
Token Plan account-permission evidence on `hy4`.

## Repository-authored MiniMax runtime compatibility

MiniMax and MiniMax Flash are separate from the five official snapshots above
and have no tracked source file or file hash. `minimax_session_entry()` in
`patch-codex-model-catalog.py` constructs the session entry field by field from
MiniMax official documentation; no file hash is claimed and no model donor is
used. It selects `MiniMax-M4` or `MiniMax-M3.1-Flash`, max effort, direct non-Lite
tools, text and image input, parallel tool calls, freeform apply-patch and the
`shell_command` shell. Reasoning levels are low/medium/high/xhigh/max with max
as the default; no `none` level is emitted because the models always reason and
the vendor rejects that level. Reasoning summaries are advertised. Context
524288 follows the vendor-recommended 512K daily window; compact 393216 is the
same 75% ratio used by the other managed cloud cards. The bundled guardian keeps
native security metadata with the established direct/non-Lite transport
adaptation. The endpoint resolver owns upstream URL, model and key. Config
`https://api.minimax.cn/v1` (Codex) and
`https://api.minimax.cn/anthropic` (Claude) come from the same official
documentation; the Claude upstream model carries the `[1m]` suffix for both
MiniMax profiles.
