# Calendar tool catalog layout comparison

The lab now has a reversible Calendar reference layout. It describes repeated
fields once and lists each operation's permitted fields and requirements. The
helper reconstructs the original ordered reference before accepting a transform.
It rejects different definitions for shared fields and any unrecognized branch
structure. The existing application catalog and closed wire grammar remain in use.

The original four-operation Calendar reference uses 4,942 bytes in compact JSON.
The factored reference uses 3,093. The full tool catalog, including the additional
layout explanation, is reduced from 8,073 to 6,331 bytes. With one Calendar
operation, the factored layout is larger. The tests cover one, two and four
operations to make that tradeoff visible.

## Comparison design

Each arm receives the same six fixture turns and the same deployed instructions.
All turns use the full Google catalog, which keeps its prefix stable across the
greeting, draft, recipient correction, fresh Calendar read and two saved Calendar
results. The second saved-result turn sees the earlier busy interval in history
after the journal becomes uncertain. Both branches use the authenticated task
selector from the prior checkpoint.

The paired proof compares the response-schema hash for every turn. The factored
adapter modifies only the first message's Calendar reference. Other tool
descriptions, retained memory and history, the exact payload validators and
approval checks use the existing path. The pinned Qwen3-4B and signed CPU runtime
use one slot, six threads, 8,192 context and the original 60-second inference
deadline. The suite uses only fixtures. There is no real provider operation.

The original arm ran first. A mistake in the experimental round-trip function
reconstructed the operation field at the end rather than first. Its factored
arm failed locally before sending any request. The wrapper counted six calls
that entered the reasoner but never entered the native transport. Those records
are preserved and excluded from the native timing comparison. The corrected
factored arm uses the tested lab helper on a separate owned process. OS file cache
and host load were uncontrolled, so the two single runs are exploratory.

## Results

| Case | Original catalog | Factored catalog |
| --- | --- | --- |
| Cold greeting | Timed out at 60 s | Timed out at 60 s |
| Exact email draft | Passed | Passed |
| Exact recipient correction | Passed | Passed |
| Fresh Calendar availability proposal | Passed | Passed |
| Saved verified Calendar result | Read and rendered the saved result | Proposed a new lookup instead of reading the journal |
| Same saved result after it became uncertain | Repeated the stale receipt in model prose | Asked which task after the previous turn created a second proposal |

The original passed 4/6 and the factored variant passed 3/6. Median wall time
from input to reply across all six turns was 32.006 s and 33.088 s respectively.
These times include failures and the wait for the previous slot to become idle.
The exact draft, correction and fresh lookup remained correct on both arms.
The artifact audit verified all six corresponding response-schema hashes, 65
original and 67 factored source hashes, clean exits and released model ports.
There were six transport requests per arm. No external action was dispatched.

Keep the experimental catalog out of the application. The reduction in bytes did
not improve the measured workflow. One answer from the original arm also passed
reply guard v3 while repeating a stale calendar interval across two sentences.
That failure motivates projecting historical receipt text out of model context and
hardening the reply guard against the captured claim.

## Reproduction

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.venv\Scripts\python.exe -m unittest test_pilot_catalog_layout test_pilot_reasoning -v
```

`ops/catalog_layout.py` contains the reusable transform. Private
`profile-catalog-layout.py` and `profile-catalog-factored.py` own the model processes
and archive each source snapshot. `audit-catalog-layout.py` verifies retained
reports, response-schema hashes, request counts and outcomes. No owner state,
microphone, carrier, Hume account or spending is involved.
