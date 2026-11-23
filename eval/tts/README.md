# Frozen narration scripts

Frozen on 24 November 2026 for [RFC-008](../../docs/rfcs/008-narrated-study-videos.md), before comparing models on these scripts. The earlier Fourier-transform clip was a separate engineering probe.

[scripts.json](scripts.json) contains 24 original English scripts. Development and held-out sets each contain four mathematics, four computing and four science scripts. Each script has a distinct concept identifier. Use the development set for settings and diagnostics, then freeze the configurations before collecting scores on the held-out set. The English bank matches the language of the Phase 3 recognizer.

The first string in each term group is the exact spoken reference. The rest are acceptable transcription variants. Freeze the spelling alternatives with the scripts and report any cases that the recognizer cannot distinguish. The UTF-8 SHA-256 with LF line endings is b7c3a309b9d6a1da68e7a26eaf107189a5f87409228462a2a6ece383c198414c.

The scripts were written for this evaluation. They contain no lecture recordings, extracted transcript text or participant information. Keep audio, the mapping from blind IDs to models, and per-listener responses in private evaluation storage.
