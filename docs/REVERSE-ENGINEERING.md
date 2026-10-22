# Reverse engineering Wispr Flow (for a Linux rebuild)

Wispr Flow has no Linux build. This documents what was learned from its Windows package and how
each part maps to Bolo. **The goal was behaviour, not code:** no Wispr Flow code, assets, prompts or
branding were copied into Bolo. Everything in Bolo was written from scratch.

## Tool: REA (Reverse Engineer Anything)

[morluto/rea](https://github.com/morluto/rea) (MIT), run as `npx rea-agents@latest` (v6.7.0).
The command used was `analyze-javascript-application`, REA's static reconstruction of Electron apps.

## Getting the app

| Step | Result |
| --- | --- |
| `https://dl.wisprflow.ai/windows/latest` | → `WisprFlowInstaller.exe` (6 MB Squirrel bootstrapper) |
| `…/win32/x64/RELEASES` | `WisprFlow-1.6.1174-full.nupkg`, 331,745,546 bytes, SHA-1 `60B4507B…1A10` (verified) |
| Extract `lib/net45/resources/app.asar` | 135 MB Electron app: `wispr-flow` 1.6.1174, main `.webpack/main` |

The package was analysed in a throwaway folder and deleted afterwards.

## What REA found

`rea analyze-javascript-application app --source-path .webpack/main/index.js`:
The 10 MB main bundle hit REA's 900 MB heap limit, which is all this 7 GB machine allows. The **inventory**
still covered all 228 relevant files:

- **Windows (renderers):** `hub` (main window), `status` (**the Flow Bar**), `overlay`, `scratchpad`,
  `contextMenu`, `feature_tour`, `meeting_recorder`, `meeting_ax_inspector`, `accessibility_drop`.
- **Native addons:** `node_sqlite3.node`, Windows `crypt32` bindings, and two hashed `.node` helpers
  (keyboard hooks and accessibility). Plus `Wispr Flow Helper.exe` and `ax-inspect*.mjs` (reads the
  focused text field through accessibility APIs).
- **Audio:** `opusEncoder.worker.js`, `incrementalOpusEncoder.worker.js`, `opusscript_native_wasm.wasm`.
  The mic audio is Opus-encoded in a worker and streamed.

`rea analyze-javascript-application … --source-path .webpack/renderer/status/index.js --source-path …/status/preload.js`
(the Flow Bar) fit in memory: 162 modules, 153k AST nodes, 4 context-bridge APIs, 23 IPC operations.
**Every IPC channel is `zubridge:*`** (`dispatch`, `get-state`, `state-update-ack`, `register-thunk`, …).
The Flow Bar is a thin view over one Zustand store that lives in the main process.

## Behaviour from targeted static reads (strings and schemas only)

| Finding | Evidence | Bolo's equivalent |
| --- | --- | --- |
| Dictation is **cloud ASR** | endpoints `api.wisprflow.ai`, `inference-info.wisprflow.com/dictation_url.txt` | Local Whisper Hinglish model: free and offline |
| Pipeline: `asrText` → `formattedText` → `editedText` | `History` table columns | `history.raw_text` → `final_text` |
| An LLM "polish" step with **styles** `formal, casual, veryCasual, excited` | enum in main bundle; `personalizationStyleSettings` column | Rule-based formatter with formal / casual / very casual |
| **Dictionary** = phrase plus frequency, with `toReplace` added later | `Dictionary(phrase, lastUsed, frequencyUsed, manuallyAdded)` plus migration `to_replace_dictionary` | `dictionary(phrase, replacement, uses)` |
| **Snippets are dictionary rows** with `isSnippet` | migration `snippets.js` | same: `is_snippet` flag |
| Paste-based insertion with outcomes `paste_failed`, `not_editable`, `no_text`, `cancelled` | `PasteOutcomePayload` schema | statuses `inserted`, `copied`, `no_text`, `cancelled`, `failed` |
| Reads the focused textbox for context | `textboxContents`, `focusedElementContents`, `ax-inspect` | Not possible on Wayland without accessibility hooks; left out |
| SQLite through Sequelize, about 150 migrations (history, notes, meetings, todos…) | `resources/migrations/*` | One small SQLite schema; meetings and notes are out of scope |

## What Bolo deliberately does differently

- **Offline instead of cloud.** No account and no cost, and audio never leaves the machine.
- **Hinglish in Latin script is native.** The Oriserve fine-tune emits romanised Hindi directly, so
  there's no transliteration step.
- **Rules instead of an LLM for polish.** An offline LLM would not fit in this machine's RAM (7 GB, about 1 GB free).
  Fillers, voice commands, spelling and style are handled by rules (`bolo/formatter.py`).
- **Toggle instead of hold-to-talk.** Wayland gives apps no global key-up events without root, and Ubuntu 24.04
  has no GlobalShortcuts portal. GNOME custom shortcuts fire on key press only, so Bolo toggles, like
  Wispr's hands-free mode.

## Second pass (Wispr Flow 1.6.1209, 2026-10-21): languages and accuracy

The same release feed (`dl.wisprflow.com/wispr-flow/win32/x64/RELEASES`) gave `WisprFlow-1.6.1209-full.nupkg`,
SHA-1 `C3303A7E…4A08` (verified). It was analysed in a throwaway folder (strings and schemas only) and deleted.

| Finding | Evidence (main bundle) | In Bolo now |
| --- | --- | --- |
| **Hinglish is its own language**, `hien`, next to `hi`. Users who pick Hindi see a tip suggesting it | language enum `HINDI`, `HINGLISH`; label map `hien:"Hinglish"`; flags `HinglishPickerNote`, `hinglish_note_*` | Bolo's default output is Hinglish |
| **The language is detected per chunk**, and each request carries the *previous* chunk's text and detected language (`prev_asr_text`, `prev_llm_text`, `prev_detected_language`) | request builder for the dictation stream | the online engine sends the previous chunk's text as context, and picks the language for each ~12 s group |
| **Two LLM format paths**: `formatEnglish` (a fine-tuned Llama 3.1 8B) and `formatNonEnglish(content, detected_language, user_languages)` | `AriaWebClient` methods | English groups skip the LLM; Hindi/Hinglish groups go through it with "Detected language" in the prompt |
| **Fallback ASR** (`transcribeOpenAI`): language = the previous detected language, or the user's only selected language | `language: prevDetectedLanguage()…` | the language for each group comes from the offline text (`is_english`), which is always available |
| **Context words**: dictionary (starred first), team dictionary, user's first/last name, app/OCR words | `dictionary_context: [...starred, ...dictionaryContext]`, `user_first_name` | dictionary words go to Whisper as the prompt and to the LLM |

What this means for accuracy: Wispr Flow's quality comes from cloud ASR plus an LLM pass that knows the language
and the text before it. Bolo now does the same with free services (Groq Whisper large-v3 + gpt-oss-120b) when the
user adds a free key, and keeps the offline pipeline as the fallback.
