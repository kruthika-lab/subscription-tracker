"""Check the input contract rules. Nothing here calls OpenAI or Airtable."""

from input_validation import validate_email

GOOD_EMAIL = {
    "email_id": "test_001",
    "sender": "billing@netflix.example",
    "subject": "Your Netflix membership has been renewed",
    "received_at": "2026-12-01T09:15:00Z",
    "body": "Your Standard plan has been renewed for €13.99 per month.",
}


def test_valid_email_has_no_errors():
    assert validate_email(GOOD_EMAIL) == []


def test_missing_body_is_rejected():
    email = {name: value for name, value in GOOD_EMAIL.items() if name != "body"}
    assert validate_email(email) == ["missing required field 'body'"]


def test_number_as_email_id_is_rejected():
    email = {**GOOD_EMAIL, "email_id": 103}
    assert validate_email(email) == ["email_id must be a string"]


def test_wrong_date_is_rejected():
    email = {**GOOD_EMAIL, "received_at": "last Tuesday"}
    assert validate_email(email) == ["received_at is not a valid date-time"]


def test_sender_without_at_sign_is_rejected():
    email = {**GOOD_EMAIL, "sender": "netflix"}
    assert validate_email(email) == ["sender must contain '@'"]


def test_short_body_is_rejected():
    email = {**GOOD_EMAIL, "body": "Hello"}
    assert validate_email(email) == ["body must have at least 20 characters"]
