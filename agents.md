# agents.md: Subscription Tracker (Project 1)

Instructions for any coding agent (and for us) working on this repository.
Read this whole file before changing anything. Follow the steps in order.

---

## 1. Project purpose

**Problem:** People sign up for subscriptions (streaming, apps, gym, food boxes) and then forget them.
When they want to cancel, they cannot remember what they have, and the emails are lost among
hundreds of other emails. Free trials quietly turn into paid plans.

**What the tool does:** It reads subscription emails, uses an LLM to pull out the key details
(service, plan, price, billing cycle, next payment date), checks them with Python rules, and
creates or updates one row per subscription in an **Airtable** table. An Airtable dashboard
shows all subscriptions, the total monthly cost, and upcoming payments.

**Who it is for:** Anyone who wants one clear view of what they pay for, such as students and households.
Budgeting apps and banks could also use the same idea to show customers their subscriptions.

**Flow:**

```
data/emails.json (source system)
   │
   ▼
[1] Input validation (Python)          → reject bad emails with a clear error
   │
   ▼
[2] Duplicate check (Python)           → skip emails we already processed
   │
   ▼
[3] LLM extraction (OpenAI gpt-4o-mini) → JSON with service, price, cycle, dates…
   │
   ▼
[4] Output validation + rules (Python) → reject invalid JSON; flag "Needs review"
   │
   ▼
[5] Airtable REST API (destination)    → create/update the subscription row
   │
   ▼
[6] Evidence: run log + ledger         → links every row to its source email_id
```

---

## 2. Active scope (what we build NOW)

- One source: a local JSON file of **synthetic** subscription emails (`data/emails.json`).
- One LLM transformation: **email → structured subscription details** (extraction + classification).
- One destination: **Airtable** (REST API), table `Subscriptions`.
- Validation of input and LLM output against `contracts.md`.
- Handling of the 6 required failure cases (see Step 9).
- A `--dry-run` mode that runs everything except the Airtable call (a safe mock).
- An Airtable dashboard (built by clicking in Airtable, no code).

---

## 3. System contracts (summary)

**Full details, examples and rejection rules are in `contracts.md`.** If this summary and
`contracts.md` disagree, `contracts.md` wins.

### 3.1 Input contract (source → our app)

- Source system: local JSON file `data/emails.json`, a **list** of email objects.
- Required fields (all strings, not empty):

| Field | Type | Rule |
|---|---|---|
| `email_id` | string | unique ID of the email; used for duplicates and traceability |
| `sender` | string | must contain `@` |
| `subject` | string | not empty |
| `received_at` | string | ISO 8601 date-time, e.g. `2026-12-01T09:15:00Z` |
| `body` | string | at least 20 characters |

- Optional fields: `recipient_name` (string), `labels` (list of strings). Never sent to the LLM.
- An email that breaks a rule is **rejected** with a clear message and never reaches the LLM.

### 3.2 LLM contract (our app → OpenAI → our app)

- Model: OpenAI `gpt-4o-mini`, temperature 0, JSON response format.
- The LLM receives **only** `sender`, `subject`, `body`. Nothing else.
- The LLM must return exactly these keys:

| Key | Allowed values |
|---|---|
| `email_type` | `new_subscription`, `renewal`, `trial_ending`, `cancellation`, `not_subscription` |
| `service_name` | string or `null` |
| `plan_name` | string or `null` |
| `category` | `streaming_music`, `software_cloud`, `health_fitness`, `food_shopping`, `other` |
| `price` | number or `null` |
| `currency` | 3-letter code like `EUR`, or `null` |
| `billing_cycle` | `weekly`, `monthly`, `yearly`, or `null` |
| `next_payment_date` | `YYYY-MM-DD` or `null` (for trials: the date the first payment happens) |

- **The LLM must never invent** `price`, `currency`, `next_payment_date` or `service_name`.
  If the email does not say it, the value is `null`.

### 3.3 Output contract (our app → Airtable)

- Destination: Airtable REST API, table `Subscriptions`, one row per service.
- Method: `PATCH https://api.airtable.com/v0/{AIRTABLE_BASE_ID}/{AIRTABLE_TABLE_NAME}`
  with `performUpsert` on the field `Service` (create if new, update if it exists).
- Fields sent:

