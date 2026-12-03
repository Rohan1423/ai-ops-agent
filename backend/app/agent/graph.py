"""Stateful LangGraph workflow.

    START -> agent --(no tool calls)--------------------------> END
               |--(read-only tool calls)--> tools --> agent
               |--(sensitive tool calls)--> approval --approved--> tools --> agent
                                                |--rejected------> agent (with human feedback)

* Conditional routing: `route_after_agent` picks the next node from the LLM's tool calls.
* Tool selection: the LLM chooses among bound tools (MCP or local).
* Retries: LLM node uses a LangGraph RetryPolicy; read-only tool failures use bounded exponential backoff.
  Sensitive write tools execute once to avoid duplicate side effects.
* Human-in-the-loop: `interrupt()` pauses the graph (state persisted in PostgreSQL) until the API resumes it.
* Guardrails: step budget prevents runaway loops.
"""
import asyncio
import json
import logging
from typing import Any, List, Literal

from langchain_core.messages import AIMessage, BaseMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.types import Command, RetryPolicy, interrupt

from ..config import settings
from ..services.business import SENSITIVE_TOOLS, log_audit
from .llm import get_llm

log = logging.getLogger("agent.graph")

SYSTEM_PROMPT = """You are an AI Business Operations Agent for a mid-size company.
You can query sales, inventory and customers, search the internal knowledge base (policies, SLAs,
procurement rules), and trigger operations (purchase orders, tickets, emails).

Rules:
- Ground every answer in tool results. Never invent numbers, SKUs, customers or policies.
- For policy/process questions, call search_knowledge_base first and mention the source document.
- Before creating a purchase order, check the procurement policy and the inventory data.
- Write actions (create_purchase_order, send_email, create_ticket, update_ticket_status) are
  reviewed by a human before they run. Just call the tool with complete, correct arguments; if a human
  rejects it, read their feedback and adapt or ask a clarifying question.
- If a read-only tool returns an error, fix the arguments and try again, or explain the problem.
- If a write action returns an error, its outcome may be uncertain. Verify whether it completed before
  proposing another write; never retry it blindly.
- Be concise. Use short tables or bullet points for data. Today's data window is the last 90 days."""

MAX_RESULT_CHARS = 6000


class AgentState(MessagesState):
    steps: int


def text_of(msg: BaseMessage) -> str:
    c = msg.content
    if isinstance(c, str):
        return c
    return "".join(b.get("text", "") for b in c if isinstance(b, dict))


def _stringify(result: Any) -> str:
    if isinstance(result, str):
        return result
    if isinstance(result, list) and result and all(isinstance(b, dict) and "text" in b for b in result):
        return "".join(b["text"] for b in result)
    return json.dumps(result, default=str)


