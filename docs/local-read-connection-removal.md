# Manage saved read connections in Studio

The authenticated normal owner Studio offers **Your session → Manage saved
read connections** for currently admitted Canvas, Workspace (Drive/Docs),
and GitHub read grants. A fixture, catalog listing, disconnected/expired
grant, private Company context, offline/credential-free session or crew
profile is not represented as a removable connected account.

Select **Review removal** for one exact connection. The host checks the
current owner session, conversation generation, provider namespace, protected
revision and independent admission mirror. The review carries only a display
label and bound digest, no credentials or source data. No action happens at
preview. Cancel discards the review. A new turn, scope/session change, grant
replacement, stale digest or closed/muted session invalidates confirmation.

Select **Remove local connection** only if you want that protected VANCE
grant and its saved retrieved copies removed. The exact provider manager
uses its existing CAS and shared durable revoke callback; success requires
both a verified new protected local tombstone and matching journal mirror.
The old private session ends, and older pending work is fenced. Peer provider
grants remain admitted; rejoin to use them with fresh work review. External
effects already dispatched, external provider access itself, and independently
held backups are separate. This local operation does not contact a provider to
revoke consent or change billing, and does not authorize any new work.

An interrupted/pending callback is reported as unconfirmed, never completed;
there is no automatic repeat. A new session may perform the existing protected
publication recovery before exposing current status. The control is restricted
to a presently verified local grant, not a general credential-recovery UI.
Gmail/Calendar's separate existing Google disconnect mechanism is unchanged.

## Verification

Five focused tests cover exact confirmation, wrong digest/namespace/session,
new turn, private/offline state, replacement and pending callback. Actual
Chrome `ops/test_voice_studio_github.py` read an exact GitHub issue through
the disposable five-GET fixture, cancelled the first local removal review
with no change, then selected and confirmed the same connection. The grant
was tombstoned, saved retrieved data purged, old session ended, two peer
admissions remained, and fresh Canvas review worked in a new session. No
additional GitHub HTTP request, Gmail/SMS/live provider effect, real owner
credential change, or spend. Screenshot and sanitized report:
`.vance/studio-github-local-removal-1/`. This is an actual browser fixture,
not a claim that a live GitHub token was connected or revoked.
