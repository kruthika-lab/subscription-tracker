"""Load the source emails and check each one against the input contract (contracts.md)."""

import json
import sys
from datetime import datetime

REQUIRED_FIELDS = ["email_id", "sender", "subject", "received_at", "body"]
MIN_BODY_LENGTH = 20


def load_emails(path):
    """Read the JSON file and return the list of emails."""
    try:
        with open(path, encoding="utf-8") as file:
            emails = json.load(file)
    except FileNotFoundError:
        raise ValueError(f"source file not found: {path}")
    except json.JSONDecodeError as error:
        raise ValueError(f"source file is not valid JSON: {path} (line {error.lineno})")

    if not isinstance(emails, list):
        raise ValueError("source file must contain a list of emails")
    return emails


def is_valid_datetime(text):
    """Return True for an ISO 8601 date-time with a time zone."""
    try:
        return datetime.fromisoformat(text).tzinfo is not None
    except ValueError:
        return False


def validate_email(email):
    """Return a list of error messages. An empty list means the email is valid."""
    if not isinstance(email, dict):
        return ["email must be a JSON object"]

    errors = []

    # Check 1: every required field exists, is text, and is not empty
    for field in REQUIRED_FIELDS:
        if field not in email:
            errors.append(f"missing required field '{field}'")
        elif not isinstance(email[field], str):
            errors.append(f"{field} must be a string")
        elif email[field].strip() == "":
            errors.append(f"{field} must not be empty")

    # Check 2: optional fields have the right type when they are present
    if not isinstance(email.get("recipient_name", ""), str):
        errors.append("recipient_name must be a string")
    labels = email.get("labels", [])
    if not isinstance(labels, list) or not all(isinstance(label, str) for label in labels):
        errors.append("labels must be a list of strings")

    # The next checks need text to work with, so stop here if something is already wrong
    if errors:
        return errors

    # Check 3: the values follow the contract rules
    if "@" not in email["sender"]:
        errors.append("sender must contain '@'")
    if not is_valid_datetime(email["received_at"]):
        errors.append("received_at is not a valid date-time")
    if len(email["body"].strip()) < MIN_BODY_LENGTH:
        errors.append(f"body must have at least {MIN_BODY_LENGTH} characters")

    return errors


# Runs only when this file is started directly:
#   python src/input_validation.py data/emails.json
if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    path = sys.argv[1] if len(sys.argv) > 1 else "data/emails.json"

    try:
        emails = load_emails(path)
    except ValueError as error:
        sys.exit(f"Error: {error}")

    for position, email in enumerate(emails, start=1):
        email_id = email.get("email_id") if isinstance(email, dict) else None
        name = email_id or f"email number {position}"
        errors = validate_email(email)
        if errors:
            print(f"✗ {name}: {'; '.join(errors)}")
        else:
            print(f"✓ {name}: valid")
