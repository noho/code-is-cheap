# Local Magnitude default

1. Replace only the local factory endpoints and Codex card/provider defaults with Magnitude and the exact Mistral 5 Flash 422B IQ3 model. Preserve local names, saved-thread provider ID, security policy, and private endpoint precedence.
2. Normalize trailing slashes before health checks; map Magnitude inference endpoints to root `/health` while retaining llama.cpp and custom path behavior. Advertise max effort in the generated local Codex catalog.
3. Document defaults and explicit `override.local` migration in both READMEs. Add focused regression coverage for defaults, health, catalog generation, launchers, and runners using isolated homes and stub native clients; run relevant checks without live inference or settings changes.

Controller owns verification, independent review, git delivery, and any separately authorized live sync.
