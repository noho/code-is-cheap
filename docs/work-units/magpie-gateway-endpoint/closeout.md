# Private Magpie gateway and macOS background item

## Configuration

All three interactive launchers use one explicit Magpie connection from the client's private `~/.config/agent-tools/endpoints.json` (mode `600`). Merge `magpie` into the existing `default` object. A complete `override.magpie` takes precedence. Keep the raw Gateway Key on the client and provider credentials on the gateway.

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

For a local gateway, explicitly configure `{"base_url":"http://127.0.0.1:3425","api_key":""}`. No factory address, inherited credential or retry to localhost is available. Use HTTPS or a trusted network. HTTP carries the token in clear text.

## Controller evidence

- Astra planned and implemented the change through the repository runner. The user's subsequent instruction removed the proposed localhost fallback. Both README files describe the required migration.
- A draft test used the OS home after the mock discovery process lost its HOME variable. The attempted write failed. The actual private file retained its earlier modification time, size, permissions and original connection counts. The installed offline validator passed. The corrected test locates its fixture from the temporary executable.
- A disposable macOS app confirmed that `open --env NAME` cleared the value. Astra removed the argument. The app inherited the synthetic credential directly and observed the isolated Codex home and proxy exemption.
- In disposable homes, Claude Code 2.1.358 and Codex CLI 0.180.0 contacted a test gateway serving Magpie metadata and synthetic inference. Requests reached the configured model list and messages or responses URL with the expected credential. Mocked HTTP 401 responses stopped all three launchers after one request. Tests used invalid proxy settings and conflicting saved Claude credentials.
- With real Magpie catalog requests relayed over loopback, Claude's picker included gateway models. A shorter catalog used arrow navigation. With five additional fixture entries the native search box found both Kimi models. The CLI bundled in ChatGPT also consumed the composed desktop configuration and received a synthetic PONG.
- The GUI launch handoff and the desktop client's API behavior were tested separately. No production desktop session, cross-machine LAN inference or live deployment was performed.

## Background item

The launchd service keeps its existing label. The first program argument now points to `~/.codex-agent/launchd/Codex 第三方模型代理`. The wrapper uses exec to retain the PID and forward the installer's absolute Python and shim paths. The separate directory leaves an existing same-named script under `bin` untouched. A temporary plist launched the real shim with `--routes` from a path containing spaces, Chinese text, a quote and an ampersand. Installation, rollback and restart tests stubbed launchctl. We did not change the live LaunchAgent or verify a new entry in System Settings.

## Review decisions

The first pair independently reviewed `e7099e8..285c709`. The execution session restarted before the controller collected the first Kimi review and the first review fix. Both runner logs contained a final response and a completed turn. The original outer exit codes could not be recovered, so the controller inspected the patch and reviewed the final test results independently.

- [Business](../../reviews/code-review-20261227-192956.md) raised three issues. All were accepted and addressed in `df58086`. Reject model IDs that echo a real key. Scope the desktop credential variable to its public gateway URL so a delayed read cannot pair it with a different gateway. Verify the final parsed TOML against the expected complete provider and reject leftover catalog overrides before publication.
- [Kimi Flash](../../reviews/code-review-20261227-194412.md) identified the missing pre-exec error signal. Accepted and fixed in `001a7fa` with failure and successful-exec coverage. Magpie remains interactive only.


The same two review routes independently reviewed the fixes and the added shim installation changes in `285c709..7e2b90e`.

- [Business](../../reviews/code-review-20261227-204433.md) reproduced an overwrite when the managed launchd directory points at bin. Accepted and fixed in `d76c8b4`. The synchronizer now stops before writing when the directories alias one another, the target is a symlink, or the two files share an inode. The negative test covers five layouts, plus ordinary and repeat sync coverage.
- [Kimi Flash](../../reviews/code-review-20261227-205017.md) noted that a caller manually attaching an internal runner error pipe to the desktop launcher receives no pipe text on an early shell validation error. Outside the supported contract. The README reserves this descriptor for runner invocations. Runners reject Magpie and never launch the desktop. Interactive validation continues to report failures on stderr with nonzero status. Adding another trap could also report the nested launcher's return twice.

## Final checks

All 19 default test modules ran in separate disposable homes. Of 484 tests, 455 passed and 29 were skipped. The tested checkout had the same base commit and byte-identical final sync script and test patch as `d76c8b4`. The Bash, Zsh and POSIX shell syntax checks and Git whitespace checks passed. The native credential probes were repeated with gateway-specific App variable names. The final offline run used repository catalog data and synthetic responses.

## Deployment after merge

Deploy from the merged checkout only after authorization. Quit the Magpie-backed ChatGPT instance before changing gateways. Add the explicit private connection on each client. Sync does not write it.

```bash
./scripts/sync-agent-tools.sh
./scripts/sync-codex-agent.sh
~/.codex-agent/bin/codex-auto-review-shim-service install
source ~/.zshrc
```

The install step refreshes the LaunchAgent name on an existing installation. Sync alone keeps the existing plist. Opening a fresh shell also reloads launcher functions. No skills sync is needed.