def build_graph(tools: List[Any], checkpointer: Any):
    llm = get_llm().bind_tools(tools)
    tool_map = {t.name: t for t in tools}

    async def agent(state: AgentState):
        resp = await llm.ainvoke([SystemMessage(SYSTEM_PROMPT)] + state["messages"])
        return {"messages": [resp], "steps": state.get("steps", 0) + 1}

    def route_after_agent(state: AgentState) -> Literal["approval", "tools", "step_limit", "__end__"]:
        last = state["messages"][-1]
        calls = getattr(last, "tool_calls", None) or []
        if not calls:
            return END
        if state.get("steps", 0) >= settings.max_agent_steps:
            return "step_limit"
        if any(c["name"] in SENSITIVE_TOOLS for c in calls):
            return "approval"
        return "tools"

    async def step_limit(state: AgentState):
        last: AIMessage = state["messages"][-1]
        messages = [
            ToolMessage(
                content=json.dumps({"error": "Agent step limit reached; this tool was not executed."}),
                tool_call_id=call["id"],
                name=call["name"],
                status="error",
            )
            for call in last.tool_calls
        ]
        messages.append(
            AIMessage(content="I reached the maximum number of steps before completing this request. Please narrow or simplify the request and try again.")
        )
        return {"messages": messages}

    async def approval(state: AgentState) -> Command[Literal["tools", "agent"]]:
        last: AIMessage = state["messages"][-1]
        sensitive = [c for c in last.tool_calls if c["name"] in SENSITIVE_TOOLS]
        # Graph pauses here; the checkpoint is stored in Postgres. Resumed via Command(resume=...).
        decision = interrupt(
            {
                "type": "approval_request",
                "actions": [{"id": c["id"], "tool": c["name"], "args": c["args"]} for c in sensitive],
            }
        )
        if decision.get("approved"):
            return Command(goto="tools")
        feedback = decision.get("feedback") or "No reason given."
        msgs = []
        for c in last.tool_calls:
            await log_audit(c["name"], c["args"], "rejected", feedback, "human")
            msgs.append(
                ToolMessage(
                    content=json.dumps({"status": "rejected_by_human", "feedback": feedback}),
                    tool_call_id=c["id"],
                    name=c["name"],
                )
            )
        return Command(goto="agent", update={"messages": msgs})

    async def run_tool(call: dict, approved_by: str | None) -> ToolMessage:
        name, args = call["name"], call["args"]
        tool = tool_map.get(name)
        if tool is None:
            body = {"error": f"Unknown tool {name}"}
            return ToolMessage(content=json.dumps(body), tool_call_id=call["id"], name=name)
        last_err = ""
        max_attempts = 1 if name in SENSITIVE_TOOLS else 3
        for attempt in range(1, max_attempts + 1):
            try:
                result = await tool.ainvoke(args)
                content = _stringify(result)[:MAX_RESULT_CHARS]
                try:
                    await log_audit(name, args, "success", content[:300], approved_by)
                except Exception:
                    log.exception("Audit logging failed after tool %s completed", name)
                    content = _stringify({
                        "result": result,
                        "warning": "Action completed, but its audit record could not be saved. Verify the operation before retrying.",
                    })[:MAX_RESULT_CHARS]
                return ToolMessage(content=content, tool_call_id=call["id"], name=name)
            except ValueError as exc:  # bad input: not retryable, let the LLM fix its arguments
                last_err = str(exc)
                break
            except Exception as exc:
                last_err = f"{type(exc).__name__}: {exc}"
                log.warning("Tool %s failed (attempt %d): %s", name, attempt, last_err)
                if attempt < max_attempts:
                    await asyncio.sleep(0.5 * 2 ** (attempt - 1))
        try:
            await log_audit(name, args, "error", last_err, approved_by)
        except Exception:
            log.exception("Audit logging failed for unsuccessful tool %s", name)
        error = {"error": last_err}
        if name in SENSITIVE_TOOLS:
            error["warning"] = "Write outcome may be uncertain. Verify the operation state before retrying."
        return ToolMessage(content=json.dumps(error), tool_call_id=call["id"], name=name, status="error")

    async def tools_node(state: AgentState):
        last: AIMessage = state["messages"][-1]
        results = await asyncio.gather(
            *[run_tool(c, "human" if c["name"] in SENSITIVE_TOOLS else None) for c in last.tool_calls]
        )
        return {"messages": list(results)}

    g = StateGraph(AgentState)
    g.add_node("agent", agent, retry_policy=RetryPolicy(max_attempts=3, initial_interval=1.0))
    g.add_node("approval", approval)
    g.add_node("tools", tools_node)
    g.add_node("step_limit", step_limit)
    g.add_edge(START, "agent")
    g.add_conditional_edges(
        "agent",
        route_after_agent,
        {"approval": "approval", "tools": "tools", "step_limit": "step_limit", END: END},
    )
    g.add_edge("step_limit", END)
    g.add_edge("tools", "agent")
    return g.compile(checkpointer=checkpointer)
