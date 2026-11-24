# Narration candidate status

Reviewed on 24 November 2026. Developer credentials are listed here only by availability. The full list follows RFC-008.

| Candidate | Configuration or unresolved evidence |
| --- | --- |
| Eleven v4 | George, eleven_v4 REST dialogue with timestamps, MP3 44.1 kHz and 128 kbps. Measured on the development bank. |
| Eleven v4 Turbo | George, eleven_v4_turbo WebSocket dialogue, MP3 44.1 kHz and 128 kbps with synchronized alignment. The evaluation and English serving paths share the request and caption parser. All 12 archived development responses passed the serving replay with websockets 17.4. [WebSocket model and alignment](https://elevenlabs.io/docs/eleven-api/guides/how-to/websockets/realtime-tdd) · [Render evidence](../../../docs/plans/phase-4-evidence.md) |
| Eleven Flash | George, eleven_flash_v2_5 REST speech with timestamps, MP3 44.1 kHz and 128 kbps. Measured on the development bank. |
| Azure Neural HD 2.5 | Microsoft documents HD 2.5 under DragonHDLatestNeural. An Azure credential is present. The resource region and included HD allocation are unverified. [Azure Speech release notes](https://learn.microsoft.com/en-us/azure/ai-services/speech-service/releasenotes) |
| Cartesia Sonic 3.6 | The current evaluation environment has no Cartesia credential. Confirm the exact model, stock voice and available allowance before synthesis. |
| Gemini TTS | Google lists gemini-3.1-flash-tts-preview with a free standard tier. The evaluation environment has no Gemini credential. [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing) |
| DeepSeek TTS | The REST endpoint offers Stella and Tide. The account's grant did not cover the planned development comparison at either the standard or promotional rate. Native timing data is also unverified. [DeepSeek TTS API and billing](https://api-docs.deepseek.com/guides/tts/) |
| Kokoro-82M | af_heart, English v1.0 ONNX INT8 model, the v1.0 voice bundle and kokoro-onnx 0.6.1. Measured on local CPU. The native output supplies phoneme timings. [Weights and voice provenance](https://huggingface.co/hexgrad/Kokoro-82M) · [Runtime assets](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.1) |
| Qwen3-TTS 1.7B | Ryan, CustomVoice Q8_0 GGUF with bundled 12 Hz codec decoder, speech.cpp 0.11.2 on local CPU. Synthesized the full development bank. The CLI supplies audio without native caption timing. [Upstream checkpoint](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice) · [Pinned conversion](https://huggingface.co/sakasegawa/Qwen3-TTS-12Hz-1.7B-CustomVoice-GGUF/tree/a72e6c6575d67652488cdffc1c863215a9899978) |
| VoxCPM2 | Apache 2.0 Q8_0 backbone and BF16 audio projector, llama.cpp b12651 on local CPU. Synthesized the full development bank from a fixed written voice description for an original narrator. The CLI supplies audio without native caption timing. [OpenBMB model card](https://huggingface.co/openbmb/VoxCPM2) · [Pinned GGUF conversion](https://huggingface.co/ggml-org/VoxCPM2-GGUF/tree/7ea3060b0878d56dc14325b24daadd18de7a943c) |
| Magpie TTS | Aria, v2607 F16 GGUF and matching NanoCodec, NeMo-Speech.cpp 0.3.0 on local CPU. Measured on the development bank. The runtime model index pins the tokenizer and both model revisions. [NVIDIA model card](https://huggingface.co/nvidia/magpie_tts_multilingual_357m) · [NeMo-Speech.cpp release](https://github.com/NVIDIA/NeMo-Speech.cpp/releases/tag/v0.3.0) |

## Held-out shortlist

The shortlist was frozen before generating or reviewing held-out clips. It includes all four configurations whose development synthesis produced complete native caption tracks. Eleven v4, Eleven v4 Turbo with synchronized alignment, and Eleven Flash v2.5 use the premade George voice. Kokoro uses the checksum-verified English `af_heart` stock voice and the renderer's two-thread CPU configuration. The frozen shortlist SHA-256 is `536b9ffd719a14ebffcde48415f9507a5396241814f89e07820f13b1ce56621c`. [Development caption results](report.md) · [Voice provenance](voices.md)

Magpie, Qwen3 and VoxCPM2 remain in the development report. The strongest forced-alignment configuration delivered complete caption tracks on 23 of their 36 scripts. Azure, Cartesia, Gemini and DeepSeek remain unmeasured for the access and allowance reasons above. The hosted preflight verified included credits for three arms of 1,482 characters each, with usage extension disabled. Only the authored evaluation scripts are sent for hosted synthesis. [ElevenLabs subscription API](https://elevenlabs.io/docs/api-reference/user/subscription/get/)
