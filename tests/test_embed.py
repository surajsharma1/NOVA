from types import SimpleNamespace

import numpy as np
import pytest

from assistant.embed import DIM, Embedder, model_dir


class FakeTok:
    def encode_batch(self, texts):
        longest = max(len(t.split()) for t in texts) or 1
        return [SimpleNamespace(ids=[i + 1 for i in range(len(t.split()))] + [0] * (longest - len(t.split())),
                                attention_mask=[1] * len(t.split()) + [0] * (longest - len(t.split()))) for t in texts]


class FakeSession:
    def __init__(self): self.batches = []
    def run(self, _, feed):
        ids = feed["input_ids"]
        self.batches.append(ids.shape)
        hidden = np.zeros((*ids.shape, DIM), dtype=np.float32)
        hidden[..., 0] = 3.0            # every real token points the same way
        hidden[..., 1] = ids            # padding (id 0) pulls the other axis to zero: it must be ignored by the mask
        return [hidden]


def make(tmp_path, session=None):
    (tmp_path / "model_quantized.onnx").write_bytes(b"x")
    (tmp_path / "vocab.txt").write_text("a")
    return Embedder(tmp_path, session_factory=lambda p: session or FakeSession(), tokenizer_factory=lambda p: FakeTok())


def test_available_needs_both_files(tmp_path):
    assert not Embedder(tmp_path).available()
    assert make(tmp_path).available()


def test_vectors_are_unit_length_and_padding_is_masked_out(tmp_path):
    e = make(tmp_path)
    v = e.embed(["one two three", "one"])
    assert v.shape == (2, DIM)
    assert np.allclose(np.linalg.norm(v, axis=1), 1.0, atol=1e-5)
    assert v[1, 1] == pytest.approx(1 / np.sqrt(9 + 1))             # the single token: id 1, not diluted by the padding of the longer sentence


def test_empty_input_and_batching(tmp_path):
    s = FakeSession()
    e = make(tmp_path, s)
    assert e.embed([]).shape == (0, DIM)
    assert e.embed(["w"] * 70).shape == (70, DIM)
    assert [b[0] for b in s.batches] == [32, 32, 6]


def test_model_loads_lazily(tmp_path):
    loaded = []
    (tmp_path / "model_quantized.onnx").write_bytes(b"x"); (tmp_path / "vocab.txt").write_text("a")
    e = Embedder(tmp_path, session_factory=lambda p: loaded.append(p) or FakeSession(), tokenizer_factory=lambda p: FakeTok())
    assert loaded == []
    e.embed(["hi"]); e.embed(["again"])
    assert len(loaded) == 1


real = pytest.mark.skipif(not (model_dir() / "model_quantized.onnx").is_file(), reason="MiniLM model not installed")


@real
def test_the_real_model_ranks_by_meaning():
    v = Embedder().embed(["what is on my calendar today", "do I have any meetings this afternoon", "turn the volume down", "the weather is lovely"])
    sim = v @ v.T
    assert sim[0, 1] > sim[0, 3] + 0.05 and sim[0, 1] > sim[0, 2] + 0.2
    assert Embedder().embed(["x"]).shape == (1, DIM)
