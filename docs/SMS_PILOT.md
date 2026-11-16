# SMS-first VANCE pilot

The portable pilot is being built alongside the existing desktop prototype. Its first acceptance target is a real owner phone, a dedicated VANCE number, persistent conversation, authorized Gmail/Calendar work, and externally verified results. It is not yet a live verified service.

## Environment

Python 3.11 or later. From the repository root on Windows:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.lock
.\.venv\Scripts\python -m pip install --no-deps -e .
```

On Linux use `.venv/bin/python` in place of the Windows interpreter path. The lock records the installed pilot environment; the existing macOS UI retains separate build requirements.

## Architectural decision

Reuse `imperium.text_channel.TwilioTextAdapter` for provider signatures, exact phone-route binding, outbound submission and delivery verification. Add account storage, task execution and conversational approval independently of the Mac shell. SQLite transactions provide a durable local journal; a supervised service will run webhook intake and a separate worker. A request only acknowledges after durable ingestion. Provider timeouts after writes are uncertain and require reconciliation rather than blind resubmission.

Ordinary SMS does not require desktop review. Tool writes require an exact SMS approval or an explicit, scoped standing grant. Source text cannot change either. Each service number is unique in the account registry; no shared public number is described as a dedicated account number.

## Acceptance and blockers

See `PROJECT_STATE.md` for current evidence. Provider credentials, a provisioned number, confirmed test destinations, authorized Google login, a configured reasoning runtime, and an approved always-on HTTPS host are absent. No purchases or live provider messages have been made. Runtime configuration must be stored outside Git. The pilot timezone starts from Aarav's available America/Chicago context and will be recorded explicitly during account setup.

Voice must share the account and conversation, and remains separately unverified until real call evidence exists. Hume's two supplied voice URLs currently redirect to its Audio Decisions documentation, which returns audio-rating probabilities, not a conversational reply. Do not treat this as an available conversational voice engine. [Current Hume overview](https://dev.hume.ai/audio-decisions/docs/overview)

Later image/voice inputs should carry source, timestamps, cancellation and capability status. Cloud providers require connectivity; this Earth pilot is not lunar qualification, flight hardware selection or an offline cloud-service claim.
