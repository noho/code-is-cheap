# Magnitude Claude tool search

1. Default `ENABLE_TOOL_SEARCH` to `false` in the filtered child environment shared by `magnitude_claude` and `claude-agent-run --provider magnitude`. Preserve explicit values and leave settings, permissions, effort, Codex and other providers unchanged.
2. Document the Magnitude 0.3.48 `tool_reference` incompatibility, preload cost and opt-in in both READMEs.
3. Run isolated offline tests in a temporary HOME with stub CLIs. Check both paths with unset and explicit values, settings argv and non-Magnitude isolation.
