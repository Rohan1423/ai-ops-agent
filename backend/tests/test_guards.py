import asyncio
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from app.agent.graph import build_graph
from app.config import Settings, settings
from app.services.business import validate_readonly_sql
from app.services.rag import _bge_scores, _hash_embed, _lexical_scores, chunk_text
from scripts.evaluate_rag import _metrics


def test_select_allowed():
    assert validate_readonly_sql("SELECT * FROM products;") == "SELECT * FROM products"
    assert validate_readonly_sql("with x as (select 1) select * from x")


@pytest.mark.parametrize("q", [
    "DROP TABLE products", "DELETE FROM sales", "SELECT 1; DROP TABLE x",
    "UPDATE products SET stock=0", "select * from products; select 2",
])
def test_unsafe_sql_rejected(q):
    with pytest.raises(ValueError):
        validate_readonly_sql(q)


def test_multiple_trailing_sql_statements_rejected():
    with pytest.raises(ValueError):
        validate_readonly_sql("SELECT 1;;")


def test_created_at_column_is_not_flagged():
    assert validate_readonly_sql("select created_at from tickets")


def test_production_settings_require_real_deployment_configuration():
    production = Settings(
        _env_file=None,
        environment="production",
        openai_api_key="configured-for-test",
        seed_demo_data=False,
        database_url="postgresql+asyncpg://ops:unique-test-password@db:5432/ops",
        cors_origins="https://ops.example.com",
    )
    assert production.environment == "production"
    with pytest.raises(ValueError, match="SEED_DEMO_DATA"):
        Settings(
            _env_file=None,
            environment="production",
            openai_api_key="configured-for-test",
            cors_origins="https://ops.example.com",
            database_url="postgresql+asyncpg://ops:unique-test-password@db:5432/ops",
        )
    with pytest.raises(ValueError, match="CORS_ORIGINS"):
        Settings(
            _env_file=None,
            environment="production",
            openai_api_key="configured-for-test",
            seed_demo_data=False,
            database_url="postgresql+asyncpg://ops:unique-test-password@db:5432/ops",
        )


def test_chunking_and_embedding():
    chunks = chunk_text("a" * 500 + "\n\n" + "b" * 500 + "\n\n" + "c" * 100)
    assert len(chunks) == 2
    v = _hash_embed("purchase order policy")
    assert abs(sum(x * x for x in v) - 1) < 1e-6


def test_local_knowledge_ranking_prefers_matching_documents():
    docs = [
        "refund-and-returns-policy.md Refunds require Finance approval.",
        "inventory-reorder-playbook.md Reordering low stock products and reorder levels.",
        "procurement-policy.md Purchase order approval thresholds and preferred suppliers.",
    ]

    reorder_scores = _lexical_scores("reordering policy", docs)
    assert reorder_scores[1] > reorder_scores[0]

    procurement_scores = _lexical_scores("purchase order approvals", docs)
    assert procurement_scores[2] == max(procurement_scores)


def test_local_knowledge_search_has_no_unrelated_zero_score_hits():
    assert _lexical_scores("spacecraft telemetry", ["refund policy", "stock reorder"]) == [0, 0]


def test_rag_metrics_report_recall_mrr_and_ndcg():
    cases = [("question", {"expected.md"})]
    metrics = _metrics([["other.md", "expected.md"]], cases)
    assert metrics == {
        "mrr": 0.5,
        "recall@1": 0.0,
        "recall@3": 1.0,
        "recall@5": 1.0,
        "ndcg@3": 0.6309,
        "ndcg@5": 0.6309,
    }


def test_bge_reranker_scores_query_document_pairs():
    class Model:
        def predict(self, pairs, **kwargs):
            assert pairs == [("question", "document")]
            assert kwargs["show_progress_bar"] is False
            return [0.75]

    with patch("app.services.rag._bge_reranker", return_value=Model()):
        assert _bge_scores("question", ["document"]) == [0.75]


def test_chunking_respects_limit_for_long_paragraphs():
    chunks = chunk_text("word " * 200, max_chars=80)
    assert len(chunks) > 1
    assert all(len(chunk) <= 80 for chunk in chunks)


