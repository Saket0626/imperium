# Projects in regular VANCE chat

Open **VANCE Studio - Quick start** and type in personal chat. An event page takes a date, local start time, venue and optional parking directions. Weekday corrections refer to the saved event date. Times on the site refer to the venue. Creating a page has no effect on Calendar or Gmail.

For a guide or checklist, describe the site you want. The installed Qwen model writes structured content within the owner's shared daily call allowance. Follow-up model changes open as a draft. **Save site edit** applies them to the current preview. **Discard site edit** drops them. A newer revision from another channel requires reopening the page. Saved projects survive a restart. Desktop preview links last for the current authenticated session.

## Owner phone

Pair the existing owner phone through the Everyday signup workspace. In personal Studio chat, open the project and type **Share this page with my phone**. From the paired phone, **Open the car meet page** reads it and **For car meet page, move it to Sunday** updates the event after a current read. **Unshare this page** revokes access. The grant expires after an hour and also requires the original pairing. Anyone who receives the signed preview URL can view that page during its grant.

Text details require the admitted Bandwidth route. To open an HTML preview on a separate phone, set `VANCE_SITE_PREVIEW_ORIGIN` to a dedicated HTTPS origin on both the SMS worker and reader. Start `python ops/serve_site_phone_preview.py --database <pilot-database>` on the pilot host. The reader binds to 127.0.0.1:8789 and opens SQLite read-only. Forward only GET /p/ requests from the dedicated TLS endpoint, preserve the original Host, and disable URL logging at the proxy because paths carry access tokens. Keep the carrier callback on its existing separate route.

## Design and verification

Catalogs use Maxwell Barvian’s NumberFlow for changing currency totals. The exported file bundles the vanilla component and MIT notices so it works offline. The pinned 0.6.2 bundle has SHA-256 `10da794f341bef0668d2ea663ed759f9189498d973b8ddfc3b262adb24e01452`. [21st.dev component](https://21st.dev/@barvian/components/number-flow) · [Author’s vanilla implementation](https://number-flow.barvian.me/vanilla)

Run these with Studio Python and `PYTHONPATH=ops;prototype;prototype/tests` from the repository root. Use a fresh output directory each time.

- `ops/verify_site_chat.py --model --output <directory>` drives the chat UI in two Chromium sessions, exercises local model creation and revision, and saves the corrected event HTML and screenshots.
- `-m unittest test_site_chat test_site_design test_site_studio test_signup_workspace test_pilot_bandwidth_integration test_pilot_local_review test_pilot_studio_gmail_inbox` covers the paired callback, expiry, revocation, duplicate and stale requests, and a single session with Gmail and Calendar provider fixtures.
- `ops/verify_site_design.py --output <directory>` reads public themes and exercises offline exports and selection totals in Chromium. `ops/verify_signup_handoff.py --output <directory>` covers the existing signup and registration workflow using synthetic carrier events.
