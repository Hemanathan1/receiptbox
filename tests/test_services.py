import pytest

from app import services


def test_amount_is_stored_in_minor_units():
    assert services.clean_amount(12.5) == 1250
    assert services.clean_amount("1249.50") == 124950


@pytest.mark.parametrize("bad", [0, -5, "abc", 10**9])
def test_bad_amounts_are_rejected(bad):
    with pytest.raises(ValueError):
        services.clean_amount(bad)


def test_currency_and_category_rules():
    assert services.clean_currency(" inr ") == "INR"
    with pytest.raises(ValueError):
        services.clean_currency("RUPEES")
    assert services.clean_category("meals") == "Meals"
    with pytest.raises(ValueError):
        services.clean_category("Gambling")


def test_date_must_be_iso():
    assert services.clean_date("2026-11-27").isoformat() == "2026-11-27"
    with pytest.raises(ValueError):
        services.clean_date("27/11/2026")


def test_csv_blocks_formula_injection():
    from datetime import date
    from app.db import Expense

    e = Expense(id=1, user_id=1, merchant="=HYPERLINK(\"x\")", amount_minor=100, currency="INR",
                spent_on=date(2026, 11, 27), category="Other", notes="", status="pending")
    out = services.to_csv([e])
    assert "'=HYPERLINK" in out