| Airtable field | Type | Filled by |
|---|---|---|
| `Service` | text | LLM (validated) |
| `Plan` | text | LLM |
| `Category` | single select (5 values above) | LLM (validated) |
| `Price` | number | LLM, **only if the price text appears in the email body** |
| `Currency` | text | LLM |
| `Billing Cycle` | single select | LLM (validated) |
| `Monthly Cost` | number | **Python** (yearly ÷ 12, weekly × 52 ÷ 12) |
| `Next Payment Date` | date | LLM (validated date format) |
| `Status` | single select: `Active`, `Trial`, `Cancelled` | **Python**, from `email_type` |
| `Needs Review` | checkbox | **Python** |
| `Review Reason` | text | **Python** (e.g. "price missing", "currency not EUR") |
| `Last Email ID` | text | **Python**, the source `email_id` (traceability) |
| `Last Email Date` | date | **Python**, from `received_at` |

- **Rules decided by Python, never by the LLM:**
  - `not_subscription` → not sent to Airtable; logged as skipped. Random emails
    (newsletters, OTPs, personal mail) therefore never appear in the tracker.
  - Subscription email but `service_name` is `null` → **still sent**, so a hidden charge is
    never lost. Python sets `Service` = `Unknown service (from <sender>)`,
    `Needs Review` = true, reason "service name missing". Price and dates are kept if present.
  - `price` is `null` on a `new_subscription`, `renewal` or `trial_ending` email →
    `Needs Review` = true, reason "price missing". (A `cancellation` email without a
    price is normal and is **not** flagged.)
  - `billing_cycle` or `next_payment_date` is `null` (except on a `cancellation`) →
    `Needs Review` = true, reason "billing cycle missing" / "payment date missing".
  - A price with no currency, or not in `EUR` → `Needs Review` = true, reason "currency not EUR".
  - `price` not found in the email body → treat as invented: set to `null` and flag for review.
  - Only fields that are **not null** are sent, so an update never erases known data.

---

## 4. Repository map

```
week3_project/
├── README.md              # purpose, setup, run, file map (for humans)
├── agents.md              # this file (for coding agents and us)
├── contracts.md           # full input, LLM and output contracts
├── requirements.txt       # Python packages
├── pytest.ini             # tells pytest where the code and tests are
├── .env.example           # env variable names, no values
├── .gitignore             # keeps .env and .venv out of git
├── data/
│   ├── emails.json        # synthetic source emails (happy path + edge cases)
│   └── emails_invalid.json# emails that break the input contract
├── src/
│   ├── input_validation.py   # checks each email against the input contract
│   ├── ledger.py             # remembers processed email_ids (duplicates)
│   ├── llm_transform.py      # builds the prompt, calls OpenAI, parses JSON
│   ├── output_validation.py  # checks LLM JSON + applies Python rules
│   ├── airtable_client.py    # sends the record to Airtable (with retries)
│   ├── integration.py        # entry point: runs the whole flow
│   └── failure_demo.py       # triggers the six failure cases on purpose
├── examples/
│   ├── input_valid.json
│   ├── input_invalid.json
│   ├── llm_response.json
│   └── output_record.json
├── evidence/              # saved logs of successful and failed runs
├── output/                # created by the program, not in git
│   ├── processed_emails.json # the ledger (email_id → result)
│   └── run_log.jsonl         # one line per email per run
└── tests/
    ├── test_input_validation.py
    ├── test_output_validation.py
    └── test_integration.py      # full flow with a fake LLM and Airtable
```

---

## 5. Commands (Windows PowerShell)

```powershell
# one-time setup
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env        # then fill in your own keys

# run
python src/integration.py                     # full run → Airtable
python src/integration.py --dry-run           # everything except Airtable
python src/integration.py --input data/emails_invalid.json   # see input errors
python src/failure_demo.py                    # show the six failure cases

# test
pytest
```

---

## 6. Step-by-step build plan

Rubric rows: **R1** contracts · **R2** AI integration · **R3** API integration ·
**R4** reliability · **R5** agents.md and documentation.

Rule: **one step at a time.** Finish "Done when" before starting the next step.

### Step 0: Scaffold and environment · R5 ✅ (done)
- `.gitignore`, `.env`, `.env.example`, `git init`, `.venv` created.
- **Done when:** `git status` does not list `.env`.

