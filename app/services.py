"""Business rules shared by the web pages and the MCP tools."""
import csv
import io
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import Expense, User

CATEGORIES = ["Travel", "Meals", "Software", "Office", "Utilities", "Other"]
MAX_AMOUNT = Decimal("10000000")


def clean_amount(value) -> int:
    """Return the amount in minor units (cents/paise). Raises ValueError if invalid."""
    try:
        amount = Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        raise ValueError(f"Amount '{value}' is not a number.")
    if amount <= 0:
        raise ValueError("Amount must be greater than zero.")
    if amount > MAX_AMOUNT:
        raise ValueError("Amount is too large.")
    return int(amount * 100)


def clean_currency(value: str) -> str:
    value = (value or "").strip().upper()
    if len(value) != 3 or not value.isalpha():
        raise ValueError("Currency must be a 3-letter code such as INR or USD.")
    return value


def clean_date(value) -> date:
    if value in (None, ""):
        return date.today()
    if isinstance(value, date):
        return value
    try:
        return datetime.strptime(str(value).strip(), "%Y-%m-%d").date()
    except ValueError:
        raise ValueError(f"Date '{value}' must look like 2026-11-27.")


def clean_text(value: str, field: str, max_len: int, required: bool = False) -> str:
    value = (value or "").strip()
    if required and not value:
        raise ValueError(f"{field} is required.")
    if len(value) > max_len:
        raise ValueError(f"{field} must be at most {max_len} characters.")
    return value


def clean_category(value: str) -> str:
    value = (value or "Other").strip().title()
    if value not in CATEGORIES:
        raise ValueError(f"Category must be one of: {', '.join(CATEGORIES)}.")
    return value


def create_expense(db: Session, user: User, *, merchant, amount, currency="INR",
                   spent_on=None, category="Other", notes="", source="claude") -> Expense:
    expense = Expense(
        user_id=user.id,
        merchant=clean_text(merchant, "Merchant", 120, required=True),
        amount_minor=clean_amount(amount),
        currency=clean_currency(currency),
        spent_on=clean_date(spent_on),
        category=clean_category(category),
        notes=clean_text(notes, "Notes", 500),
        source=source,
        status="pending",
    )
    db.add(expense)
    db.flush()
    return expense


def list_expenses(db: Session, user: User, status: str = "all", limit: int | None = None) -> list[Expense]:
    query = select(Expense).where(Expense.user_id == user.id)
    if status in ("pending", "approved"):
        query = query.where(Expense.status == status)
    query = query.order_by(Expense.spent_on.desc(), Expense.id.desc())
    if limit:
        query = query.limit(limit)
    return list(db.scalars(query))


def totals(expenses: list[Expense]) -> list[dict]:
    """Totals per currency and category, in major units."""
    grouped: dict[tuple[str, str], int] = {}
    for e in expenses:
        grouped[(e.currency, e.category)] = grouped.get((e.currency, e.category), 0) + e.amount_minor
    return [
        {"currency": cur, "category": cat, "total": minor / 100}
        for (cur, cat), minor in sorted(grouped.items())
    ]


def _safe_cell(value: str) -> str:
    # Stops spreadsheet programs from treating text as a formula.
    return "'" + value if value[:1] in ("=", "+", "-", "@") else value


def to_csv(expenses: list[Expense]) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["id", "date", "merchant", "amount", "currency", "category", "notes", "status"])
    for e in expenses:
        writer.writerow([e.id, e.spent_on.isoformat(), _safe_cell(e.merchant), f"{e.amount:.2f}",
                         e.currency, e.category, _safe_cell(e.notes), e.status])
    return out.getvalue()


def summary(expenses: list[Expense]) -> dict:
    """Numbers for the dashboard cards."""
    per_currency: dict[str, int] = {}
    per_category: dict[str, int] = {}
    approved = 0
    for e in expenses:
        per_currency[e.currency] = per_currency.get(e.currency, 0) + e.amount_minor
        per_category[e.category] = per_category.get(e.category, 0) + 1
        approved += e.status == "approved"
    count = len(expenses)
    return {
        "count": count,
        "approved": approved,
        "pending": count - approved,
        "percent": round(100 * approved / count) if count else 0,
        "currencies": [{"currency": c, "total": m / 100} for c, m in sorted(per_currency.items())],
        "categories": sorted(per_category.items(), key=lambda kv: -kv[1]),
    }
