# Studio: owner-reviewed Google Tasks date correction

Final related source regression: 82/82 tests in 35.355 s, including the final Stop-work separation.

**Evidence type:** authenticated owner Studio and disposable localhost Google HTTP fixtures. No live Google write, consent, account access, public ingress, model execution or spend. The runtime service is explicitly injected in tests; no production configuration constructs it. Live conditional PATCH/ETag, recurrence and related-task effects remain unverified.

## Owner experience

Open Activity, expand a previously independently verified VANCE-created task, choose **Correct scheduled date**, enter the complete date, and read the exact task for review. The read-only preview uses five GETs. It displays the literal title, previous date and new date, not opaque provider identifiers. Cancel has no external effects. Approved review binds the exact source and new date to a one-use token, digest, owner scope, current independent grant and expiry. Approval reserves a durable central operation before a single conditional date-only PATCH. Three pre-write and three post-write GETs independently confirm the exact outcome. A rejected condition is failed, not completed. A missing response is uncertain; do not repeat the PATCH.

For an uncertain correction, reopen that Activity item and explicitly check the original correction. Five fresh GETs of the known item can observe the date; observation is not proof of causation. No second write. Selection, cancellation, approval and recovery are specific to this Activity surface. Generic/model/carrier/Company/crew/Offline action paths cannot claim this operation. Expired, stale, revoked or erased source authority is fenced and historical evidence is redacted where access was lost. A lost worker does not silently retry an issuing write.

Stopping speech or retiring a presentation does not cancel work already durably approved. A separate action cancellation policy applies; after an issuing write, reconcile instead. Scope, grant and owner-bound work authority continue to be checked independently.

## Verification

- Actual Chrome source-pinned `.vance/studio-tasks-reschedule-20261201-3/report.json`: selected historical verified create, preview/cancel, fresh approval, exact one conditional PATCH and independent read-back; uncertain single effect; explicit rejoin GET-only observation; Stop speech during held PATCH retires presentation and preserves one approved write. Owned browser closed. Desktop/mobile review and recovery captures included.
- Eight focused broker tests include actual durable source creation; seven independent admission tests; six exact JS groups. Before final Stop correction, related source suite 86/86; the additional interruption regression also passed locally. Final source and archive verification recorded separately.
- Reproduce with `$env:PYTHONPATH='prototype;prototype/tests;ops'`, `python -m unittest test_pilot_studio_tasks_reschedule test_pilot_tasks_reschedule_admission`, and `python ops/test_voice_studio_tasks_reschedule.py --chrome <existing Chrome executable> --output <new directory>` using the existing project environment.

The original standalone contract and setup gate are preserved. Next: independently validate genuine provider behavior only with explicitly admitted, approved, zero-cost disposable test resources; keep production service disabled until then.