### Step 1: Write contracts.md · R1 ✅ (done)
- Write the full input, LLM and output contracts (section 3 is the summary).
- Include for each: fields, types, allowed values, one valid example, one rejected example.
- **Done when:** every contract has types, examples and rejection rules.

### Step 2: Synthetic data · R1, R4 ✅ (done)
- Create `data/emails.json` with about 12 emails that cover:
  - each email type (new, renewal, trial ending, cancellation)
  - one email that is **not** a subscription (e.g. a newsletter)
  - one email with **no price**
  - one email in **USD**
  - one **yearly** plan
  - one **duplicate** (same `email_id` twice)
- Create `data/emails_invalid.json` with: a missing `body`, a `received_at` that is not a date,
  an `email_id` that is a number instead of a string.
- Create `requirements.txt`: `openai`, `requests`, `python-dotenv`, `pytest`. Install it.
- **Done when:** both files load with `json.load` and match the plan above.

### Step 3: Input validation · R1, R4 ✅ (done)
- File: `src/input_validation.py`
- Function `validate_email(email) -> list of error messages` (empty list = valid).
- Check: required fields exist, types are correct, `sender` has `@`,
  `received_at` parses as a date, `body` is at least 20 characters.
- **Done when:** valid emails return `[]`, and each invalid email returns a clear message such as
  `✗ msg_103: missing required field 'body'`.

### Step 4: Airtable setup and client · R3 ✅ (done)
- In Airtable: create a base and a table `Subscriptions` with the fields in section 3.3.
- Create a personal access token (scopes: `data.records:read`, `data.records:write`)
  limited to this base. Put it in `.env` with the base ID and table name.
- File: `src/airtable_client.py`, function `upsert_subscription(fields) -> result`.
  - Use `requests` with `timeout=`, header `Authorization: Bearer <token>`.
  - Retry up to 3 times on HTTP 429 or 5xx, waiting longer each time.
  - On other errors (401, 403, 404, 422): no retry, return a clear message.
- Test it **without the LLM**: send one hand-written record.
- **Done when:** a test row appears in Airtable, and a wrong token gives a readable error.

### Step 5: Duplicate ledger · R3, R4 ✅ (done)
- File: `src/ledger.py`, saved to `output/processed_emails.json`.
- Before processing an email: if its `email_id` is already in the ledger → skip with
  `↺ msg_007: duplicate, already processed`.
- After a successful send, or a `not_subscription` skip: add `email_id`, time and result to the ledger.
  Rejected and failed emails are not added, so they can be tried again.
- **Done when:** running twice on the same file sends nothing the second time.

### Step 6: Prompt and LLM call · R2 ✅ (done)
- File: `src/llm_transform.py`
- System message: role, rules, allowed values, "never invent; use null", JSON only.
- User message: only `sender`, `subject`, `body`, clearly marked as the email.
- Call `gpt-4o-mini`, temperature 0, `response_format={"type": "json_object"}`.
- Handle OpenAI errors (authentication, rate limit, connection, timeout) with clear messages.
- If the reply is not valid JSON: retry once, then reject.
- Save one real response to `examples/llm_response.json`.
- **Done when:** one email returns correct JSON, and a fake API key gives a readable error.

### Step 7: Output validation and business rules · R1, R2, R4 ✅ (done)
- File: `src/output_validation.py`
- Check: all keys present, allowed values only, `price` is a number or null,
  `next_payment_date` is a real date or null.
- Apply the Python rules from section 3.3 (status, monthly cost, needs review,
  price-must-appear-in-body check).
- Build the final Airtable fields. Save one to `examples/output_record.json`.
- **Done when:** a good LLM reply becomes a correct record, and a broken one
  (missing key, wrong category) is rejected with a clear reason.

### Step 8: Wire everything together · R2, R3 ✅ (done)
- File: `src/integration.py`, run with `python src/integration.py`.
- Order per email: validate input → duplicate check → LLM → validate output → Airtable → ledger.
- Print one clear line per email, e.g. `✓ msg_001 Netflix → Airtable (updated)`.
- Write one line per email to `output/run_log.jsonl`.
- Options: `--input <file>`, `--dry-run`.
- One bad email must never stop the others.
- **Done when:** a full run fills Airtable, and a summary prints at the end
  (sent / skipped / rejected / needs review).

