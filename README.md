# code-is-cheap

English | [中文](README.zh.md)

Tools for using multiple models in Codex / Claude Code, with an engineering control framework for automated AI coding.

## Features

### Claude Code / Codex launchers for common models

Use consistent launchers for models supported by each runtime, such as `mimo_claude`, `ds-flash_codex`, and `gpt_codex`.
Choose a model for interactive work in Claude Code / Codex CLI, or use a runner for non-interactive tasks.
For third-party models, a private local connection file manages upstream URLs, model IDs, and API keys, so you can switch
gateways that support the corresponding API. GPT/business profiles retain their Codex account login and model cards.
See the launcher table below for the commands available in each runtime.

### Replace built-in subagents with the sub-agents SKILL

Different models suit different tasks. Built-in subagents are constrained by the model choices and routing offered by
their runtime. The `sub-agents` skill launches external agents through `claude-agent-run` / `codex-agent-run` / `agy-agent-run`, letting an
Orchestrator choose the provider and runtime for each task in place of built-in subagent dispatch.

More importantly, large AI workflows consume many tokens, and not every step needs an expensive model.
Assign demanding reasoning to capable models and retrieval, organization, or routine checks to more economical ones.
The controller checks results, adjudicates disagreements, and accepts artifacts.

### Stricter isolation for child agents

Large AI workflows often need roles to reach independent conclusions without reading another role's answers.
For example, Agent A creates questions and answers; Agent B may read the questions but must not read A's answers,
analysis, or historical records before solving them independently.

Default Codex / Claude Code sandboxes, working directories, and prompt-only read prohibitions do not themselves define
that task-specific read boundary. On **macOS**, code-is-cheap offers the optional `agent-sandbox` envelope: the caller
supplies forbidden files/directories through `--deny-list`, reads are blocked at the filesystem access layer, and the
runner starts only after kernel read-denial verification. It retains a conservative subset of the original write limits.
Install the pinned srt dependency first; ordinary runner calls do not enable this isolation automatically. The caller
must also list known copies; unlisted copies remain readable. See "Optional task read restrictions (macOS)" below.

### Communication between agents

With `tmux-agents` and `tmux-cli`, running CLI agents can exchange prompts, wait for responses, and read feedback.
For example, project A depends on project B. When A's agent finds a bug, it sends reproduction evidence and a repair
request to B's agent; after receiving the fix result, A's agent verifies the dependency and continues its workflow.
Repairs, merges, and further execution follow each project's process and user authorization.
This connects existing CLI sessions; it does not inject instructions into a running one-shot runner task.

### Engineering controls for automated coding of large features

Prepare the architecture and implementation control plan first, then complete preflight. `phaseflow` advances phases /
work units according to `gateflow`'s gate order. After goal confirmation, the controller checks simple plans and uses
Planreview for important decisions. Implementation defaults to one slice, followed by one complete review of the final
combined version, necessary fixes and affected re-review, commits as needed, a draft PR, controller delivery checks, and final closeout.

Each step leaves traceable artifacts, review decisions, residual risks, and a next entry point, so a long workflow can
proceed within explicit boundaries. The user merges PRs manually. Across sessions, the control document and accepted
artifacts provide the basis for resuming work.
Merging, approving, marking a PR ready for review, requesting reviewers, deleting branches, public comments, and
creating or modifying external issues still require explicit user authorization.

This repository is the source of truth for the skills under `skills/`, the agent launcher under
`scripts/agent-tools.zsh`, the child-agent runners under `scripts/*-agent-run`, and the provider registry under
`codex-agent/model-providers.toml`. Local runtime files are installation
targets for project code. Edit and validate sources here, then sync them out. The private connection JSON is user-owned and never overwritten by sync.

## Included Skills

| Skill | Responsibility |
| --- | --- |
| `gateflow` | Defines the gated workflow for one work unit: preflight, goal confirmation, necessary planning and applicable plan review, implementation/validation, one complete code review, necessary fixes, draft PR delivery checks, and final closeout. It does not define project-level control documents or multi-agent routing. |
| `phaseflow` | Project step controller. It reads `design_doc` and `control_doc`, identifies the current `phase = work unit`, performs preflight and goal confirmation, checks simple plans and PR delivery, dispatches plan / implementation / fix and applicable independent reviews to Agents, adjudicates results, updates `control_doc`, and reconciles residual risks. |
| `planreview` | Adversarial review of important contract, architecture, migration or state-machine decisions, or an explicitly requested plan review. |
| `deepreview` | You want strict code review of current workspace changes, a GitHub PR, or the whole repository. |
| `tmux-agents` | Defines tmux communication only: Agent CLI type, `/skill` vs `$skill`, pane discovery, clear/session rules, `tmux-cli send/wait_idle/capture`, and send-safety rules. It does not assign roles. |
| `sub-agents` | Launches external Claude Code, Codex, or Antigravity (`agy`) child agents through runner subprocesses, validates structured results, and supports isolated parallel dispatch without assigning roles. |

## Demo

```text
Proceed with $phaseflow; the design source of truth is docs/host/design.md, and the control document is docs/host/issues-implementation-control.md.
Strictly follow the constraints in AGENTS.md.
```

Equivalent explicit argument form:

```text
$phaseflow design_doc=docs/host/design.md control_doc=docs/host/issues-implementation-control.md
```

## Core Workflow

A typical flow is:

1. Prepare the design source document, such as `docs/design.md` or `docs/host/design.md`.
2. Prepare the implementation control document, such as `docs/implementation-control.md`, with phases/work units, status, validation requirements, artifacts, residual risks, and the next entry point.
3. Use `phaseflow` to read both documents, identify the current `phase = work unit`, and perform preflight plus goal confirmation with the user.
4. `phaseflow` reads Gateflow's `Gate Order`, dispatches planning, checks simple plans itself, and dispatches Planreview for important contract, architecture, migration or state-machine decisions or explicit review requirements.
5. After each Agent return, `phaseflow` reads the artifact, adjudicates findings, updates `control_doc`, and advances to the next gate.
6. Dispatch implementation/validation, defaulting to one slice. After all necessary slices finish, run one complete Deepreview of the final combined version, including overall goal coverage and slice interactions. Repair accepted findings and re-review affected paths; record readiness and residual-risk ownership when the review passes.
7. Commit as needed, push, and create a draft PR. The controller checks PR identity, head/base versions, the complete diff against the reviewed version, title/body, necessary CI, and final push status before `draft-PR-pass`. Changed content or base/diff requires affected review/validation; identical content does not trigger another complete review.
8. Final closeout then records what changed, what was verified, docs updates, finding status, remaining risks and owners, the draft PR URL, and the next entry point.
9. For issue work units, the draft PR body should link the issue; final closeout should confirm the issue closeout comment and the merge-time closing expectation.
10. After final closeout passes, the user manually merges the PR, pulls the latest target base branch, clears the agent session if desired, and resumes `phaseflow` from the `control_doc` next entry point.

Plans give enough direction for correct implementation, while agents choose local implementation details within the
confirmed scope. Records may share a file or reference existing evidence; separate artifacts and commits for every gate are not required.

## Requirements

- Codex CLI, Claude Code, or another agent runtime that supports local skill-style instruction files.
- Python 3.11+ (invoked as `python3`) and the `pyyaml` package if you want to run the bundled skill validator.
- `tmux` and `tmux-cli` if you use `tmux-agents` for multi-agent handoff.

If you use the zsh agent launcher functions below, their `tmux select-pane -T` calls rely on stable pane titles. Add this to `~/.tmux.conf` first so running programs cannot overwrite the title:

```tmux
# Keep pane titles fixed; do not let running programs overwrite them.
set -gw allow-set-title off
```

`tmux-cli` is part of the `claude-code-tools` package. Install or update to the pinned official release:

```bash
uv tool install --force 'claude-code-tools==1.29.1'
```

