# What other dictation apps do (and what Bolo adopted)

Research done on 2026-10-21, after real use showed a "huh" at the start and words appearing
while nobody was speaking. The source code of five open-source dictation tools was read
(cloned into a throwaway folder, nothing copied):

| Project | Stars | License | Language |
| --- | --- | --- | --- |
| [cjpais/Handy](https://github.com/cjpais/Handy) | 34k | MIT | Rust |
| [KoljaB/RealtimeSTT](https://github.com/KoljaB/RealtimeSTT) | 10k | MIT | Python |
| [OpenWhispr/openwhispr](https://github.com/OpenWhispr/openwhispr) | 9.7k | MIT | JavaScript |
| [Beingpax/VoiceInk](https://github.com/Beingpax/VoiceInk) | 6.9k | (custom) | Swift |
| [ufal/whisper_streaming](https://github.com/ufal/whisper_streaming) | 3.7k | MIT | Python |

## Findings → what Bolo does now

| Finding (where) | Problem it solves | In Bolo |
| --- | --- | --- |
| Handy plays its start sound to the end **before** recording (`actions.rs`: `play_feedback_sound_blocking`) | the chime is picked up and transcribed as "huh" | chime first, mic opens 0.25 s later, first 0.1 s dropped |
| Silero VAD in front of Whisper (Handy, RealtimeSTT, whisper_streaming) | Whisper invents text on silence | only VAD speech reaches the model |
| Handy: onset needs several voiced frames, plus pre-roll and hangover | clicks and breaths start "speech" | min 250 ms of speech, 200 ms padding |
| OpenWhispr: RMS / speech gate, and decoder thresholds cut hallucinated tails from 2.25% to 0.06% over 4,814 dictations (`whisperServer.js`) | trailing invented text | no_speech + log-prob checks; lone noise words dropped |
| OpenWhispr #1454: Whisper outputs the **dictionary prompt** as the transcript | "words I never said" | output made only of dictionary words is dropped |
| VoiceInk `TranscriptionOutputFilter`: strip `[...]`, `(...)` | "[Music]", "(laughs)" | same |
| whisper_streaming: commit stable text, re-decode only the unstable tail | live text rewriting itself | sentences are frozen at pauses; only the current one updates |

## Models evaluated on real speech (this laptop: 16 CPU threads, no GPU, 7 GB RAM)

Real Indian-accented English: 80 recordings from AI4Bharat **Svarah** (CC-BY-4.0).
Real Hindi: 60 recordings from Google **FLEURS** hi_in (CC-BY-4.0), with room noise added.
Hindi is scored on consonant skeletons, so spelling variants (chahiye / chaahie / चाहिए) count as equal.

| Model | Indian English | Hindi | Speed | Used |
| --- | --- | --- | --- | --- |
| Oriserve Whisper-Hindi2Hinglish-Swift (base) | 17.6% | 34.2% | 0.8 s / clip | yes: live text and every sentence |
| Whisper base.en | 12.6% | (English only) | 0.8 s | optional "Faster" English |
| Whisper small.en | **9.9%** | (English only) | 2.3 s | yes: re-does clearly English sentences |
| distil-small.en | 14.1% | (English only) | 1.9 s | no |
| Collabora whisper-small-hindi (Devanagari) | | **24.0%** | 8.1 s | yes: re-does mostly-Hindi sentences, romanised |
| Oriserve Apex (large-v3-turbo) | | | 12 s / clip | no: too slow on this CPU |
| moorlee Srota (Qwen3-ASR 0.6B Hinglish) | | (15.9% WER on their test) | GPU model, ~3 GB | no: too heavy for 7 GB RAM |

Combined, as shipped (Swift + small.en + small-hindi with English-word merge):

| Test set | Swift only | Bolo now |
| --- | --- | --- |
| Indian-accented English (Svarah) | 17.5% | **12.6%** |
| Real Hindi speakers, noisy (FLEURS) | 34.2% | **28.4%** |
| Hinglish script (Hindi + English words) | 7.7% | **7.3%** |
| Real code-mixed Hinglish (MUCS, 150 clips) | 42.2% | 42.5% |

Tried and rejected (no gain on real speech): loudness normalisation, beam 6, previous sentence as context.

## Background voices

One FLEURS recording contains a second person talking quietly in the background; both models
transcribe them ("Ham log kuchh karte hain…"), which looks exactly like "words I never said".
Bolo learns the loudness of the user's own voice (90th-percentile frame loudness of their speech)
and mutes speech under 25% of it. Tuned on real recordings: 0% of a single speaker's speech is
muted with ±6 dB natural variation, and the background talker (a third as loud) is muted.
It can be turned off in Settings ("Ignore background voices").

## Round 7 (2026-10-21): online engine and language switching

Measured on a fixed sample of real recordings: 40 FLEURS Hindi, 40 Svarah Indian English and 60 MUCS code-mixed
Hinglish (`tests/long/router_eval.py`, `tests/long/cloud_eval.py`). The figure is the share of words wrong; lower is better.

**Language switching (offline).** Some English sentences were misheard by the Hinglish model as Hindi-looking words ("Aakar isi" for "accuracy").
They then never reached the English model. A new rule fixes this: when the text has at most one Hindi word and the English
model is confident (average log-probability > −0.4), the English model's text is used.

| | Hindi | Indian English | Hinglish |
| --- | --- | --- | --- |
| before | 13.9% | 10.5% | 37.3% |
| with the confidence rule | 13.9% | **9.4%** | 37.3% |

**Online engine (Groq free plan), same recordings.**

| | Hindi | Indian English | Hinglish |
| --- | --- | --- | --- |
| offline (shipped) | 13.9% | 10.5% | 37.3% |
| **Whisper large-v3, language per chunk + gpt-oss-120b (shipped)** | **12.8%** | 10.9% | **33.9%** |
| Whisper large-v3, Whisper picks the language | 22.5% | 9.7% | 56.5% |
| … + gpt-oss-20b | 14.7% | – | 38.3% |
| … + qwen3.8-27b | 14.5% | – | 34.3% |

Letting Whisper pick the language helps English but often *translates* Hindi into English, which is why Bolo picks it per
chunk. A combination of the two was simulated and was worse overall. Earlier I said large-v3 would be "2–3× more
accurate". It isn't on this data: about **10% fewer wrong words** for Hindi and Hinglish. Part of the remaining error
on MUCS is in the dataset, whose clips are cut from lectures and start or end mid-sentence.

**Hindi re-check during dictation.** Before this round only sentences that already looked English were re-checked while you
spoke, so the Hindi model only ever saw the last few seconds. Now every sentence is queued, the re-check models run at half the
threads so the live text keeps up, and at most 3 s is spent after you stop. On the same 10-minute real session, wrong words went
from **25.0% to 23.2%**, and the wait after stopping went from 2.0 s to about 4–6 s. It can be turned off in Settings (Hindi accuracy: Off).
