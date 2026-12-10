# Third-party components

## "Hey Nova" keyword detector (assistant/kws.py, tools/wake/)

- **openWakeWord** feature models `melspectrogram.onnx` and `embedding_model.onnx` (https://github.com/dscripka/openWakeWord, release v0.5.1),
  downloaded once by `tools/wake/fetch_features.py`. The openWakeWord code is Apache-2.0. The embedding network is Google's *speech_embedding*
  (TFHub, Apache-2.0), re-implemented by that project.
  **Licence caution:** openWakeWord states that its *pre-trained wake-word models* are CC BY-NC-SA 4.0. NOVA uses none of those: only the two
  feature models above, and its own classifier (`hey_nova.npz`) trained on NOVA's own synthetic speech. If NOVA is ever distributed commercially,
  confirm with the openWakeWord authors that the feature models carry no non-commercial restriction.
- The classifier is trained on speech synthesised with **Kokoro-82M** (Apache-2.0), the voice NOVA already ships.
- Design after Apple's "Hey Siri" write-up (https://machinelearning.apple.com/research/hey-siri): a small always-on first pass, a larger second pass
  that confirms, and a lower "second chance" threshold.

## Hindi: understanding it and answering in it (assistant/translate.py, assistant/tts.py)

- **NLLB-200 distilled 600M**, ctranslate2 int8 conversion `JustFrederik/nllb-200-distilled-600M-ct2-int8` (Meta AI, fetched once by
  `tools/fetch_translate_model.py`). Translates Hindi speech (written down by Whisper) to English, and Nova's English replies to Hindi when asked.
  **Licence caution:** NLLB-200 is **CC-BY-NC-4.0, non-commercial**. Fine for personal use; before NOVA is distributed or used commercially, replace it
  with a permissively licensed translation model (for example a ctranslate2 conversion of Helsinki-NLP's opus-mt-hi-en / en-hi). `assistant/translate.py`
  would need adapting: its language codes and `target_prefix` handling are NLLB-specific.
- **Piper voice `hi_IN-priyamvada-medium`** (https://huggingface.co/rhasspy/piper-voices): the Hindi voice. Check its model card for the licence of the
  underlying dataset before redistributing.

## Web demo wallpapers (web/public/backgrounds/)

Eight still wallpapers (metallic-ribbons, holographic-layers, translucent-ribbons, phantom, jatin-gajjar, milad-fakurian, montylov,
ryunosuke-kikuno) were added by the project owner from their own downloads, and some carry their authors' names. **Before redistributing
or using the project commercially, confirm each image's licence and add the author credit here** (or replace them with your own images).
The demo vault's video, audio and PDF samples in `web/public/vault-demo/` were generated for this project.
