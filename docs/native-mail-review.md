# Native Gmail reviews: readable exact payloads

The version `native-mail-review-v1` is a presentation codec for reviewed Gmail
send/reply proposals authored through authenticated, timed native-text ingress.
It is not an action parser, a permission, a standing grant, a delivery status,
or a way to construct an email from a received message. The outgoing Gmail API
request continues to use the saved exact arguments, never the displayed review.

For an ordinary meeting offer the payload portion now reads:

```text
To: joe@example.test
Subject: Meeting time options
Message:
> Hi Joe,
>
> Would noon or 2:30 PM work for you?
> Thanks!
```

The existing wording-profile introduction and separate `Reply APPROVE <id> ...`
footer still surround these details. The original message identifier remains
visible for Gmail replies. Each line of the body is explicitly marked `> `
(empty lines are just `>`); a body line that looks like a recipient, subject,
message identifier or approval footer cannot become one of the outer fields.
Quotes and backslashes are displayed literally instead of requiring the reader
to mentally decode JSON string syntax. No line, whitespace, payload character,
recipient, subject, or identifier is changed for an eligible payload.

`recover_details()` independently reconstructs the exact arguments from this
canonical details block. It accepts no unframed body line and rejects alternate
spellings of the framing; the returned arguments must render to identical
details. It is for tests/evidence, not runtime approval authority.

The renderer conservatively declines unusual whitespace, control characters,
bidirectional text, combining/variation marks, invalid shapes and unsupported
operations. The established quoted renderer remains available for such
payloads rather than dropping, rewriting or guessing at characters. Normal
accents and punctuation remain readable. Existing review bytes, including
Bandwidth's exact split text, are not migrated to the new format.

The selected version is frozen in the action envelope. The action identifier,
payload digest, native binding, delivery and later authenticated approval are
still separate; the presentation version does not relax them. An untimed
legacy iMessage, carrier SMS, local review, voice handoff, or Telegram review
does not get marked with the native format.

Evidence remains synthetic provider fixtures and local tests, not real
handset delivery. No real provider transaction or spending is needed to
exercise this renderer.
