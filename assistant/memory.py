"""Nova's memory is NOVA's Notes: "remember that the dentist is on Tuesday" saves a note, and "when is my dentist appointment" finds it by MEANING
(local embeddings, assistant.embed), not only by exact words. Without the model it falls back to a keyword search of the same notes."""
import hashlib
import re

import numpy as np

MIN_SCORE, TOP_K, MAX_NOTE = 0.35, 3, 2000
_FALLBACK_STOP = frozenset({"the", "a", "an", "is", "are", "was", "my", "me", "i", "of", "to", "on", "in", "when", "what", "where", "who", "did", "do", "about", "that"})


class Memory:
    def __init__(self, notes, db, embedder):
        self._notes, self._db, self._emb = notes, db, embedder
        db.execute("CREATE TABLE IF NOT EXISTS memory_vectors(note_id INTEGER PRIMARY KEY, hash TEXT NOT NULL, vec BLOB NOT NULL)")

    def remember(self, text: str) -> int:
        text = " ".join(str(text or "").split())[:MAX_NOTE]
        title = "Voice note: " + (text[:40] + "…" if len(text) > 40 else text)
        return self._notes.create(title, text)

    @staticmethod
    def _text(n: dict) -> str:
        return f"{n['title']}. {n['body']}"[:MAX_NOTE]

    def _sync(self, notes: list) -> None:
        """Embed the notes that are new or changed; forget vectors of deleted notes."""
        have = {r["note_id"]: r["hash"] for r in self._db.query("SELECT note_id, hash FROM memory_vectors")}
        stale = [n for n in notes if have.get(n["id"]) != hashlib.sha1(self._text(n).encode()).hexdigest()]
        if stale:
            vecs = self._emb.embed([self._text(n) for n in stale])
            for n, v in zip(stale, vecs):
                self._db.execute("INSERT INTO memory_vectors(note_id, hash, vec) VALUES (?,?,?) ON CONFLICT(note_id) DO UPDATE SET hash=excluded.hash, vec=excluded.vec",
                                 (n["id"], hashlib.sha1(self._text(n).encode()).hexdigest(), np.asarray(v, dtype=np.float32).tobytes()))
        alive = {n["id"] for n in notes}
        for gone in set(have) - alive:
            self._db.execute("DELETE FROM memory_vectors WHERE note_id=?", (gone,))

    def recall(self, query: str, k: int = TOP_K) -> list:
        """The notes closest in meaning to `query`: [{id, title, body, score}], best first; [] when nothing is relevant."""
        query = " ".join(str(query or "").split())[:300]
        notes = self._notes.list()
        if not query or not notes:
            return []
        if not self._emb.available():
            words = [w for w in re.findall(r"\w+", query.lower()) if w not in _FALLBACK_STOP]
            hits = [n for n in notes if any(w in f"{n['title']} {n['body']}".lower() for w in words)] if words else []
            return [{"id": n["id"], "title": n["title"], "body": n["body"], "score": 1.0} for n in hits[:k]]
        self._sync(notes)
        rows = {r["note_id"]: np.frombuffer(r["vec"], dtype=np.float32) for r in self._db.query("SELECT note_id, vec FROM memory_vectors")}
        q = self._emb.embed([query])[0]
        scored = sorted(((float(rows[n["id"]] @ q), n) for n in notes if n["id"] in rows), key=lambda s: -s[0])
        return [{"id": n["id"], "title": n["title"], "body": n["body"], "score": s} for s, n in scored[:k] if s >= MIN_SCORE]
