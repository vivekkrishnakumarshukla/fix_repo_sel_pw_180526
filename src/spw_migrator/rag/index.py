from __future__ import annotations

import json
import pickle
from dataclasses import asdict
from pathlib import Path

import numpy as np
try:
    from rank_bm25 import BM25Okapi
except Exception:  # pragma: no cover
    class BM25Okapi:  # tiny fallback when optional rank-bm25 is unavailable
        def __init__(self, tokenized_corpus):
            self.docs = [list(doc) for doc in tokenized_corpus]
        def get_scores(self, query_tokens):
            q = set(query_tokens)
            scores = []
            for doc in self.docs:
                d = set(doc)
                scores.append(float(len(q & d)) / float(len(q) + 1e-9))
            return scores

from .chunker import chunks_for_files
from .embeddings import make_embedder
from ..config import Settings
from ..models import Chunk, SourceFile


def _tokens(text: str) -> list[str]:
    return [t for t in text.replace("/", " ").replace(".", " ").replace("_", " ").split() if t]


class RagIndex:
    def __init__(self, chunks: list[Chunk], vectors: np.ndarray, embedder, bm25: BM25Okapi):
        self.chunks = chunks
        self.vectors = vectors
        self.embedder = embedder
        self.bm25 = bm25

    @staticmethod
    def build(files: list[SourceFile], settings: Settings) -> "RagIndex":
        chunks = chunks_for_files(files)
        texts = [f"{c.path}\n{c.kind}\n{' '.join(c.symbols)}\n{c.text}" for c in chunks]
        embedder = make_embedder(settings)
        vectors = embedder.fit_transform(texts)
        bm25 = BM25Okapi([_tokens(t) for t in texts])
        return RagIndex(chunks, vectors, embedder, bm25)

    def save(self, workspace: Path) -> None:
        idx = workspace / "index"
        idx.mkdir(parents=True, exist_ok=True)
        (idx / "chunks.jsonl").write_text("\n".join(json.dumps(asdict(c), ensure_ascii=False) for c in self.chunks), encoding="utf-8")
        np.save(idx / "vectors.npy", self.vectors)
        with (idx / "index.pkl").open("wb") as f:
            pickle.dump({"embedder": self.embedder, "bm25": self.bm25}, f)

    @staticmethod
    def load(workspace: Path) -> "RagIndex":
        idx = workspace / "index"
        chunks = [Chunk(**json.loads(line)) for line in (idx / "chunks.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
        vectors = np.load(idx / "vectors.npy")
        with (idx / "index.pkl").open("rb") as f:
            payload = pickle.load(f)
        return RagIndex(chunks, vectors, payload["embedder"], payload["bm25"])

    def search(self, query: str, top_k: int = 10, max_chars: int = 28000) -> list[Chunk]:
        if not self.chunks:
            return []
        q_vec = self.embedder.transform([query])[0]
        denom = (np.linalg.norm(self.vectors, axis=1) * (np.linalg.norm(q_vec) + 1e-9)) + 1e-9
        cosine = (self.vectors @ q_vec) / denom
        bm25_scores = np.array(self.bm25.get_scores(_tokens(query)), dtype=np.float32)
        if bm25_scores.max() > 0:
            bm25_scores = bm25_scores / bm25_scores.max()
        scores = 0.65 * cosine + 0.35 * bm25_scores
        order = np.argsort(scores)[::-1]
        picked: list[Chunk] = []
        total = 0
        seen_paths = set()
        for idx in order:
            chunk = self.chunks[int(idx)]
            # Prefer diversity, but allow same file when query is highly specific.
            if len(picked) < top_k // 2 and chunk.path in seen_paths:
                continue
            picked.append(chunk)
            seen_paths.add(chunk.path)
            total += len(chunk.text)
            if len(picked) >= top_k or total >= max_chars:
                break
        return picked
