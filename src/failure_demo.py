"""Trigger the six required failure cases on purpose and show how each one is handled.

Safe to run at any time: it never adds rows to Airtable and never changes the ledger.
    python src/failure_demo.py
"""

import json
import os
import sys
from unittest.mock import patch

from input_validation import validate_email
from integration import process_email

EMAIL = {
    "email_id": "demo_001",
    "sender": "billing@netflix.example",
    "subject": "Your Netflix membership has been renewed",
    "received_at": "2026-12-01T09:15:00Z",
    "body": "Your Standard plan has been renewed for €13.99 per month. Next payment date: 1 January 2027.",
}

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


def without(data, key):
    """Return a copy of the data with one field removed."""
    return {name: value for name, value in data.items() if name != key}


def process_with_fake_reply(reply, ledger):
    """Run the real flow, but with a fake LLM reply and without sending anything."""
    with patch("llm_transform.call_llm", return_value=reply), \
         patch("integration.upsert_subscription", return_value="created") as fake_send:
        _, message = process_email(EMAIL, ledger, dry_run=False)
    return message, fake_send.called


def process_with_wrong_token():
    """Send a good record to the real Airtable, but with a wrong token."""
    with patch("llm_transform.call_llm", return_value=json.dumps(GOOD_REPLY)), \
         patch.dict(os.environ, {"AIRTABLE_API_KEY": "wrong-token"}):
        result, message = process_email(EMAIL, {}, dry_run=False)
    return message, result == "sent"


def show(number, title, message, was_sent):
    print(f"{number}. {title}")
    print(f"   {message}")
    print(f"   Saved in Airtable: {'YES' if was_sent else 'no'}\n")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print("Failure cases, triggered on purpose\n")

    errors = validate_email(without(EMAIL, "body"))
    show(1, "Missing required input field", f"✗ demo_001: {'; '.join(errors)}", not errors)

    errors = validate_email({**EMAIL, "email_id": 101})
    show(2, "Invalid input type", f"✗ 101: {'; '.join(errors)}", not errors)

    show(3, "LLM reply is not valid JSON", *process_with_fake_reply("Sure! Here are the details", {}))

    incomplete_reply = json.dumps(without(GOOD_REPLY, "category"))
    show(4, "LLM reply is missing a required field", *process_with_fake_reply(incomplete_reply, {}))

    show(5, "Airtable failure (wrong token)", *process_with_wrong_token())

    ledger = {"demo_001": {"result": "created"}}
    show(6, "Duplicate email", *process_with_fake_reply(json.dumps(GOOD_REPLY), ledger))
