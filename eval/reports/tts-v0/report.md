# Narration evaluation · tts-v0

**Release eligibility is closed.** The [RFC-008 protocol](../../../docs/rfcs/008-narrated-study-videos.md) defines the candidate comparisons. There are no held-out voice results and no selected voice or quota.

The [frozen English script bank](../../tts/README.md) contains 12 development and 12 held-out scripts with accepted technical-term and number spellings.

| Measure | Evidence |
| --- | --- |
| Student blind pairwise preference | Pending candidate synthesis and listener study |
| Technical-term round trip | Pending the RFC-007 ASR release selection |
| Timing accuracy | Pending timings and human anchor labels for candidate narration |
| Cost and latency | Two short ElevenLabs technical probes used the existing included balance. No recurring unit cost, workload latency or Modal measurements are available. |

Two short eSpeak NG readings with scene-level cues verified the local composition path. That voice is a development fixture outside the candidate pool. [Render evidence](../../../docs/plans/phase-4-evidence.md)

## Development probes · 24 November 2026

One original 114-character English script was submitted once per model in the existing ElevenLabs account. The voice endpoint classified George as premade. No prospective lecture material was used.

| Configuration | Exact character alignment | Final character time | Client wall time | Response credits |
| --- | --- | ---: | ---: | ---: |
| Eleven v4, REST dialogue with timestamps | 114 / 114 | 8.000 s | 4.095 s | 46 |
| Flash v2.5, REST speech with timestamps | 114 / 114 | 7.662 s | 0.570 s | 23 |

The account had included credits and usage extension was disabled. These are single observations of whole-request latency and coverage. Timing accuracy and synthesis quality still need independent evaluation. Eleven v4 Turbo uses the Text to Dialogue WebSocket and was not exercised. [Voice models](https://elevenlabs.io/docs/overview/models) · [Dialogue with timing](https://elevenlabs.io/docs/api-reference/text-to-dialogue/convert-with-timestamps) · [Speech with timing](https://elevenlabs.io/docs/api-reference/text-to-speech/convert-with-timestamps)
