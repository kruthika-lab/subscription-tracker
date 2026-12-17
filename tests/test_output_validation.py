"""Check the LLM contract and the Python rules. Nothing here calls OpenAI or Airtable."""

from output_validation import build_record, monthly_cost, validate_llm_output

EMAIL = {
    "email_id": "test_001",
    "sender": "billing@netflix.example",
    "subject": "Your Netflix membership has been renewed",
    "received_at": "2026-12-01T09:15:00Z",
    "body": "Your Standard plan has been renewed for €13.99 per month. Next payment: 1 January 2027.",
}

# A hand-written LLM reply that follows the contract
GOOD_REPLY = {
    "email_type": "renewal",
    "service_name": "Netflix",
    "plan_name": "Standard",
    "category": "streaming_music",
    "price": 13.99,
    "currency": "EUR",
    "billing_cycle": "monthly",
    "next_payment_date": "2027-01-01",
}


# ---------- Is the LLM reply in the right shape? ----------

def test_good_reply_has_no_errors():
    assert validate_llm_output(GOOD_REPLY) == []


def test_missing_category_is_rejected():
    reply = {name: value for name, value in GOOD_REPLY.items() if name != "category"}
    assert validate_llm_output(reply) == ["LLM reply missing 'category'"]


def test_unknown_category_is_rejected():
    reply = {**GOOD_REPLY, "category": "movies"}
    assert validate_llm_output(reply) == ["category 'movies' is not allowed"]


def test_price_as_text_is_rejected():
    reply = {**GOOD_REPLY, "price": "13.99"}
    assert validate_llm_output(reply) == ["price must be a number (zero or more) or null"]


def test_impossible_date_is_rejected():
    reply = {**GOOD_REPLY, "next_payment_date": "2027-02-30"}
    assert validate_llm_output(reply) == ["next_payment_date must be a real date (YYYY-MM-DD) or null"]


# ---------- Rules that Python decides ----------

def test_good_reply_becomes_a_complete_row():
    record = build_record(EMAIL, GOOD_REPLY)
    assert record["Service"] == "Netflix"
    assert record["Price"] == 13.99
    assert record["Status"] == "Active"
    assert record["Needs Review"] is False
    assert record["Last Email ID"] == "test_001"


def test_invented_price_is_removed_and_flagged():
    record = build_record(EMAIL, {**GOOD_REPLY, "price": 15.99})
    assert "Price" not in record
    assert "Monthly Cost" not in record
    assert record["Needs Review"] is True
    assert record["Review Reason"] == "price not found in email"


def test_missing_price_is_flagged():
    record = build_record(EMAIL, {**GOOD_REPLY, "price": None, "currency": None})
    assert record["Needs Review"] is True
    assert record["Review Reason"] == "price missing"


def test_cancellation_without_price_is_not_flagged():
    reply = {
        **GOOD_REPLY, "email_type": "cancellation", "price": None,
        "currency": None, "billing_cycle": None, "next_payment_date": None,
    }
    record = build_record(EMAIL, reply)
    assert record["Status"] == "Cancelled"
    assert record["Needs Review"] is False


def test_missing_service_name_is_still_shown():
    record = build_record(EMAIL, {**GOOD_REPLY, "service_name": None})
    assert record["Service"] == "Unknown service (from billing@netflix.example)"
    assert record["Review Reason"] == "service name missing"


def test_other_currency_is_flagged_and_not_counted():
    record = build_record(EMAIL, {**GOOD_REPLY, "currency": "USD"})
    assert "Monthly Cost" not in record
    assert record["Review Reason"] == "currency not EUR"


def test_random_email_gets_no_row():
    assert build_record(EMAIL, {**GOOD_REPLY, "email_type": "not_subscription"}) is None


def test_monthly_cost():
    assert monthly_cost(99, "EUR", "yearly") == 8.25
    assert monthly_cost(12, "EUR", "weekly") == 52
    assert monthly_cost(13.99, "EUR", "monthly") == 13.99
