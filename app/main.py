import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Form, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from . import services
from .db import Expense, SessionLocal, User, init_db
from .mcp_server import mcp, public_url
from .security import hash_password, new_token, verify_password

BASE = Path(__file__).parent
templates = Jinja2Templates(directory=str(BASE / "templates"))


def seed_demo_user() -> None:
    """Creates a login for reviewers when DEMO_EMAIL and DEMO_PASSWORD are set."""
    email, password = os.getenv("DEMO_EMAIL"), os.getenv("DEMO_PASSWORD")
    if not email or not password:
        return
    with SessionLocal() as db:
        if db.scalar(select(User).where(User.email == email.lower())):
            return
        db.add(User(email=email.lower(), password_hash=hash_password(password),
                    mcp_token=os.getenv("DEMO_TOKEN") or new_token()))
        db.commit()


mcp_asgi = mcp.streamable_http_app()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    seed_demo_user()
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="ReceiptBox", lifespan=lifespan)
app.add_middleware(
    SessionMiddleware,
    secret_key=os.getenv("SECRET_KEY", "dev-only-secret-change-me"),
    same_site="lax",
    https_only=os.getenv("PUBLIC_URL", "").startswith("https://"),
)


def get_db():
    with SessionLocal() as db:
        yield db


def current_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    user_id = request.session.get("user_id")
    return db.get(User, user_id) if user_id else None


def render(request: Request, name: str, user: User | None = None, status_code: int = 200, **ctx):
    return templates.TemplateResponse(request, name, {"user": user, **ctx}, status_code=status_code)


@app.get("/healthz", response_class=PlainTextResponse)
def healthz():
    return "ok"


@app.get("/", response_class=HTMLResponse)
def home(request: Request, user: User | None = Depends(current_user)):
    if user:
        return RedirectResponse("/expenses", status_code=303)
    return render(request, "home.html")


@app.get("/signup", response_class=HTMLResponse)
def signup_page(request: Request):
    return render(request, "auth.html", mode="signup", error=None)


@app.post("/signup")
def signup(request: Request, email: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    email = email.strip().lower()
    if "@" not in email or len(email) > 255:
        return render(request, "auth.html", status_code=400, mode="signup", error="Enter a valid email.")
    if len(password) < 8:
        return render(request, "auth.html", status_code=400, mode="signup", error="Password needs at least 8 characters.")
    if db.scalar(select(User).where(User.email == email)):
        return render(request, "auth.html", status_code=400, mode="signup", error="That email is already registered.")
    user = User(email=email, password_hash=hash_password(password), mcp_token=new_token())
    db.add(user)
    db.commit()
    request.session["user_id"] = user.id
    return RedirectResponse("/connect", status_code=303)


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return render(request, "auth.html", mode="login", error=None)


@app.post("/login")
def login(request: Request, email: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if not user or not verify_password(password, user.password_hash):
        return render(request, "auth.html", status_code=400, mode="login", error="Wrong email or password.")
    request.session["user_id"] = user.id
    return RedirectResponse("/expenses", status_code=303)


@app.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/", status_code=303)


def require(user: User | None):
    return user is None


@app.get("/connect", response_class=HTMLResponse)
def connect(request: Request, user: User | None = Depends(current_user)):
    if require(user):
        return RedirectResponse("/login", status_code=303)
    return render(request, "connect.html", user, mcp_url=f"{public_url()}/mcp?token={user.mcp_token}")


@app.get("/expenses", response_class=HTMLResponse)
def expenses_page(request: Request, status: str = "all", user: User | None = Depends(current_user),
                  db: Session = Depends(get_db)):
    if require(user):
        return RedirectResponse("/login", status_code=303)
    everything = services.list_expenses(db, user)
    shown = [e for e in everything if status == "all" or e.status == status]
    return render(request, "expenses.html", user, expenses=shown, status=status,
                  totals=services.totals(everything),
                  pending=sum(1 for e in everything if e.status == "pending"))


def _owned(db: Session, user: User, expense_id: int) -> Expense | None:
    expense = db.get(Expense, expense_id)
    return expense if expense and expense.user_id == user.id else None


@app.get("/expenses/{expense_id}/edit", response_class=HTMLResponse)
def edit_page(request: Request, expense_id: int, user: User | None = Depends(current_user),
              db: Session = Depends(get_db)):
    if require(user):
        return RedirectResponse("/login", status_code=303)
    expense = _owned(db, user, expense_id)
    if not expense:
        return render(request, "message.html", user, status_code=404, text="That expense was not found.")
    return render(request, "edit.html", user, e=expense, categories=services.CATEGORIES, error=None)


@app.post("/expenses/{expense_id}")
def edit_save(request: Request, expense_id: int, merchant: str = Form(""), amount: str = Form(""),
              currency: str = Form(""), spent_on: str = Form(""), category: str = Form("Other"),
              notes: str = Form(""), status: str = Form("pending"),
              user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    if require(user):
        return RedirectResponse("/login", status_code=303)
    expense = _owned(db, user, expense_id)
    if not expense:
        return render(request, "message.html", user, status_code=404, text="That expense was not found.")
    try:
        expense.merchant = services.clean_text(merchant, "Merchant", 120, required=True)
        expense.amount_minor = services.clean_amount(amount)
        expense.currency = services.clean_currency(currency)
        expense.spent_on = services.clean_date(spent_on)
        expense.category = services.clean_category(category)
        expense.notes = services.clean_text(notes, "Notes", 500)
        expense.status = "approved" if status == "approved" else "pending"
    except ValueError as err:
        db.rollback()
        return render(request, "edit.html", user, status_code=400, e=expense,
                      categories=services.CATEGORIES, error=str(err))
    db.commit()
    return RedirectResponse("/expenses", status_code=303)


@app.post("/expenses/{expense_id}/delete")
def delete(expense_id: int, user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    if require(user):
        return RedirectResponse("/login", status_code=303)
    expense = _owned(db, user, expense_id)
    if expense:
        db.delete(expense)
        db.commit()
    return RedirectResponse("/expenses", status_code=303)


@app.post("/expenses-approve-all")
def approve_all(user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    if require(user):
        return RedirectResponse("/login", status_code=303)
    for e in services.list_expenses(db, user, status="pending"):
        e.status = "approved"
    db.commit()
    return RedirectResponse("/expenses", status_code=303)


@app.get("/export.csv")
def export_csv(user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    if require(user):
        return RedirectResponse("/login", status_code=303)
    body = services.to_csv(services.list_expenses(db, user))
    return Response(body, media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="receiptbox-expenses.csv"'})


# Must stay last: the MCP endpoint lives at /mcp inside this mounted app.
app.mount("/", mcp_asgi)
