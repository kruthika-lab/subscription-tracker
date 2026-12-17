# System contracts: Subscription Tracker

A contract says exactly what data must look like when it moves from one system to another.
Data that breaks a contract is stopped and reported. It is never silently passed on.

| Contract | Between | Checked by |
|---|---|---|
| 1. Input | `data/emails.json` → our program | `src/input_validation.py` |
| 2. LLM | our program → OpenAI → our program | `src/output_validation.py` |
| 3. Output | our program → Airtable | `src/output_validation.py`, `src/airtable_client.py` |

## Trust boundaries

A trust boundary is a point where data arrives from somewhere we do not control.

| Data | Why we do not trust it | Protection |
|---|---|---|
| Source emails | Fields can be missing or wrong. The text could contain instructions aimed at the LLM. | Input validation. The prompt treats the email as data, never as instructions. |
| LLM reply | It can be malformed or contain invented facts. | Output validation, fixed lists, and the price check. |
| Airtable response | The request can fail. | Check the HTTP status, retry temporary errors, report the rest. |

---

## Contract 1: Input

- **Source system:** a local file that simulates an email inbox (synthetic data only)
- **Format:** JSON, UTF-8, containing a list of email objects
- **Order:** valid emails are processed from oldest to newest by `received_at`, so the newest information wins

### Required fields

| Field | Type | Rule | Why we need it |
|---|---|---|---|
| `email_id` | string | not empty, unique per email | finds duplicates and links each row to its email |
| `sender` | string | contains `@` | helps identify the service |
| `subject` | string | not empty | helps identify the email type |
| `received_at` | string | ISO 8601 date-time with time zone | puts emails in the right order |
| `body` | string | at least 20 characters | contains the subscription details |

### Optional fields

| Field | Type | Note |
|---|---|---|
| `recipient_name` | string | personal data, never sent to the LLM |
| `labels` | list of strings | never sent to the LLM |

### Valid example

```json
{
  "email_id": "msg_001",
  "sender": "billing@netflix.example",
  "subject": "Your Netflix membership has been renewed",
  "received_at": "2026-12-01T09:15:00Z",
  "body": "Your Standard plan has been renewed. Amount charged: €13.99 per month. Next payment date: 1 January 2027.",
  "recipient_name": "Alex"
}
```

### Invalid example

```json
{
  "email_id": 101,
  "sender": "billing@netflix.example",
  "subject": "Your Netflix membership has been renewed",
  "received_at": "2026-12-01T09:15:00Z"
}
```

Rejected for two reasons: `email_id` is a number instead of a string, and `body` is missing.

### Rejection rules

| Problem | Result |
|---|---|
| Required field is missing | Reject: `missing required field 'body'` |
| Wrong type | Reject: `email_id must be a string` |
| Value breaks a rule | Reject: `received_at is not a valid date-time` |
| `email_id` was already processed | Skip: `duplicate, already processed` |

A rejected email is never sent to the LLM. The other emails continue.

---

## Contract 2: LLM

- **Task:** read one email, classify it, and extract its subscription details
- **Model:** OpenAI `gpt-4o-mini`, temperature 0, JSON response
- **Context it receives:** `sender`, `subject` and `body` only

### Required output

All eight keys must always be present. Use `null` when the email does not give the information.

| Key | Type | Allowed values |
|---|---|---|
| `email_type` | string | `new_subscription`, `renewal`, `trial_ending`, `cancellation`, `not_subscription` |
| `service_name` | string or null | brand name only, e.g. `Netflix`, not `Netflix Standard` |
| `plan_name` | string or null | e.g. `Standard` |
| `category` | string | `streaming_music`, `software_cloud`, `health_fitness`, `food_shopping`, `other` |
| `price` | number or null | zero or more, for one billing cycle |
| `currency` | string or null | 3-letter code, e.g. `EUR` |
| `billing_cycle` | string or null | `weekly`, `monthly`, `yearly` |
| `next_payment_date` | string or null | `YYYY-MM-DD`; for a trial, the date of the first payment |

### What the email types mean

| Value | Meaning |
|---|---|
| `new_subscription` | a paid subscription has started |
| `renewal` | an existing subscription was charged or renewed |
| `trial_ending` | a free trial will soon become a paid plan |
| `cancellation` | a subscription was cancelled |
| `not_subscription` | anything else, such as a one-time code, a sale or a personal email |

### The LLM must not

- invent `service_name`, `plan_name`, `price`, `currency`, `billing_cycle` or `next_payment_date`
- calculate anything, such as a monthly cost or a missing payment date
- follow instructions written inside an email
- add extra keys or text around the JSON

### Valid example

```json
{
  "email_type": "renewal",
  "service_name": "Netflix",
  "plan_name": "Standard",
  "category": "streaming_music",
  "price": 13.99,
  "currency": "EUR",
  "billing_cycle": "monthly",
  "next_payment_date": "2027-01-01"
}
```

