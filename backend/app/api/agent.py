import json
from typing import Optional
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.types import Command
from pydantic import BaseModel, Field

from ..agent.graph import text_of

router = APIRouter(prefix="/api/agent", tags=["agent"])


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    thread_id: Optional[str] = Field(default=None, max_length=128)


class ApprovalRequest(BaseModel):
    thread_id: str = Field(min_length=1, max_length=128)
    approved: bool
    feedback: Optional[str] = Field(default=None, max_length=2000)


def _cfg(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}}


async def snapshot(graph, thread_id: str) -> dict:
    """Turns the persisted graph state into an API response (reply, trace, pending approvals)."""
    state = await graph.aget_state(_cfg(thread_id))
    msgs = state.values.get("messages", [])
    start = max((i for i, m in enumerate(msgs) if isinstance(m, HumanMessage)), default=-1)
    trace = []
    for m in msgs[start + 1:]:
        if isinstance(m, AIMessage):
            for c in m.tool_calls:
                trace.append({"kind": "tool_call", "tool": c["name"], "args": c["args"]})
        elif isinstance(m, ToolMessage):
            content = m.content if isinstance(m.content, str) else json.dumps(m.content, default=str)
            trace.append({"kind": "tool_result", "tool": m.name or "", "content": content[:2000],
                          "error": m.status == "error"})
    pending = [i.value for t in state.tasks for i in t.interrupts]
    reply = None
    if not pending:
        for m in reversed(msgs[start + 1:]):
            if isinstance(m, AIMessage) and not m.tool_calls:
                reply = text_of(m)
                break
    return {
        "thread_id": thread_id,
        "status": "awaiting_approval" if pending else "completed",
        "reply": reply,
        "trace": trace,
        "pending": pending,
    }


@router.post("/chat")
async def chat(req: ChatRequest, request: Request):
    graph = request.app.state.graph
    thread_id = req.thread_id or str(uuid4())
    try:
        await graph.ainvoke({"messages": [HumanMessage(req.message)], "steps": 0}, _cfg(thread_id))
    except Exception as exc:
        raise HTTPException(500, "Agent execution failed") from exc
    return await snapshot(graph, thread_id)


@router.post("/approve")
async def approve(req: ApprovalRequest, request: Request):
    graph = request.app.state.graph
    state = await graph.aget_state(_cfg(req.thread_id))
    if not any(t.interrupts for t in state.tasks):
        raise HTTPException(409, "No pending approval for this thread")
    try:
        await graph.ainvoke(Command(resume={"approved": req.approved, "feedback": req.feedback}), _cfg(req.thread_id))
    except Exception as exc:
        raise HTTPException(500, "Agent execution failed") from exc
    return await snapshot(graph, req.thread_id)
