"""Understands a request by MEANING when no rule matches: "am I free this afternoon" -> your agenda, "did anyone write to me" -> your unread mail.
Compares the sentence with example phrasings using the local embedding model (assistant.embed). Only harmless read-only requests are ever routed this
way, and only when one meaning clearly beats the rest; anything else still goes to the AI agent or a web search."""
import re
from types import MappingProxyType

import numpy as np

from assistant.intents import Intent

MIN_SCORE, MARGIN = 0.50, 0.12            # measured on the MiniLM model: unrelated requests score below 0.3, real matches 0.55 and up
EXAMPLES = {
    "agenda": ["what's on my calendar today", "what meetings do I have", "what's my schedule for tomorrow", "do I have anything on this afternoon",
               "when is my next meeting", "am I free later today", "what's happening this week", "what appointments do I have"],
    "unread_mail": ["any new email", "check my inbox", "do I have new messages", "read my emails", "anything new in my mailbox", "do I have unread mail"],
    "list_tasks": ["what are my tasks", "what's on my to do list", "what do I need to do today", "what should I get done today", "read my task list"],
}


def _day(text: str) -> str:
    t = text.lower()
    return "tomorrow" if "tomorrow" in t else "week" if re.search(r"\b(?:week|weekend)\b", t) else "next" if re.search(r"\bnext\b", t) else "today"


class SemanticRouter:
    def __init__(self, embedder, examples=EXAMPLES):
        self._emb, self._examples, self._matrix = embedder, examples, None

    def _load(self):
        if self._matrix is None:
            flat = [(name, e) for name, es in self._examples.items() for e in es]
            self._labels = [n for n, _ in flat]
            self._matrix = self._emb.embed([e for _, e in flat])

    def route(self, text: str):
        """An Intent, or None when nothing clearly matches (or the model is not installed)."""
        text = " ".join(str(text or "").split())
        if not text or len(text.split()) > 25 or not self._emb.available():
            return None
        self._load()
        sims = self._matrix @ self._emb.embed([text])[0]
        best = {n: float(max(s for s, l in zip(sims, self._labels) if l == n)) for n in self._examples}
        ranked = sorted(best.items(), key=lambda kv: -kv[1])
        (name, top), second = ranked[0], (ranked[1][1] if len(ranked) > 1 else 0.0)
        if top < MIN_SCORE or top - second < MARGIN:
            return None
        return Intent(name, MappingProxyType({"day": _day(text)} if name == "agenda" else {}), text)
