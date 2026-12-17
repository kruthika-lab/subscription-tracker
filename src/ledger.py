"""Remember which emails are already processed, so none is handled twice."""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

LEDGER_PATH = Path("output/processed_emails.json")


def load_ledger(path=LEDGER_PATH):
    """Return the saved ledger, or an empty one if nothing was processed yet."""
    path = Path(path)
    if not path.exists():
        return {}
    try:
        ledger = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        raise ValueError(f"ledger file is damaged: {path}")
    if not isinstance(ledger, dict):
        raise ValueError(f"ledger file is damaged: {path}")
    return ledger


def is_processed(ledger, email_id):
    """Return True if this email was already handled."""
    return email_id in ledger


def mark_processed(ledger, email_id, result):
    """Add one email to the ledger in memory, with the result and the time."""
    ledger[email_id] = {
        "result": result,
        "processed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def save_ledger(ledger, path=LEDGER_PATH):
    """Write the ledger to disk so the next run remembers it."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(ledger, indent=2, ensure_ascii=False), encoding="utf-8")


# Runs only when this file is started directly. Shows how duplicates are found.
# Nothing is saved:
#   python src/ledger.py
if __name__ == "__main__":
    from input_validation import load_emails

    sys.stdout.reconfigure(encoding="utf-8")
    demo_ledger = {}
    for email in load_emails("data/emails.json"):
        email_id = email["email_id"]
        if is_processed(demo_ledger, email_id):
            print(f"↺ {email_id}: duplicate, already processed")
        else:
            print(f"• {email_id}: new")
            mark_processed(demo_ledger, email_id, "demo")
