# ASR evaluation source register

Initial source review on 24 November 2026. Pin the acquired revision and SHA-256 for each admitted file in the private inventory. Record attribution, reference quality, data terms and authorization for each hosted processor before executing that arm. Project use is evaluation only. Published results contain aggregates.

| Source | Planned coverage | Source terms and admission notes |
|---|---|---|
| [L2-ARCTIC](https://psi.engr.tamu.edu/l2-arctic-corpus/) | Mandarin L1 English, short read speech | CC BY-NC 4.0. Hold for legal confirmation of the planned commercial-product evaluation and hosted processing. Only four Mandarin speakers. |
| [AppTek Call-Center Dialogues](https://huggingface.co/datasets/apptek-com/apptek_callcenter_dialogues) | Chinese, Indian, Scottish, Southern US and General American, using the published accent tags | CC BY-SA 4.0. Preserve session pairing in the partition and use publisher metadata for label inclusion. Confirm permitted hosted handling against each processor's terms. |
| [EdAcc](https://datashare.ed.ac.uk/items/355c07b4-500d-4e80-8f12-225e646293c9/full) | Chinese, Indian and Scottish conversational English, with a Mainstream US control candidate | The publisher's v1.0 uses CC BY-SA 4.0. Use the linguist's accent labels for screening and link recordings with either speaker in common. Candidate for local review. |
| [Svarah](https://huggingface.co/datasets/ai4bharat/Svarah) | Indian English | CC BY 4.0. Dataset files require acceptance of the publisher's gated access conditions. Preserve source speaker IDs and include both spoken styles where permitted. |
| [Voice Arena Monsoon en-IN](https://huggingface.co/datasets/VoiceArena/MonsoonASR-Open-ASR-leaderboard-en-IN) | Indian English, spontaneous single-channel conversation excerpts | CC BY 4.0. Public speaker identifiers and references. Candidate source pending confirmation of links between clips from the same underlying calls. |
| [Speechocean762](https://www.openslr.org/101/) | Mandarin-L1 adult read English | CC BY 4.0. Local development admission only. Source references are reading prompts. |
| [CSTR VCTK 0.92](https://datashare.ed.ac.uk/items/30e7453c-9ea8-48b4-8e18-f96d0dc62928) | Scottish English studio read speech | CC BY 4.0. Candidate source pending audio and reference review. Use one microphone per utterance. |
| [NPTEL2020](https://github.com/AI4Bharat/NPTEL2020-Indian-English-Speech-Dataset) | Indian English and longer technical lectures | The crawler reports Creative Commons generically. Verify permission for each original recording and script. Most distributed captions are weak references. Manually correct any scored full recordings. |
| [TIE Shorts](https://huggingface.co/datasets/raianand/TIE_shorts) | Indian English technical lecture excerpts with publisher lecturer IDs | Its card and Hub license labels differ. Candidate for local listening review when the video also has a historical attribution label. Confirm recording and reference terms before scoring. |
| [CORAAL](https://oraal.github.io/coraal) | Atlanta, Valdosta and Princeville varieties of African American English in the Southern US | Publisher lists CC BY-NC-SA 4.0. Hold for rights confirmation for the planned product evaluation and hosted processing. Verify each pinned component and keep its region and dialect labels explicit. |
| [DASS2019](https://www.lap.uga.edu/Projects/DASS2019/) | Historical Southern US dialect interviews with aligned manual transcripts | The Linguistic Atlas Project allows copying and sharing under its cost-of-reproduction terms, prohibits resale and asks publications to credit the source. Candidate for local evaluation. Verify cut points, references and speaker links before admission. [Source terms](https://www.lap.uga.edu/Projects/DASS2019/readme_DASS2019.txt) |
| [Earnings21](https://huggingface.co/datasets/Revai/earnings21) | Long-form public earnings calls | Source is CC BY-SA 4.0. Group by recurring speakers when known. Record audio redistribution and hosted-processing decisions in the inventory. |
| Prospective lectures | 20–30 independently collected human-transcribed English lectures | Collect written recording and evaluation permission, including each intended data processor, applicable institutional permissions, withdrawal terms and expiry. Store consent records separately from scoring inputs. |

The General American control uses verified AppTek General American metadata. If the frozen cohort cannot meet coverage, add a documented control source and refreeze before any test run. Take room-tone and aligned long-form windows only from sources approved for the corresponding run. Raw audio, references, glossary terms and per-recording predictions belong in private storage. No public corpus is treated as proof of generalization to the prospective lectures.

## Public lecture sources reviewed

| Source | Evidence it could provide | Access and reference check |
|---|---|---|
| [NPTEL2020](https://github.com/AI4Bharat/NPTEL2020-Indian-English-Speech-Dataset) | Indian-accented technical lectures | Use the publisher's manually corrected Pure Set for short utterances where source terms allow. Full lectures require recording-level rights checks and corrected references. |
| [MIT OpenCourseWare](https://ocw.mit.edu/pages/privacy-and-terms-of-use/) | Complete technical lectures with course materials and transcripts | Check individual lecture rights and subtitle provenance. OCW generally uses CC BY-NC-SA and flags third-party exceptions. |
| [NER-MIT-OpenCourseWare](https://huggingface.co/datasets/lucille0he/ocw/tree/cce75fdc56b276b6e501f5f9866b5a21f2df8f3e) | Two courses with publisher transcripts, lecture slides, and annotated terms for contextual ASR | The corpus files are gated. The paper uses machine segmentation of 30–60 minute lectures, so its cut points need listening review before use as timing labels. Check both course terms and speaker overlap before admission. Only the public file index was inspected. [Dataset paper](https://arxiv.org/html/2506.10779v2) |
| [ELFA](https://www.kielipankki.fi/corpora/elfa/) | Diverse English accents in university lectures, seminars and academic presentations | Transcripts are public. [Audio terms](https://www.kielipankki.fi/lic/elfa-audio-dl/) require an application and limit use to non-commercial research. |
| [TED-LIUM 3](https://www.openslr.org/51/) | Transcribed public talks on technical and general topics | The source uses CC BY-NC-ND. Treat as public-speaking evidence, with rights review before use for this project. |
| [ML/Math Lecture Archive](https://huggingface.co/datasets/olive5/ml-lectures) | A discovery index for full university lecture videos | Mirror metadata alone cannot establish redistribution, processor rights or human authorship of every caption. Verify original course terms and captions per recording. |

The AppTek diarization release is the first local development corpus. Its paired, speaker-labeled annotations let the intake group both speakers in each recording. The five-channel accent check uses a single conversation per accent, so it provides development measurements with no held-out confidence intervals.

The pinned [Earnings21 inventory](https://huggingface.co/datasets/Revai/earnings21/tree/33b26fbc8bb1e1ab1815d89867c65f13ffdb7422) has 44 audio files. The largest, `4341191`, is 5,740.608 seconds of 16 kHz mono PCM. Its published reference has 14,593 token rows with blank timing fields. It was acquired for local development WER. It still needs human-verified time labels and the first and last 15-minute references for drift scoring.

The United States Supreme Court publishes the unbroken 149-minute recording for docket 24-656 and invites public downloads. The first two hours supply an operational development fixture for testing verification, decoding and recognition locally. It is oral argument. Neither the audio nor the accompanying reporter transcript was submitted to hosted providers or included in a release split. [Court recording](https://www.supremecourt.gov/oral_arguments/audio/2024/24-656) · [Download availability](https://www.supremecourt.gov/oral_arguments/availabilityoforalargumenttranscripts.aspx)

## Recorded non-speech review source

The pinned Hush-Bench `clips.csv` contains 240 recorded noise clips with empty references and no publisher flag, totaling 62.20 minutes across 214 original source URLs. This count selects the `commons` and `fsd50k` recordings and excludes generated noise. All 240 clip hashes are distinct. The manifest lists 123 clips as public domain and 117 as CC0. The publisher used automated screening without listening review. Confirm individual source rights, listen for speech and distinguish room tone from other noise before admission to the 20-minute release gate. This metadata audit acquired no audio and assigned no clips to a frozen split. [Pinned manifest](https://huggingface.co/datasets/udgamlabs/hush-bench/blob/1a9f28d6a3e65497dad0f4e6b5fcc24bd4bf7122/clips.csv) · [Publisher screening method](https://huggingface.co/datasets/udgamlabs/hush-bench/blob/1a9f28d6a3e65497dad0f4e6b5fcc24bd4bf7122/README.md)

## AppTek coverage audit

On 24 November 2026, all five accent metadata files were loaded from the pinned diarization release. Linking both speakers in each call and connecting calls with a reused speaker ID yielded these counts before audio download. The coverage projection applies the RFC-007 seed and split after assigning groups linked to either prior AppTek run to development. Every slice needs at least eight groups, even when it has enough words.

| Accent | Calls | Published speaker IDs | Linked groups in full source | Calls linked to prior development | Eligible test groups at 30% |
| --- | ---: | ---: | ---: | ---: | ---: |
| Chinese-accented | 79 | 11 | 5 | 18 | 1 |
| Indian-accented | 73 | 13 | 6 | 13 | 2 |
| Scottish | 66 | 12 | 6 | 12 | 2 |
| Southern US | 56 | 10 | 5 | 10 | 1 |
| General American | 67 | 14 | 7 | 13 | 2 |

The calls add reference words and coverage across scenarios. The independent group deficit requires other admitted sources under the frozen protocol. [Pinned AppTek corpus](https://huggingface.co/datasets/apptek-com/apptek_callcenter_dialogues/tree/82a72903da3c868604f6dc20ddc8788b25ed4f86)

The Common Voice 26.0 US packages use the broad `United States English` label. Establishing General American compatibility requires finer speaker metadata. [Common Voice US subset and metadata](https://mozilladatacollective.com/datasets/cmrt70j4z001qmm07nvfsmgmr)

Silencio's public English accent dataset viewer returned 16 clips from nine speaker IDs with a General American self-label. The metadata totals 926.7 seconds and 2,054 normalized reading-prompt words, with zero transcripts. The publisher explicitly requires a separate license for commercial-product benchmarking. This review accessed metadata only and added zero eligible control groups. [Pinned Silencio dataset and terms](https://huggingface.co/datasets/SilencioNetwork/english-accents-speech/blob/7ff9a4945c52d2ea117dcf7fa31e1890b91c812f/README.md#license)

The original Speechocean762 release is CC BY 4.0. Matching the publisher's `spk2age` and `utt2spk` tables across both source partitions found 128 speakers age 18 or older and 2,560 recorded utterances in that age range. The publisher designed the corpus for pronunciation scoring. Its prompts are useful for a read-English diagnostic and require a verbatim reference review before any held-out use. RFC 007 revision 1 admits the sampled adult audio only for local development. [Original release](https://www.openslr.org/101/)

The original VCTK 0.92 archive lists 19 adult speakers labeled Scottish and 7,611 pairs of microphone 1 audio and prompt filenames. The publisher's `speaker-info.txt` has SHA-256 `ee6447edab776828e0c2e726c04a4965c4602c32047b14fac2f5294d18728eee`. If all groups are admitted and confirmed disjoint, the 19 speakers, five eligible AppTek groups and one screened EdAcc group give a projected eight held-out groups at the preregistered split. [Publisher record and archive](https://datashare.ed.ac.uk/items/30e7453c-9ea8-48b4-8e18-f96d0dc62928)

The local review intake excluded 24 widely shared prompt types and staged 875 clips with 875 distinct prompts, 6,149 normalized prompt words and 45 minutes 46 seconds of audio. All 19 speakers have at least 320 prompt words. The staged WAV format, audio checksums and unique prompts were checked for every clip. Bounded downloads cached 400 MiB of the original archive. The unreviewed manifest SHA-256 is `cb3834390329d713c1794aefcdf431e9fcc199d6d571f5fa2dce0904aa919d27`. Reference review and cross-source speaker checks remain pending. [Intake reproduction](README.md#scottish-reference-review)

## EdAcc conversational reference audit

The University of Edinburgh's original v1.0 test annotations join 9,289 timestamped turns to 40 recording IDs. Eighteen speakers occur on multiple recordings. Linking those sessions leaves 30 independent groups. All test speakers match the pinned Hugging Face rows in publisher order and 8,886 turn references agree under the RFC-007 normalizer. The publisher's test and validation splits share zero exact speaker IDs. [Publisher annotations](https://datashare.ed.ac.uk/server/api/core/bitstreams/23371402-f1d6-46f3-b5d8-9104f207f83a/content) · [Pinned mirror](https://huggingface.co/datasets/edinburghcstr/edacc/tree/d9ae7bd344f0562b766ec93ee5ce8f2f9568ce66)

The screen keeps turns spanning 1.5–30 seconds with at least four normalized words, matching reference text and no transcript markup, publisher exclusion flag or overlap with another annotated speaker. It selects turns in publisher order until each eligible group has at least 340 reference words for its accent. These counts precede listening and the project split. [Intake reproduction](README.md#edacc-conversational-reference-review)

| Publisher accent | Mirror pair tags across validation and test | Linked test groups | Linked test groups with ≥340 screened words |
| --- | ---: | ---: | ---: |
| Chinese | 3 | 2 | 2 |
| Indian English | 4 | 3 | 2 |
| Mainstream US English | 16 | 8 | 4 |
| Scottish English | 2 | 1 | 1 |

The mirror has 17 speaker IDs with the linguist's Mainstream US English label. Zero of their self-labels exactly match “General American” or “General American English.” Even treating all 16 pair tags as compatible independent groups and adding the seven full-source AppTek groups would yield seven held-out groups at 30%, before any development exclusions. The staged control candidates keep their publisher label and require curator confirmation. [EdAcc accent definitions](https://huggingface.co/datasets/edinburghcstr/edacc/blob/d9ae7bd344f0562b766ec93ee5ce8f2f9568ce66/README.md) · [Aggregate audit](../reports/asr-v0/edacc-review.json)

The local intake contains 156 clips, 3,212 reference words and 18 minutes 41 seconds of audio across nine independent groups. Every WAV checksum and publisher duration was rechecked, with a maximum difference of one 16 kHz sample. The source and converted audio hashes are in the ignored manifest. Listening review, cross-source links and admission are pending. [Aggregate audit](../reports/asr-v0/edacc-review.json)

## CORAAL metadata and transcript audit

The University of Oregon publishes component metadata and time-aligned orthographic transcripts. The table counts annotated primary-speaker windows of 1–30 seconds, with at least four normalized words, no bracketed or similar annotation markers and no time overlap with another annotated speaker. Files joined on exact publisher identifiers. This measures available annotation coverage for preparing single-speaker clips. It still requires listening checks, curator-confirmed accent labels and linked groups after clipping. In particular, the Atlanta component includes people who moved to the city. [Publisher components](https://oraal.github.io/coraal-components) · [Download and license terms](https://is-usslingtools.uoregon.edu/coraal/index.php)

| Component | Primary speakers in metadata | Speakers with ≥320 candidate words | Matched transcript files | Candidate windows | Candidate words |
| --- | ---: | ---: | ---: | ---: | ---: |
| Atlanta 2020.05 | 13 | 13 | 14 | 3,747 | 37,011 |
| Princeville 2018.10.06 | 16 | 16 | 32 | 6,410 | 55,937 |
| Valdosta 2021.07 | 12 | 11 | 13 | 6,874 | 60,230 |

One Valdosta metadata file identifier and one transcript filename lack counterparts and were excluded from the counts. Forty primary speakers had at least 320 candidate words. The default CC BY-NC-SA 4.0 license is still under review for product evaluation. The publisher lists additional licensing options for all three components. This audit used metadata and transcripts only and collected no audio or recognition results. [Publisher license and additional terms](https://is-usslingtools.uoregon.edu/coraal/index.php)

## DASS2019 historical Southern US interviews

DASS2019 is a separate candidate source for the Southern US slice. The Linguistic Atlas Project's source includes 64 informants from eight Southern states, covering interviews recorded between 1968 and 1983. Its manually prepared reel transcripts include turn offsets and explicit marks for overlap, doubtful readings, non-speech and redactions. The Hugging Face derivative documents its clip processing and omits explicit speaker and overlap fields. The review intake reads the original annotated transcripts to screen for the named informant and keep reels linked. [University of Georgia release](https://www.lap.uga.edu/Projects/DASS2019/readme_DASS2019.txt) · [Hugging Face dataset and processing](https://huggingface.co/datasets/stcoats/DASS2019_NLP/blob/5e3eb1a08fcad2f9a48dbd9b01ef214689c261b7/README.md) · [Corpus study](https://aclanthology.org/2026.lrec-1.107/)

The screen examined 70 reel transcripts and found 63 informants with at least 340 words in eligible turns. Their selected turns total 22,123 normalized words across 1,446 excerpts. One informant did not have a suitable reel under these rules. This is coverage calculated from the publisher's annotations. [Intake reproduction](README.md#southern-us-reference-review)

The seeded local review subset contains 791 clips, 11,181 normalized reference words and 78 minutes 16 seconds of audio across 32 informants. The reviewed count is zero. If all 32 pass review and remain independently assignable, the 30% split would yield 10 held-out groups from DASS alone. The staged manifest SHA-256 is `3eb36183fa002778f1716e7af8cf04c7a3e03765d995f84b8624aa6a418df116`. Audio was staged using FFmpeg 9.0.2 and no recognition service. [Intake reproduction](README.md#southern-us-reference-review)

Keep the DASS source breakdown visible alongside any approved CORAAL components. Historical dialect interviews offer regional comparison material. Prospective lectures still require their own human references and consent. [Intake reproduction](README.md#southern-us-reference-review)

## NPTEL2020 Pure Set audit

The v0.1 release archive contains 1,000 exact matches across audio, original caption, corrected transcript and metadata filenames. These represent 970 underlying video IDs, 17,307 normalized corrected words and 7,819.561 seconds. The longest excerpt is 19.73 seconds. The original captions have 2,239 word edits against the corrected references with the RFC 007 normalizer. The archive SHA-256 is `cad8b68cce78adb4af2b432a2112d43c4c4425b0762564db20a03c3263bc051e`. [Published sample and annotation process](https://github.com/AI4Bharat/NPTEL2020-Indian-English-Speech-Dataset)

Archived per-video metadata records a Creative Commons Attribution label for 235 excerpts across 227 video IDs, with 4,222 corrected words. The other 765 excerpts have no license value. The 235 excerpts have no creator or artist value in the release metadata. A video ID can recur across clips, and different videos can share a lecturer. NPTEL's site carries a general CC BY-NC-SA notice. Verify the source-specific license and independently identify lecturers before using this set as a speaker-disjoint comparison. The release contains short excerpts. Long-form evidence still requires a separate recording and corrected continuous references. [NPTEL site terms and notice](https://nptel.ac.in/)

The pinned public Monsoon en-IN release has 2,102 clips, 1,444 speaker IDs, 48,489 normalized reference words and 5.62 audio hours. A bounded read of the identifier, speaker, reference and duration columns verified those counts without fetching the audio column or demographic records. The publisher describes the source as two-person conversations segmented by channel. The Parquet schema lacks a session field and the first identifier component is unique for every clip. Session-disjoint admission still needs the original call links. [Pinned Monsoon corpus](https://huggingface.co/datasets/VoiceArena/MonsoonASR-Open-ASR-leaderboard-en-IN/tree/bc1da7b42ef6e2853123c97bf6d22067e4802d11) · [Publisher collection methodology](https://huggingface.co/blog/open-asr-leaderboard-global-south)

## TIE Shorts technical lecture audit

The pinned TIE Shorts metadata contains 9,856 unique source video IDs, 331 lecturer IDs and 518,073 normalized reference words. Training contains all 280 lecturer IDs in each of the publisher's validation and test sets. The source labels are unsuitable for VibeChecker's speaker-disjoint split. Of the pinned excerpts, 849 list a duration above 30 seconds. The publisher describes the original recordings as prerecorded NPTEL technical monologues and provides separate manual and machine transcripts in the full corpus. Verify the excerpt captions verbatim before scoring. [TIE data and recording methods](https://arxiv.org/html/2307.10587) · [TIE publisher repository](https://github.com/raianand1991/TIE)

Joining by source video ID found 514 clips with counterparts in the NPTEL2020 Pure Set. For 108 of those videos, at least one archived Pure Set record carries a Creative Commons Attribution license label. The pinned TIE Shorts Hub metadata says Apache 2.0 and the card text says CC BY-SA 2.0. NPTEL's site describes its general terms as CC BY-NC-SA. Resolve the terms for the original recording, caption text and each intended processor before admission. [Pinned TIE release](https://huggingface.co/datasets/raianand/TIE_shorts/tree/28c53e285feae86f4ba25d8aaeca4fd0c709784c) · [NPTEL license notice](https://archive.nptel.ac.in/footer.html)

The 108 local review clips span 55 lecturer IDs with 5,794 normalized reference words and 42 minutes 56 seconds of audio. The largest difference between the published and decoded durations was 28.063 milliseconds. One lecturer has at least 340 words under this source-specific screen. The staged clips are a candidate supplement for the Indian slice. They need listening review, lecturer links across sources and protocol admission. [Intake instructions](README.md#nptel-technical-lecture-reference-review) · [Aggregate audit](../reports/asr-v0/nptel-tie-review.json)

The TIE authors distribute the full lectures and manually transcribed files through an access request. On 24 November 2026, NPTEL's public download listings for courses `108106084`, `108106105`, `108106075`, `117105079`, `106106184`, `106105175` and `117104071` returned 451 video entries with no English transcript or audio download links in the corresponding language tables. The historical Analog Circuits announcement describes an earlier set of downloadable lecture PDFs. Long-form eligibility still needs a continuous recording with accessible matching references and reviewed timing labels. [TIE access instructions](https://github.com/raianand1991/TIE) · [Analog Circuits listing](https://nptel.ac.in/api/downloads/108106084) · [Original course announcement](https://onlinecourses-archive.nptel.ac.in/noc17_ee14/announcements)

## Public long recordings with publisher transcripts

NIST's *Examination Procedure for Price Verification* has an English caption track and a public 360p rendition. The decoded 16 kHz mono PCM runs 6,450.643 seconds, about 107.5 minutes. Deduplicating overlapping HLS caption fragments produced 2,176 cues and 11,942 normalized words. The first and last 15-minute windows contain 1,455 and 1,679 words in complete cues, plus one boundary cue each for review. The rendition SHA-256 is `00f4c2207a91a0d2280ec8836fc56563f48db5d04b12cc02f995f0f1a39f7052`. The local waveform SHA-256 is `d51912344999731388db6a510017179933fd8b8b4ac68a99158bd382fcf581ba`. Caption provenance, verbatim text and word-level anchors still require verification. The decoded duration is below the two-hour runtime gate. [NIST webinar](https://www.nist.gov/video/examination-procedure-price-verification)

NASA's John Mather astrophysics lecture provides a 3,662.792-second download and a separate untimed transcript. The small MP4 SHA-256 is `2115519c7b02874fde34799b74fe9f5b4dba35f72b33e141ac34900a4e9fff29`. The transcript identifies introductory music. Check the speech boundaries, media-specific terms and transcript match before use. [NASA lecture and transcript](https://svs.gsfc.nasa.gov/10370) · [NASA media guidance](https://svs.gsfc.nasa.gov/help/)

### NIST Handbook 133 technical lecture

NIST publishes an October 2023 *Overview of NIST Handbook 133* training webinar in a continuous 360p rendition with an English caption track. The 16 kHz mono decode contains 122,560,494 samples, or 7,660.031 seconds. After identical HLS boundary cues were deduplicated, the captions contained 2,559 cues and 14,572 normalized words. The exact first and last 15-minute windows have 1,641 and 1,891 words in complete cues, plus one boundary-crossing cue apiece. [Published lecture](https://www.nist.gov/video/overview-nist-handbook-133-checking-net-contents-packaged-goods) · [Reproduction](README.md#nist-handbook-133-technical-lecture-review)

NIST's site notice permits copying unmarked public information and requests appropriate credit. The intake records the exact rendition and caption digests and is for local review. Caption authorship and verbatim accuracy still need verification, and processor permission requires separate review. The prepared two-hour Opus file is a candidate for the serving-duration trial. [NIST use notice](https://www.nist.gov/copyrights-disclaimers) · [Aggregate intake](../reports/asr-v0/nist-handbook-133-review.json)

### Earnings22 two-hour review intake

The pinned Earnings22 catalog lists 125 calls. Recording `4469669` is the only item listed at or above two hours. Its Git LFS object is 29,628,186 bytes with SHA-256 `09251982f6a864867d829525e510cdb53b421291d6629485d1f8ddc23e347512`. Continuous PCM decoding verified 7,407.047 seconds. The publication describes a human verbatim transcription and separate grading process. The reference contains 16,568 token rows with empty time fields. The separate forced alignment has 15,840 of 17,021 rows with both time fields filled. Use the human text and check the proposed window boundaries and anchors by listening. [Pinned publisher release](https://github.com/revdotcom/speech-datasets/tree/c05ab6fd8b4b627d123c922a22a39e993dd37635/earnings22) · [Transcription methods](https://arxiv.org/html/2203.15591#S2.SS1)

The local review intake contains two exact 900-second mono WAV windows with 2,053 and 2,065 complete force-aligned rows, plus one boundary-crossing row each. In a monotone exact-token comparison with the human reference, 1,994 and 2,024 of those rows paired with human tokens. The unpaired rows and both cut points need explicit listening review. The publisher's CC BY-SA 4.0 grant covers transcripts and alignment text. Check the rights for the underlying audio and any intended processor before scoring or redistribution. The intake records no hosted permission. The company metadata uses headquarters geography, so this review is for long-form evidence. [Publisher license](https://github.com/revdotcom/speech-datasets/blob/c05ab6fd8b4b627d123c922a22a39e993dd37635/earnings22/LICENSE.md) · [Review files](README.md#earnings22-window-review)
