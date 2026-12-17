"""Send one subscription record to Airtable (output contract in contracts.md)."""

import os
import sys
import time
from urllib.parse import quote

import requests
from dotenv import load_dotenv

MAX_RETRIES = 3
TIMEOUT_SECONDS = 15
RATE_LIMIT_WAIT_SECONDS = 30  # Airtable asks for this pause after a 429 response

ERROR_HINTS = {
    401: "the token is wrong, check AIRTABLE_API_KEY",
    403: "the token has no access, check its scopes and base",
    404: "base or table not found, check AIRTABLE_BASE_ID and AIRTABLE_TABLE_NAME",
    422: "Airtable refused the data, check the field names and types",
}


class AirtableError(Exception):
    """Raised when a record could not be saved in Airtable."""


def get_setting(name):
    """Read one setting from .env, or stop with a clear message."""
    value = os.getenv(name, "").strip()
    if not value:
        raise AirtableError(f"{name} is missing in .env")
    return value


def describe_error(response):
    """Turn an Airtable error response into one readable line."""
    try:
        error = response.json().get("error", "")
    except (ValueError, AttributeError):
        error = ""
    detail = error.get("message", "") if isinstance(error, dict) else error

    hint = ERROR_HINTS.get(response.status_code, "unexpected response")
    message = f"Airtable error {response.status_code}: {hint}"
    return f"{message} ({detail})" if detail else message


def upsert_subscription(fields):
    """Create the row, or update it if the Service already exists.

    Returns "created" or "updated". Raises AirtableError if it fails.
    """
    load_dotenv()
    token = get_setting("AIRTABLE_API_KEY")
    base_id = get_setting("AIRTABLE_BASE_ID")
    table_name = get_setting("AIRTABLE_TABLE_NAME")

    url = f"https://api.airtable.com/v0/{base_id}/{quote(table_name, safe='')}"
    headers = {"Authorization": f"Bearer {token}"}
    body = {
        "performUpsert": {"fieldsToMergeOn": ["Service"]},
        "records": [{"fields": fields}],
    }

    # The first try, plus up to MAX_RETRIES more for temporary problems
    for attempt in range(MAX_RETRIES + 1):
        wait_seconds = 2 ** attempt  # 1, 2, 4 seconds
        try:
            response = requests.patch(url, headers=headers, json=body, timeout=TIMEOUT_SECONDS)
        except (requests.ConnectionError, requests.Timeout):
            problem = "could not reach Airtable, check the internet connection"
        else:
            if response.status_code == 200:
                return "created" if response.json().get("createdRecords") else "updated"

            problem = describe_error(response)
            is_temporary = response.status_code == 429 or response.status_code >= 500
            if not is_temporary:
                raise AirtableError(problem)
            if response.status_code == 429:
                wait_seconds = RATE_LIMIT_WAIT_SECONDS

        if attempt < MAX_RETRIES:
            time.sleep(wait_seconds)

    raise AirtableError(f"{problem} (gave up after {MAX_RETRIES} retries)")


# Runs only when this file is started directly. Sends one hand-written test row:
#   python src/airtable_client.py
if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    test_fields = {
        "Service": "Test Service",
        "Plan": "Test Plan",
        "Category": "other",
        "Price": 12.00,
        "Currency": "EUR",
        "Billing Cycle": "yearly",
        "Monthly Cost": 1.00,
        "Next Payment Date": "2027-01-01",
        "Status": "Active",
        "Needs Review": True,
        "Review Reason": "test row, please delete",
        "Last Email ID": "test_001",
        "Last Email Date": "2026-12-16",
    }
    try:
        print(f"✓ Test Service → Airtable ({upsert_subscription(test_fields)})")
    except AirtableError as error:
        print(f"✗ {error}")
        sys.exit(1)
