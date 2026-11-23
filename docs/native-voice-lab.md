# VANCE audio-native voice lab

The lab runs **LFM3-Audio-2B** on this Windows laptop. Chrome streams
16 kHz microphone audio to the model, which generates 24 kHz speech
and reply text. The same session carries earlier turns. Automatic
turns use local audio level and silence. An intentional interruption
clears scheduled audio and can cancel the response in the model.
The web session is local, ephemeral and isolated from VANCE accounts,
stored memory and tools. [Liquid model](https://huggingface.co/LiquidAI/LFM3-Audio-2B)
· [Realtime protocol](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md#realtime-conversation).

## Run on the current checkout

Use the existing signed Ollama-bundled llama-server `0.9.0-dev`,
build `6c01da627`, and the `websockets==15.0.1` voice lab environment.
The two local GGUF files come from public
[Liquid release `39670cb`](https://huggingface.co/LiquidAI/LFM3-Audio-2B-GGUF/tree/39670cb5c42e9c4bfe046519ba7ffbe47f9552ad).
Their SHA-256 values were verified before execution.

| File | SHA-256 |
| --- | --- |
| `LFM3-Audio-2B-Q4_K_M.gguf` | `9a773289bd321ed879cd3a76545f6aca506e403851a45fb315420aee45625be2` |
| `mmproj-LFM3-Audio-2B-Q4_K_M.gguf` | `1a3a895160aad17c1f52117a6ee4cea8e68988651ea5a33c5b990539e8eae81d` |

```powershell
$python = '.vance/activity-env/Scripts/python.exe'
$server = '.vance/assets/ollama-v0.40.16-cpu/lib/ollama/llama-server.exe'
$assets = '.vance/lfm3-audio-gguf'
& $python -u ops/vance_native_voice_lab.py --server $server `
  --model "$assets/LFM3-Audio-2B-Q4_K_M.gguf" `
  --projector "$assets/mmproj-LFM3-Audio-2B-Q4_K_M.gguf"
```

Open the private link printed by the command, select **Start
conversation** and grant microphone access. **Finish turn** ends
the current utterance. **Interrupt** clears audio immediately and
requests model cancellation when a reply is in progress. **End
session** releases the microphone and clears the visible conversation.
Keep the terminal running while using the page. Each launch prints
a new private link.

## Verified November 23, 2026

- Four spoken synthetic turns ran in one isolated model session.
  First returned PCM ranged from 400.5 to 537.1 ms after the send of
  `response.create`, with a median of 431.9 ms. This excludes browser
  endpointing, the microphone, playback buffering and time to the first
  intelligible word. The model answered Paris, acknowledged explicitly
  stated disappointment and recalled the job news on the next turn.
- The native cancellation probe cancelled after the first PCM frame.
  The runtime acknowledged in 110.4 ms. The client discarded 8,640
  late bytes and the same session returned its next spoken answer.
- The Chrome fake-microphone trial admitted the synthetic question
  through the real capture worklet and scheduled the model's streamed
  PCM with Web Audio. Clicking **Interrupt** stopped two scheduled
  buffers and scheduled zero more over the following 750 ms. Ending
  the session cleared the visible reply. The reply contained some
  repeated text. An actual listener and room acoustics remain
  unverified. The original smoke run needed a trusted click to start
  the audio context. Browser and headless fixture evidence is local.
- The local relay rejected a different browser origin with HTTP 403
  and closed an invalid private-link session with code 1008. No Hume
  calls, actual handset call, connected-app access or spend.
- Ruff, formatting, compile checks and all 80 existing phone voice
  synthesis, interruption, render and endpoint tests passed.

Run a repeatable session on bounded mono PCM16 WAV fixtures:

```powershell
& $python -u ops/probe_native_voice.py --server $server `
  --model "$assets/LFM3-Audio-2B-Q4_K_M.gguf" `
  --projector "$assets/mmproj-LFM3-Audio-2B-Q4_K_M.gguf" `
  --output .vance/native-replay --audio $firstWav $secondWav
```

Use a new ignored output directory for each replay. Add `--cancel-first`
to cancel the first response and grade a subsequent turn. The tool saves
WAVs and reply text explicitly for the selected fixture.

## Compare the paths

| Path | Relevant capabilities | Evidence and decision |
| --- | --- | --- |
| LFM3-Audio | Direct audio input, generated speech, in-session continuity and interruptible streaming replies | Runs on this laptop with six CPU threads. Its model generates after the user turn. The Chrome lab schedules and can stop playback. [Model card](https://huggingface.co/LiquidAI/LFM3-Audio-2B) |
| Moshi and PersonaPlex | Simultaneous speech and listening. PersonaPlex adds voice and role conditioning. | Architecturally closer to spontaneous backchannels and overlapping speech. Windows real-time performance remains unmeasured. [Moshi paper](https://kyutai.org/assets/pdfs/Moshi.pdf) · [PersonaPlex source](https://github.com/NVIDIA/personaplex) |
| Caramel and Dessa | Two ongoing audio streams can learn turn-taking from recordings. | Caramel releases the code, training recipe and 413M-parameter checkpoint. Its author reports weak coherence. Dessa is a useful experience reference with a waitlist. Neither was run here. [Caramel source](https://github.com/naklecha/caramel) · [Dessa demos](https://block.xyz/dessa) |
| Unmute, Smart Turn and VANCE's existing speech pipeline | Replaceable recognition, timing and synthesis while VANCE owns reasoning, permissions and verified tools | Keep this as a comparison and a path to exact replies. Pocket TTS has local streaming evidence. [Unmute source](https://github.com/kyutai-labs/unmute) · [Smart Turn source](https://github.com/pipecat-ai/smart-turn) · [Pocket TTS evidence](hume-integration.md#measure-speech-streaming-on-the-current-laptop) |
| Hume's EVI and TADA | Joint speech and text reasoning, and a separate released speech generation model | EVI is the experience reference. TADA's documented Meta dependency was gated in the local access check. [Hume architecture](https://www.hume.ai/blog/introducing-evi-3) · [TADA source](https://github.com/HumeAI/tada) |

The community `audio.cpp` package passed the published archive checksum
and Windows Application Control refused to run its executable. The
working path uses the already trusted signed runtime. A separate ONNX
download timed out and its inference path remains untested.

The LFM3 model invented the same detail about octopus heart colors in
two small-talk replies. Its reassurance also sounded formulaic in text.
The next comparison should use matched whole turns from this native
voice, the existing tool-backed path and a full-duplex candidate.
Grade how each handles the same words spoken with different emphasis,
hesitations, noise, overlapping speech and corrections. For consequential
work, keep VANCE's authenticated executor and verified receipts as the
source of truth and test the exact words delivered by the voice.
