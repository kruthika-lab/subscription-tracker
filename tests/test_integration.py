"""Check the full flow with a fake LLM and a fake Airtable. No keys, no internet."""

import json
from unittest.mock import patch

from integration import process_email

EMAIL = {
    "email_id": "test_001",
    "sender": "billing@netflix.example",
    "subject": "Your Netflix membership has been renewed",
    "received_at": "2026-12-01T09:15:00Z",
    "body": "Your Standard plan has been renewed for €13.99 per month. Next payment: 1 January 2027.",
}

# The reply we pretend the LLM gave
FAKE_REPLY = json.dumps({
    "email_type": "renewal",
    "service_name": "Netflix",
    "plan_name": "Standard",
    "category": "streaming_music",
    "price": 13.99,
    "currency": "EUR",
    "billing_cycle": "monthly",
    "next_payment_date": "2027-01-01",
})


def test_good_email_reaches_airtable_only_once():
    ledger = {}
    with patch("llm_transform.call_llm", return_value=FAKE_REPLY), \
         patch("integration.upsert_subscription", return_value="created") as fake_airtable:
        first_result, _ = process_email(EMAIL, ledger, dry_run=False)
        second_result, _ = process_email(EMAIL, ledger, dry_run=False)

    assert first_result == "sent"
    assert second_result == "duplicate"
    fake_airtable.assert_called_once()

    row = fake_airtable.call_args.args[0]
    assert row["Service"] == "Netflix"
    assert row["Price"] == 13.99
    assert row["Status"] == "Active"
    assert row["Last Email ID"] == "test_001"


def test_broken_llm_reply_never_reaches_airtable():
    ledger = {}
    with patch("llm_transform.call_llm", return_value="Sure! Here are the details"), \
         patch("integration.upsert_subscription") as fake_airtable:
        result, message = process_email(EMAIL, ledger, dry_run=False)

    assert result == "failed"
    assert "LLM reply is not valid JSON" in message
    fake_airtable.assert_not_called()
    assert ledger == {}  # not remembered, so it can be tried again
