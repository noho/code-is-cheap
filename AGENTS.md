# Project development workflow

These instructions apply to development of this repository.

1. Create a work branch before changing files; reuse the current work branch when continuing an unmerged PR.
2. Use `$sub-agents` to dispatch `gpt-6-astra` through `codex-agent-run` (Codex runtime) for plan, implementation, and fixes. Plan, implementation, and fix child agents perform only the role requested by the controller; they must not dispatch nested sub-agents or reviews (including `$deepreview` / `$planreview`), and must not commit, push, or create PRs unless the controller explicitly requests it. If `gpt-6-astra` is unavailable (for example, due to quota exhaustion or authentication failures), the controller may use `codex-agent-run --provider ds-flash` (Codex runtime) as the backup for the same task after recording the reason.
3. Only the controller dispatches two independent `$deepreview` reviews in parallel: `business` through `codex-agent-run` (Codex runtime), and `kimi-flash` through `codex-agent-run` (Codex runtime). If either reviewer is unavailable (for example, due to authentication, package, quota, or invocation permission failures), the controller may use `codex-agent-run --provider ds-flash` (Codex runtime) as the backup for that reviewer after recording the reason, preserving independent parallel review with the other reviewer. This backup applies only while the other primary reviewer (`business` or `kimi-flash`) is available. If both primary reviewers are unavailable, the controller must pause the review gate and ask the user how to proceed. Do not dispatch both reviews to `ds-flash`, as this would eliminate provider diversity.
4. The controller checks the evidence, adjudicates findings, and dispatches accepted fixes to `gpt-6-astra` before closing the review loop.
5. Commit as needed, push the work branch, and create a PR. The user merges it manually.
6. After final closeout passes, remind the user to sync to live and record the applicable sync commands in the closeout artifact. Run the following commands from the repository checkout containing the approved changes, selecting the scripts needed for the changed components. Live deployment requires user authorization.

   ```bash
   ./scripts/sync-skills.sh       # Codex / Claude / Antigravity skills
   ./scripts/sync-agent-tools.sh  # Launchers, runners, and shared helpers
   ./scripts/sync-codex-agent.sh  # Codex profiles, catalogs, routes, and shim service
   ```

   Reload interactive launcher functions with `source ~/.zshrc` or open a new shell after deploying them; reopen Agent sessions (or run `/skills reload` in Antigravity CLI) to load updated skills. Runner callers do not need to source `~/.zshrc` when the installed runner is already on `PATH`.

These provider/runtime pairs are the default review routes for this repository, with the `ds-flash` Codex runtime backup allowed under the conditions above. Explicit user instructions for a task take precedence.
