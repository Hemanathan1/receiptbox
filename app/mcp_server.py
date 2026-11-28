"""The MCP side: this is what Claude talks to. There is no AI inside this app."""
import os
from typing import Literal

from mcp.server.fastmcp import Context, FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel, Field
from sqlalchemy import select

from . import services
from .db import SessionLocal, User

INSTRUCTIONS = """\
ReceiptBox saves expense receipts for a finance review.
When the user shares receipt photos or text, read each one yourself and extract:
merchant, total amount, currency, date (YYYY-MM-DD) and a category.
Then call add_expenses (or add_expense for one receipt).
Never guess an amount you cannot read: ask the user instead.
Saved items are 'pending' until a person reviews and approves them in the web app.
"""

# Authentication is done with a private token in the connector URL, so the
# host-header check meant for local servers is switched off.
mcp = FastMCP(
    "ReceiptBox",
    instructions=INSTRUCTIONS,
    stateless_http=True,
    json_response=True,
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)

Category = Literal["Travel", "Meals", "Software", "Office", "Utilities", "Other"]


class ReceiptIn(BaseModel):
    merchant: str = Field(description="Shop or company name on the receipt")
    amount: float = Field(description="Total paid, as a plain number such as 1249.50")
    currency: str = Field(default="INR", description="3-letter code, e.g. INR, USD")
    date: str | None = Field(default=None, description="Receipt date as YYYY-MM-DD")
    category: Category = "Other"
    notes: str = Field(default="", description="Short note, e.g. what was bought")


def public_url() -> str:
    return os.getenv("PUBLIC_URL", "http://localhost:8000").rstrip("/")


def _token_from(ctx: Context) -> str:
    request = ctx.request_context.request
    token = request.query_params.get("token", "") if request else ""
    if not token and request:
        header = request.headers.get("authorization", "")
        if header.lower().startswith("bearer "):
            token = header[7:].strip()
    return token


def _user(db, ctx: Context) -> User:
    token = _token_from(ctx)
    user = db.scalar(select(User).where(User.mcp_token == token)) if token else None
    if user is None:
        raise ValueError("This connection is not authorised. Check the connector URL (token missing or wrong).")
    return user


def _view(e) -> dict:
    return {"id": e.id, "merchant": e.merchant, "amount": e.amount, "currency": e.currency,
            "date": e.spent_on.isoformat(), "category": e.category, "status": e.status}


@mcp.tool()
def add_expenses(receipts: list[ReceiptIn], ctx: Context) -> dict:
    """Save one or more receipts. They appear in the user's ReceiptBox as 'pending' for review."""
    if not receipts:
        raise ValueError("No receipts were given.")
    if len(receipts) > 50:
        raise ValueError("Send at most 50 receipts at a time.")
    with SessionLocal() as db:
        user = _user(db, ctx)
        saved = []
        for r in receipts:
            expense = services.create_expense(
                db, user, merchant=r.merchant, amount=r.amount, currency=r.currency,
                spent_on=r.date, category=r.category, notes=r.notes)
            saved.append(_view(expense))
        db.commit()
    return {"saved": saved, "review_url": f"{public_url()}/expenses",
            "message": f"Saved {len(saved)} receipt(s) as pending. A person can now review and edit them."}


@mcp.tool()
def add_expense(merchant: str, amount: float, ctx: Context, currency: str = "INR",
                date: str | None = None, category: Category = "Other", notes: str = "") -> dict:
    """Save a single receipt. It appears in ReceiptBox as 'pending' for review."""
    with SessionLocal() as db:
        user = _user(db, ctx)
        expense = services.create_expense(db, user, merchant=merchant, amount=amount, currency=currency,
                                          spent_on=date, category=category, notes=notes)
        db.commit()
        saved = _view(expense)
    return {"saved": saved, "review_url": f"{public_url()}/expenses/{saved['id']}/edit"}


@mcp.tool()
def list_expenses(ctx: Context, status: Literal["all", "pending", "approved"] = "all", limit: int = 20) -> dict:
    """Show saved expenses, newest first."""
    limit = max(1, min(limit, 100))
    with SessionLocal() as db:
        user = _user(db, ctx)
        items = services.list_expenses(db, user, status=status, limit=limit)
        return {"expenses": [_view(e) for e in items], "count": len(items)}


@mcp.tool()
def get_summary(ctx: Context) -> dict:
    """Totals by currency and category, plus how many items still wait for review."""
    with SessionLocal() as db:
        user = _user(db, ctx)
        items = services.list_expenses(db, user)
        return {"totals": services.totals(items),
                "pending_review": sum(1 for e in items if e.status == "pending"),
                "approved": sum(1 for e in items if e.status == "approved")}
