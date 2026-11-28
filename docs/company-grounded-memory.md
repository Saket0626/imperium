# Company: explicit memory-claim grounding

The native Company reflection comparisons remain rejected. The preserved baseline
also produced a specific false-memory claim: “I remember those Sunday dinners—warm
table, family around, the smell of food. Sounds like a good one to look forward
to again.” No owner-supplied memory described that event. The assistant should not
present this as shared experience.

This narrow production defense **does not manufacture empathy** or replace the
model's ordinary conversation. It leaves the prompt, plain current user role,
model, schema, tone, and all action/approval paths unchanged. It checks only
recognizable positive first-person recall assertions in actionless Company replies
before delivery. It is intentionally conservative lexical defense in depth, not
a general semantic truth or emotion detector.

- No claim of shared or autobiographical experience is supported simply because
  the owner just described a situation. Unattributed explicit “I remember/recall”
  and “we remember/recall” assertions are withheld.
- A model may honestly attribute a prior owner's statement to that owner. A
  narrowly recognized “I remember you saying/telling me...” clause must match an
  entire source statement in the already scoped prior owner-authored history, or
  an exact explicitly saved private Remember fact. Exact quoted first-person
  wording is allowed only as an actual quotation. Formatting and bounded owner
  to listener pronouns can normalize; unsupported names, times, events, negative
  changes, and extra clauses cannot.
- The current owner turn is excluded from prior-history evidence. Assistant text,
  old Remember command wording, bundled offline reference content, or unsupported
  fact rows do not qualify. Recall-off/facts-only, deletion and private context
  selection are provided by the existing host snapshot, not by model claims.
- Normal Company and offline owner Company use the same source-validated explicit
  saved-fact projection. The guard performs no additional retrieval, model call,
  durable write, credential access, or action. Existing scope/cancellation and
  receipt checks remain authoritative.
- A rejection is marked `company-unsubstantiated-memory` under reply guard v18.
  The profile-specific reply is a truthful admission that the purported memory
  is unsupported, not a fabricated replacement or evidence of successful
  listening. Ordinary present-tense acknowledgment, open conversation, explicit
  uncertainty, and quoted creative/language examples remain generative.

## Verification

The rejected native report remains unchanged at
`.vance/company-reflection-20261128/report.json` (SHA-256
`7e4a7fc15558724c11df652261a8920cb5d85bc759e51122a859cacbfdee10df`).
The exact raw Sunday-dinner failure is a synthetic guard replay fixture.
This is not a new native inference pass or a claim that the model learned empathy.

- Four focused tests pass: exact historic bad output across all three wording
  profiles and SMS/voice, genuine prior-user and explicit-fact recall, unsupported
  extra detail, current input/assistant-only/normal context exclusion, literal
  creative and language quotes, actual private SMS + local voice and credential-
  free owner-offline sessions, facts-only/recall-off/forget, and no work attempts.
- 144 related Company, presence, offline owner, and reply-evidence tests passed.
  The focused tests were repeated after the narrower exact-quote role boundary.
- Ruff format/check and diff check pass for the scoped files.

Reproduce from the checkout:

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_company_grounding test_pilot_company_boundaries test_pilot_company_controls test_pilot_presence test_pilot_offline_owner test_pilot_reply_evidence -q
```

The English lexical grammar does not recognize every paraphrase or language;
it may conservatively withhold a semantically supported paraphrase that lacks
literal attribution, and cannot detect every implicit or indirect invented
experience. It does not inspect real audio, expression, human comfort or clinical
conditions. Real listening quality is still an unresolved product gate.
