# Upstream HTTP error relay

## Scope and verification

An ordinary handler consumed the upstream error body, then tried to stream it again. The fix returns the bytes already read for non-2xx responses. It preserves ordinary 2xx streaming and restricts buffered response diagnostics to the existing guardian and native cases.

- With isolated homes, all 19 default test files passed. Of 462 tests, 433 passed and 29 were skipped. Source and test fingerprints matched before and after the run.
- All nine separately enabled native guardian tests passed, including denial and HTTP failure cases.
- Before the fix, a loopback 429 delivered zero of 46 JSON bytes. After the fix, all nine loopback comparisons passed, including 307, 401, empty 403, 429, compressed 503, 9,002-byte 502, native and guardian responses.
- A separate managed-route probe with a rewritten model verified all 58 compressed bytes of a chunked 429, the retry header and no new response content in diagnostics. A successful SSE response arrived before the upstream finished.
- With a synthetic upstream, Codex CLI 0.180.0 displayed its own retry message even though the shim relayed the complete 87-byte HTTP 429 body. Client presentation and gateway quotas remain outside the shim's control. No live provider traffic was used to test this fix.

## Independent review

Astra planned and implemented the change. Both reviewers checked `50c7b94...02970c7`. Business reported workspace credit exhaustion before review. Under the repository fallback rule, DS Flash took that slot while Kimi Flash continued independently.

- [Kimi Flash](../../reviews/code-review-20261226-103941.md) found no material issues after static and loopback checks.
- [DS Flash](../../reviews/code-review-20261226-103659.md) found no material issues after static and focused regression checks.

I verified both reports against the diff and the independent probes. No finding requires a follow-up change. Existing request dumps and guardian or native response diagnostics remain unchanged. The fix assumes a readable upstream error body and leaves handling of upstream truncation unchanged.

## Deployment

After merge and user authorization, run the following from the checkout containing the merged fix.

```bash
./scripts/sync-codex-agent.sh
```

This restarts a loaded launchd shim. Restart a manually managed shim separately. No runner, shell or skill sync is needed. Live was left unchanged.
