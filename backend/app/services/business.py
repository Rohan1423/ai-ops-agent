"""Business operations. Plain async functions with type hints + docstrings.

The same functions are exposed three ways:
  * as in-process LangChain tools (agent/tools.py)
  * as MCP tools (mcp_server/server.py)
  * and reused by REST routes where useful
"""
import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import desc, func, select, text

from ..db import SessionLocal
from ..models import AuditLog, Customer, Email, Product, PurchaseOrder, Sale, Ticket
from . import rag

# Tools that change state. The LangGraph agent pauses for human approval before running these.
SENSITIVE_TOOLS = {"create_purchase_order", "send_email", "create_ticket", "update_ticket_status"}


def jsonable(v: Any) -> Any:
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    return v


def _d(s: Optional[str]) -> Optional[date]:
    return date.fromisoformat(s) if s else None


# ------------------------------------------------------------------ read tools
async def query_sales(
    group_by: str = "region",
    region: Optional[str] = None,
    product_sku: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 20,
) -> list:
    """Aggregate sales. group_by is one of: region, product, month, day.
    Optional filters: region, product_sku, start_date/end_date (YYYY-MM-DD).
    Returns rows of {group, revenue, units, orders}."""
    cols = {
        "region": Sale.region,
        "product": Product.name,
        "month": func.to_char(Sale.sold_at, "YYYY-MM"),
        "day": Sale.sold_at,
    }
    if group_by not in cols:
        raise ValueError(f"group_by must be one of {list(cols)}")
    col = cols[group_by]
    stmt = (
        select(
            col.label("grp"),
            func.sum(Sale.total).label("revenue"),
            func.sum(Sale.quantity).label("units"),
            func.count(Sale.id).label("orders"),
        )
        .join(Product, Product.id == Sale.product_id)
        .group_by(col)
        .limit(min(max(limit, 1), 100))
    )
    stmt = stmt.order_by(col) if group_by in ("month", "day") else stmt.order_by(desc("revenue"))
    if region:
        stmt = stmt.where(Sale.region.ilike(region))
    if product_sku:
        stmt = stmt.where(Product.sku == product_sku)
    if start_date:
        stmt = stmt.where(Sale.sold_at >= _d(start_date))
    if end_date:
        stmt = stmt.where(Sale.sold_at <= _d(end_date))
    async with SessionLocal() as s:
        rows = (await s.execute(stmt)).all()
    return [
        {"group": jsonable(r.grp), "revenue": jsonable(r.revenue), "units": int(r.units), "orders": r.orders}
        for r in rows
    ]


async def query_inventory(low_stock_only: bool = False, category: Optional[str] = None) -> list:
    """List products with stock levels. Set low_stock_only=true to return only products at or below
    their reorder level. Includes supplier and unit price."""
    stmt = select(Product).order_by(Product.stock - Product.reorder_level)
    if low_stock_only:
        stmt = stmt.where(Product.stock <= Product.reorder_level)
    if category:
        stmt = stmt.where(Product.category.ilike(category))
    async with SessionLocal() as s:
        rows = (await s.execute(stmt)).scalars().all()
    return [
        {"sku": p.sku, "name": p.name, "category": p.category, "stock": p.stock,
         "reorder_level": p.reorder_level, "unit_price": jsonable(p.unit_price), "supplier": p.supplier}
        for p in rows
    ]


async def get_customer(name_query: str) -> list:
    """Find customers by (partial) name. Returns profile, lifetime revenue and open ticket count."""
    async with SessionLocal() as s:
        custs = (
            await s.execute(select(Customer).where(Customer.name.ilike(f"%{name_query}%")).limit(5))
        ).scalars().all()
        out = []
        for c in custs:
            rev = (await s.execute(select(func.coalesce(func.sum(Sale.total), 0)).where(Sale.customer_id == c.id))).scalar()
            tix = (await s.execute(select(func.count(Ticket.id)).where(Ticket.customer_id == c.id, Ticket.status != "closed"))).scalar()
            out.append({"id": c.id, "name": c.name, "region": c.region, "segment": c.segment,
                        "email": c.email, "lifetime_revenue": jsonable(rev), "open_tickets": tix})
    return out


_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|create|truncate|grant|revoke|copy|call|do|vacuum|execute|set|pg_sleep)\b", re.I
)


def validate_readonly_sql(query: str) -> str:
    q = query.strip()
    if q.endswith(";"):
        q = q[:-1].rstrip()
    if ";" in q:
        raise ValueError("Only a single statement is allowed.")
    if not q:
        raise ValueError("Query cannot be empty.")
    if not re.match(r"^(select|with)\b", q, re.I):
        raise ValueError("Only SELECT queries are allowed.")
    if _FORBIDDEN.search(q):
        raise ValueError("Query contains a forbidden keyword; only read-only SELECTs are allowed.")
    return q