### Step 9: Failure cases and evidence · R4 ✅ (done)
Trigger each case on purpose and save the terminal output in `evidence/`:

| Case | How to trigger | Expected message |
|---|---|---|
| Missing required field | `data/emails_invalid.json` | `✗ msg_101: missing required field 'body'` |
| Invalid input type | `email_id` is a number | `✗ email_id must be a string` |
| LLM reply not valid JSON | test with a fake reply | `✗ msg_003: LLM reply is not valid JSON` |
| LLM reply missing a field | test with a fake reply | `✗ msg_003: LLM reply missing 'category'` |
| Airtable failure | wrong token or table name | `✗ Airtable error 401: …` |
| Duplicate email | run twice / duplicate in file | `↺ msg_007: duplicate, already processed` |

- **Done when:** all six print clear messages with no traceback, and nothing invalid reaches Airtable.

### Step 10: Automated tests · R4 ✅ (done)
- `tests/test_input_validation.py` and `tests/test_output_validation.py` with `pytest`.
- `tests/test_integration.py`: the full flow with a fake LLM and a fake Airtable.
- Tests must **not** call OpenAI or Airtable (use hand-written data).
- **Done when:** `pytest` passes.

### Step 11: Airtable dashboard · R3, R5 ✅ (done)
- In Airtable, create an Interface (no code) with:
  total monthly cost, subscriptions by category, upcoming payments, rows needing review.
- **Done when:** a screenshot is saved in `evidence/`.

### Step 12: README · R5 ✅ (done)
- Purpose, audience, flow, setup, env variable names, run commands, file map,
  failure-case table, one limitation, one next improvement.
- **Done when:** a classmate can run the project using only the README.

### Step 13: Clean run and submit · R5 ✅ (done)
- Delete `.venv`, follow the README exactly, fix anything missing.
- Commit, create an empty GitHub repo, push.
- Check that no key was ever committed: `git log -p | Select-String "sk-"` returns nothing.
- **Done when:** the repo link works and contains the code, examples and evidence.

### Step 14: Demo (5 to 7 minutes) · R5
1. The problem, in one sentence.
2. Source (emails.json) and destination (Airtable).
3. The input contract.
4. Run the happy path, then show the new rows and the dashboard in Airtable.
5. Trigger one failure (e.g. an email with no price → "Needs review").
6. Explain one decision from this file (e.g. "Python calculates the monthly cost, never the LLM").

---

## 7. Definition of done

- [x] Input, LLM and output contracts written in `contracts.md`
- [x] Happy path runs: emails → LLM → validation → Airtable
- [x] The LLM does only one job: extraction and classification
- [x] Output is validated before it is sent
- [x] All six failure cases handled, with evidence saved
- [x] Duplicates are never sent twice
- [x] Examples saved in `examples/`
- [x] `pytest` passes
- [x] Airtable dashboard shows monthly cost and upcoming payments
- [x] README complete; clean-environment run works
- [x] No secrets in the repository
- [ ] Repository link submitted

---

## 8. Rules for handling secrets

- Keys live **only** in `.env`. Never in code, prints, logs, examples, or evidence files.
- `.env` is in `.gitignore`. Never remove it from there.
- `.env.example` lists names only, with no values.
- Error messages must never print the key or the full request headers.
- Never paste keys into chat with a coding agent.
- Use a fine-grained Airtable token limited to this one base.

## 9. Rules for changing files

- Work on **one step at a time**. Do not start the next step unless asked.
- Before editing, say which files you will change and why, in simple words.
  The project owner is a beginner: explain each change briefly.
- Do not change `contracts.md` or section 3 of this file without the owner's approval.
- Do not edit `.env`. Do not delete files in `data/`, `examples/` or `evidence/`.
- Do not add new packages beyond `requirements.txt` without asking.
- Keep code simple: plain functions, clear names, short comments. No clever tricks.
- Business rules (numbers, dates, IDs, status) go in Python, never in the prompt alone.

## 10. Out of scope (do NOT build)

- Agents, tool-calling loops, MCP, or RAG.
- Reading a real Gmail inbox (we use synthetic data only).
- Cancelling subscriptions automatically.
- Currency conversion (non-EUR → "Needs review").
- A custom web UI (Gradio, Streamlit) or audio.
- Multiple users, logins, or multi-tenant features.
- Any extra system (Slack, email alerts…) before the required path works.
