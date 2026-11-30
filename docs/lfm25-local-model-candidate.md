# Different local model candidate: LFM2.5-8B-A1B — acquisition did not complete

**Research only; not a new VANCE model, quality result, deployment, or commercial-license determination.** The current pinned Qwen3-4B and all voice/authority settings remain unchanged.

## Why this candidate

The repeated current-model Company framing, separate reply-only repair and Qwen3.5-4B comparison did not meet grounded companionship quality. Another comparable prompt-only experiment is not justified. [Liquid AI's model card](https://huggingface.co/LiquidAI/LFM2.5-8B-A1B) describes an 8.3B-total/1.5B-active hybrid MoE text model optimized for local assistants and structured work. This is a materially different architecture, not independent evidence that it will respond better. The [official quantized repo](https://huggingface.co/LiquidAI/LFM2.5-8B-A1B-GGUF) offers Q4_0 and Q4_K_M; Q4_0 was selected for this resource-limited research machine, not a quality preference. The current [pinned llama.cpp b12428 source](https://github.com/ggml-org/llama.cpp/blob/b12428/src/llama-arch.cpp) recognizes the lfm2moe architecture, but actual loaded runtime compatibility still needs proof.

The [official license](https://huggingface.co/LiquidAI/LFM2.5-8B-A1B/blob/main/LICENSE) is LFM Open License 1.0 with a commercial-use revenue threshold and attribution/distribution terms, not a blanket unrestricted commercial approval. Only a local research candidate was considered. No commercial rights conclusion or production deployment. Before any future use in a product, independently determine the actual applicable license and approved resources.

Actual available hardware at study: Windows Intel UHD integrated GPU, 15.73 GiB visible physical RAM, 6.24 GiB free, ~162 GiB free disk. The 4.51 GiB quantized artifact alone does not establish enough working memory for native inference, context/hardware buffers or concurrent services. No OS change, runtime upgrade, paging override, actual model load or user environment modification.

## Exact public data pin

| Field | Value |
| --- | --- |
| Repository | LiquidAI/LFM2.5-8B-A1B-GGUF |
| Immutable revision | 49c14831707011e64d70b2ebd8462ba08d608434 |
| File | LFM2.5-8B-A1B-Q4_0.gguf |
| Exact bytes | 4,844,678,368 |
| Published SHA256 | 48ed1465d761311b2fd57b7fb46cf969a20b3a8281945b04e10f52bd1609e715 |
| License Git blob | 25e731c697c4fe4c52ee654cedf7106a827748d2; 10,574 bytes |

Public anonymous metadata at the pinned HF API revision reported private=false/gated=false, exact file size and LFS SHA256; [official file pointer](https://huggingface.co/LiquidAI/LFM2.5-8B-A1B-GGUF/blob/main/LFM2.5-8B-A1B-Q4_0.gguf) corroborated hash. Local metadata and verified license saved in .vance/lfm25-8b-public-candidate-20261202. No account token, paid API or user data. The source driver checks all metadata, allows only documented public HTTPS Hugging Face/Xet redirect origins, accepts exact complete byte coordinate responses, preserves stopped prefix, and requires the full pinned SHA before publish. Three independent transfer fixtures passed including wrong coordinates, wrong origin, corrupt prefix, exact resume and license hash.

## Actual acquisition — negative feasibility result

1. Direct exact HTTP range attempt A completed four 16 MiB ranges, 67,108,864 bytes (64 MiB), in roughly 13.5 minutes, only ~80 KiB/s. The 4.84 GB artifact would take many hours at that observed rate; deliberately stopped at a complete range to try the official optimized transport rather than leave the build waiting. Original successful prefix retained, but it is not a verified model. Prefix SHA256 71162f20261f237621497937d581aeac7b4aeb8e39b029e20dc046a269ab2673; acquisition-a.json SHA256 3ce755c79367e2948ddf4f7a240321786c952cc9a4ec64482d2f20ebd32d9a0c. No failed range, no retry of denied access. Its task-owned stop.request remains; deliberate future resume can clear that file only after verifying no active acquired lock and choose a distinct attempt report.
2. Official [Xet transfer documentation](https://huggingface.co/docs/hub/en/models-downloading) describes chunk-based downloads; used default adaptive settings, not high-performance CPU/memory saturation. Downloaded official huggingface-hub 2.5.0 / hf-xet 1.8.0 and 14 resolver-selected dependencies as wheels-only from PyPI, reviewed the exact version/file SHA256/size/yanked status against each published PyPI JSON; 16/16 matching wheels (6,264,996 bytes), manifest SHA256 e9a4a0a2e05977b383905e470e42dc51df6465e469d98edf21565ab1c2cd6484. Installed **only** into ignored separate .vance/lfm25-xet-deps-20261202 via offline verified wheel files, no upgrade of pip or any existing environment. The child had a separate private cache and disabled implicit account token, no inherited provider credentials, public pinned revision and token=False. Actual attempt A exited RuntimeError (sanitized, precise underlying restriction/transport failure not established) after 1,650.609 seconds, exit 1, no final/partial model bytes, child reaped strictly. .vance/lfm25-8b-xet-candidate-20261202-a/report.json SHA256 b26fd20c087b8d3f2a3fc12daaaea5fadccb172c46729c23b34e0e80692d2071. Both attempts closed; no automatic retry, authentication bypass or paid alternative.

## Remaining gate

This is a real download constraint, not a benchmark or model admission. Better authorized network availability or an independently supplied exact complete model artifact is needed. If resolved, verify exact byte count/checksum and license, then check working memory before loading using the existing pinned native runtime in isolated synthetic sessions; compare the same current Company/common-template factual/authority/latency suite, preserve raw and presented outputs, no relaxed guard or automatic default change. No inference was run from either acquisition; no physical voice/listener or improved model claim. The current functioning model/voice trial and normal Studio remain available. No spend.
