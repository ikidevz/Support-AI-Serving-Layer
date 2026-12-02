"""Chunking (blueprint 9.3.6)."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from ..settings import Settings


@dataclass
class Chunk:
    chunk_no: int
    text: str
    token_count: int


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+", text)
    return [p.strip() for p in parts if p.strip()]


def _split_long(sentence: str, emb, max_tokens: int) -> list[str]:
    if emb.count_tokens(sentence) <= max_tokens:
        return [sentence]
    words, out, cur = sentence.split(), [], []
    for w in words:
        cur.append(w)
        if emb.count_tokens(" ".join(cur)) >= max_tokens:
            out.append(" ".join(cur))
            cur = []
    if cur:
        out.append(" ".join(cur))
    return out


def window(text: str, emb, size: int, overlap: int, max_tokens: int) -> list[str]:
    """Sentence windows: add sentences until the budget, then start the next chunk with trailing sentences <= overlap."""
    sents = [x for s in _sentences(text) for x in _split_long(s, emb, max_tokens)]
    chunks, cur = [], []
    for sent in sents:
        trial = cur + [sent]
        if cur and emb.count_tokens(" ".join(trial)) > size:
            chunks.append(" ".join(cur))
            carry, tot = [], 0
            for x in reversed(cur):
                t = emb.count_tokens(x)
                if tot + t > overlap:
                    break
                carry.insert(0, x)
                tot += t
            cur = carry + [sent]
        else:
            cur = trial
    if cur:
        chunks.append(" ".join(cur))
    return chunks


def split_sections(text: str) -> tuple[str, list[tuple[str, str]]]:
    """Articles: title from '# ', sections from '## ' headings (7.2.3)."""
    title, sections, cur_name, cur = "", [], None, []
    for line in text.split("\n"):
        if line.startswith("# ") and not title:
            title = line[2:].strip()
        elif line.startswith("## "):
            if cur_name is not None:
                sections.append((cur_name, "\n".join(cur).strip()))
            cur_name, cur = line[3:].strip(), []
        elif cur_name is not None:
            cur.append(line)
    if cur_name is not None:
        sections.append((cur_name, "\n".join(cur).strip()))
    return title, [(n, b) for n, b in sections if b]


def chunk_document(doc: dict, emb, s: Settings) -> list[Chunk]:
    size, ov, mn, mx = s.chunk_size_tokens, s.chunk_overlap_tokens, s.min_chunk_tokens, s.max_chunk_tokens
    pieces: list[str] = []
    if doc["document_type"] == "article_version":
        title, sections = split_sections(doc["text_masked"])
        title = title or doc["title"]
        for name, body in sections or [("Body", doc["text_masked"])]:
            prefix = f"{title} - {name}\n"
            budget = max(size - emb.count_tokens(prefix), 20)
            for part in window(body, emb, budget, ov, mx - emb.count_tokens(prefix)):
                pieces.append(prefix + part)
    else:
        prefix = f"Resolved ticket - {doc['title']}\n"
        for part in window(doc["text_masked"], emb, max(size - emb.count_tokens(prefix), 20), ov, mx - emb.count_tokens(prefix)):
            pieces.append(prefix + part)
    # merge below-minimum chunks into the previous chunk (or the next one if first); never exceed max
    merged: list[str] = []
    for p in pieces:
        if merged and emb.count_tokens(p) < mn and emb.count_tokens(merged[-1] + "\n" + p) <= mx:
            merged[-1] += "\n" + p
        elif merged and emb.count_tokens(merged[-1]) < mn and emb.count_tokens(merged[-1] + "\n" + p) <= mx:
            merged[-1] += "\n" + p
        else:
            merged.append(p)
    return [Chunk(i, t, emb.count_tokens(t)) for i, t in enumerate(merged)]


def content_hash(text: str, s: Settings, model_id: str, revision: str) -> str:
    return hashlib.sha256(f"{text}|{model_id}|{revision}|{s.chunker_version}".encode()).hexdigest()


def chunk_id(document_id: str, chunk_no: int, chash: str) -> str:
    return hashlib.sha256(f"{document_id}|{chunk_no}|{chash}".encode()).hexdigest()[:32]
