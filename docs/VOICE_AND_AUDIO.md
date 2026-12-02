# Hindi voice and audio studio

StoryForge's initial offline TTS adapter is Piper. The backend invokes an already installed Piper CLI in a child process with `shell=False`; each project voice profile points to local `.onnx`, `.onnx.json`, and optional `MODEL_CARD` files. The app does not download, install, copy, or mirror voice models. It checks that the model and config exist and that the config identifies `hi_IN` before use. The profile's license must be explicitly reviewed before synthesis is enabled.

## Model and license evaluation

Reviewed 2026-12-02 against the project/model maintainers' own documentation:

| Candidate | Hindi support and profile | License notes | Fit for this PC |
| --- | --- | --- | --- |
| Piper `hi_IN-pratham-medium` | Hindi `hi_IN`, one speaker, 22,050 Hz; ONNX file about 63.5 MB | Piper engine is GPL-3.0-or-later. The voice MODEL_CARD reports CC BY-NC-SA 4.0 for its dataset. Treat that voice as non-commercial and share-alike restricted; do not use it for a commercial release without rights review. Check each voice's own MODEL_CARD and training ancestry. | Small model is the lowest-friction local audition choice; the generated accent, names, and Hindi prosody still need a human listening test. |
| AI4Bharat IndicF5 | Supports Hindi and ten other Indian languages; model card reports 0.4B parameters; synthesis requires reference audio and its transcript. | Model repository reports MIT, but its terms require permission to clone a voice. Reference speaker consent and training-data/output rights remain necessary. The model access page may require accepting its terms. | Heavier model/runtime stack; keep as a future quality candidate, not an automatic install for the known 16 GB PC. |
| eSpeak NG | Has broad language coverage and can serve as a basic intelligibility baseline. | GPL-3.0-or-later. | Very small/runtime-light, but use it only as a comparison; it is not selected as natural-sounding Hindi narration. |

The Piper project lists Hindi support, but explicitly says voice rights come from the individual voice's training data/model card; the engine license does not license the voice weights. Piper's licensing guide also advises following each voice's training chain because a voice may be fine-tuned from other datasets. StoryForge records a user-entered license label and requires a license-reviewed confirmation; this is a reminder, not a legal determination. If intended use is commercial or redistributable, choose a voice with appropriate rights before generating production assets.

Sources: [Piper voice list](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/VOICES.md), [Piper licensing guide](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/LICENSING.md), [Pratham model card](https://huggingface.co/rhasspy/piper-voices/blob/main/hi/hi_IN/pratham/medium/MODEL_CARD), [IndicF5 model card and terms](https://huggingface.co/ai4bharat/IndicF5), [eSpeak NG project/license](https://github.com/espeak-ng/espeak-ng).

## Configure Piper

1. Install the Piper engine separately in an environment you control. The Piper provider can be found on `PATH` or configured with its executable path in **Settings → Providers**.
2. Obtain a Hindi voice model only after separately reviewing its model card, license, training lineage, and intended use. Keep its ONNX, JSON config, and model card together on local storage, for example under `C:\StoryForgeData\models\piper\`.
3. Enable Piper in provider settings and create a voice profile in **Voice Studio** with the existing model/config paths and exact license label. StoryForge never fetches model files.
4. Check the profile's license-reviewed box only after doing that review. Assign separate installed voices to characters for human comparison.
5. Use the test categories with natural Hindi phrases, proper nouns, numbers, and dialogue punctuation. Listen to every sample: model presence does not establish natural pronunciation or audio quality.

## Synthesis, versions, timing, and export

`POST /api/v1/projects/{project_id}/audio/generate` accepts a text block, kind (`pronunciation`, `narration`, `dialogue`), voice profile, optional episode/character, test focus, optional existing `line_id` for regeneration, and a timeout. Dialogue requires a project character. StoryForge passes text only as an argument vector to the local Piper process; it never invokes a shell or interprets text as code.

The backend measures duration from the returned WAV frame count/sample rate, checks that the output is readable audio, and imports it into the existing on-disk asset store. Regenerating with the same `line_id` creates a later immutable audio-asset version and a matching take record. When requested, an SRT is generated as a separate subtitle asset. Sentence timings are distributed from sentence character lengths across measured audio duration and are always labelled **estimated, not phoneme-aligned**; review and retime them before final use. Each successful job enters human review with approvals tied to the exact audio and subtitle asset versions.

In Voice Studio, audio can be played inline or downloaded as WAV; SRT subtitles can be downloaded separately. Tests should be listened to and judged by a person for Hindi pronunciation, voice differentiation, dialogue timing, clipping, noise, and overall quality. No automatic quality score or automatic approval is claimed. Provider errors and failed jobs are shown with their stored error message.

## API routes

- `GET|POST /api/v1/projects/{project_id}/voice-profiles`: list and register existing local Hindi Piper model profiles.
- `PUT /api/v1/characters/{character_id}/voice-assignment`: assign a same-project profile and append a character profile version.
- `POST /api/v1/projects/{project_id}/audio/generate`: synthesize a preview/narration/dialogue take using an enabled, healthy local Piper CLI.
- `GET /api/v1/projects/{project_id}/audio/takes`: list versioned audio records and download URLs.
- Existing asset routes serve the WAV and SRT at the exact versions recorded on each take.

No schema stores media bytes. Audio and subtitle files remain on disk while SQLite keeps project metadata, checksums through assets, timing records, job history, and exact-version approvals.
