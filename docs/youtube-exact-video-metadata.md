# YouTube exact own selected video metadata

**Status:** fixture-only independent read contract. No actual YouTube OAuth consent, app registration, live API calls, account changes, media access, public ingress or spending. Production admission remains gated.

## Contract

- Trusted, separately consented OAuth provenance: only `openid`, `https://www.googleapis.com/auth/userinfo.email`, and `https://www.googleapis.com/auth/youtube.readonly`. Pin one verified stable Google subject and exact channel ID plus 1–20 known selected video IDs. The local allowlist only accepts usual `UC` channel IDs (24 ASCII characters total) and 11-character ASCII video IDs, not URL, alias, handle, comma lists or arbitrary lookup. The OAuth scope itself can reveal broader account data, so do not reuse or broker the grant, or admit service accounts, broader scopes, CMS on-behalf-of or other Google tokens.
- Fixed UserInfo and `channels.list` before/after the read. `part=id`, `mine=true`, one bounded page (`maxResults=1`), field mask limited to kind, singleton paging counts, optional continuation markers (any continuation is rejected), and channel ID. The single returned channel must exactly match the trusted pinned channel and current subject. Zero, multiple, unknown or changed identity/channel fails. The endpoint reports provider-recognized channel ownership; it does not establish exclusive access, legal ownership, permission to act, nor recipient identity.
- Exact `videos.list` with one video ID and `part=snippet,status` plus `fields` limiting to video ID, channel ID/title and upload/visibility metadata only. Require one returned item, exact video/channel, no continuation or extra fields, ordinary `uploaded` or `processed` status and `private`, `unlisted`, or `public` visibility. Read twice around the actor/channel checks, rejecting any drift. A status is the provider's report as retrieved, not proof of actual public availability. No dates, contents, descriptions/tags, thumbnails, links, media retrieval/download/playback, analytics/statistics, comments, content-owner traversal or writes.
- Each read is separately reviewed in authenticated normal Studio. Transient owner-only literal display title, upload status and visibility. Review args retain the owner-requested video ID under local approval history only; mask it from reasoning. Provider-derived data, response proofs, actor and channel are not persisted; generic audit only. Local disconnect removes independent encrypted grant and pending action authority without altering other provider accounts. This is not provider-side revocation or deletion of YouTube data.

## Production setup prerequisites

Before a real account is admitted, establish an eligible separate OAuth client/YouTube Data API project and granted owner access, current Google OAuth consent requirements, YouTube API Services Terms and developer policies, privacy policy and informed authorization, visible source attribution and terms, deletion/disconnect and appropriate ongoing quota handling. Each list call is documented as one quota unit; this contract makes six fixed reads per reviewed action. No new billing, paid API expansion, registration or consent has been authorized or performed. Fixture-only owner-local guide is not production policy certification. No YouTube login credentials may be collected.

Ignored local profile shape only (no secret values):

```json
{"youtube":{"enabled":true,"expected_subject":"<verified subject>","expected_channel_id":"<exact owned UC channel ID>","account_context":"youtube-readonly-oauth","metadata_retention":"transient-only","encryption_key_env":"VANCE_YOUTUBE_ENCRYPTION_KEY","operations":["youtube.video.get"]}}
```

Trusted external grant admission must establish exact independent consent/token scope provenance; the current UserInfo check does not independently attest scopes. Use the distinct protected key and grant store CAS; no access-token copy to another provider or secrets in config/chat. The exact saved video chooser prepares but never dispatches a review. Literal request:

`Read YouTube metadata for video ID "abcDEF123_-"`

## Official sources checked 2026-11-30

- [Channels list](https://developers.google.com/youtube/data/reference/rest/v3/channels/list) documents `mine`, exact ownership reporting, `part=id`, quota and paging.
- [Videos list](https://developers.google.com/youtube/data/reference/rest/v3/videos/list), [video resource](https://developers.google.com/youtube/data/reference/rest/v3/videos) document selected ID, channel ID, title, visibility/upload fields and quota.
- [Data API partial fields](https://developers.google.com/youtube/data/getting-started), [Google OAuth scopes](https://developers.google.com/identity/protocols/oauth2/scopes#youtube), [OpenID Connect](https://developers.google.com/identity/openid-connect/openid-connect).
- [YouTube API Services Developer Policies](https://developers.google.com/youtube/terms/developer-policies), [YouTube Terms](https://www.youtube.com/t/terms), [Google Privacy Policy](https://policies.google.com/privacy).

## Tests

```powershell
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_youtube*.py' -v
.venv\Scripts\python.exe ops/test_read_provider_registry_contract.py
.venv\Scripts\python.exe -m unittest discover -s ops -p test_youtube_owner_profile.py -v
.venv\Scripts\python.exe ops/test_voice_studio_youtube.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/youtube-browser-proof-new
```

## Recorded evidence

- Disposable HTTP provider 4/4 test methods passed, including wrong/late Google subject, zero/multiple/paged or wrong channel, wrong video, changed visibility, deleted/unknown status, descriptions/thumbnails/statistics or unexpected title, wrong scopes/expired/revoked admission, URL/multi-ID grammar denial.
- Exact reviewed workflow 3/3, connection directory 5/5, registry 3/3, protected launcher profile minimization 1/1, PowerShell parser and all new-file Ruff checks passed. Independent local revoke prevents dispatch and preserves peer grant.
- Actual authenticated disposable desktop/mobile Chrome `.vance/youtube-browser-proof-a/report.json` passed: no provider HTTP before review and one six-GET exact reviewed sequence, title/visibility/status shown only in the temporary owner panel, no provider literals in durable SQL, reasoning history or browser storage, zero model and live provider calls, strict owned browser closure. Synthetic data only, no live YouTube account or real content.
