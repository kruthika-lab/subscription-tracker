"""Check the LLM's answer, apply the Python rules, and build the Airtable row (contracts.md)."""

import json
import re
import sys
from datetime import date, datetime

EMAIL_TYPES = ["new_subscription", "renewal", "trial_ending", "cancellation", "not_subscription"]
CATEGORIES = ["streaming_music", "software_cloud", "health_fitness", "food_shopping", "other"]
BILLING_CYCLES = ["weekly", "monthly", "yearly"]

LLM_KEYS = [
    "email_type", "service_name", "plan_name", "category",
    "price", "currency", "billing_cycle", "next_payment_date",
]

STATUS_BY_EMAIL_TYPE = {
    "new_subscription": "Active",
    "renewal": "Active",
    "trial_ending": "Trial",
    "cancellation": "Cancelled",
}

REQUIRED_RECORD_FIELDS = [
    "Service", "Category", "Status", "Needs Review",
    "Review Reason", "Last Email ID", "Last Email Date",
]


# ---------- Part 1: is the LLM's answer in the right shape? ----------

def is_real_date(text):
    """Return True for a real date written as YYYY-MM-DD."""
    try:
        return date.fromisoformat(text).isoformat() == text
    except (TypeError, ValueError):
        return False


def is_valid_price(price):
    """Return True for a number that is zero or more."""
    is_number = isinstance(price, (int, float)) and not isinstance(price, bool)
    return is_number and 0 <= price < float("inf")


def validate_llm_output(details):
    """Return a list of error messages. An empty list means the answer is valid."""
    errors = [f"LLM reply missing '{key}'" for key in LLM_KEYS if key not in details]
    if errors:
        return errors

    # These two must always have a value from the fixed lists
    if details["email_type"] not in EMAIL_TYPES:
        errors.append(f"email_type '{details['email_type']}' is not allowed")
    if details["category"] not in CATEGORIES:
        errors.append(f"category '{details['category']}' is not allowed")

    # The others may be null, but a value must follow the contract
    for key in ["service_name", "plan_name"]:
        value = details[key]
        if value is not None and (not isinstance(value, str) or value.strip() == ""):
            errors.append(f"{key} must be text or null")

    if details["price"] is not None and not is_valid_price(details["price"]):
        errors.append("price must be a number (zero or more) or null")

    currency = details["currency"]
    if currency is not None and not re.fullmatch(r"[A-Z]{3}", str(currency)):
        errors.append("currency must be a 3-letter code or null")

    if details["billing_cycle"] is not None and details["billing_cycle"] not in BILLING_CYCLES:
        errors.append(f"billing_cycle '{details['billing_cycle']}' is not allowed")

    if details["next_payment_date"] is not None and not is_real_date(details["next_payment_date"]):
        errors.append("next_payment_date must be a real date (YYYY-MM-DD) or null")

    return errors


# ---------- Part 2: rules that Python decides, never the LLM ----------

def price_is_in_text(price, text):
    """Return True if the price is written in the text, e.g. 13.99, 13,99 or 1,299.00."""
    for number in re.findall(r"\d+(?:[.,]\d+)*", text):
        # A dot or comma before the last 1 or 2 digits marks the cents
        match = re.fullmatch(r"(.*?)(?:[.,](\d{1,2}))?", number)
        whole = re.sub(r"[.,]", "", match.group(1))
        cents = match.group(2) or "0"
        if abs(float(f"{whole}.{cents}") - price) < 0.001:
            return True
    return False


def monthly_cost(price, currency, billing_cycle):
    """Return the cost per month in EUR, or None if it cannot be calculated."""
    if price is None or currency != "EUR" or billing_cycle is None:
        return None
    if billing_cycle == "yearly":
        return round(price / 12, 2)
    if billing_cycle == "weekly":
        return round(price * 52 / 12, 2)
    return round(price, 2)


def build_record(email, details):
    """Build the Airtable row. Returns None if the email is not about a subscription."""
    if details["email_type"] == "not_subscription":
        return None

    is_cancellation = details["email_type"] == "cancellation"
    service = details["service_name"]
    price = details["price"]
    reasons = []

    if service is None:
        service = f"Unknown service (from {email['sender']})"
        reasons.append("service name missing")

    if price is None:
        if not is_cancellation:
            reasons.append("price missing")
    elif not price_is_in_text(price, email["body"]):
        price = None
        reasons.append("price not found in email")
    elif details["currency"] != "EUR":
        reasons.append("currency not EUR")

    if not is_cancellation:
        if details["billing_cycle"] is None:
            reasons.append("billing cycle missing")
        if details["next_payment_date"] is None:
            reasons.append("payment date missing")

    record = {
        "Service": service,
        "Plan": details["plan_name"],
        "Category": details["category"],
        "Price": price,
        "Currency": details["currency"],
        "Billing Cycle": details["billing_cycle"],
        "Monthly Cost": monthly_cost(price, details["currency"], details["billing_cycle"]),
        "Next Payment Date": details["next_payment_date"],
        "Status": STATUS_BY_EMAIL_TYPE[details["email_type"]],
        "Needs Review": len(reasons) > 0,
        "Review Reason": ", ".join(reasons),
        "Last Email ID": email["email_id"],
        "Last Email Date": datetime.fromisoformat(email["received_at"]).date().isoformat(),
    }
    # Leave out empty values, so an update never erases what Airtable already has
    return {name: value for name, value in record.items() if value is not None}


# ---------- Part 3: last check before sending ----------

def validate_record(record):
    """Return a list of error messages for the finished row. Empty means ready to send."""
    errors = [f"record missing '{name}'" for name in REQUIRED_RECORD_FIELDS if name not in record]
    if "Status" in record and record["Status"] not in STATUS_BY_EMAIL_TYPE.values():
        errors.append(f"Status '{record['Status']}' is not allowed")
    return errors


# Runs only when this file is started directly. Nothing is sent to Airtable:
#   python src/output_validation.py msg_008
if __name__ == "__main__":
    from input_validation import load_emails
    from llm_transform import LLMError, extract_details

    sys.stdout.reconfigure(encoding="utf-8")
    wanted_id = sys.argv[1] if len(sys.argv) > 1 else "msg_002"
    matches = [e for e in load_emails("data/emails.json") if e["email_id"] == wanted_id]
    if not matches:
        sys.exit(f"Error: no email with the ID {wanted_id}")

    try:
        details = extract_details(matches[0])
    except LLMError as error:
        sys.exit(f"Error: {error}")
    print("LLM ANSWER:")
    print(json.dumps(details, indent=2, ensure_ascii=False))

    errors = validate_llm_output(details)
    if errors:
        sys.exit(f"Rejected: {'; '.join(errors)}")

    record = build_record(matches[0], details)
    print("\nROW FOR AIRTABLE:")
    if record is None:
        print("none, this is not a subscription email")
    else:
        print(json.dumps(record, indent=2, ensure_ascii=False))
