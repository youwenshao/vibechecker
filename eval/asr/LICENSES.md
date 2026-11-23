# ASR evaluation source register

Initial source review on 24 November 2026. Pin the acquired revision and SHA-256 for each admitted file in the private inventory. Record attribution, reference quality, data terms and authorization for each hosted processor before executing that arm. Project use is evaluation only. Published results contain aggregates.

| Source | Planned coverage | Source terms and admission notes |
|---|---|---|
| [L2-ARCTIC](https://psi.engr.tamu.edu/l2-arctic-corpus/) | Mandarin L1 English, short read speech | CC BY-NC 4.0. Hold for legal confirmation of the planned commercial-product evaluation and hosted processing. Only four Mandarin speakers. |
| [AppTek Call-Center Dialogues](https://huggingface.co/datasets/apptek-com/apptek_callcenter_dialogues) | Chinese, Indian, Scottish and General American, using the published accent tags | CC BY-SA 4.0. Preserve session pairing in the partition and use publisher metadata for label inclusion. Confirm permitted hosted handling against each processor's terms. |
| [EdAcc](https://groups.inf.ed.ac.uk/edacc/) | Chinese and Scottish, where documented | Publisher lists CC BY-SA. Record exact pinned release terms and group both participants in each conversation. |
| [Svarah](https://huggingface.co/datasets/ai4bharat/Svarah) | Indian English | CC BY 4.0. Dataset files require acceptance of the publisher's gated access conditions. Preserve source speaker IDs and include both spoken styles where permitted. |
| [NPTEL2020](https://github.com/AI4Bharat/NPTEL2020-Indian-English-Speech-Dataset) | Indian English and longer technical lectures | The crawler reports Creative Commons generically. Verify permission for each original recording and script. Most distributed captions are weak references. Manually correct any scored full recordings. |
| [CORAAL](https://oraal.github.io/coraal) | Atlanta, Valdosta and Princeville varieties of African American English in the Southern US | Publisher lists CC BY-NC-SA 4.0. Hold for rights confirmation for the planned product evaluation and hosted processing. Verify each pinned component and keep its region and dialect labels explicit. |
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

The pinned [Earnings21 inventory](https://huggingface.co/datasets/Revai/earnings21/tree/33b26fbc8bb1e1ab1815d89867c65f13ffdb7422) has 44 audio files. The largest, `4341191`, is 5,740.608 seconds of 16 kHz mono PCM. Its published reference has 14,593 token rows with blank timing fields. It was acquired for local development WER. It still needs human-verified time labels and the first and last 15-minute references for drift scoring.

The United States Supreme Court publishes the unbroken 149-minute recording for docket 24-656 and invites public downloads. The first two hours supply an operational development fixture for testing verification, decoding and recognition locally. It is oral argument. Neither the audio nor the accompanying reporter transcript was submitted to hosted providers or included in a release split. [Court recording](https://www.supremecourt.gov/oral_arguments/audio/2024/24-656) · [Download availability](https://www.supremecourt.gov/oral_arguments/availabilityoforalargumenttranscripts.aspx)

## AppTek coverage audit

On 24 November 2026, all five accent metadata files were loaded from the pinned diarization release. Linking both speakers in each call and connecting calls with a reused speaker ID yielded these counts before audio download. Applying the RFC-007 seed and split to this metadata gives two test groups per slice. Every slice needs at least eight groups, even when it has enough words.

| Accent | Calls | Published speaker IDs | Linked groups in full source | Test groups at 30% |
| --- | ---: | ---: | ---: | ---: |
| Chinese-accented | 79 | 11 | 5 | 2 |
| Indian-accented | 73 | 13 | 6 | 2 |
| Scottish | 66 | 12 | 6 | 2 |
| Southern US | 56 | 10 | 5 | 2 |
| General American | 67 | 14 | 7 | 2 |

The calls add reference words and coverage across scenarios. The independent group deficit requires other admitted sources under the frozen protocol. [Pinned AppTek corpus](https://huggingface.co/datasets/apptek-com/apptek_callcenter_dialogues/tree/82a72903da3c868604f6dc20ddc8788b25ed4f86)

The official EdAcc dataset viewer adds three paired sessions tagged Chinese and two tagged Scottish English across the publisher's validation and test splits. These are counts of candidate sessions before joining with the other sources and applying RFC-007's own split. The AppTek and EdAcc totals together are too small to yield eight held-out groups for either accent at 30%. The viewer also lists 16 paired sessions under Mainstream US English. A curator still needs to verify compatibility with the General American control definition. [EdAcc dataset card and accent fields](https://huggingface.co/datasets/edinburghcstr/edacc/blob/d9ae7bd344f0562b766ec93ee5ce8f2f9568ce66/README.md)

Speechocean762 has a substantial Mandarin-L1 read-English cohort and publisher-provided age metadata. The original release permits commercial and noncommercial use under CC BY 4.0. An adult-only subset could supplement the Chinese-accented slice in a protocol revision. Its short read prompts and adult filtering need to be recorded with the sampling method. [Original release](https://www.openslr.org/101/)
