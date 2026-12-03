import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from .agent.graph import build_graph
from .agent.tools import load_tools
from .api import agent, data, knowledge
from .config import settings
from .db import engine, init_db
from .seed import seed_if_empty

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logging.getLogger().setLevel(settings.log_level.upper())
    try:
        await init_db()
        if settings.seed_demo_data:
            await seed_if_empty()
        async with AsyncPostgresSaver.from_conn_string(settings.psycopg_url) as saver:
            await saver.setup()
            app.state.graph = build_graph(await load_tools(), saver)
            yield
    finally:
        await engine.dispose()


app = FastAPI(
    title="AI Business Operations Agent",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs" if settings.environment != "production" else None,
    redoc_url=None,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"],
)
app.include_router(agent.router)
app.include_router(data.router)
app.include_router(knowledge.router)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logging.getLogger("api").exception(
        "Unhandled API error: %s %s", request.method, request.url.path
    )
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})
