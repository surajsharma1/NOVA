"""`./start.sh --check`: look at this computer and say which NOVA setup suits it. Read-only: it changes nothing and sends nothing.

NOVA never needs a large model on the laptop. It has two "brains", and either one runs the whole app:
  cloud  - the AI provider you set up once in Assistant → Setup (free keys exist for Groq, Gemini, OpenRouter, Cerebras and Mistral). Light on the laptop.
  local  - the small on-device tool-calling model (models/nova-functiongemma-v5-ct2, about 270 MB) plus, optionally, your own Ollama for open questions.
Without the local files NOVA simply uses the cloud brain, so a fresh clone works on any laptop."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

MIN_RAM_GB_LOCAL = 8          # below this, the on-device model is not worth the memory
MIN_CPUS_LOCAL = 4
FREE_KEYS = (("Groq", "https://console.groq.com/keys"), ("Google Gemini", "https://aistudio.google.com/apikey"),
             ("OpenRouter", "https://openrouter.ai/keys"), ("Cerebras", "https://cloud.cerebras.ai"))


@dataclass(frozen=True)
class Machine:
    cpus: int
    ram_gb: float
    local_model: bool


@dataclass(frozen=True)
class Advice:
    mode: str                 # "cloud" or "local"
    lines: tuple


def ram_gb(meminfo: str | None = None) -> float:
    text = meminfo if meminfo is not None else Path("/proc/meminfo").read_text()
    for line in text.splitlines():
        if line.startswith("MemTotal:"):
            return round(int(line.split()[1]) / 1024 / 1024, 1)
    return 0.0


def inspect(root: Path, cpus: int | None = None, meminfo: str | None = None, env: dict | None = None) -> Machine:
    env = os.environ if env is None else env
    model = Path(env.get("NOVA_GEMMA_DIR") or root / "models" / "nova-functiongemma-v5-ct2")
    have = all((model / f).is_file() for f in ("model.bin", "tokenizer.json", "developer_prompt.txt"))
    return Machine(cpus or os.cpu_count() or 1, ram_gb(meminfo), have)


def advise(m: Machine) -> Advice:
    keys = tuple(f"    {name}: {url}" for name, url in FREE_KEYS)
    if m.local_model and m.ram_gb >= MIN_RAM_GB_LOCAL and m.cpus >= MIN_CPUS_LOCAL:
        return Advice("local", (f"This computer ({m.cpus} cores, {m.ram_gb} GB) can run the on-device model, and it is installed.",
                                "Everyday commands run on your computer. Open questions still go to your AI provider, so set one up in Assistant → Setup."))
    why = "the on-device model is not installed" if not m.local_model else f"{m.cpus} cores and {m.ram_gb} GB are on the small side for the on-device model"
    return Advice("cloud", (f"Recommended: the cloud brain, because {why}. That is fine: NOVA works fully this way and stays light.",
                            "1. Get a free key from one of these (no card needed):", *keys,
                            "2. Start NOVA, open Assistant → Setup, pick the provider and paste the key. The key is kept in your system keyring.",
                            "Prefer everything offline? Install Ollama, then in Setup choose \"Custom / local (OpenAI-compatible)\" with http://localhost:11434/v1."))


def main() -> int:
    m = inspect(Path(__file__).resolve().parents[1])
    a = advise(m)
    print(f"NOVA check · {m.cpus} CPU cores · {m.ram_gb} GB RAM · on-device model: {'installed' if m.local_model else 'not installed'}")
    print(f"Suggested setup: {a.mode}")
    for line in a.lines:
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