async def run_sql_readonly(query: str) -> dict:
    """Run a read-only SQL SELECT against the business database (max 200 rows).
    Tables: products(sku,name,category,unit_price,stock,reorder_level,supplier),
    customers(id,name,region,segment,email), sales(customer_id,product_id,quantity,total,region,sold_at),
    tickets(id,customer_id,subject,description,priority,status,created_at),
    purchase_orders(id,sku,quantity,supplier,total_cost,status,created_at)."""
    q = validate_readonly_sql(query)
    async with SessionLocal() as s:
        await s.execute(text("SET TRANSACTION READ ONLY"))
        await s.execute(text("SET LOCAL statement_timeout = '5s'"))
        res = await s.execute(text(f"SELECT * FROM ({q}) AS _q LIMIT 200"))
        cols = list(res.keys())
        rows = [{c: jsonable(v) for c, v in zip(cols, r)} for r in res.all()]
    return {"columns": cols, "rows": rows, "row_count": len(rows)}


async def search_knowledge_base(query: str, top_k: int = 4) -> list:
    """Semantic search over internal company knowledge (policies, SLAs, procurement rules, playbooks).
    Always use this before answering policy questions. Returns passages with their source."""
    return await rag.search(query, min(top_k, 8))


async def list_tickets(status: Optional[str] = None, priority: Optional[str] = None) -> list:
    """List support tickets, optionally filtered by status (open/in_progress/closed) or priority (low/medium/high/urgent)."""
    stmt = select(Ticket).order_by(desc(Ticket.created_at)).limit(50)
    if status:
        stmt = stmt.where(Ticket.status == status)
    if priority:
        stmt = stmt.where(Ticket.priority == priority)
    async with SessionLocal() as s:
        rows = (await s.execute(stmt)).scalars().all()
    return [{"id": t.id, "customer_id": t.customer_id, "subject": t.subject, "priority": t.priority,
             "status": t.status, "created_at": jsonable(t.created_at)} for t in rows]


# ----------------------------------------------------- write tools (need approval)
async def create_ticket(subject: str, description: str, priority: str = "medium",
                        customer_id: Optional[int] = None) -> dict:
    """Create a support/operations ticket. priority: low, medium, high, urgent."""
    if priority not in {"low", "medium", "high", "urgent"}:
        raise ValueError("priority must be low, medium, high or urgent")
    async with SessionLocal() as s:
        t = Ticket(subject=subject, description=description, priority=priority, customer_id=customer_id)
        s.add(t)
        await s.commit()
        return {"ticket_id": t.id, "status": "open"}


async def update_ticket_status(ticket_id: int, status: str) -> dict:
    """Change a ticket's status to open, in_progress or closed."""
    if status not in {"open", "in_progress", "closed"}:
        raise ValueError("status must be open, in_progress or closed")
    async with SessionLocal() as s:
        t = await s.get(Ticket, ticket_id)
        if not t:
            raise ValueError(f"Ticket {ticket_id} not found")
        t.status = status
        await s.commit()
        return {"ticket_id": t.id, "status": t.status}


async def create_purchase_order(sku: str, quantity: int, supplier: Optional[str] = None) -> dict:
    """Create a purchase order to restock a product. Cost is estimated at 60% of unit price.
    Supplier defaults to the product's supplier. Check the procurement policy in the knowledge base first."""
    if quantity <= 0:
        raise ValueError("quantity must be positive")
    async with SessionLocal() as s:
        p = (await s.execute(select(Product).where(Product.sku == sku))).scalar_one_or_none()
        if not p:
            raise ValueError(f"Unknown SKU {sku}")
        cost = (p.unit_price * Decimal("0.6") * quantity).quantize(Decimal("0.01"))
        po = PurchaseOrder(sku=sku, quantity=quantity, supplier=supplier or p.supplier,
                           total_cost=cost, status="pending")
        s.add(po)
        await s.commit()
        return {"purchase_order_id": po.id, "sku": sku, "quantity": quantity,
                "supplier": po.supplier, "total_cost": float(cost), "status": po.status}


async def send_email(to: str, subject: str, body: str) -> dict:
    """Queue an email for delivery to a customer, supplier or teammate in the outbox."""
    if "@" not in to:
        raise ValueError("Invalid email address")
    async with SessionLocal() as s:
        m = Email(to=to, subject=subject, body=body, status="queued")
        s.add(m)
        await s.commit()
        return {"email_id": m.id, "status": "queued", "to": to}


async def log_audit(tool: str, args: dict, status: str, summary: str = "", approved_by: Optional[str] = None) -> None:
    async with SessionLocal() as s:
        s.add(AuditLog(tool=tool, args=args, status=status, result_summary=summary[:1000], approved_by=approved_by))
        await s.commit()


ALL_TOOLS = [
    query_sales, query_inventory, get_customer, run_sql_readonly, search_knowledge_base,
    list_tickets, create_ticket, update_ticket_status, create_purchase_order, send_email,
]