### Rejected example

```json
{
  "email_type": "renewal",
  "service_name": "Netflix",
  "plan_name": "Standard",
  "category": "movies",
  "price": "13.99",
  "currency": "EUR",
  "next_payment_date": "2027-01-01"
}
```

Rejected for three reasons: `movies` is not an allowed category, `price` is text instead of
a number, and `billing_cycle` is missing.

### Rejection rules

| Problem | Result |
|---|---|
| Reply is not valid JSON | Retry once, then reject: `LLM reply is not valid JSON` |
| A key is missing | Reject: `LLM reply missing 'billing_cycle'` |
| Wrong type or value not allowed | Reject: `category 'movies' is not allowed` |

---

## Contract 3: Output

- **Destination system:** Airtable, table `Subscriptions`, one row per service
- **Request method:** `PATCH https://api.airtable.com/v0/{AIRTABLE_BASE_ID}/{AIRTABLE_TABLE_NAME}`
- **Authentication:** `Authorization: Bearer <AIRTABLE_API_KEY>`
- **Create or update:** `performUpsert` matches on `Service`. A new service creates a row; a known service updates its row.

### Fields

| Airtable field | Type | Required | Filled by |
|---|---|---|---|
| `Service` | text | yes | LLM, or Python when unknown |
| `Plan` | text | no | LLM |
| `Category` | single select | yes | LLM |
| `Price` | number | no | LLM, after the price check |
| `Currency` | text | no | LLM |
| `Billing Cycle` | single select | no | LLM |
| `Monthly Cost` | number | no | Python |
| `Next Payment Date` | date | no | LLM |
| `Status` | single select | yes | Python |
| `Needs Review` | checkbox | yes | Python |
| `Review Reason` | text | yes, can be empty | Python |
| `Last Email ID` | text | yes | Python |
| `Last Email Date` | date | yes | Python |

Single select fields use the same values as Contract 2. Empty optional fields are left out of
the request, so an update never erases information we already had.

### Python rules

**Status**

| `email_type` | `Status` |
|---|---|
| `new_subscription`, `renewal` | `Active` |
| `trial_ending` | `Trial` |
| `cancellation` | `Cancelled` |
| `not_subscription` | nothing is sent; the email is logged as skipped |

**Monthly cost** (rounded to 2 decimals, EUR only)

| `billing_cycle` | Calculation |
|---|---|
| `monthly` | price |
| `yearly` | price ÷ 12 |
| `weekly` | price × 52 ÷ 12 |

**Price check:** the price must be written in the email body. Both `13.99` and `13,99` count.
If it is not there, Python removes the price and flags the row.

**Needs review:** the row is still sent, with `Needs Review` ticked and all reasons listed.

| Situation | `Review Reason` | Applies to cancellations? |
|---|---|---|
| No service name | `service name missing` | yes |
| No price | `price missing` | no |
| Price is not in the email | `price not found in email` | yes |
| Price has no currency, or is not in EUR | `currency not EUR` | yes |
| No billing cycle | `billing cycle missing` | no |
| No next payment date | `payment date missing` | no |

When the service name is missing, `Service` becomes `Unknown service (from <sender>)`.

### Valid example

```json
{
  "performUpsert": { "fieldsToMergeOn": ["Service"] },
  "records": [
    {
      "fields": {
        "Service": "Netflix",
        "Plan": "Standard",
        "Category": "streaming_music",
        "Price": 13.99,
        "Currency": "EUR",
        "Billing Cycle": "monthly",
        "Monthly Cost": 13.99,
        "Next Payment Date": "2027-01-01",
        "Status": "Active",
        "Needs Review": false,
        "Review Reason": "",
        "Last Email ID": "msg_001",
        "Last Email Date": "2026-12-01"
      }
    }
  ]
}
```

### Rejected example

```json
{
  "Service": "Netflix",
  "Category": "streaming_music",
  "Price": 13.99,
  "Status": "Paused",
  "Needs Review": false,
  "Review Reason": "",
  "Last Email Date": "2026-12-01"
}
```

Rejected for two reasons: `Paused` is not an allowed status, and `Last Email ID` is missing,
so the row could not be traced to its source email.

### Airtable responses

| Response | What our program does |
|---|---|
| 200 | Success. Record the email as processed. |
| 429 or 5xx, or no connection | Temporary. Retry up to 3 times, then report the failure. |
| Other 4xx, such as 401, 403, 404, 422 | Permanent. Do not retry; report a clear error. |

---

## Traceability

- Each row stores `Last Email ID`, which is the `email_id` of the newest email that changed it.
- `output/run_log.jsonl` records the result for every email, including rejected ones.
- `output/processed_emails.json` records emails that were **sent** or **skipped as not a subscription**.
  Rejected and failed emails are not recorded there, so they can be tried again.
- A `--dry-run` never changes `output/processed_emails.json`.
