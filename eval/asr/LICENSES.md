# ASR evaluation source register

Initial source review on 24 November 2026. Pin the acquired revision and SHA-256 for each admitted file in the private inventory. Record attribution, reference quality, data terms and authorization for each hosted processor before executing that arm. Project use is evaluation only. Published results contain aggregates.

| Source | Planned coverage | Source terms and admission notes |
|---|---|---|
| [L2-ARCTIC](https://psi.engr.tamu.edu/l2-arctic-corpus/) | Mandarin L1 English, short read speech | CC BY-NC 4.0. Hold for legal confirmation of the planned commercial-product evaluation and hosted processing. Only four Mandarin speakers. |
| [AppTek Call-Center Dialogues](https://huggingface.co/datasets/apptek-com/apptek_callcenter_dialogues) | Chinese, Indian, Scottish and General American, using the published accent tags | CC BY-SA 4.0. Preserve session pairing in the partition and use publisher metadata for label inclusion. Confirm permitted hosted handling against each processor's terms. |
| [EdAcc](https://groups.inf.ed.ac.uk/edacc/) | Chinese and Scottish, where documented | Publisher lists CC BY-SA. Record exact pinned release terms and group both participants in each conversation. |
| [Svarah](https://huggingface.co/datasets/ai4bharat/Svarah) | Indian English | CC BY 4.0. Dataset files require acceptance of the publisher's gated access conditions. Preserve source speaker IDs and include both spoken styles where permitted. |
| [NPTEL2020](https://github.com/AI4Bharat/NPTEL2020-Indian-English-Speech-Dataset) | Indian English and longer technical lectures | The crawler reports Creative Commons generically. Verify permission for each original recording and script. Most distributed captions are weak references. Manually correct any scored full recordings. |
| [CORAAL](https://oraal.uoregon.edu/coraal) | Atlanta, Valdosta and Princeville varieties of African American English in the Southern US | Verify terms and access for each pinned component. Keep region and dialect labels explicit in the report. Confirm rights before hosted processing. |
| [Earnings21](https://huggingface.co/datasets/Revai/earnings21) | Long-form public earnings calls | Source is CC BY-SA 4.0. Group by recurring speakers when known. Record audio redistribution and hosted-processing decisions in the inventory. |
| Prospective lectures | 20–30 independently collected human-transcribed English lectures | Collect written recording and evaluation permission, including each intended data processor, applicable institutional permissions, withdrawal terms and expiry. Store consent records separately from scoring inputs. |

The General American control uses verified AppTek General American metadata. If the frozen cohort cannot meet coverage, add a documented control source and refreeze before any test run. Take room-tone and aligned long-form windows only from sources approved for the corresponding run. Raw audio, references, glossary terms and per-recording predictions belong in private storage. No public corpus is treated as proof of generalization to the prospective lectures.

## Public lecture sources reviewed

| Source | Evidence it could provide | Access and reference check |
|---|---|---|
| [NPTEL2020](https://github.com/AI4Bharat/NPTEL2020-Indian-English-Speech-Dataset) | Indian-accented technical lectures | Use the publisher's manually corrected Pure Set for short utterances where source terms allow. Full lectures require recording-level rights checks and corrected references. |
| [MIT OpenCourseWare](https://ocw.mit.edu/pages/privacy-and-terms-of-use/) | Complete technical lectures with course materials and transcripts | Check individual lecture rights and subtitle provenance. OCW generally uses CC BY-NC-SA and flags third-party exceptions. |
| [ELFA](https://www.kielipankki.fi/corpora/elfa/) | Diverse English accents in university lectures, seminars and academic presentations | Transcripts are public. [Audio terms](https://www.kielipankki.fi/lic/elfa-audio-dl/) require an application and limit use to non-commercial research. |
| [TED-LIUM 3](https://www.openslr.org/51/) | Transcribed public talks on technical and general topics | The source uses CC BY-NC-ND. Treat as public-speaking evidence, with rights review before use for this project. |
| [ML/Math Lecture Archive](https://huggingface.co/datasets/olive5/ml-lectures) | A discovery index for full university lecture videos | Mirror metadata alone cannot establish redistribution, processor rights or human authorship of every caption. Verify original course terms and captions per recording. |

The AppTek diarization release is the first local development corpus. Its paired, speaker-labeled annotations let the intake group both speakers in each recording. The five-channel accent check uses a single conversation per accent, so it provides development measurements with no held-out confidence intervals.

The pinned [Earnings21 inventory](https://huggingface.co/datasets/Revai/earnings21/tree/33b26fbc8bb1e1ab1815d89867c65f13ffdb7422) has 44 audio files. The largest corresponds to about 96 minutes at the published 16 kHz mono PCM rate. Its reference has 14,593 token rows with blank timing fields. It can support long-form WER once admitted, while the endpoint anchors and contiguous two-hour trial require additional material.
