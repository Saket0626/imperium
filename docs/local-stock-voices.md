# Choose and preview VANCE's local expressive voice

Studio's Audio setup now plays a real sample of the selected expressive
voice, in addition to the existing device tone and microphone tests. Leaving
the step, closing/muting the session, or starting a conversation stops the
preview. In the workspace open **Voice → Expressive voice**. George, Alba,
Anna and Marius are independently available when their exact public local
assets have been verified. **Preview** does not save the choice. **Use this
voice** changes the saved stock voice for subsequent expressive speech;
**Reset** restores George without changing the wording profile, system voice,
language, accent, speed or pronunciations. A missing optional saved voice is
explicitly reported while the pinned default renders; the stored preference
is never overwritten simply because a machine lacks that asset.

The system voice remains a separate fallback for unsupported language or accent
settings. [Literal name pronunciation guides](studio-expressive-pronunciation.md)
work with the selected expressive voice as well. Choosing a stock voice does not impersonate a
person, infer an accent or authorize a provider action. Preview audio is a
fixed non-conversational English reference, with no conversation text or
played/displayed/approval acknowledgment written to the journal.

## Recorded local assets and transport

Attribution: Kyutai Labs' public **Pocket TTS without voice cloning** English
stock presets, CC-BY-4.0, pinned [model repository and revision](https://huggingface.co/kyutai/pocket-tts-without-voice-cloning/tree/a3055dcb533cf2ec90458008a01e7cef550bae2a/languages/english/embeddings).
The runtime continues to use the existing pinned Rust Pocket TTS 3.3.0,
no-cloning weights and tokenizer. The optional downloader accepts only known
public stock IDs, checks exact size and SHA-256, never overwrites a changed
asset, and leaves no partial file on failure. It requires no account or key.
The default remains George, independently verified by the existing launcher.

```powershell
$env:PYTHONPATH='prototype;ops'
& .vance/activity-env/Scripts/python.exe ops/fetch_pocket_stock_voices.py
```

These assets are optional and live under ignored `.vance` state. Studio
does not fetch them at runtime. The pinned engine rejected exact local path
and multipart safetensors overrides at `/tts` (HTTP 400); its documented
voice URL form accepted the same public exact embedding over private loopback.
The Studio host snapshots the verified bytes, exposes only random exact
asset paths on `127.0.0.1` for its owned speech process, never accepts a path,
URL or voice sample from the browser/model, and closes the bank when Studio
ends. The browser only sees the closed stock IDs/labels. The media route
uses the same existing authenticated speech grant and generation/policy
fences. The renderer binds a selected ID at the start of each synthesis;
preview uses a separate fixed phrase and never changes the selection.

## Actual quality and timing evidence

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
& .vance/activity-env/Scripts/python.exe ops/probe_pocket_stock_voices.py --output .vance/stock-voice-bank-dynamic-new
& .vance/activity-env/Scripts/python.exe ops/grade_pocket_stock_voices.py --input .vance/stock-voice-bank-dynamic-new --output .vance/stock-voice-bank-dynamic-new/intelligibility.json
& .vance/activity-env/Scripts/python.exe ops/test_voice_studio_stock_voices.py --output .vance/studio-stock-voice-browser-new
```

Actual single owned Pocket process, 3 matched synthetic phrases × 2
repetitions × 4 public voices (24 valid 24-kHz PCM clips). The three alternate
assets were each served once through exact host-only loopback, then reused by
the pinned renderer; George used the preloaded default. The measured first
PCM chunk is not necessarily first intelligible speech or acoustic playback.

| Voice | n | Median first PCM | Median completion | Vosk exact | Word error rate |
| --- | ---: | ---: | ---: | ---: | ---: |
| George | 6 | 148.5 ms | 742 ms | 6/6 | 0.0% |
| Alba | 6 | 117.5 ms | 711 ms | 5/6 | 1.9% |
| Anna | 6 | 140.5 ms | 797 ms | 4/6 | 9.3% |
| Marius | 6 | 109.5 ms | 789 ms | 1/6 | 18.5% |

Vosk English recognition is a rough machine-only check, sensitive to accent,
names, tokenization and the particular sample; not a human comfort or speech
quality ranking. George stays default. Preserve all clips and errors for
listening (private `.vance/stock-voice-bank-dynamic-1/`, `report.json` and
`intelligibility.json`). The live stock preview browser and the transport
do not transmit any real speaker's audio.

Actual muted Chrome (`.vance/studio-stock-voice-browser-3/report.json`):
sample played during Audio setup, navigation stopped it; Alba preview did
not save, Marius selected and actual conversation synthesis fetched its
verified embedding, separate room rejoin restored Marius, limited bank
reported George fallback without rewriting saved Marius, complete bank
reopened with saved Marius, Reset preserved Butler wording and other voice
fields, and mobile width fit at 390 px. Invalid/unauthenticated preview
requests refused. Screenshots record the real interface. Physical hearing,
human naturalness, mixed-language delivery, carrier and Hume benefit remain
unverified. No model/provider calls or spending were needed for the speech
probe; the browser model dialogue used an injected fixture, not live owner
reasoning or external action.
