import re


def signup(client, email="a@example.com", password="password123"):
    return client.post("/signup", data={"email": email, "password": password}, follow_redirects=False)


def test_home_page_loads(client):
    assert client.get("/").status_code == 200


def test_signup_then_connect_page_shows_private_link(client):
    r = signup(client, "link@example.com")
    assert r.status_code == 303
    page = client.get("/connect")
    assert page.status_code == 200
    assert "/mcp?token=" in page.text


def test_short_password_is_rejected(client):
    r = signup(client, "short@example.com", "123")
    assert r.status_code == 400


def test_duplicate_email_is_rejected(client):
    signup(client, "dup@example.com")
    client.post("/logout")
    assert signup(client, "dup@example.com").status_code == 400


def test_wrong_password_is_rejected(client):
    r = client.post("/login", data={"email": "demo@example.com", "password": "nope"})
    assert r.status_code == 400


def test_pages_need_login(client):
    for path in ["/expenses", "/connect", "/export.csv"]:
        r = client.get(path, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/login"


def test_demo_user_can_log_in(client):
    r = client.post("/login", data={"email": "demo@example.com", "password": "demo-password"},
                    follow_redirects=False)
    assert r.status_code == 303
    assert client.get("/expenses").status_code == 200


def test_user_cannot_open_another_users_expense(client):
    from app.db import Expense, SessionLocal, User
    from sqlalchemy import select

    signup(client, "owner@example.com")
    with SessionLocal() as db:
        owner = db.scalar(select(User).where(User.email == "owner@example.com"))
        from app import services
        e = services.create_expense(db, owner, merchant="Cafe", amount=100)
        db.commit()
        expense_id = e.id
    client.post("/logout")
    signup(client, "intruder@example.com")
    assert client.get(f"/expenses/{expense_id}/edit").status_code == 404
    client.post(f"/expenses/{expense_id}/delete")
    with SessionLocal() as db:
        assert db.get(Expense, expense_id) is not None


def test_editing_with_bad_values_shows_a_friendly_error_and_keeps_data(client):
    from app import services
    from app.db import Expense, SessionLocal, User
    from sqlalchemy import select

    signup(client, "editor@example.com")
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == "editor@example.com"))
        e = services.create_expense(db, user, merchant="Cafe", amount=100)
        db.commit()
        expense_id = e.id

    bad = client.post(f"/expenses/{expense_id}", data={"merchant": "", "amount": "abc", "currency": "INR",
                                                       "spent_on": "2026-11-26", "category": "Meals"})
    assert bad.status_code == 400
    assert "required" in bad.text or "not a number" in bad.text

    good = client.post(f"/expenses/{expense_id}", data={"merchant": "Cafe Coffee Day", "amount": "250",
                                                        "currency": "INR", "spent_on": "2026-11-26",
                                                        "category": "Meals", "status": "approved"},
                       follow_redirects=False)
    assert good.status_code == 303
    with SessionLocal() as db:
        saved = db.get(Expense, expense_id)
        assert saved.merchant == "Cafe Coffee Day" and saved.amount_minor == 25000 and saved.status == "approved"
