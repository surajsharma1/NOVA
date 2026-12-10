"""Local sentence embeddings (all-MiniLM-L6-v2, quantised ONNX, 384 numbers per sentence): what lets Nova match what you MEAN to what she can do, and find
your own notes by meaning ("that thing about the dentist"). Runs on this computer with onnxruntime; nothing is sent anywhere.
The model files live in ~/.local/share/nova/models/embed/all-MiniLM-L6-v2/ (model_quantized.onnx + vocab.txt). Without them everything that uses
embeddings quietly falls back to the plain rules."""
import os
import threading
from pathlib import Path

import numpy as np

MODEL_NAME, DIM, MAX_TOKENS, MAX_BATCH = "all-MiniLM-L6-v2", 384, 128, 32


def model_dir() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "nova" / "models" / "embed" / MODEL_NAME


def _real_session(path: Path):
    import onnxruntime as ort
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = max(1, min(4, (os.cpu_count() or 2) // 2))
    return ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])


def _real_tokenizer(vocab: Path):
    from tokenizers import BertWordPieceTokenizer
    tok = BertWordPieceTokenizer(str(vocab), lowercase=True)
    tok.enable_truncation(MAX_TOKENS)
    tok.enable_padding()
    return tok


class Embedder:
    """embed(texts) -> an (n, 384) array of unit vectors, so a dot product is the cosine similarity."""

    def __init__(self, directory=None, session_factory=_real_session, tokenizer_factory=_real_tokenizer):
        self._dir = Path(directory) if directory else model_dir()
        self._factories = (session_factory, tokenizer_factory)
        self._session = self._tok = None
        self._lock = threading.Lock()

    def available(self) -> bool:
        return (self._dir / "model_quantized.onnx").is_file() and (self._dir / "vocab.txt").is_file()

    def _load(self) -> None:
        if self._session is None:
            self._session = self._factories[0](self._dir / "model_quantized.onnx")
            self._tok = self._factories[1](self._dir / "vocab.txt")

    def embed(self, texts) -> np.ndarray:
        texts = [str(t or "")[:2000] for t in texts]
        if not texts:
            return np.zeros((0, DIM), dtype=np.float32)
        with self._lock:
            self._load()
            out = [self._batch(texts[i:i + MAX_BATCH]) for i in range(0, len(texts), MAX_BATCH)]
        return np.vstack(out)

    def _batch(self, texts) -> np.ndarray:
        enc = self._tok.encode_batch(texts)
        ids = np.array([e.ids for e in enc], dtype=np.int64)
        mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
        hidden = self._session.run(None, {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)})[0]
        m = mask[..., None].astype(np.float32)
        pooled = (hidden * m).sum(axis=1) / np.maximum(m.sum(axis=1), 1e-9)
        return (pooled / np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-9)).astype(np.float32)


_shared = []


def shared() -> Embedder:
    if not _shared:
        _shared.append(Embedder())
    return _shared[0]
