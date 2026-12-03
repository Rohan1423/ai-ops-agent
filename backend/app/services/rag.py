"""RAG: chunking, embeddings (OpenAI or offline hashing), pgvector retrieval."""
import hashlib
import math
import re
import asyncio
from collections import Counter
from threading import Lock
from typing import Any, List

from sqlalchemy import delete, select

from ..config import settings
from ..db import SessionLocal
from ..models import KnowledgeChunk

DIM = settings.embed_dim
_reranker: Any | None = None
_reranker_lock = Lock()


def _hash_embed(text: str) -> List[float]:
    """Deterministic bag-of-words hashing embedding. Zero dependencies; good enough for demos/tests."""
    vec = [0.0] * DIM
    for tok in re.findall(r"[a-z0-9]+", text.lower()):
        h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
        vec[h % DIM] += 1.0 if (h >> 1) & 1 else -1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


async def embed_texts(texts: List[str]) -> List[List[float]]:
    if settings.embeddings_provider == "openai":
        from langchain_openai import OpenAIEmbeddings

        emb = OpenAIEmbeddings(model="text-embedding-3-small", dimensions=DIM)
        return await emb.aembed_documents(texts)
    return [_hash_embed(t) for t in texts]


def chunk_text(text: str, max_chars: int = 800) -> List[str]:
    paras = []
    for paragraph in re.split(r"\n\s*\n", text):
        paragraph = paragraph.strip()
        while len(paragraph) > max_chars:
            split_at = paragraph.rfind(" ", 0, max_chars + 1)
            if split_at <= 0:
                split_at = max_chars
            paras.append(paragraph[:split_at].strip())
            paragraph = paragraph[split_at:].strip()
        if paragraph:
            paras.append(paragraph)
    chunks, cur = [], ""
    for p in paras:
        if cur and len(cur) + len(p) > max_chars:
            chunks.append(cur)
            cur = p
        else:
            cur = f"{cur}\n\n{p}" if cur else p
    if cur:
        chunks.append(cur)
    return chunks


def _terms(text: str) -> List[str]:
    terms = []
    for token in re.findall(r"[a-z0-9]+", text.lower()):
        if token.endswith("ies") and len(token) > 4:
            token = token[:-3] + "y"
        elif token.endswith("ing") and len(token) > 6:
            token = token[:-3]
            if len(token) > 3 and token[-1] == token[-2]:
                token = token[:-1]
        elif token.endswith("s") and len(token) > 3 and not token.endswith("ss"):
            token = token[:-1]
        terms.append(token)
    return terms


def _lexical_scores(query: str, documents: List[str]) -> List[float]:
    """Rank local embeddings by corpus-aware term relevance rather than random hash collisions."""
    query_terms = set(_terms(query))
    if not query_terms or not documents:
        return [0.0] * len(documents)

    tokenized = [_terms(document) for document in documents]
    avg_length = sum(map(len, tokenized)) / len(tokenized) or 1
    frequencies = [Counter(tokens) for tokens in tokenized]
    document_frequency = {
        term: sum(term in frequency for frequency in frequencies)
        for term in query_terms
    }

    scores = []
    for tokens, frequency in zip(tokenized, frequencies):
        length = len(tokens)
        score = 0.0
        for term in query_terms:
            term_frequency = frequency[term]
            if not term_frequency:
                continue
            df = document_frequency[term]
            inverse_frequency = math.log(1 + (len(documents) - df + 0.5) / (df + 0.5))
            denominator = term_frequency + 1.5 * (1 - 0.75 + 0.75 * length / avg_length)
            score += inverse_frequency * term_frequency * 2.5 / denominator
        scores.append(score)
    return scores


def _bge_reranker():
    global _reranker
    if _reranker is not None:
        return _reranker
    with _reranker_lock:
        if _reranker is not None:
            return _reranker
        from sentence_transformers import CrossEncoder

        _reranker = CrossEncoder(settings.rag_reranker_model, max_length=512)
        return _reranker


def _bge_scores(query: str, documents: List[str]) -> List[float]:
    if not documents:
        return []
    model = _bge_reranker()
    scores = model.predict(
        [(query, document) for document in documents],
        show_progress_bar=False,
        convert_to_numpy=True,
    )
    return [float(score) for score in scores]


async def ingest_document(source: str, text: str) -> int:
    chunks = chunk_text(text)
    if not chunks:
        return 0
    vectors = await embed_texts(chunks)
    async with SessionLocal() as s:
        await s.execute(delete(KnowledgeChunk).where(KnowledgeChunk.source == source))
        s.add_all(
            KnowledgeChunk(source=source, content=c, embedding=v) for c, v in zip(chunks, vectors)
        )
        await s.commit()
    return len(chunks)


async def search(query: str, top_k: int = 4) -> List[dict]:
    candidate_k = max(top_k, settings.rag_reranker_candidates)
    async with SessionLocal() as s:
        if settings.embeddings_provider == "local":
            chunks = (await s.execute(select(KnowledgeChunk))).scalars().all()
            documents = [f"{chunk.source}\n{chunk.content}" for chunk in chunks]
            scores = _lexical_scores(query, documents)
            ranked = sorted(zip(chunks, scores), key=lambda item: item[1], reverse=True)
            candidates = [chunk for chunk, score in ranked[:candidate_k] if score > 0]
            if not candidates and settings.rag_reranker == "bge":
                candidates = [chunk for chunk, _ in ranked[:candidate_k]]
            first_stage_scores = {
                id(chunk): score for chunk, score in ranked
            }
        else:
            qv = (await embed_texts([query]))[0]
            dist = KnowledgeChunk.embedding.cosine_distance(qv).label("dist")
            rows = (
                await s.execute(select(KnowledgeChunk, dist).order_by(dist).limit(candidate_k))
            ).all()
            candidates = [row.KnowledgeChunk for row in rows]
            first_stage_scores = {
                id(row.KnowledgeChunk): 1 - float(row.dist) for row in rows
            }

    if settings.rag_reranker == "bge":
        texts = [f"{chunk.source}\n{chunk.content}" for chunk in candidates]
        scores = await asyncio.to_thread(_bge_scores, query, texts)
        ranked_candidates = sorted(zip(candidates, scores), key=lambda item: item[1], reverse=True)
    else:
        ranked_candidates = sorted(
            ((chunk, first_stage_scores[id(chunk)]) for chunk in candidates),
            key=lambda item: item[1],
            reverse=True,
        )

    return [
        {"source": chunk.source, "content": chunk.content, "score": round(score, 4)}
        for chunk, score in ranked_candidates[:top_k]
    ]
