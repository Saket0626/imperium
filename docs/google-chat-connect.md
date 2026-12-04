# Chat-initiated Google connection

In a configured, authenticated, normal owner Studio, type "Connect my Google account" (or "Connect to Google", "Link Gmail", etc.). The host recognizes the explicit setup request without consulting the model. The conversation presents Continue with Google, which starts the existing desktop loopback PKCE OAuth flow. Google collects sign-in and consent; the chat never collects account credentials. A valid configured desktop OAuth client path and independent protected token-store key are runtime prerequisites. No paid provider is introduced.

A consent result is staged in memory, not immediately published. The live owner host rechecks the current scope, account epoch, saved grant revision, and private session before publication. An existing grant must retain the same verified subject and email. First connection and an explicitly disconnected grant may use fresh consent. Cancel, close, or stale authority prevents a staged result from being published. Existing Google publication invalidates the prior account epoch and outstanding work, so Studio rotates its one-use browser credential and automatically starts a fresh session rather than relabeling an old session as current. A saved authorization is not a provider resource-read receipt.

## Verification

- `python -B -m unittest test_pilot_studio_google_connect test_pilot_studio_google_setup test_run_shared_voice_studio` with `PYTHONPATH=prototype;prototype/tests;ops`: 48 passing.
- `ops/test_voice_studio_google_connect.py`: real Chromium/host, disposable token store and simulated consent callback. Verified first connection, cancellation before publication, one publication, automatic private session replacement, and the visible success message. Earlier run verified same-identity reconnect. No external HTTP or real credentials.
- Live browser Google sign-in still requires the owner's actual consent; this test does not claim a fresh live account connection, provider reachability, or public SaaS OAuth deployment.
