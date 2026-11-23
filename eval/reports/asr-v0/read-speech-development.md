# Adult Mandarin-L1 read-English diagnostic

On 24 November 2026, Parakeet TDT 0.6B v2 INT8, Qwen3-ASR 1.7B Q8_0 and Cohere Transcribe INT8 processed the same 48 Speechocean762 clips locally. The seeded sample used two clips each from 24 speakers age 18 or older, across 214.379 seconds and 348 prompt words. Sampling used the publisher's age and utterance tables and did not filter by pronunciation scores. [OpenSLR release](https://www.openslr.org/101/) · [Reproduction](../../asr/README.md#adult-read-english-development-sample)

| Candidate | WER against prompts | Speaker-bootstrap 95% interval | Substitutions | Insertions | Deletions |
| --- | ---: | ---: | ---: | ---: | ---: |
| Parakeet TDT 0.6B v2 INT8 | 36.21% | 24.64–48.96% | 71 | 52 | 3 |
| Qwen3-ASR 1.7B Q8_0 | 21.26% | 11.88–30.75% | 52 | 16 | 6 |
| Cohere Transcribe INT8 | 40.80% | 28.24–54.11% | 82 | 57 | 3 |

All three candidates returned 48 nonempty predictions. Qwen and Cohere returned text without timing. The runs used a four-CPU Linux container on an Intel Core Ultra 7 258V. Parakeet used two ONNX intra-op threads, Qwen used four llama.cpp threads, and Cohere used four sherpa-onnx threads. The sums of per-clip decoding and recognition times were 21.49, 110.74 and 75.00 seconds respectively, with model startup excluded. The runs incurred no hosted charges. [Configuration and result digests](read-speech-development.json)

The publisher's reading prompts can differ from what speakers actually said. Any future held-out use of this corpus requires unexposed speakers and human-verified verbatim references. The enforced scorecard rejected release on this development set. [RFC 007 revision 1](../../../docs/rfcs/007-speech-recognition.md#revision-1--prior-development-exposure)