This command updates the entire `claude-code-tools` package, not just `tmux-cli`. Release [v1.29.1](https://github.com/pchalasani/claude-code-tools/releases/tag/v1.29.1) includes our [PR #212](https://github.com/pchalasani/claude-code-tools/pull/212) through merged upstream [PR #213](https://github.com/pchalasani/claude-code-tools/pull/213): remote status/preflight no longer create a managed session, and cached window targets are revalidated before reuse. The fork is no longer required. Sync this project's skills separately with `./scripts/sync-skills.sh`.

Official documentation:

- `tmux-cli`: https://pchalasani.github.io/claude-code-tools/tools/tmux-cli/
- `claude-code-tools` installation: https://pchalasani.github.io/claude-code-tools/getting-started/

## Install

On macOS, with Git, Codex CLI, Claude Code, Python 3.11+, jq, uv, tmux, rsync, zsh and curl available, download and run the installer:

```bash
curl -fsSL https://raw.githubusercontent.com/noho/code-is-cheap/main/install.sh -o install-code-is-cheap.sh
bash install-code-is-cheap.sh
```

Run the second command only after the download succeeds. From an existing checkout, run `bash ./install.sh` instead.
The downloaded installer clones to `~/.local/share/code-is-cheap`; rerunning it updates that clean `main` checkout with a fast-forward pull. Set `AGENT_INSTALL_DIR` to choose another checkout location.

The installer creates a private validator environment with PyYAML (also reused automatically by later manual syncs), installs `claude-code-tools==1.29.1`, syncs skills to `~/.codex/skills`, `~/.claude/skills`, and (when Antigravity is detected) `~/.gemini/config/skills`, deploys launchers/runners/model cards, adds PATH and launcher loading to `~/.zshrc`, and installs the launchd shim service. Use `bash install.sh --no-service` to skip service installation. It does not install the Codex/Claude/Antigravity CLIs, log in, create the optional business account home, or start a local model server.

Existing private connection JSON, Codex login and unrelated Codex settings are preserved. Reopen Agent sessions (or run `/skills reload` in Antigravity CLI) to reload skills, and run `source ~/.zshrc` to load launchers in the current shell.

### Private connections: default and override

`override` takes precedence over `default`. Neither layer implies a billing type.

[Magpie](#interactive-magpie) uses a single private URL/key pair for all three launchers and has no factory connection. The runtime-specific rules below apply to the other providers.

`~/.config/agent-tools/endpoints.json` now owns the upstream URL, model ID and API key for each provider/runtime. Keep it private with mode `600`. The installer creates it only when absent; sync never creates or changes it. Project defaults in `config/endpoints.example.json` contain no cloud credentials and are deployed separately. Existing default URLs and model choices remain the initial values; the examples below do not select a new gateway automatically.

- `default`: your baseline connections, in a required object for existing files. As in `override`, unrecognized provider/runtime names are ignored (skipped); each recognized runtime must contain exactly `base_url`, `upstream_model` and `api_key`, and is validated strictly.
- `override`: optional connections with the same provider/runtime nesting. An override replaces **all three fields together**, so a new gateway cannot inherit an old gateway's key. Other runtimes/providers keep their defaults. Delete that runtime's override to revert.
- Missing files or omitted runtime connections use program defaults. A cloud launch still requires a nonempty key in the effective connection; backup data and inherited environment keys cannot supply it. Empty strings do not mean inheritance.

**Upgrade note for existing installations:** Sync never modifies your private `~/.config/agent-tools/endpoints.json`, and entries in its `default` object shadow factory defaults. Manually update `default.glm.{codex,claude}.upstream_model` from `glm-5.3` to `glm-5.4` (or remove `default.glm` to inherit the factory default), update `default.qwen.codex.upstream_model` to `qwen4-max` and `default.qwen.claude.upstream_model` to `qwen4-max[1m]` (or remove `default.qwen`). For Kimi, update `default.kimi.codex.upstream_model` from `kimi-k3` to `k3.1-pro` and `default.kimi.claude.upstream_model` from `kimi-k3[1m]` to `k3.1-pro[1m]`. Removing `default.kimi` also restores the factory models, along with the factory URLs and empty keys.

The `mimo-fast` factory URLs for Codex and Claude require a Token Plan key with access to the UltraSpeed model. To use `api.xiaomimimo.com`, keep your complete private `default` entries or set a complete `override` for each runtime. Sync never rewrites existing private entries.

Direct launches of Flash providers require a non-empty `api_key`. If you use Flash only for Codex approval review or Claude auto mode classification, the factory Flash entry can supply the model with its key left empty. Every cloud `override` still requires a non-empty key, including a Flash override.

To temporarily disable one runtime's override, rename `override.ds-flash.codex` to `override.ds-flash.codex-bak` or any other unrecognized runtime name, such as `override.ds-flash.saved`. The `claude` sibling and other providers' overrides remain active. To disable a provider's overrides, rename `override.ds-flash` to an unrecognized name such as `override.ds-flash-bak` or `override.overrideds-flash-bak`. To disable all overrides, rename root `override` to `overridexxx`, retaining `default`. An empty override-provider object (`"ds-flash": {}`), or one with all runtime names unrecognized, contributes no overrides. The affected connections fall back to your complete default tuples, then program defaults for omitted connections. Restore the exact recognized name to revalidate and reactivate the saved overrides; the helper preserves the private file unchanged.

Only exact root `override` and exact provider/runtime names recognized by the installed factory are active. There are no special backup suffixes or name normalization. Unknown private root fields, and unrecognized provider/runtime names in either `default` or `override`, are ignored before inspecting their values; a recognized provider with no recognized runtimes (including an empty provider object) contributes nothing. The whole file must still be valid JSON with no duplicate fields, including inside backups. A recognized provider in either section must contain an object; null, scalar and list containers fail. Every recognized connection retains strict tuple validation: incomplete or extra fields, invalid URLs/models/keys and blank cloud override keys fail even for an unrelated connection query. Renaming a field inside an active connection tuple still fails validation. The file must be an owned regular file with mode `600`, not a symlink. Project defaults retain their strict schema and cannot contain cloud credentials.

For example, add this connection under `override` to change only `ds-flash_codex` (use the gateway's actual URL/model/key):

```json
{
  "default": {},
  "override": {
    "ds-flash": {
      "codex": {
        "base_url": "https://gateway.example/custom/v1",
        "upstream_model": "gateway/model-id",
        "api_key": "YOUR_GATEWAY_KEY"
      }
    }
  }
}
```

In your initialized file, retain the existing `default` block and add the override; the empty block above only shortens the example. For Codex, `base_url` is the full Responses API base URL without `/responses`. For Claude, it is the Anthropic API base URL without `/v1/messages`; `upstream_model` is passed exactly, without adding `[1m]`. Both use Bearer authentication through their existing mechanisms. Protocols are not translated: a gateway must support streaming/tool calls and the selected API/model. Profile context limits/catalog metadata are retained; confirm the gateway supports those capabilities before switching.

For cloud providers, Claude resolves one connection snapshot at launch and passes only its selected token to the Claude process, outside argv/settings JSON. The Codex shim reads a fresh snapshot of factory defaults and private settings for every request, including app sessions. Ordinary requests stream using the selected provider’s configured model. The shim supplies the selected provider’s required Bearer token and rejects upstream redirects. Connection edits take effect on the next request without a sync or restart.

**Codex automatic approval review.** Codex keeps its native `codex-auto-review` identity, catalog and approval policy. On managed `mimo`, `glm`, `qwen`, `hy`, `minimax` and `kimi` routes, only the guardian uses the corresponding `-flash` provider’s **Codex** `upstream_model` when both effective Codex `base_url` strings match exactly. The shim compares them before stripping trailing slashes, so even a single extra slash keeps the main model. A missing sibling or mapping also keeps the selected model. Flash routes, `mimo-fast`, `ds-flash` and unmanaged routes are unchanged.

The guardian keeps the selected route’s URL, key and transport settings. It never needs or uses the sibling key. Guardian responses remain buffered and retries reuse the same model. If the gateway rejects the Flash model or the selected key lacks access, the shim forwards the error without trying another model.

Claude launchers clear any inherited `CLAUDE_CODE_AUTO_MODE_MODEL` and set it in `--settings` under `env`. The auto mode classifier defaults to the launch model, including the discovered model for `magnitude`. When the effective Claude `base_url` strings match exactly, `mimo`, `glm`, `kimi`, `qwen`, `hy`, and `minimax` use the Claude `upstream_model` from `mimo-flash`, `glm-flash`, `kimi-flash`, `qwen-flash`, `hy-flash`, and `minimax-flash` respectively (defaults `mimo-v2.6-flash[1m]`, `glm-5.3-flash`, `k3.2-flash[1m]`, `qwen3.8-flash[1m]`, `hy4-flash`, and `MiniMax-M3.1-Flash[1m]`). `mimo-fast` and other providers without a flash sibling keep their own model. Sibling lookup uses only the sibling’s effective `upstream_model` and an exact `base_url` match; it neither requires nor uses the sibling’s API key, and authentication always uses the selected provider’s token. Strict `override` validation still requires a non-empty `api_key` for every cloud override, so if both a provider and its flash sibling are overridden, both override entries need a key.

`magnitude.codex` remains a direct, unauthenticated connection (`api_key` must be empty); its URL requires `sync-codex-agent.sh`, while its model is applied at CLI/app launch. `magnitude.claude` uses the configured URL and token with [Magnitude model selection](#magnitude-setup); its initial token is `local`. GPT/business profiles continue to use their existing account login and model cards. Gateway API keys are not written into provider registries, catalogs, app config or service plists; account login still uses Codex's auth files. Inherited credential environment variables are still scrubbed; mode `600` does not isolate the file from other processes running as the same user.

## Optional task read restrictions (macOS)

**Platform support:** `agent-sandbox --deny-list` currently supports **macOS only**, using Seatbelt through srt.
This project's Linux envelope is not implemented or tested; Windows is unsupported. On non-macOS systems the command
fails explicitly without falling back to an unsandboxed run. `--full-access` uses native runtime options and does not require Seatbelt.

Normal runner/launcher behavior is unchanged. `--full-access` is opt-in: Codex skips approvals and its inner sandbox;
Claude uses `bypassPermissions` with its inner sandbox disabled. This flag alone does not isolate input.

For filesystem read denials, install the optional dependency after normal installation (Node >=22.12 and npm required):

```bash
install-agent-sandbox.sh
```

This pins Anthropic's Apache-2.0 `@anthropic-ai/sandbox-runtime` to 0.0.79. Normal installation/sync does not install or require srt.
The envelope requires the installed **Node package CLI** (not a standalone srt executable). Sync deploys its adjacent
`agent-sandbox-launch.mjs` adapter. It groups sibling literal/subpath conditions within each deny rule into bounded, exact regex unions to avoid
Seatbelt's literal data table limit; it preserves every path, descendant coverage, rule order and operation.
It retains the generated source as `seatbelt.source.sb` when compacting, saves the effective policy
as `seatbelt.sb`, and loads it with `sandbox-exec -f`, avoiding inline-argv `spawn E2BIG`.
Their original paths deny writes/moves, but hard-link aliases can alter retained files after loading;
this does not change the loaded kernel policy. Before spawning, the adapter prints `profile_sha256`
and `source_sha256` to envelope stderr. The caller must collect that stream through a trusted parent
pipe and compare retained files against those hashes before using them as evidence; an Agent-writable
log or the retained files alone do not prove integrity. Keep the first adapter `seatbelt_profile=`
record in envelope stderr, before runner startup; later duplicates can be child-authored and must
never overwrite it (do not use last-wins parsing). When no compaction occurs, only `seatbelt.sb`
is retained and the source/effective hashes are identical.
Preflight and launch share a non-spawning package/module-layout check; preflight validates the layout before executing `srt --version`. Unsupported CLI layouts fail closed. Native macOS policy compiler limits still apply; a compiler failure stops
the run before verification/runner startup and does not remove denies or grant additional permissions.
Both helper commands are deployed by `scripts/sync-agent-tools.sh`. Tested with Codex 0.161.0 and Claude Code 2.1.294 on macOS.

Create `denied.json` containing a nonempty JSON array of **absolute, existing** files/directories. Entries are literal regular-file paths;
directories are recursive. Include every known forbidden history/report copy yourself. Unlisted copies remain readable.

```bash
agent-sandbox --cwd /path/to/workspace --deny-list /path/to/denied.json -- \
  codex-agent-run --provider mimo --prompt-file /path/to/task.md \
  --output /path/to/new-events.jsonl --stderr /path/to/new-stderr
# claude-agent-run works through the same envelope.
```

Valid symlink targets keep strict stdlib canonicalization. For a dangling symlink discovered while scanning a denied directory,
only a confirmed ENOENT uses `os.path.realpath(strict=os.path.ALLOW_MISSING)`; this capability is required for that branch
and its absence produces a located setup failure, with no installation or fallback (the Python 3.11+ minimum is unchanged).
Missing-aware canonicalization can reach an existing target after `..`; setup reports and conservatively denies that target,
without claiming the raw link is currently reachable. Subsequent non-ENOENT errors fail with declared/link/raw-target context;
stdlib resolution and kernel open need not report the same error first.

A final missing target remains denied, together with its nearest existing directory ancestor, recursively for reads and writes.
That ancestor is scanned through the same symlink expansion graph; further dangling links can add ancestors in other trees.
Each expansion reports its origin and discovery directory. This can block siblings, enlarge scanning or conflict with required
inputs; root ancestors, unreadable/unsupported targets, scan failures and input conflicts stop setup without relaxing the policy.
Verification first queries and actually proves denial of every existing boundary. Only a registered missing target covered by
an actually verified ancestor may return ENOENT; ENOENT or a denied-looking query alone is never isolation proof. Allowed
probe reads and writes must still succeed before the fixed runner starts.

The envelope adds `--full-access --no-persist`, fixes the policy before launch, and checks the denial **inside Seatbelt** before starting the runner.
It rejects unsupported arguments, declared missing paths, incompatible srt, pre-existing hardlinks and configurations whose original write boundary
cannot be preserved. It keeps a conservative subset of the runtime's original writes: Codex read-only retains no cwd writes;
workspace-write retains cwd with `.git/.codex/.agents/.aws` protected. Additional write roots are not carried over. Claude retains cwd
and absolute/home-relative literal sandbox `denyWrite` rules across discovered settings layers. Only explicitly selected output **files**, plus private per-run state, are added; their parent
directories are not granted. Codex permission profiles/project-layer configs and Claude custom read, glob/relative write or tool deny rules are currently unsupported. User Codex `.rules` are copied into the fresh home and protected against writes.
Required credential/config files (including endpoints JSON and selected Codex auth) must remain readable for runtime startup. Listing them as denied stops setup; this wrapper does not isolate credentials from the Agent or its tools. Denied paths also become unwritable. The process exits on setup or verification failure, with no unsandboxed fallback.

Isolated Codex HTTPS prepares explicit CA input in both `--check` and launch. Nonempty
`CODEX_CA_CERTIFICATE` takes priority over nonempty `SSL_CERT_FILE`; exactly empty values fall through,
while whitespace remains a literal path (CA behavior verified on Codex 0.162.1). When neither is effective,
the wrapper selects `/etc/ssl/cert.pem`. Only the selected input is checked; a bad explicit input fails
with its source/path and is never replaced by a lower-priority bundle. Relative paths use `--cwd`,
exported literal `~` is not expanded, and the child receives the canonical path without changing the parent env.

Inputs must be permitted, readable regular PEM files with one or more `CERTIFICATE` and/or
`TRUSTED CERTIFICATE` entries. Every recognized certificate is syntax-checked; malformed companions fail.
Trusted labels are normalized only in memory for validation; native Codex reads the original file and AUX data.
`X509 CRL` entries are ignored, with no revocation validation. Surrounding comments and noncertificate
entries (including CSRs) are ignored and do not count as certificates. Setup does not prove endpoint trust,
kernel enforcement or full native parser/algorithm equivalence, and grants no extra permissions or network access.

The public system PEM may omit enterprise roots installed only in the macOS keychain; provide an explicit
permitted PEM containing the required roots. The wrapper does not export keychain roots, grant trustd or disable TLS verification.
For example, export an absolute custom bundle path before the envelope command above:

```bash
export CODEX_CA_CERTIFICATE=/absolute/path/to/permitted-ca.pem
```

Original task restoration and large deny-list verification remain with the caller after deployment;
this work does not merge or sync a live installation.

This envelope uses fresh runtime state, disables host integrations (MCP/hooks/plugins/browser tools), blocks Apple Events/Unix sockets,
and restricts network access to the selected model route. Claude tools are Bash/Read/Write/Edit/Glob/Grep; Codex native local tools
remain available. Optional `--allow-domain host[:port]` adds a caller-authorized network destination. Permission failures report missing
access; the runner does not expand the policy. Per-run policy/evidence paths are printed to stderr and retained under the temporary directory.
Do not let another unsandboxed process replace denied paths or create readable copies during a run. Path denial does not identify identical
content elsewhere or isolate information already supplied in prompts. A runtime upgrade needs boundary tests before claiming coverage.

Preflight supports `--deny-list /absolute/denied.json` and prints the wrapped command; `--check` validates setup only, not kernel enforcement.
Launch the envelope outside the **controller's** sandbox: Codex uses `exec_command` with `require_escalated`; Claude must add
`agent-sandbox` to its own `sandbox.excludedCommands` and invoke it as a standalone bare command. Lifecycle and explicitly selected result checks still apply.
There is no resume, dynamic input delivery or native argument passthrough in an isolated invocation. Exactly one nonempty `--prompt` or regular `--prompt-file` is required; stdin is closed and the prepared prompt is copied to protected per-run state. Verification queries Seatbelt itself as well as actual file opens; ordinary Unix permission errors are insufficient proof.

## Prepare Agent Environment

If `install.sh` completed successfully, skip the manual deployment steps in this section: it has deployed the launchers/runners and model cards and configured shell loading. You still need to set API keys and any custom URLs as described above, then run `source ~/.zshrc` (or open a new shell) to load the launchers; also reopen Agent sessions to reload skills. Prepare the optional `business` account home and Magnitude server separately if needed. The steps below are for manual installation or later updates.

The versioned sources are `scripts/agent-tools.zsh`, `scripts/claude-agent-run`, `scripts/codex-agent-run`, and `scripts/agy-agent-run`. Their
installed copies live under `~/.config/zsh` and `~/.local/bin`; edit the repository sources and sync them rather than
editing installed copies.
`sync-agent-tools.sh` also installs the URL helper, the Magnitude discovery module `magnitude_discovery.py` and default URL resources to `~/.local/bin`.

Prerequisites:

- `zsh`, `claude`, `codex`, `jq`, and `curl` are available on `PATH` (`agy` is optional and required only when invoking `*_agy` launchers or `agy-agent-run`, using your authenticated local Antigravity CLI login).
- `python3` 3.11 or newer is required for URL resolution and connection helpers/runners; `agent-endpoint.py` must be on `PATH` alongside the runners.
- `~/.local/bin` is on `PATH` so the child-agent runners can be invoked by name.
- The selected cloud runtime has a nonempty `api_key` in the private connection JSON.
- Each Codex profile has its model card deployed at `~/.codex/<agent-id>.config.toml` (Business cards live at `~/.codex-agent/business/<agent-id>.config.toml`).
- For `magnitude`, complete [Magnitude setup](#magnitude-setup).

Keep credentials only in the private connection JSON, outside the repository.

Install or update the launcher and child-agent runners:

```bash
./scripts/sync-agent-tools.sh
```

Load it from `~/.zshrc`:

```zsh
[[ -r "$HOME/.config/zsh/agent-tools.zsh" ]] && source "$HOME/.config/zsh/agent-tools.zsh"
```

Reload the current shell after syncing:

```bash
source ~/.zshrc
```

Available launchers:

| Runtime | Launcher prefixes | Commands |
| --- | --- | --- |
| Claude Code | `ds-flash`, `mimo`, `mimo-fast`, `mimo-flash`, `qwen`, `qwen-flash`, `kimi`, `kimi-flash`, `glm`, `glm-flash`, `magpie`, `magnitude`, `hy`, `hy-flash`, `minimax`, `minimax-flash` | `<prefix>_claude [args...]` |
| Codex CLI | `ds-flash`, `mimo`, `mimo-fast`, `mimo-flash`, `qwen`, `qwen-flash`, `kimi`, `kimi-flash`, `glm`, `glm-flash`, `hy`, `hy-flash`, `minimax`, `minimax-flash`, `magpie`, `magnitude`, `gpt-6-astra`, `gpt-6-astra-x`, `gpt-6-astra-max`, `gpt-6-sol`, `gpt-6-sol-x`, `gpt-6-sol-max`, `gpt-6-luna`, `business`, `business-x`, `business-max` | `<prefix>_codex [args...]` |
| Codex app | All Codex CLI prefixes | `<prefix>_codex_app [workspace]` or `<prefix>_codex app [workspace]` |
| Antigravity (`agy`) | `neon`, `neon-x`, `carbon`, `hydrogen`, `hydrogen-x` | `<prefix>_agy [args...]` |

Use `--provider magnitude` with either runner. The Codex profile and private connection key are both `magnitude`.

Pass `--title` to a CLI launcher to set a stable tmux pane title such as `ClaudeAgent-DS-Flash`, `CodexAgent-GPT-6-Astra`, or `AgyAgent-Neon`.
Antigravity (`agy`) launchers and `agy-agent-run` use your local `agy` CLI account login (such as Google AI Ultra / Pro), requiring no API key in `endpoints.json` and no shim: `neon` / `neon-x` select `gemini-4-neon-high` / `gemini-4-neon-xhigh`, `carbon` selects `gemini-4-carbon-high`, and `hydrogen` / `hydrogen-x` select `gemini-4-hydrogen-high` / `gemini-4-hydrogen-xhigh`. Slash commands and skills stay enabled by default in `agy-agent-run`; pass `-- --disable-slash-commands` when sending literal prompts that start with `/`.
`kimi` uses `k3.1-pro` for Codex and `k3.1-pro[1m]` for Claude. `kimi-flash` uses `k3.2-flash` and `k3.2-flash[1m]` respectively. Both use `https://api.kimi.com/coding/v1` for Codex and `https://api.kimi.com/coding/` for Claude. Their Codex shim ports are 8790 and 8801.

`hy` uses `hy4` for Claude and Codex; `hy_codex`, `hy_codex_app` and runner alias `hunyuan` select the Hy card. The `hy` shim uses port 8796. Hy uses repository-authored text-only compatibility metadata, `high` effort and the ordinary 1048576 / 786432 context/compact configuration; those limits were not measured. Its independently bundled guardian preserves native security metadata with existing direct/non-Lite transport. `hy-flash` uses `hy4-flash` for both runtimes (Claude without a `[1m]` suffix), shares the same compatibility metadata and context/compact contract, and uses shim port 8800.

`minimax` uses MiniMax-M4 for both runtimes with a subscription key supplied through the private `minimax` connection in `endpoints.json`; the factory bases are `https://api.minimax.cn/v1` (Codex, shim port 8797) and `https://api.minimax.cn/anthropic` (Claude), and the Claude upstream model is `MiniMax-M4[1m]`. The catalog is repository-authored from MiniMax documentation rather than a tracked official snapshot. It advertises low/medium/high/xhigh/max reasoning with `max` as the default and deliberately omits the `none` level because M4 always reasons; reasoning summaries, image input, parallel tool calls, freeform apply-patch and `shell_command` are advertised. Context/compact is 524288 / 393216: the vendor-recommended 512K daily window and the same 75% compact ratio as the other cloud cards. `minimax-flash` uses `MiniMax-M3.1-Flash` for Codex and `MiniMax-M3.1-Flash[1m]` for Claude, shares the same gateway bases and repository-authored metadata contract, and uses shim port 8798.

`qwen-flash` uses `qwen3.8-flash` for Codex and `qwen3.8-flash[1m]` for Claude on the same DashScope bases as `qwen`, with shim port 8799; its catalog maps directly to the tracked official `qwen3.8-flash` snapshot entry. `glm` now selects `glm-5.4` and `qwen` selects `qwen4-max` (`qwen4-max[1m]` for Claude). Their catalogs are derived identities over the tracked official `glm-5.3` and `qwen3.8-max` snapshots respectively; the repository does not claim an official `glm-5.4` or `qwen4-max` snapshot.

Both `hy` and `hy-flash` default to Tencent Token Plan at `https://tokenhub.tencentmaas.com/plan/v3` (Codex) and `https://tokenhub.tencentmaas.com/plan/anthropic` (Claude). Supply a Token Plan key with access to the selected model. Availability depends on account permissions and service status.

**Upgrading an existing installation?** Sync preserves ordinary API URLs in your private `default.hy` and `default.hy-flash`. Changing only the key would send your Token Plan key to the wrong endpoint. To switch to Token Plan, copy each needed runtime’s complete entry from `default.hy` or `default.hy-flash` in `config/endpoints.example.json` into the same location in your private `default` and fill in the matching Plan key. Disable any corresponding active ordinary API override by renaming its provider or runtime to an unrecognized name.

For the ordinary Tencent API, merge the desired entries below into your private `override` object and replace the placeholders with an ordinary API key. Sync preserves existing private settings. Each runtime selects its complete URL, model and key from private `override`, then private `default`, then factory defaults. Keys never fall back to another entry or the environment.

```json
{
  "hy": {
    "codex":  {"base_url":"https://tokenhub.tencentmaas.com/v1","upstream_model":"hy4","api_key":"YOUR_TENCENT_API_KEY"},
    "claude": {"base_url":"https://tokenhub.tencentmaas.com","upstream_model":"hy4","api_key":"YOUR_TENCENT_API_KEY"}
  },
  "hy-flash": {
    "codex":  {"base_url":"https://tokenhub.tencentmaas.com/v1","upstream_model":"hy4-flash","api_key":"YOUR_TENCENT_API_KEY"},
    "claude": {"base_url":"https://tokenhub.tencentmaas.com","upstream_model":"hy4-flash","api_key":"YOUR_TENCENT_API_KEY"}
  }
}
```

For the ordinary Moonshot API in China, merge these entries into your private `override` object. `override.kimi-api` and `override.kimi-flash-api` are inactive standbys and create no provider IDs. Before activation, fill every `api_key` in the chosen entry with a Moonshot API key separate from Kimi Coding. Then remove `-api` so the name matches `kimi` or `kimi-flash` exactly.

```json
{
  "kimi-api": {
    "codex":  {"base_url":"https://api.moonshot.cn/v1","upstream_model":"kimi-k3.1-pro","api_key":""},
    "claude": {"base_url":"https://api.moonshot.cn/anthropic","upstream_model":"kimi-k3.1-pro[1m]","api_key":""}
  },
  "kimi-flash-api": {
    "codex":  {"base_url":"https://api.moonshot.cn/v1","upstream_model":"kimi-k3.2-flash","api_key":""},
    "claude": {"base_url":"https://api.moonshot.cn/anthropic","upstream_model":"kimi-k3.2-flash[1m]","api_key":""}
  }
}
```

The app launchers open a new Codex app instance with the selected profile and optional workspace. The desktop app reads `$CODEX_HOME/config.toml` in full (no `-p` layering), so each shared-account app instance gets its own **composed home** under its user-data directory (shared base + the selected model card, composed idempotently at launch by `compose-codex-app-config.py`) — the app starts on the selected model. These app homes have separate session histories.

```bash
mimo_claude --title
gpt-6-astra_codex --title
gpt-6-astra-x_codex --title
gpt-6-astra-x_codex app /path/to/workspace
gpt-6-astra-x_codex_app /path/to/workspace
business-x_codex resume <session-id>
business_codex_app /path/to/workspace
business-x_codex app /path/to/workspace
business-max_codex_app /path/to/workspace
```

`tmux-agents` discovers these pane titles but does not assign roles. Put the desired assignment in the current user
prompt.

For non-interactive child-agent calls, use the installed runner commands:

```bash
claude-agent-run --provider mimo --cwd /path/to/workspace --prompt-file task.md
codex-agent-run --provider gpt-6-astra --cwd /path/to/workspace --prompt-file task.md
codex-agent-run --provider gpt-6-astra-x --cwd /path/to/workspace --prompt-file task.md
agy-agent-run --provider neon-x --cwd /path/to/workspace --prompt-file task.md
```

The runners accept prompts through `--prompt`, `--prompt-file`, positional text, or stdin, and support output files,
ephemeral or persistent sessions, and provider-specific passthrough arguments. Run either command with `--help` for the
complete interface. Orchestrators must always pass `--cwd` explicitly so child agents do not accidentally inherit the
controller's workspace.

Direct runner calls are the ordinary path. Private logs and a Claude instance identity are generated automatically;
no separate preflight, label, fixed prompt headings, runtime/provider/model self-report, canary or extra report is required.
Provide sufficient task context: child agents do not inherit the controller conversation. For file deliverables, ask for
paths in the final answer and use/verify the files according to the task. Existing source edits need no separate artifact report.

`sub-agent-preflight` is an optional early setup check and command generator:

```bash
sub-agent-preflight --runtime codex --provider gpt-6-sol --cwd /path/to/workspace --task-file task.md
```

It checks only the selected runner/provider/launcher/profile, creates a private run directory and auto label, copies the
task and appends a brief final-answer instruction. Exactly one non-whitespace `--task`, `--task-file` or `--prompt-file`
is required; no headings are prescribed. It prints `key=value` and a quoted runnable command on success, no command on
failure. `--label` is optional. Add `--canary` only when a file-read proof is needed; by default no proof files or arguments
are created. The token is never printed or embedded in the prompt.

### Interactive Magpie

Start Magpie on this machine or another device. On the client, merge this example into
`~/.config/agent-tools/endpoints.json` (owned by you, mode `600`). Keep your other providers.
For LAN access enable the gateway on the server and issue a dedicated Gateway Key for this client.
Replace the example host and key. Prefer HTTPS because plain HTTP exposes the Bearer token on the network.

```json
{
  "default": {
    "magpie": {
      "base_url": "http://192.168.1.20:3425",
      "api_key": "REPLACE_WITH_CLIENT_GATEWAY_KEY"
    }
  }
}
```

`magpie_claude`, `magpie_codex` and `magpie_codex_app` share exactly these two fields.
Use an HTTP(S) root URL without credentials, path, query or fragment. Supply the raw key
(visible ASCII without spaces) instead of a `Bearer` prefix or an upstream provider key.
For a local gateway that accepts unauthenticated requests, explicitly set
`"magpie": {"base_url": "http://127.0.0.1:3425", "api_key": ""}`. Only loopback addresses
and `localhost` allow an empty key. A complete `override.magpie` replaces both fields for all
three launchers. Remove that object to restore `default.magpie`. Invalid or missing connections
stop startup before discovery. No environment, factory or implicit localhost fallback applies.

Use a Codex version with provider
`model_catalog_url` support (0.180.0 or compatible). For an existing checkout, run
`./scripts/sync-agent-tools.sh` and `./scripts/sync-codex-agent.sh`, then `source ~/.zshrc`.
The installer already includes both steps. Magpie needs no shim or App login.
These launchers are interactive only. Runner provider lists and skills stay unchanged.

```zsh
magpie_claude
magpie_claude --model 'provider/model'
magpie_codex
magpie_codex -m 'provider/model'
magpie_codex resume "$SESSION_ID"
magpie_codex resume "$SESSION_ID" -m 'provider/another/model'
magpie_codex_app --model 'provider/model' "$PWD"
```

Set `SESSION_ID` to the saved session ID. Codex CLI validates explicit `-m` and `--model` values
natively, including aliases. For `MAGPIE_MODEL` and explicit Claude or App choices, use exact
gateway IDs, including all slashes. Hidden models are allowed if the API supports them.
For new and resumed chats, an explicit model wins over `MAGPIE_MODEL`. The Claude launcher
rejects an invalid selection. Without either, Codex CLI and App use the
highest-priority visible gateway model, keeping gateway order for ties.
Codex resume without a model uses this launcher default. Pass `-m` to resume with a specific model.
Codex can save TUI preferences, the last model and reasoning effort in `~/.codex/magpie.config.toml`.
The launcher leaves that file intact and supplies the default with `--model` when needed.
The App starts without the CLI's reasoning default. Relaunching refreshes the provider and startup
model, keeps the App's saved reasoning effort and other preferences, and clears stale catalog overrides.
Before replacing the App config, the launcher checks the full Magpie provider against the shared
template and the current route. If stale route or catalog settings remain, startup stops
and the original file stays intact.

Discovery sends the Gateway Key as a Bearer token. If any model ID or slug contains the
configured nonempty key, all three launchers reject the list without printing the ID or key.
Claude uses the gateway root and `/v1/models`. The launcher supplies the token only in the
child's `ANTHROPIC_AUTH_TOKEN`
(`magpie-claude` is a public marker for keyless loopback). Use Claude Code with
`CLAUDE_CODE_PROVIDER_MANAGED_BY_HOST` support to keep saved credentials from replacing it.
The launcher reserves `--settings` to disable `apiKeyHelper`, custom headers and other provider
switches for this launch. User and project settings remain enabled.

`magpie_claude` requests `/v1/models` with a Claude Code user agent so startup and `/model`
use the same IDs (for example, `anthropic/magpie-27`). It checks older raw IDs such as
`group/cheap` against the regular gateway list as needed, without translating IDs by name or order.
If the launcher cannot fetch or parse that list to verify a raw ID, it stops to avoid silently
switching models and incurring unexpected charges.
For saved choices, `--model` and `MAGPIE_MODEL`, an exact Claude catalog entry takes precedence, even if disabled.
Only when that entry is absent can a numeric alias such as `anthropic/magpie-27[1m]` match its
API-supported base ID. The launcher preserves a single `[1m]` or `[1M]` suffix and never adds one.
`/model` saves the choice in the top-level `model` field of `~/.claude/settings.json`
(or `$CLAUDE_CONFIG_DIR/settings.json`). With neither `--model` nor `MAGPIE_MODEL`, the launcher
checks the saved choice against the current gateway if user settings are enabled.
It passes a supported choice unchanged via `--model` so it takes precedence over the project's `model`.
If the choice is missing or unsupported, or `--setting-sources` excludes user settings, the launcher
passes the highest-priority visible Claude model via `--model`, keeping gateway order for ties.
In both cases the launcher leaves `ANTHROPIC_MODEL` unset and the settings file untouched.
Claude Code manages context limits and auto-compaction and may still warn about an unknown
model or context window.

Only `magpie_claude` defaults `CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY` to `1` for the native
`/model` menu. Claude Code decides when to show a search box. In 2.1.358, you can use the arrow
keys on short lists and search long lists. Only a literal `0` in the process environment
disables Claude's native discovery. Run `CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY=0 magpie_claude`
to opt out for one launch. Startup model selection stays the same.
All three Magpie launchers add the configured host to `NO_PROXY` and `no_proxy` for that launch, preserving
existing exemptions and proxy settings.
Codex uses Responses under `/v1` and loads `/v1/codex/models` natively for `/model`.
The image tool retains its actor header. For authenticated connections, the CLI reads
`MAGPIE_API_KEY`. The App's `env_key` is `MAGPIE_API_KEY_<sha256>`, where the digest uses only
the public gateway root URL without a trailing slash. Each launch supplies only that gateway's
variable, so a process that reads another gateway's config cannot send its own key there.
On macOS, ChatGPT inherits the variable from `open`. Passing just its name to `--env` would clear it.
The key stays out of launcher arguments, logs, TOML and the parent shell.
Before switching gateways or keys, quit the ChatGPT desktop instance launched by `magpie_codex_app`.
Update `endpoints.json` and relaunch the instance. Leave the Magpie gateway running.
All Magpie models use the internal Codex provider `mpgate`. CLI sessions use `~/.codex`. All Magpie App models share
`~/.codex-agent/app-data/magpie/home`, separate from the CLI and Business.

**Upgrading from the old provider.** Magpie 0.1.8185 can move threads recorded as `magpie` back
to `openai` at startup. With Codex 0.180.0, `/resume` can then use the wrong ChatGPT service
or fail with an explicit session ID ([upstream issue #12190](https://github.com/yetone/magpie/issues/12190)).
Run both sync commands above and reload your shell. Keep `-p magpie`, `magpie.config.toml`,
the `magpie` connection, model IDs and actor header unchanged. Claude is unaffected.
Sync updates only the old provider assignment in a valid Magpie card and preserves saved preferences.
On the next launch, the dedicated App replaces its recognized generated route. Ambiguous routes
or conflicting cards stop the upgrade so you can inspect the original configuration.

Installation and sync leave saved history untouched. There is no managed `magpie` alias.
Existing affected sessions need separate offline repair after backup and verification of their
Magpie origin. The six ASCII bytes in `mpgate` match the length of both former IDs, allowing a
targeted repair to preserve byte offsets. Never relabel all `openai` threads.

If the gateway is unavailable, start it manually and retry. Keep static `model_catalog_json`
settings in their owning profiles. A shared static catalog blocks the Magpie CLI launch.
Codex CLI and App launchers check the Magpie provider against the managed registry before discovery.
Sync preserves user-defined `model_providers.magpie` tables and refuses an existing
`model_providers.mpgate` outside its managed block.

On upgrade, `sync-agent-tools.sh` removes the obsolete history repair tool only if it is a
standalone regular file matching the repository's previous SHA-256 checksum. Modified files,
links, saved sessions and existing backups are left alone. Restoring an older backup skips the
retired `~/.local/bin/repair-codex-reasoning-history.py` and leaves any local copy in place.

### Magnitude setup

**Upgrading from the old local provider.** Use `magnitude` everywhere, including `default.magnitude` or `override.magnitude` in the private file. Old `local` entries are ignored and never migrated. Configure both runtimes explicitly for LAN use or the factory loopback defaults will apply. Reloading removes the old launcher functions. Codex sync replaces the managed `local_llama` registry entry with `model_providers.magnitude` and archives the recognized old card under `~/.codex/.retired-local.*/`. Other profiles and old session files stay in place. Start a new Magnitude session because provider IDs and desktop homes have changed.

**Start the server manually.** Install Magnitude and Nano on the Mac Studio that will run inference. Start Magnitude Desktop, use your own `start_magnitude` function if defined, or run `~/.magnitude/bin/magnitude serve` in a foreground terminal. Stop it yourself when finished. Launchers, runners, sandbox, preflight and sync never start or stop Magnitude. They leave network settings and personal `start_magnitude` and `stop_magnitude` functions alone.

On the same computer the defaults are `http://127.0.0.1:10100/inference/anthropic` for Claude and `http://127.0.0.1:10100/inference/v1` for Codex. **A second computer needs only the client tools.** No Magnitude install, CLI or model files are required there.

**Example for two computers.** Suppose the Mac Studio already serves Nano at `192.168.1.20:10100` on a trusted LAN with `network.enabled=true` and `requireApiKey=false`. On the client, merge just `override.magnitude` below into `~/.config/agent-tools/endpoints.json` (owned by you, mode `600`). Keep all other entries. Private overrides win over private defaults, then project defaults. Use the server’s actual address in each full runtime URL. A hostname with HTTPS and a custom port such as `https://studio.lan:9443/inference/v1` also works.

```json
{
  "default": {},
  "override": {
    "magnitude": {
      "claude": {
        "base_url": "http://192.168.1.20:10100/inference/anthropic",
        "upstream_model": "",
        "api_key": "local"
      },
      "codex": {
        "base_url": "http://192.168.1.20:10100/inference/v1",
        "upstream_model": "",
        "api_key": ""
      }
    }
  }
}
```

If a LAN hostname returns HTTP 421 (invalid Host header), use the server IP or check that Magnitude’s `network.allowedHosts` includes that trusted hostname.

**Sync on the client** from the updated checkout. You can do this while the server is offline. Reload the launchers as shown or open a fresh shell. Reopen agent sessions to load the updated skill.

```bash
./scripts/sync-skills.sh
./scripts/sync-agent-tools.sh
./scripts/sync-codex-agent.sh
source ~/.zshrc
```

Run `./scripts/sync-codex-agent.sh` again after changing the Codex URL. Restart any open desktop instance for that selection. Claude reads its URL at each launch. Choose one of these commands. Both desktop forms use the same profile.

```bash
magnitude_claude
magnitude_codex
magnitude_codex_app "$PWD"
magnitude_codex app "$PWD"
claude-agent-run --provider magnitude --prompt 'Reply with PONG'
codex-agent-run --provider magnitude --sandbox read-only --prompt 'Reply with PONG'
```

**Claude tool search.** Magnitude 0.3.48 rejects Anthropic `tool_reference` blocks, so `magnitude_claude` and `claude-agent-run --provider magnitude` default to `ENABLE_TOOL_SEARCH=false`. Preloading tool definitions can use more context. To opt in, prefix either command with `ENABLE_TOOL_SEARCH=true` or `ENABLE_TOOL_SEARCH=auto:5`.

**Discovery.** Both runtimes request `/inference/v1/models` at their own configured origin. They require a valid HTTP 200 model list and never follow discovery redirects. Magnitude paths need no `/health` access. If the endpoint is unreachable, check the server, address and firewall. Initialization and model assessment retries are bounded by 30 seconds. The first inference may still wait for model loading.

- With API discovery alone, one advertised model wins. For several, copy Nano’s exact `data[].id` into each runtime’s `upstream_model`. An unresolved choice stops the launch. A display name may differ from the ID.
- Only at the default loopback origin outside `agent-sandbox`, an executable `~/.magnitude/bin/magnitude` can supply additional residency data via `models list --json`. One active model (`Ready`, `Requested` or `Loading`) takes priority. Otherwise the only eligible model or an exact idle default wins. Multiple active models, invalid inventory or a stopping model require attention on the server.

**Security.** A keyless listener lets anyone who can reach it use the server. Restrict access to trusted clients and never expose it publicly. Plain HTTP exposes prompts, code and tokens to network observers. Use verified HTTPS or a trusted SSH tunnel. For example, if the server accepts keyless loopback inference, run `ssh -N -L 127.0.0.1:10101:127.0.0.1:10100 user@studio.lan` on the client and use `http://127.0.0.1:10101` with both runtime paths above. A tunnel does not bypass authentication.

Direct Codex requires an empty `api_key` and a keyless inference endpoint. Claude’s `local` is a placeholder. For a server requiring authentication, store the Bearer token only in private `magnitude.claude.api_key` for that trusted URL. Replace or clear it when changing servers. Discovery passes it to curl over stdin and the launcher passes it to Claude through its environment. Keep credentials out of URLs, commands and Git.

**Switching.** Change `upstream_model` or, when the local CLI reports residency, load the desired model. Then launch again. Existing sessions retain their settings. The launchers use the reported `context_length`, compact at 7/8 within native limits (256K → 224K), and request the highest advertised compatible effort up to `max`. Output limits remain with the client.

Without a compatible reasoning level, Claude uses `CLAUDE_CODE_EFFORT_LEVEL=auto` and `MAX_THINKING_TOKENS=0` to suppress effort and adaptive thinking. Codex sets `model_reasoning_effort="none"` when `none` is the only compatible advertised level or when it must clear an inherited effort. Otherwise it omits the unsupported setting.

Codex builds a catalog for the selected ID and metadata from the synced template. Desktop selections use separate app homes under `~/.codex-agent/app-data/magnitude/`. Moving the home directory keeps the same selection’s history directory. For private HTTPS endpoints, the metadata check honors `CURL_CA_BUNDLE`, `SSL_CERT_FILE` and `SSL_CERT_DIR`.

**Bare Codex.** Direct `codex -p magnitude` skips discovery and dynamic context and effort settings. During offline sync, `sync-codex-agent.sh` copies a safe, explicit `magnitude.codex.upstream_model` into the static card and catalog. **Without a synced explicit ID, bare Codex has no usable target.** An empty, unsafe or reserved ID (including a native catalog collision) leaves the `magnitude` placeholder in place. Re-sync to change this static target. The launchers, runners and desktop continue to discover the active or only model even when the synced ID is stale.

Switching models through the launchers, runners or desktop requires no sync. Both runtimes connect directly. Only the runtime paths shown above are supported, with an optional trailing slash. Custom paths fail even with an explicit model ID. The Codex card defaults to `danger-full-access`. For read-only runs pass `--sandbox read-only` to the Codex runner.

### Runner results

After actual runtime exit, the runner returns one schema-v2 JSON report on stdout with `final_answer`, diagnostics, full log
paths and statistics. `--output` / `--stderr` retain raw logs, even when stdout returns the summary; omitted destinations
get private files. Explicit `-` destinations (`--output`, `--stderr`, Codex `--last-message`) require `--detail`;
collected mode rejects them instead of silently replacing them. Claude and Antigravity (`agy`) use stream-json internally. Wait for the managed process handle's exit, then consume the final
answer and task artifacts. This adds no mid-run channel or automatic completion notification.

```bash
codex-agent-run --provider mimo --cwd /path/to/workspace --prompt-file task.md
claude-agent-run --provider ds-flash --cwd /path/to/workspace --prompt-file task.md
agy-agent-run --provider neon --cwd /path/to/workspace --prompt-file task.md
# Raw output and original redirection behavior:
codex-agent-run --provider mimo --cwd /path/to/workspace --prompt-file task.md --detail
```

The outer exit is the actual native CLI exit, including nonzero 1/2/126/127. Final prose explaining missing input,
blocked work or inability is a normal reply. Missing artifacts, canary mismatches, tool errors, damaged logs and protocol
observations never change a known native exit. The caller owns task acceptance and any further interactions under its
user/project authorizations and routing rules. Preserve attempts/logs and measurement batch membership/concurrency;
a retry must not replace a failed measured sample. No automatic retry or provider switch is added.

Collected schema version **2** has these fields:

| Fields | Meaning |
| --- | --- |
| `schema_version`, `source`, `runtime`, `provider` | `2`, `subagent_report`, selected runtime/provider. |
| `runtime_exit_code`, `final_answer` | Actual native exit and **full, untruncated** native text, preserving whitespace and Unicode. |
| `session_id`, `terminal` | Observed native identity and terminal type/subtype/status; null when unavailable/ambiguous. |
| `wall_clock_seconds`, `usage`, `runtime_metrics` | Measured time to collection invocation; single-terminal native totals, Claude duration/cost/modelUsage, and Antigravity (`agy`) `duration_seconds`/`num_turns`. Missing values are null/empty, genuine zero remains zero; streaming fragments are not summed. |
| `logs` | Absolute `output`, `stderr`, optional `last_message` paths. Raw partial material remains in logs. |
| `diagnostics` | One list of `{message, path, line}` facts. Warning text is opaque and preserved verbatim with its source; wording never changes behavior. No severity/status classifier or text-based recovery inference. |
| `checks` | `artifacts: [{path, exists, regular_file}]`; `canary: null` unless requested, otherwise `{proof_observed, proof_matches_expected, read_candidate_observed}`. Matching is null when no comparable proof is available. |

Migration from v1: remove dependencies on `agent_status`, `validation_status`, `result_status`, `runner_exit_code`,
`final_answer_chars`, `final_answer_truncated`, the three diagnostic classes/counts/truncation fields and tool/event
rollups. Use `runtime_exit_code`, `final_answer`, source diagnostics and `checks`; missing files/check observations no
longer produce rejection exits. No replacement wrapper verdict exists. The collector itself exits 0 when it successfully
serializes observations, including missing/malformed sources; its process exit is not task acceptance.

Codex's latest completed agent message owns final; Claude's unique root `result` string owns final; Antigravity (`agy`)'s unique `result` event `result.response` string owns final. Claude assistant
text, nested results, and `agy` partial `text_delta` fragments never substitute. Missing/nontext/ambiguous final is null; an observed empty string stays empty.
An identifiable final remains available despite negative native metadata or unrelated damaged frames. Missing/conflicting
identity or terminal is diagnostic information. Only explicitly persisted sessions can be resumed; an ID does not imply
an ephemeral run was saved (`agy` CLI starts a fresh conversation for each new run and has no `--no-session-persistence` flag; `--no-persist` is accepted for runner parity). Usage/metrics require an unambiguous native terminal.

Before native exec, argument/input/path/dependency/launcher failures return setup code 2, with cause and allocated log
paths on stderr and no invented native report. If the wrapper cannot execute/serialize/write the primary result after
native exit, stderr reports that delivery failure, known native code and retained paths; outer exit is 1 for native 0,
or the exact native nonzero. Codex auxiliary `--last-message` missing/copy/race/cleanup problems preserve native exit,
retain available temporary source and report its location; existing destinations are never clobbered. `--detail` returns
raw streams, skips collection and optional post-run checks, and keeps the same native exit behavior.

`AGENT_TOOLS_FILE` remains supported, but custom launchers must explicitly implement **pre-exec-error-v1**. After sourcing,
`_agent_tools_runner_contract` must print exactly `pre-exec-error-v1` and return 0 only when its terminal helper supports
that contract. Under runner invocation, `AGENT_RUN_ERROR_FD` names an internal error-only pipe: report any return/failure
before native exec there, and close it on successful exec (CLOEXEC), removing that variable from the native environment.
No success messages or post-exit protocol are used. Repository launchers use `agent-endpoint.py` for terminal exec; the
capability check detects helper skew before launch. Unsupported/stale custom launchers fail as setup before running.
Ordinary interactive launcher calls without the internal descriptor retain their behavior. Sync runners, launchers and
helper together; native attribution is never inferred from missing events, numeric sentinels or warning prose.

Optional repeatable `--artifact /path/to/new-file` requires a fresh path before dispatch. Post-run existence, file type,
hard links/log aliases and read errors are observations; they do not prove provenance or content. No artifact option
means no automatic extraction of final-answer paths. Paired `--canary-file` / `--canary-expected` validate readable,
nonempty regular inputs and a valid token before launch; preflight `--canary` supplies the pair. Proofs are standalone,
unindented `CANARY=<token>` lines outside code blocks. A match and candidate read trace do not prove task correctness;
secondary proof-line offsets are included in diagnostic messages. Under `agent-sandbox`, checks stay within existing
boundaries. `text` output and Claude/`agy` `json` are available with `--detail`. `agent-sandbox --deny-list` supports Codex and Claude only (`agy` is not supported).
See [advanced sub-agent calls](skills/sub-agents/references/advanced.md) when selecting these capabilities.

## Codex Agent Profiles

Outside Business, managed profiles share one Codex home (`~/.codex`, Codex's default home — it must be a real directory; the desktop app's sandbox rejects symlink components in its writable paths): the base
`config.toml` carries policy and machine-local runtime state, and each profile is a model card at
`~/.codex/<agent-id>.config.toml` layered in with `codex -p <agent-id>` — picking a card at launch
selects the profile and shares the session pool. Use native `resume`, for example
`gpt-6-sol_codex resume <session-id>` or `codex resume -p gpt-6-sol <session-id>`. The sixteen
third-party profiles (`ds-flash`, `glm`, `glm-flash`, `kimi`, `kimi-flash`, `mimo`, `mimo-fast`, `mimo-flash`, `minimax`, `minimax-flash`, `qwen`, `qwen-flash`, `hy`, `hy-flash`, `magnitude`, `magpie`) and the seven subscription-backed OpenAI
profiles (`gpt-6-astra`, `gpt-6-astra-x`, `gpt-6-astra-max`, `gpt-6-sol`, `gpt-6-sol-x`, `gpt-6-sol-max`, `gpt-6-luna`) are versioned in this repository under `codex-agent/profiles/`;
the CLI and runner share one Business CODEX_HOME across all three tiers (`~/.codex-agent/business`, a separate account). The shared base config remains
machine-owned except for the marked provider registry managed by this repository.

Launchers pass native `resume` arguments through to Codex, including session names, picker options,
`--help`, `--last` and prompts. Codex handles provider compatibility and session history.

`gpt-6-astra` is kept for important, low-volume work; `gpt-6-sol` runs the high-volume daily tasks and
`gpt-6-luna` the low-cost bulk work. Astra and Sol each have three providers: the base name uses high,
`-x` uses xhigh, and `-max` uses max. All Astra variants select `gpt-6.3-astra`; all Sol variants select
`gpt-6.1-sol`. Luna stays at max. These subscription providers use account login without API keys or shim.

**Business** uses `gpt-6.3-astra` on a separate account. Prepare an independent
`~/.codex-agent/business/config.toml` and run `./scripts/sync-codex-agent.sh`. Sync installs the three
Astra cards there and updates only the base model and effort to Astra / high. It skips a missing config.
If the Business home has no `auth.json`, run `business_codex login` to sign in. Normal launches, including
runner and sandbox calls, require the Business login and never fall back to the personal account.

The CLI and runner select a card per invocation, including resume. For example,
`codex-agent-run --provider business-max --prompt-file task.md` uses max without changing the default.
The runner alias `biz` selects `business` (high). Preflight uses canonical names.

All three tiers support both app commands above. The high app keeps the original Business home and
history. If its base model or effort differs from the high card, the launcher stops and requests a sync.
For `business-x` and `business-max`, `compose-codex-app-config.py` uses only the Business base and
matching card. These two tiers each keep their own configuration and history in
`~/.codex-agent/app-data/<provider>/home/`.

When a tier has no `auth.json`, the launcher creates a private copy (mode `0600`) from the Business
home. Unsafe links or a failed copy stop launch. Each app maintains its own copy. Refreshing, changing
or removing the CLI login does not update or delete existing copies. To refresh a copy, quit that app,
verify the Business login and remove only that tier’s `home/auth.json` before relaunching.

`gpt_codex` selects `gpt-6-sol`, including its resume handling and arguments; runner aliases `sol` and `astra`
still select their base high providers.

`gpt-6-astra-x` replaces `gpt-6-astra-xhigh`; the old name is no longer a supported runner provider or
managed launcher. Sync retains extra installed cards, so an old card may still be selected directly by native
Codex; its presence does not mean the runner supports that provider. Existing App data, sessions and personal
settings are retained. Open a new shell to discard previously loaded old launcher functions, or explicitly run
`unfunction gpt-6-astra-xhigh_codex gpt-6-astra-xhigh_codex_app` before reloading with `source ~/.zshrc`.
Sourcing alone does not remove old functions. Reopen Agent sessions to load updated skills.

| Profile | Session model | Gateway | Shim port | Gateway fix |
| --- | --- | --- | --- | --- |
| `ds-flash` | `deepseek-flash` | api.deepseek.com | 8788 | model-name rewrite + native agent-message adapter + patched catalog |
| `glm` | `glm-5.4` | open.bigmodel.cn | 8789 | model-name rewrite + derived catalog |
| `glm-flash` | `glm-5.3-flash` | open.bigmodel.cn | 8795 | model-name rewrite + derived catalog |
| `kimi` | `k3.1-pro` | api.kimi.com | 8790 | + derived catalog |
| `kimi-flash` | `k3.2-flash` | api.kimi.com | 8801 | + derived catalog |
| `mimo` | `mimo-v2.6-pro` | token-plan-cn.xiaomimimo.com | 8791 | + patched catalog + `json_object` downgrade |
| `mimo-fast` | `mimo-v2.6-pro-ultraspeed` | token-plan-cn.xiaomimimo.com | 8794 | + patched catalog + `json_object` downgrade |
| `mimo-flash` | `mimo-v2.6-flash` | token-plan-cn.xiaomimimo.com | 8793 | + patched catalog + `json_object` downgrade |
| `qwen` | `qwen4-max` | dashscope.aliyuncs.com | 8792 | + derived catalog + message-id prefix fix |
| `hy` | `hy4` | tokenhub.tencentmaas.com | 8796 | authored compatibility catalog |
| `minimax` | `MiniMax-M4` | api.minimax.cn | 8797 | authored compatibility catalog |
| `minimax-flash` | `MiniMax-M3.1-Flash` | api.minimax.cn | 8798 | authored compatibility catalog |
| `qwen-flash` | `qwen3.8-flash` | dashscope.aliyuncs.com | 8799 | + patched official catalog + message-id prefix fix |
| `hy-flash` | `hy4-flash` | tokenhub.tencentmaas.com | 8800 | authored compatibility catalog |
| `magpie` | Selected at launch | Private Magpie gateway | none | interactive only, native catalog, no shim |
| `magnitude` | Selected at launch | Magnitude (default 127.0.0.1:10100) | none | patched catalog, runs unsandboxed, no shim |
| `gpt-6-astra` | `gpt-6.3-astra` | OpenAI (ChatGPT login) | none | no shim, subscription-backed, high effort |
| `gpt-6-astra-x` | `gpt-6.3-astra` | OpenAI (ChatGPT login) | none | no shim, subscription-backed, xhigh effort |
| `gpt-6-astra-max` | `gpt-6.3-astra` | OpenAI (ChatGPT login) | none | no shim, subscription-backed, max effort |
| `gpt-6-sol` | `gpt-6.1-sol` | OpenAI (ChatGPT login) | none | no shim, subscription-backed, high effort |
| `gpt-6-sol-x` | `gpt-6.1-sol` | OpenAI (ChatGPT login) | none | no shim, subscription-backed, xhigh effort |
| `gpt-6-sol-max` | `gpt-6.1-sol` | OpenAI (ChatGPT login) | none | no shim, subscription-backed, max effort |
| `gpt-6-luna` | `gpt-6-luna` | OpenAI (ChatGPT login) | none | no shim, subscription-backed, max effort |
| `business` | `gpt-6.3-astra` | OpenAI (Business login) | none | high effort, app default |
| `business-x` | `gpt-6.3-astra` | OpenAI (Business login) | none | xhigh effort, CLI, runner and app |
| `business-max` | `gpt-6.3-astra` | OpenAI (Business login) | none | max effort, CLI, runner and app |

All fourteen managed cloud routes (`ds-flash`, `glm`, `glm-flash`, `kimi`, `kimi-flash`, `mimo`, `mimo-fast`, `mimo-flash`, `minimax`, `minimax-flash`, `qwen`, `qwen-flash`, `hy`, `hy-flash`) explicitly enable `agent_message_fix`; unrelated, new, and environment-only routes default to off. `magpie`, `magnitude` and OpenAI subscription profiles do not use this shim. It adapts Codex 0.167.0 native inter-agent items to standard user messages, preserving content order and routing metadata as text; native rollouts remain unchanged. It assumes the observed `agent_message` `encrypted_content` slots hold plaintext, and cannot decrypt actual opaque ciphertext. Reasoning, tool arguments, and other native top-level item types are untouched. Unknown or invalid content within an actual `agent_message` fails with a sanitized HTTP 400 rather than forwarding a partial task. Deploy shim code/routes with `./scripts/sync-codex-agent.sh` only when authorized; the installed service needs the updated code/routes loaded.

The compatibility flags `agent_message_fix`, `native_agent_request_flatten`, and `native_agent_response_restore` are route-level only and default to off: enable them explicitly in each route; file-level defaults do not apply. Existing legacy flags retain their historical inheritance. Kimi and Kimi Flash enable both namespace flags for their advertised `multi_agent_v1` / `collaboration` groups; MiMo Flash enables response restoration only. The request-local map restores only missing/null namespaces on advertised native function calls, preserving their arguments and IDs. Unrelated MCP/Code Mode groups and history remain intact. Active mapped Responses require identity response encoding and SSE or JSON; SSE is relayed incrementally with an 8 MiB per-event limit (also the nonstream JSON limit). Guardian requests explicitly bypass both stages. For both Kimi routes, request flattening and mapping use only top-level `tools` native descriptors. MiMo Flash's response-only map reads native descriptors from the current request's top-level `tools` and immediate `input[type=additional_tools].tools` containers, preserving the complete request bytes.

Cloud credentials come from the private connection JSON and are added by the shim. Magpie uses its own client Gateway Key outside loopback. Magnitude needs no Codex key. The seven OpenAI profiles across three upstream models share the shared home's `auth.json`, and Business uses a separate login under `~/.codex-agent/business/` with private copies for the xhigh and max apps.

Set up or update the profiles:

```bash
# install profiles, shim scripts, routes, and regenerate the model catalogs
./scripts/sync-codex-agent.sh

# optional but recommended: keep the shim running as a launchd service
~/.codex-agent/bin/codex-auto-review-shim-service install
```

**Existing services need one extra `install` after sync** to use the name **Codex 第三方模型代理**
in macOS Background App Activity. Sync installs the wrapper at `~/.codex-agent/launchd/Codex 第三方模型代理`
and restarts a loaded service with its current plist. Neither sync nor `restart` rewrites the plist.

Run the `install` command above again after restoring the agent environment on another Mac. It discovers
that machine's Python 3.11+ interpreter, writes the wrapper, absolute interpreter path and shim path
as separate launchd arguments, and reloads the service.
Run `./scripts/sync-codex-agent.sh` from an updated checkout to deploy the service, connection helper and default resources. Missing connection files use credential-free project defaults; initialize and fill cloud keys before launching. Existing custom files are preserved.

The tracked templates write machine paths as `@HOME@`; the sync script substitutes your home directory on
install (Codex accepts only absolute paths in these fields).

Model cards carry only model deltas (model, `model_provider`, reasoning effort, context/compact windows,
`web_search`, `model_catalog_json`). The sixteen third-party gateway definitions live in
`codex-agent/model-providers.toml`; sync installs them as a marked block in the shared base config so resume can
resolve a provider used earlier in the same conversation. `glm-flash`, `kimi-flash`, `mimo-fast`, `mimo-flash`, `qwen-flash`, `hy-flash`, and `minimax-flash` each have a distinct provider ID and shim port. Legacy sessions recorded with the shared `glm`, `mimo`, `qwen`, `hy`, or `minimax` IDs cannot identify which variant created them; those IDs retain the normal main provider routes.
Normally keep retired provider IDs with their last usable routes so old sessions can resume.
The [Magpie collision](#interactive-magpie) requires retiring the old ID without an alias.
Policy (sandbox, approvals, shell environment
policy, `service_tier`, …) and the per-machine state Codex itself and the ChatGPT desktop app write —
`[projects.*]` trust entries, `[hooks.state]`, `[mcp_servers.*]`, `[plugins.*]`, `[marketplaces.*]`,
`[tui.*]`, `[desktop]`, and root-level keys such as `notify` — stay in the shared home's base `config.toml`.
The sync script changes only its marked provider block and refuses to overwrite a matching provider ID outside it.
Sync preserves Magpie card preferences and replaces the other managed cards in full. To change
one model's setting, edit its card in the repo and re-sync (layering makes card keys win over base).

`model-catalogs/<id>.json` remain **generated, untracked outputs**. Ten cloud profiles
use byte-verified [official source snapshots](codex-agent/catalog-sources/README.md), preserving
complete source metadata and instructions. Each appends an independently obtained bundled native
guardian; derived profiles also append their derived identity, and cloud sessions have no GPT donor. Five profiles use user-authorized derived identities. `glm` and `glm-flash` derive `glm-5.4` and `glm-5.3-flash` from official `glm-5.3`. `kimi` and `kimi-flash` derive `k3.1-pro` and `k3.2-flash` from official `k3`. `qwen` derives `qwen4-max` from official `qwen3.8-max`. Each derivation deep-copies the donor and changes only slug, display_name, and description. The repository claims no official snapshot for any of these five derived models. GLM Flash does not switch to Turbo. `qwen-flash` maps directly to the tracked official `qwen3.8-flash` entry. The endpoint resolver controls the upstream URL, key and model independently of the card and shim.
Qwen and Qwen Flash use context **983616** and compact limit **737712**, preserving their absent maximum; Claude
launchers use the same **737712** compact window for both. Other cloud cards retain 1048576/786432. All ten profiles select **max** effort. Official advertised/default levels stay intact:
MiMo's snapshot omits max (user reports official confirmation); Qwen advertises low/medium/xhigh for both Qwen profiles.
Informational notes expose these differences. Mock forwarding is not vendor acceptance.
Hy, Hy Flash, MiniMax, and MiniMax Flash separately use the repository-authored compatibility entries described above; their effort settings (`high` for Hy and Hy Flash, `max` for MiniMax and MiniMax Flash) and guardian transport do not alter these official sources. Neither MiniMax profile has a tracked official source file or file hash; their entries were assembled by hand from MiniMax's official documentation.

DS/GLM/Kimi/Qwen guardian transport uses direct tools with Lite disabled; MiMo retains native
Code Mode/Responses Lite and `additional_tools`. Native 0.162.1 has stable/default-true
`code_mode_host`; its key stays omitted, including isolation's existing `code_mode=false` configuration.
Required Code Mode needs the installed native host and a working kernel sandbox. Explicit host false
fails visibly. MiMo's route-wide `json_schema` → `json_object` downgrade applies to ordinary sessions
and guardians and loses schema enforcement. The Magnitude profile alone retains the compatible native
direct-session donor, chosen by capabilities rather than a fixed model ID; GPT/business are unchanged.

The generator gets the native source with `codex debug models --bundled` in an empty home, then validates
every assembled catalog with `codex -c model_catalog_json=... debug models` in another empty home.
Native parsing owns nested schema. Missing mappings, source/hash/card mismatches or native rejection fail
before registry/card/catalog replacement. Sync backs up all replaced cards/catalogs and registry bytes,
installs each pair and verifies installed bytes. Ordinary copy/replace/registry/verification failure restores
prior bytes/modes/absence; restoration failure reports an error and retains backups. This does not guarantee
atomic cross-file visibility, concurrent-writer coordination, SIGKILL/power-loss recovery or recovery from
restoration I/O failure. Later shim/service/business deployment is outside this recovery block.

Focused validation (synthetic endpoints only):

```bash
python3 -m unittest discover -s tests -p 'test_model_catalog_generation.py'
OFFICIAL_CATALOG_RUNTIME_TESTS=1 python3 -m unittest discover -s tests -p 'test_official_catalog_runtime.py'
```

Native read/write/collection and kernel tests require a parent that permits Seatbelt execution.
For the official MiMo outer-boundary case, also set `AGENT_SANDBOX_KERNEL_TESTS=1` and
`SRT_TEST_BIN=/absolute/path/to/srt` (installed 0.0.79). Missing prerequisites remain failures/unverified,
with no weaker fallback. [Implementation evidence](docs/gateflow/official-provider-catalogs/implementation.md)
records actual outcomes; vendor acceptance and desktop/future-runtime compatibility are separate checks.

### Switching sandbox mode

The shared home's base `config.toml` sets `"workspace-write"` to confine writes to the workspace.
`[sandbox_workspace_write] network_access = true` keeps the network open. Routes that use the shim require it to be running.
Set `sandbox_mode` in a model card to override the base policy. The Codex Magnitude card defaults to
`"danger-full-access"` with no sandbox. Magnitude supports interactive CLI, Codex desktop and runner dispatch.
Use `codex-agent-run --provider magnitude --sandbox read-only` to explicitly select a read-only runner sandbox.
Re-run `./scripts/sync-codex-agent.sh` after editing a card.

`magnitude` connects directly to `magnitude.codex` (default `http://127.0.0.1:10100/inference/v1`) without a shim.
Its route is in the shared provider registry.

## Usage

### Gateflow

Use `gateflow` for one work unit: a feature, issue, bug fix, migration, refactor, schema/public contract change, or
architecture-sensitive task. Gateflow defines the gates only: preflight, goal confirmation, necessary planning and
applicable plan review, implementation/validation, one complete code review, necessary fixes and affected re-review,
draft PR delivery checks, and final closeout.

Standalone Gateflow example:

```text
Develop <work-unit> with $gateflow.
Optional design basis: docs/host/design.md.
Start with preflight and goal confirmation; after the user confirms goals, non-goals, and boundaries, advance through the Gate Order to final closeout.
Strictly follow the constraints in AGENTS.md.
```

Gateflow with `tmux-agents` example:

```text
Develop <work-unit> with $gateflow.
$tmux-agents routes Agents: CodexAgent-GPT-6-Astra handles plan / implement / fix, while CodexAgent-MiMo / ClaudeAgent-DS-Flash run required independent reviews in parallel and affected re-review when needed.
Re-discover panes before every send, clear the session for new tasks, and avoid bare #numbers.
Strictly follow the constraints in AGENTS.md.
```

Gateflow with `sub-agents` example:

```text
Develop <work-unit> with $gateflow.
$sub-agents dispatches through runner subprocesses: Codex gpt-6-astra handles plan / implement / fix, while Codex mimo / Claude ds-flash run required independent reviews in parallel and affected re-review when needed.
Pass the workspace absolute path explicitly in every call and use separate output / stderr files; the controller checks the structured results and adjudicates itself.
Strictly follow the constraints in AGENTS.md.
```

### Phaseflow

Use `phaseflow` when a project has a design source document and an implementation control document. Phaseflow is the
project step controller: it reads the current `phase = work unit`, performs preflight and goal confirmation with the user,
reads Gateflow's `Gate Order`, checks simple plans and PR delivery itself, dispatches concrete work and applicable reviews
to Agents, adjudicates results, updates `control_doc`, and reconciles residual risks.

Standalone Phaseflow example:

When no dispatch protocol is named, Phaseflow uses `sub-agents` by default. Use `$tmux-agents` explicitly to route through
already-running tmux panes.

```text
Proceed with $phaseflow; the design source of truth is docs/host/design.md, and the control document is docs/host/issues-implementation-control.md.
Read control_doc first to identify the current phase/work unit, then read design_doc.
The controller Agent completes preflight and goal confirmation first; after user confirmation, follow Gateflow's Gate Order, check simple plans and PR delivery, and dispatch concrete work and applicable independent reviews to Agents.
After each gate returns, update control_doc and record the artifact / finding adjudication / residual risk.
After final closeout, explain that the user merges the PR, pulls the target base branch, and continues the next round from the next entry point in control_doc.
Strictly follow the constraints in AGENTS.md.
```

Phaseflow with `tmux-agents` example:

```text
Proceed with $phaseflow; the design source of truth is docs/host/design.md, and the control document is docs/host/issues-implementation-control.md.
$tmux-agents routes Agents: CodexAgent-MiMo / ClaudeAgent-DS-Flash run required independent reviews in parallel and affected re-review when needed, while CodexAgent-GPT-6-Astra handles plan / implement / fix.
The controller Agent completes preflight and goal confirmation first; after confirmation, follow Gateflow's Gate Order, checking simple plans and PR delivery itself.
After each Agent returns, the controller reads the artifact, adjudicates findings, updates control_doc, collects residual risks, and closes resolved risks.
After final closeout, explain that the user merges the PR, pulls the target base branch, and continues the next round from the next entry point in control_doc.
Strictly follow the constraints in AGENTS.md.
```

Phaseflow with `sub-agents` example:

```text
Proceed with $phaseflow; the design source of truth is docs/host/design.md, and the control document is docs/host/issues-implementation-control.md.
$sub-agents dispatches through runner subprocesses: Codex mimo / Claude ds-flash run required independent reviews in parallel and affected re-review when needed, while Codex gpt-6-astra handles plan / implement / fix.
The controller follows Gateflow's Gate Order, checks simple plans and PR delivery, checks each subprocess's exit status and structured output, and updates control_doc.
Strictly follow the constraints in AGENTS.md.
```

### Planreview

Use `planreview` for important decisions or explicit review requests. Check whether the plan gives enough direction for
correct implementation, uses only necessary slices and mechanisms, and addresses proven root causes without prescribing local code details.

Codex:

```text
$planreview docs/path/to/plan.md
```

Claude Code:

```text
/planreview docs/path/to/plan.md
```

Expected output is a durable review artifact, usually under `docs/reviews/` or a project-specific review directory.

### Deepreview

Use `deepreview` for strict code review.

Review current branch changes against `main`:

```text
$deepreview
```

Equivalent explicit form:

```text
$deepreview --base main
```

Review a PR:

```text
$deepreview --pr 123
```

Review the whole repository:

```text
$deepreview --all
```

For Claude Code, use `/deepreview` with the same arguments.

Expected output is a durable review artifact with evidence-based findings, status tracking, and residual risk notes.

### Tmux Agents

Use `tmux-agents` when work should be sent to already-running CLI agents through tmux panes. It only defines communication:
CLI type, `/skill` vs `$skill`, pane discovery, clear/session rules, `tmux-cli send/wait_idle/capture`, and send safety.
It does not assign roles.

Codex:

```text
Use $tmux-agents to initialize multi-agent communication conventions.
```

Claude Code:

```text
Use /tmux-agents to initialize multi-agent communication conventions.
```

`tmux-agents` works through:

```bash
tmux-cli status
tmux-cli send "<prompt>" --pane=<full-pane-id>
tmux-cli wait_idle --pane=<full-pane-id> --idle-time=3 --timeout=<seconds>
tmux-cli capture --pane=<full-pane-id>
```

It uses `tmux-cli send` + `wait_idle` + `capture` for agent-to-agent chat. `tmux-cli execute` is only for shell commands where an exit code is needed.

### Sub Agents

Use `sub-agents` when the controller should launch external Claude Code, Codex, or Antigravity (`agy`) child processes through the installed
runners. The skill covers independent prompt context, explicit workspace, managed parallel execution, final-answer collection,
and optional checks/isolation. The caller owns task-specific verification and decides continuations/retries under existing
user/project authorization and routes. Runners do not automatically retry or switch providers.

Codex:

```text
Use $sub-agents to dispatch and adjudicate the current subtasks through runner subprocesses.
```

Claude Code:

```text
Use /sub-agents to dispatch and adjudicate the current subtasks through runner subprocesses.
```

The underlying commands are:

```bash
claude-agent-run --provider <provider> --cwd <absolute-workspace> ...
codex-agent-run --provider <provider> --cwd <absolute-workspace> ...
agy-agent-run --provider <provider> --cwd <absolute-workspace> ...
```

Independent tasks may run concurrently when their write ownership does not overlap. Runners collect execution evidence;
the controller consumes final answers and verifies unresolved issues and deliverables according to task requirements.

## Repository Layout

```text
skills/
  gateflow/
    SKILL.md
    agents/openai.yaml
  phaseflow/
    SKILL.md
    agents/openai.yaml
  planreview/
    SKILL.md
    agents/openai.yaml
  deepreview/
    SKILL.md
    agents/openai.yaml
  tmux-agents/
    SKILL.md
    agents/openai.yaml
  sub-agents/
    SKILL.md
    agents/openai.yaml
codex-agent/
  model-providers.toml
  profiles/
    ds-flash/config.toml
    glm/config.toml
    glm-flash/config.toml
    hy/config.toml
    hy-flash/config.toml
    kimi/config.toml
    kimi-flash/config.toml
    mimo/config.toml
    mimo-fast/config.toml
    mimo-flash/config.toml
    minimax/config.toml
    minimax-flash/config.toml
    qwen/config.toml
    qwen-flash/config.toml
    magnitude/config.toml
    gpt-6-astra/config.toml
    gpt-6-astra-x/config.toml
    gpt-6-astra-max/config.toml
    gpt-6-sol/config.toml
    gpt-6-sol-x/config.toml
    gpt-6-sol-max/config.toml
    gpt-6-luna/config.toml
  bin/
    codex-auto-review-shim
    codex-auto-review-shim-service
  launchd/
    Codex 第三方模型代理
  shim-routes.json
install.sh
config/
  endpoints.example.json
scripts/
  agent-endpoint.py
  magnitude_discovery.py
  validate-skill.py
  agent-tools.zsh
  claude-agent-run
  codex-agent-run
  agy-agent-run
  compose-codex-app-config.py
  sub-agent-preflight
  sync-codex-providers.py
  patch-codex-model-catalog.py
  sync-codex-model-defaults.py
  sync-agent-tools.sh
  sync-codex-agent.sh
  validate-skills.sh
  sync-skills.sh
tests/
  test_install_endpoints.py
  test_codex_model_defaults.py
  test_provider_registry.py
  test_magpie.py
```

## Maintenance

Edit only the source files in this repository:

```text
skills/<skill-name>/SKILL.md
skills/<skill-name>/agents/openai.yaml
install.sh
config/endpoints.example.json
scripts/agent-endpoint.py
scripts/magnitude_discovery.py
scripts/validate-skill.py
scripts/agent-tools.zsh
scripts/claude-agent-run
scripts/agent-run-result.py
scripts/codex-agent-run
scripts/agy-agent-run
scripts/compose-codex-app-config.py
codex-agent/model-providers.toml
codex-agent/profiles/<agent-id>/config.toml
codex-agent/bin/
codex-agent/shim-routes.json
scripts/patch-codex-model-catalog.py
scripts/sync-codex-model-defaults.py
scripts/sync-codex-providers.py
tests/test_codex_model_defaults.py
tests/test_provider_registry.py
tests/test_install_endpoints.py
tests/test_magpie.py
```

Validate all skills:

```bash
./scripts/validate-skills.sh
```

Check the provider registry sync and desktop migration paths:

```bash
python3 -m unittest discover -s tests
```

Sync to local Codex / Claude / Antigravity homes:

```bash
./scripts/sync-skills.sh
```

Sync the agent launcher and child-agent runners:

```bash
./scripts/sync-agent-tools.sh
```

Sync the Codex agent profiles, shim scripts and routes:

```bash
./scripts/sync-codex-agent.sh
```

The skill sync validates first, then copies every skill directory to existing local targets (`~/.codex/skills`, `~/.claude/skills`, and `~/.gemini/config/skills`); when Antigravity is detected (`~/.gemini/config`, `~/.gemini/antigravity-cli`, or `agy` on `PATH`), `~/.gemini/config/skills` is created automatically if missing. In Antigravity CLI, run `/skills reload` or open a new conversation to reload updated skills. The agent-tools sync installs
the launcher to `~/.config/zsh/agent-tools.zsh` with mode `600` and the runners to `~/.local/bin` with mode `755`.
`sync-agent-tools.sh` and `sync-codex-agent.sh` install `scripts/magnitude_discovery.py` alongside their respective
`agent-endpoint.py` copies in `~/.local/bin` and `~/.codex-agent/bin` as a non-executable module (mode `644`).
Both backup scripts include the module when present. After restoring an older archive without it, run both sync scripts before using Magnitude.
The codex-agent sync updates only the marked provider block in the shared base `config.toml`, writes shared-account cards
wholesale into the shared home (`~/.codex/<agent-id>.config.toml`), installs the shim scripts and routes, and regenerates
the untracked `model-catalogs/`. It also updates the optional Business cards and defaults. None of these scripts push, publish, create PRs, or modify remote
repositories.

## Notes

- `gateflow` defines the gates for one work unit.
- `phaseflow` checks simple plans and PR delivery; concrete plan / implementation / fix and applicable independent review work is delegated to Agents.
- `planreview` and `deepreview` are review skills. They should produce durable artifacts, not just chat-only conclusions.
- `tmux-agents` is only needed when you route work to multiple CLI agents through tmux.
- `sub-agents` is used when the controller launches external child agents through the runner subprocesses.
