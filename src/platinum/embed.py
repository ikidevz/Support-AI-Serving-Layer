"""Embedding backends. `fastembed` is the real local model (ONNX, CPU, 384-dim class); `hashing` is a deterministic
offline stand-in so tests and CI run without a model download. Numbers measured with `hashing` say nothing about a
real model's retrieval quality."""
from __future__ import annotations

import hashlib
import re

import numpy as np

from ..settings import Settings

_TOK = re.compile(r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*")


class HashingEmbedder:
    model_id = "hashing-bow-384"
    revision = "v1"

    def __init__(self, dim: int = 384):
        self.dim = dim

    def count_tokens(self, text: str) -> int:
        return len(re.findall(r"\w+|[^\w\s]", text))

    def _vec(self, text: str) -> np.ndarray:
        v = np.zeros(self.dim, dtype=np.float32)
        toks = [t.lower() for t in _TOK.findall(text)]
        grams = toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:])]
        for g in grams:
            h = int.from_bytes(hashlib.blake2b(g.encode(), digest_size=8).digest(), "big")
            v[h % self.dim] += 1.0 if (h >> 63) & 1 else -1.0
        return v

    def embed(self, texts: list[str]) -> np.ndarray:
        arr = np.stack([self._vec(t) for t in texts]) if texts else np.zeros((0, self.dim), np.float32)
        n = np.linalg.norm(arr, axis=1, keepdims=True)
        return arr / np.where(n == 0, 1, n)


class FastEmbedEmbedder:
    def __init__(self, model_id: str, revision: str, dim: int):
        from fastembed import TextEmbedding
        self.model_id, self.revision, self.dim = model_id, revision, dim
        self._m = TextEmbedding(model_name=model_id)

    def count_tokens(self, text: str) -> int:
        try:
            return len(self._m.model.tokenizer.encode(text).ids)
        except Exception:                           # tokenizer not reachable: conservative approximation
            return int(len(re.findall(r"\w+|[^\w\s]", text)) * 1.3)

    def embed(self, texts: list[str]) -> np.ndarray:
        arr = np.array(list(self._m.embed(texts)), dtype=np.float32)
        n = np.linalg.norm(arr, axis=1, keepdims=True)
        return arr / np.where(n == 0, 1, n)


def get_embedder(s: Settings):
    if s.embedding_backend == "hashing":
        return HashingEmbedder(s.embedding_dim)
    return FastEmbedEmbedder(s.embedding_model_id, s.embedding_model_revision, s.embedding_dim)
