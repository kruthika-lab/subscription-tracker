"""Run the whole flow: emails.json -> checks -> LLM -> checks -> Airtable."""

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from airtable_client import AirtableError, upsert_subscription
from input_validation import load_emails, validate_email
from ledger import is_processed, load_ledger, mark_processed, save_ledger
from llm_transform import LLMError, extract_details
from output_validation import build_record, validate_llm_output, validate_record

LOG_PATH = Path("output/run_log.jsonl")


def write_log(email_id, result, detail, dry_run):
    """Add one line to the run log."""
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    line = {
        "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "email_id": email_id,
        "result": result,
        "detail": detail,
        "dry_run": dry_run,
    }
    with open(LOG_PATH, "a", encoding="utf-8") as file:
        file.write(json.dumps(line, ensure_ascii=False) + "\n")


def process_email(email, ledger, dry_run):
    """Take one valid email through the flow. Returns (result, message)."""
    email_id = email["email_id"]

    if is_processed(ledger, email_id):
        return "duplicate", f"↺ {email_id}: duplicate, already processed"

    try:
        details = extract_details(email)
    except LLMError as error:
        return "failed", f"✗ {email_id}: {error}"

    errors = validate_llm_output(details)
    if errors:
        return "rejected", f"✗ {email_id}: {'; '.join(errors)}"

    record = build_record(email, details)
    if record is None:
        mark_processed(ledger, email_id, "not_subscription")
        return "skipped", f"– {email_id}: skipped, not a subscription email"

    errors = validate_record(record)
    if errors:
        return "rejected", f"✗ {email_id}: {'; '.join(errors)}"

    if dry_run:
        action = "dry run, not sent"
    else:
        try:
            action = upsert_subscription(record)
        except AirtableError as error:
            return "failed", f"✗ {email_id}: {error}"

    mark_processed(ledger, email_id, action)
    message = f"✓ {email_id}: {record['Service']} → Airtable ({action})"
    if record["Needs Review"]:
        return "needs review", f"{message} ⚠ needs review: {record['Review Reason']}"
    return "sent", message


def run(path, dry_run=False):
    """Process every email in the file and return how many had each result."""
    emails = load_emails(path)
    ledger = load_ledger()
    counts = Counter()

    def report(email_id, result, message):
        print(message)
        write_log(email_id, result, message, dry_run)
        counts[result] += 1

    # Step 1: check every email, and keep only the valid ones
    valid_emails = []
    for position, email in enumerate(emails, start=1):
        errors = validate_email(email)
        if errors:
            email_id = email.get("email_id") if isinstance(email, dict) else None
            name = email_id or f"email number {position}"
            report(email_id, "rejected", f"✗ {name}: {'; '.join(errors)}")
        else:
            valid_emails.append(email)

    # Step 2: oldest first, so the newest information wins
    valid_emails.sort(key=lambda email: datetime.fromisoformat(email["received_at"]))

    # Step 3: process them one by one. A problem with one never stops the others
    for email in valid_emails:
        result, message = process_email(email, ledger, dry_run)
        report(email["email_id"], result, message)
        if not dry_run:
            save_ledger(ledger)

    return counts


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Turn subscription emails into an Airtable tracker.")
    parser.add_argument("--input", default="data/emails.json", help="JSON file with the emails")
    parser.add_argument("--dry-run", action="store_true", help="do everything except sending to Airtable")
    args = parser.parse_args()

    print(f"Subscription Tracker: reading {args.input}{' (dry run)' if args.dry_run else ''}\n")
    try:
        counts = run(args.input, args.dry_run)
    except ValueError as error:
        print(f"✗ {error}")
        sys.exit(1)

    print("\nSummary")
    for result in ["sent", "needs review", "skipped", "duplicate", "rejected", "failed"]:
        print(f"  {result}: {counts[result]}")


if __name__ == "__main__":
    main()