def test_agent_returns_a_recoverable_message_at_step_limit():
    class ToolCallingLLM:
        def bind_tools(self, tools):
            return self

        async def ainvoke(self, messages):
            return AIMessage(
                content="",
                tool_calls=[{
                    "name": "query_inventory",
                    "args": {},
                    "id": "call-1",
                    "type": "tool_call",
                }],
            )

    async def run():
        with patch("app.agent.graph.get_llm", return_value=ToolCallingLLM()):
            with patch.object(settings, "max_agent_steps", 1):
                graph = build_graph([SimpleNamespace(name="query_inventory")], MemorySaver())
                return await graph.ainvoke(
                    {"messages": [HumanMessage(content="check stock")], "steps": 0},
                    {"configurable": {"thread_id": "step-limit-test"}},
                )

    messages = asyncio.run(run())["messages"]
    assert messages[-2].status == "error"
    assert "maximum number of steps" in messages[-1].content


def test_approval_resumes_and_executes_sensitive_tool():
    class TicketTool:
        name = "create_ticket"

        async def ainvoke(self, args):
            return {"ticket_id": 7, "status": "open"}

    class TicketLLM:
        def __init__(self):
            self.calls = 0
            self.tool_result = ""

        def bind_tools(self, tools):
            return self

        async def ainvoke(self, messages):
            self.calls += 1
            if self.calls == 1:
                return AIMessage(
                    content="",
                    tool_calls=[{
                        "name": "create_ticket",
                        "args": {"subject": "Test", "description": "Test"},
                        "id": "call-1",
                        "type": "tool_call",
                    }],
                )
            return AIMessage(content="Created ticket 7.")

    async def run():
        async def no_audit(*args, **kwargs):
            return None

        with patch("app.agent.graph.get_llm", return_value=TicketLLM()):
            with patch("app.agent.graph.log_audit", no_audit):
                graph = build_graph([TicketTool()], MemorySaver())
                config = {"configurable": {"thread_id": "approval-test"}}
                pending = await graph.ainvoke(
                    {"messages": [HumanMessage(content="create a ticket")], "steps": 0},
                    config,
                )
                assert pending.get("__interrupt__")
                return await graph.ainvoke(Command(resume={"approved": True}), config)

    messages = asyncio.run(run())["messages"]
    assert messages[-1].content == "Created ticket 7."


def test_sensitive_tool_failure_is_not_retried():
    class TicketTool:
        name = "create_ticket"
        calls = 0

        async def ainvoke(self, args):
            self.calls += 1
            raise RuntimeError("uncertain write outcome")

    class TicketLLM:
        def __init__(self):
            self.calls = 0

        def bind_tools(self, tools):
            return self

        async def ainvoke(self, messages):
            self.calls += 1
            if self.calls == 1:
                return AIMessage(
                    content="",
                    tool_calls=[{
                        "name": "create_ticket",
                        "args": {"subject": "Test", "description": "Test"},
                        "id": "call-1",
                        "type": "tool_call",
                    }],
                )
            self.tool_result = messages[-1].content
            return AIMessage(content="The operation failed. Verify the ticket before trying again.")

    async def run():
        tool = TicketTool()
        llm = TicketLLM()
        async def no_audit(*args, **kwargs):
            return None

        with patch("app.agent.graph.get_llm", return_value=llm):
            with patch("app.agent.graph.log_audit", no_audit):
                graph = build_graph([tool], MemorySaver())
                config = {"configurable": {"thread_id": "sensitive-retry-test"}}
                pending = await graph.ainvoke(
                    {"messages": [HumanMessage(content="create a ticket")], "steps": 0},
                    config,
                )
                await graph.ainvoke(Command(resume={"approved": True}), config)
        return tool.calls, pending, llm.tool_result

    calls, pending, tool_result = asyncio.run(run())
    assert calls == 1
    assert pending.get("__interrupt__")
    assert "outcome may be uncertain" in tool_result
