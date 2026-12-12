"""Retrieval: split the markdown docs by section and index them with TF-IDF.

Retriever only exposes search(), so swapping in embeddings and a vector DB later
wouldn't touch the agent.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

_STOP = set(ENGLISH_STOP_WORDS)


def stem(word: str) -> str:
    for suf in ("able", "ing", "ed", "s"):
        if word.endswith(suf) and len(word) - len(suf) >= 3:
            word = word[: -len(suf)]
            break
    if word.endswith("e") and len(word) > 4:
        word = word[:-1]
    return word


def tokenize(text: str) -> list[str]:
    return [stem(w) for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in _STOP]


@dataclass(frozen=True)
class Chunk:
    id: str
    source: str
    section: str
    text: str


def load_chunks(docs_dir: Path) -> list[Chunk]:
    """One chunk per `##` section, with the document title in front of the text."""
    chunks: list[Chunk] = []
    for path in sorted(Path(docs_dir).glob("*.md")):
        raw = path.read_text(encoding="utf-8")
        title_match = re.search(r"^#\s+(.+)$", raw, re.M)
        title = title_match.group(1).strip() if title_match else path.stem
        for i, part in enumerate(re.split(r"^##\s+", raw, flags=re.M)[1:]):
            heading, _, body = part.partition("\n")
            body = body.strip()
            if body:
                chunks.append(Chunk(f"{path.name}#{i}", path.name, heading.strip(),
                                    f"{title} - {heading.strip()}: {body}"))
    return chunks


class Retriever:
    def __init__(self, docs_dir: Path):
        self.chunks = load_chunks(docs_dir)
        if not self.chunks:
            raise RuntimeError(f"No documents found in {docs_dir}")
        self._vec = TfidfVectorizer(tokenizer=tokenize, lowercase=False, stop_words=None,
                                    ngram_range=(1, 2), sublinear_tf=True, token_pattern=None)
        # the heading is added once more to the indexed text so it counts for a bit extra
        self._matrix = self._vec.fit_transform([f"{c.section}. {c.text}" for c in self.chunks])

    def search(self, query: str, k: int = 3, min_score: float = 0.0) -> list[tuple[Chunk, float]]:
        scores = cosine_similarity(self._vec.transform([query]), self._matrix)[0]
        ranked = sorted(zip(self.chunks, scores), key=lambda x: x[1], reverse=True)[:k]
        return [(c, float(s)) for c, s in ranked if s >= min_score and s > 0]
