"""Seeds demo data and knowledge-base documents on first start."""
import random
from datetime import date, timedelta

from sqlalchemy import func, select

from .db import SessionLocal
from .models import Customer, Product, Sale, Ticket
from .services.rag import ingest_document

REGIONS = ["North America", "Europe", "APAC", "LATAM"]
PRODUCTS = [
    ("LPT-100", "ProBook 14 Laptop", "Computers", 1200, 40, 25, "Nova Components"),
    ("LPT-200", "ProBook 16 Laptop", "Computers", 1600, 12, 20, "Nova Components"),
    ("MON-27", "UltraView 27\" Monitor", "Displays", 420, 95, 30, "BrightPanel Co"),
    ("MON-32", "UltraView 32\" Monitor", "Displays", 620, 8, 15, "BrightPanel Co"),
    ("KBD-MX", "Mechanical Keyboard", "Accessories", 120, 210, 60, "KeyWorks"),
    ("MSE-ER", "Ergonomic Mouse", "Accessories", 70, 18, 50, "KeyWorks"),
    ("DOC-USB", "USB-C Dock", "Accessories", 190, 64, 40, "Nova Components"),
    ("HDS-NC", "Noise-Cancelling Headset", "Audio", 240, 5, 25, "SoundForge"),
    ("CAM-4K", "4K Webcam", "Video", 160, 77, 30, "BrightPanel Co"),
    ("SRV-R1", "Rack Server R1", "Infrastructure", 5200, 6, 4, "CoreSystems"),
    ("NET-SW", "24-port Switch", "Infrastructure", 780, 22, 10, "CoreSystems"),
    ("TAB-10", "Business Tablet 10\"", "Computers", 520, 31, 20, "Nova Components"),
]
NAMES = ["Acme Corp", "Globex", "Initech", "Umbrella Ltd", "Stark Industries", "Wayne Enterprises", "Hooli",
         "Vandelay Imports", "Soylent", "Wonka Industries", "Cyberdyne", "Tyrell Corp", "Aperture Labs",
         "Massive Dynamic", "Pied Piper", "Dunder Mifflin", "Oscorp", "Gringotts Bank", "Blue Sun", "Monarch"]

DOCS = {
    "procurement-policy.md": """# Procurement Policy

All purchase orders under $5,000 may be created by operations staff without further approval.

Purchase orders between $5,000 and $25,000 require approval from the Operations Manager. Orders above $25,000 require VP Finance approval and three supplier quotes.

Preferred suppliers: Nova Components, BrightPanel Co, KeyWorks, SoundForge, CoreSystems. Using a non-preferred supplier requires written justification in the ticket.

Standard lead time is 10 business days. Urgent restocks (stock at zero) may use expedited shipping, which adds up to 15% to cost.""",
    "inventory-reorder-playbook.md": """# Inventory Reorder Playbook

A product is considered low stock when current stock is at or below its reorder level.

Recommended reorder quantity: restock to 3x the reorder level, rounded up to the nearest 5 units. For infrastructure items (servers, switches) never order more than 2x the reorder level without Ops Manager review.

When an item is low on stock: (1) check the last 30 days of sales velocity, (2) create a purchase order with the preferred supplier, (3) notify the sales lead by email if backorders are likely.""",
    "customer-support-sla.md": """# Customer Support SLA

Urgent tickets: first response within 1 hour, resolution within 8 hours.
High priority: first response within 4 hours, resolution within 2 business days.
Medium priority: first response within 1 business day, resolution within 5 business days.
Low priority: first response within 2 business days.

Enterprise-segment customers are always escalated one priority level. Tickets breaching SLA must be reported to the Support Manager.""",
    "refund-and-returns-policy.md": """# Refund & Returns Policy

Hardware may be returned within 30 days of delivery if unopened or defective. Opened non-defective items incur a 15% restocking fee.

Refunds above $2,000 require Finance approval. Refunds are processed within 7 business days after the returned item is received and inspected.""",
    "communication-guidelines.md": """# Customer Communication Guidelines

Outbound emails must be professional, concise and include a ticket or order reference. Never share another customer's data. Apologise once, state the fix and the next step with a date. Escalations to executives should be copied to the Account Manager.""",
}


async def seed_if_empty() -> None:
    async with SessionLocal() as s:
        if (await s.execute(select(func.count(Product.id)))).scalar():
            return
        rnd = random.Random(42)
        products = [Product(sku=a, name=b, category=c, unit_price=d, stock=e, reorder_level=f, supplier=g)
                    for a, b, c, d, e, f, g in PRODUCTS]
        customers = [Customer(name=n, region=rnd.choice(REGIONS), segment=rnd.choice(["Enterprise", "SMB", "Startup"]),
                              email=f"procurement@{n.lower().replace(' ', '')}.example.com") for n in NAMES]
        s.add_all(products + customers)
        await s.flush()

        today = date.today()
        sales = []
        for _ in range(900):
            p, c = rnd.choice(products), rnd.choice(customers)
            qty = rnd.randint(1, 6 if p.unit_price < 1000 else 2)
            days_ago = int(rnd.triangular(0, 90, 10))  # skew toward recent
            sales.append(Sale(customer_id=c.id, product_id=p.id, quantity=qty, total=p.unit_price * qty,
                              region=c.region, sold_at=today - timedelta(days=days_ago)))
        s.add_all(sales)

        subjects = [("Laptop arrived with cracked screen", "high"), ("Invoice mismatch on last order", "medium"),
                    ("Monitor flickering after firmware update", "medium"), ("Request for bulk discount quote", "low"),
                    ("Server rack delivery delayed", "urgent"), ("Headset backorder status?", "medium"),
                    ("Return request for opened dock", "low"), ("Switch not powering on", "high")]
        for i, (subj, prio) in enumerate(subjects):
            s.add(Ticket(customer_id=rnd.choice(customers).id, subject=subj, description=subj + ". Customer awaiting update.",
                         priority=prio, status="open" if i % 4 else "in_progress"))
        await s.commit()

    for source, text in DOCS.items():
        await ingest_document(source, text)
