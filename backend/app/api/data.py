import logging
from datetime import date, timedelta

from fastapi import APIRouter, Request, Response
from sqlalchemy import desc, func, select, text

from ..db import SessionLocal
from ..models import AuditLog, Email, Product, PurchaseOrder, Sale, Ticket
from ..services.business import jsonable

router = APIRouter(prefix="/api", tags=["data"])


def row(obj) -> dict:
    return {c.name: jsonable(getattr(obj, c.name)) for c in obj.__table__.columns}


async def _list(model, order, limit=100):
    async with SessionLocal() as s:
        rows = (await s.execute(select(model).order_by(order).limit(limit))).scalars().all()
    return [row(r) for r in rows]


async def _database_health(response: Response) -> dict:
    try:
        async with SessionLocal() as s:
            await s.execute(text("SELECT 1"))
        return {"status": "ok", "database": "ok"}
    except Exception:
        logging.getLogger("api.health").exception("Database readiness check failed")
        response.status_code = 503
        return {"status": "degraded", "database": "unavailable"}


@router.get("/health/live")
async def live():
    return {"status": "ok"}


@router.get("/health/ready")
async def ready(request: Request, response: Response):
    database = await _database_health(response)
    if database["status"] != "ok":
        return database
    if not getattr(request.app.state, "graph", None):
        response.status_code = 503
        return {"status": "degraded", "database": "ok", "agent": "unavailable"}
    return {"status": "ok", "database": "ok", "agent": "ok"}


@router.get("/health")
async def health(response: Response):
    return await _database_health(response)


@router.get("/tickets")
async def tickets():
    return await _list(Ticket, desc(Ticket.id))


@router.get("/purchase-orders")
async def purchase_orders():
    return await _list(PurchaseOrder, desc(PurchaseOrder.id))


@router.get("/emails")
async def emails():
    return await _list(Email, desc(Email.id))


@router.get("/audit")
async def audit():
    return await _list(AuditLog, desc(AuditLog.id), 200)


@router.get("/inventory")
async def inventory():
    return await _list(Product, Product.sku)


@router.get("/dashboard/summary")
async def summary():
    today = date.today()
    d30, d60 = today - timedelta(days=30), today - timedelta(days=60)
    async with SessionLocal() as s:
        async def rev(a, b=None):
            q = select(func.coalesce(func.sum(Sale.total), 0), func.count(Sale.id)).where(Sale.sold_at > a)
            if b:
                q = q.where(Sale.sold_at <= b)
            return (await s.execute(q)).one()

        r30, o30 = await rev(d30)
        rprev, _ = await rev(d60, d30)
        open_tickets = (await s.execute(select(func.count(Ticket.id)).where(Ticket.status != "closed"))).scalar()
        low = (await s.execute(
            select(Product).where(Product.stock <= Product.reorder_level).order_by(Product.stock)
        )).scalars().all()
        pending_pos = (await s.execute(select(func.count(PurchaseOrder.id)).where(PurchaseOrder.status == "pending"))).scalar()

        by_day = (await s.execute(
            select(Sale.sold_at, func.sum(Sale.total)).where(Sale.sold_at > d30).group_by(Sale.sold_at).order_by(Sale.sold_at)
        )).all()
        by_region = (await s.execute(
            select(Sale.region, func.sum(Sale.total)).where(Sale.sold_at > d30).group_by(Sale.region).order_by(desc(func.sum(Sale.total)))
        )).all()
        top = (await s.execute(
            select(Product.name, func.sum(Sale.total)).join(Product, Product.id == Sale.product_id)
            .where(Sale.sold_at > d30).group_by(Product.name).order_by(desc(func.sum(Sale.total))).limit(6)
        )).all()

    return {
        "kpis": {"revenue_30d": jsonable(r30), "revenue_prev_30d": jsonable(rprev), "orders_30d": o30,
                 "open_tickets": open_tickets, "low_stock": len(low), "pending_pos": pending_pos},
        "revenue_by_day": [{"date": jsonable(d), "revenue": jsonable(v)} for d, v in by_day],
        "revenue_by_region": [{"region": r, "revenue": jsonable(v)} for r, v in by_region],
        "top_products": [{"name": n, "revenue": jsonable(v)} for n, v in top],
        "low_stock_items": [{"sku": p.sku, "name": p.name, "stock": p.stock, "reorder_level": p.reorder_level} for p in low],
    }
