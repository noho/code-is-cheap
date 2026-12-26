# Preserve upstream HTTP error bodies

1. Relay the bytes already read for every non-2xx response. Ordinary requests currently read the exhausted stream again and lose the body.
2. Keep the buffered diagnostic prefix limited to guardian and native requests. Ordinary errors, including model aliases, must add no response content to logs or dumps. Preserve request diagnostics, authentication, header filtering, retry rules and 2xx streaming.
3. Use synthetic HTTP errors and loopback tests to check single reads, exact bytes, status, headers and diagnostics. Compare both pinned archives with only the two expected relay changes added to the existing allowances. Keep the archived hashes intact.
