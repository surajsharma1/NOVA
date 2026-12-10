"""The catalogue the model reads lives in assistant/gemma_schema.py (the runtime needs it too); training, evaluation and the runtime all import the same one."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from assistant.gemma_schema import HEADER, PSEUDO, REQUIRED, TOOLS, developer_prompt, tool_specs  # noqa: E402,F401
