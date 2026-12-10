#!/usr/bin/env bash
# Turn a trained model into the int8 CTranslate2 copy Nova runs (270 MB, CPU, no torch needed at runtime).
#   tools/functiongemma/export_ct2.sh [models/nova-functiongemma-v3]   (run with the training venv's python on PATH: it needs torch, transformers, ctranslate2)
set -euo pipefail
cd "$(dirname "$0")/../.."
SRC="${1:-models/nova-functiongemma-v3}"
OUT="${SRC}-ct2"
ct2-transformers-converter --model "$SRC" --output_dir "$OUT" --quantization int8 --force
cp "$SRC/tokenizer.json" "$OUT/"
python -c "from assistant.gemma_schema import developer_prompt; open('$OUT/developer_prompt.txt','w').write(developer_prompt())"
echo "ready: $OUT (set NOVA_GEMMA_DIR to use another folder; NOVA_BRAIN=api turns it off)"
