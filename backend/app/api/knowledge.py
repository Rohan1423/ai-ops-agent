from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from ..db import SessionLocal
from ..models import KnowledgeChunk
from ..services import rag

router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])


class IngestRequest(BaseModel):
    source: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=1_000_000)


@router.get("/documents")
async def documents():
    async with SessionLocal() as s:
        rows = (await s.execute(
            select(KnowledgeChunk.source, func.count(KnowledgeChunk.id)).group_by(KnowledgeChunk.source).order_by(KnowledgeChunk.source)
        )).all()
    return [{"source": r[0], "chunks": r[1]} for r in rows]


@router.post("/ingest")
async def ingest(req: IngestRequest):
    return {"source": req.source, "chunks": await rag.ingest_document(req.source, req.text)}


@router.get("/search")
async def search(
    q: str = Query(min_length=1, max_length=4000),
    top_k: int = Query(default=4, ge=1, le=8),
):
    return await rag.search(q, top_k)
