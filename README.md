# Subscription Tracker

Reads subscription emails, uses an LLM to pull out the key details, checks them with Python rules,
and keeps one row per subscription in Airtable.

**The problem:** People sign up for streaming, apps, gyms and food boxes, then forget about them.
The emails get lost in a full inbox, and free trials quietly turn into paid plans.

**Who it is for:** Anyone who wants one clear view of what they pay for, such as students and households.
Budgeting apps and banks could also use the same idea to show customers their subscriptions.

![Airtable dashboard](evidence/dashboard.png)

**Slides:** [presentation/slides.pdf](presentation/slides.pdf)

## How it works

```
data/emails.json          source: synthetic emails
      ↓
1. Input validation       Python rejects bad emails
      ↓
2. Duplicate check        Python skips emails it has already processed
      ↓
3. LLM extraction         OpenAI gpt-4o-mini returns the details as JSON
      ↓
4. Output validation      Python checks the JSON and applies the rules
      ↓
5. Airtable REST API      destination: creates or updates the row
```

The LLM has one job: classify the email and extract its details. Python decides everything else:
the status, the monthly cost, what needs review, and what is sent.

All emails are synthetic. No real inbox or personal data is used.

## Setup

You need Python 3.11 or newer (tested with 3.14), an OpenAI API key and a free Airtable account.
The commands are for Windows PowerShell.

### 1. Install

```powershell
git clone https://github.com/kruthika-lab/subscription-tracker.git
cd subscription-tracker
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

On macOS or Linux, activate with `source .venv/bin/activate`.

### 2. Create the Airtable table

Create a base with a table called `Subscriptions` and these fields. The names and options must match exactly.

| Field | Type |
|---|---|
| `Service` (first column) | Single line text |
| `Plan` | Single line text |
| `Category` | Single select: `streaming_music`, `software_cloud`, `health_fitness`, `food_shopping`, `other` |
| `Price` | Number, 2 decimals |
| `Currency` | Single line text |
| `Billing Cycle` | Single select: `weekly`, `monthly`, `yearly` |
| `Monthly Cost` | Number, 2 decimals |
| `Next Payment Date` | Date |
| `Status` | Single select: `Active`, `Trial`, `Cancelled` |
| `Needs Review` | Checkbox |
| `Review Reason` | Single line text |
| `Last Email ID` | Single line text |
| `Last Email Date` | Date |

Then create a personal access token with the scopes `data.records:read` and `data.records:write`,
limited to this base.

### 3. Add your keys

```powershell
copy .env.example .env
```

Fill in `.env`. It is listed in `.gitignore`, so it is never committed.

| Variable | Value |
|---|---|
| `OPENAI_API_KEY` | your OpenAI key |
| `AIRTABLE_API_KEY` | your Airtable personal access token |
| `AIRTABLE_BASE_ID` | the part of the base URL that starts with `app`, and nothing after it |
| `AIRTABLE_TABLE_NAME` | `Subscriptions` |

## Run

Run these from the project folder:

```powershell
python src/integration.py                                    # full run, sends to Airtable
python src/integration.py --dry-run                          # everything except Airtable
python src/integration.py --input data/emails_invalid.json   # shows rejected emails
python src/failure_demo.py                                   # shows the six failure cases
```

A dry run still calls OpenAI.

To run the automated tests, which need no keys and call no API:

```powershell
pytest
```

Each email gets one line, for example:

```
✓ msg_013: Disney+ → Airtable (created)
↺ msg_008: duplicate, already processed
```

| Result | Meaning |
|---|---|
| sent | saved in Airtable |
| needs review | saved in Airtable, but a person should check it (for example, no price in the email) |
| skipped | not a subscription email |
| duplicate | already processed |
| rejected | the email or the LLM reply broke the contract, so nothing was sent |
| failed | OpenAI or Airtable had a problem; the email is tried again on the next run |

The first run with `data/emails.json` should create 11 rows. A second run sends nothing, because every
email is already processed. To start again, delete the rows in Airtable and the `output` folder.

## Failure cases

`python src/failure_demo.py` triggers all six. It adds no rows to Airtable.
The saved output is in [evidence/failure_cases.txt](evidence/failure_cases.txt).

| Case | What happens |
|---|---|
| Required field missing | Email rejected before it reaches the LLM |
| Wrong input type | Email rejected before it reaches the LLM |
| LLM reply is not JSON | Tried once more, then nothing is sent |
| LLM reply is missing a field | Reply rejected, nothing is sent |
| Airtable error | Clear message. Temporary errors are retried up to 3 times |
| Duplicate email | Skipped |

One bad email never stops the others.

### Problems found while building

These problems really happened:

| Problem | How it was found | Result |
|---|---|---|
| The LLM put Netflix and ChatGPT in the category `other` | Checking the LLM replies by hand | Fixed: the prompt now explains each category |
| The LLM put Strava, a fitness app, in `other` | Testing new trial emails | Fixed: the prompt now lets the LLM use general knowledge, for the category only |
| The LLM put Headspace and Uber One in `other` | Testing brands that are not in the data | Not fixed, see Limitations |
| Airtable error 404 on the first connection | The error message named the settings to check | Fixed: `AIRTABLE_BASE_ID` also contained the table ID |

Validation cannot catch a wrong category, because `other` is an allowed value. These mistakes were only found
by comparing the replies with the emails.

The price check was also tested on purpose: a correct price of 13.99 was changed to 15.99, which is not in the
email. Python removed the price and marked the row for review.

## Files

| Path | What it is |
|---|---|
| `agents.md` | Scope, rules and build plan for coding agents |
| `contracts.md` | Full input, LLM and output contracts |
| `data/` | Synthetic emails, valid and invalid |
| `src/integration.py` | Entry point, runs the whole flow |
| `src/input_validation.py` | Checks each email |
| `src/ledger.py` | Remembers processed emails |
| `src/llm_transform.py` | Prompt and OpenAI call |
| `src/output_validation.py` | Checks the LLM reply and applies the Python rules |
| `src/airtable_client.py` | Sends the row to Airtable |
| `src/failure_demo.py` | Triggers the six failure cases |
| `tests/` | Automated tests for both validation files and the full flow (with a fake LLM and Airtable) |
| `pytest.ini` | Tells pytest where the code and tests are |
| `examples/` | A valid input, an invalid input, an LLM reply and an Airtable record |
| `evidence/` | Dashboard screenshot, failure output and run log |
| `presentation/` | Demo slides (PDF to view on GitHub, PowerPoint to download) |
| `output/` | Created when you run the program, not in git: ledger and run log |

Each row stores the ID of its last email in `Last Email ID`, so it can be traced back to its source.

## Dashboard

The dashboard is an Airtable Interface, built in Airtable without code. It shows the total monthly cost of
active subscriptions, the number of rows that need review, and upcoming payments. Its `Days Left` column is a
formula field in Airtable:

```
IF({Next Payment Date}, DATETIME_DIFF({Next Payment Date}, TODAY(), 'days'))
```

## Limitations

- It reads a file of synthetic emails, not a real inbox, and is started by hand.
- The LLM can pick the wrong category for brands it does not recognise well.
- The price check only looks for the number in the email. If the LLM returned 19 as the price and the
  email said "19 December", the check would not notice.
- If an older email fails and is sent on a later run, it can overwrite newer details.
- Only EUR is supported. Other currencies are marked for review and left out of the total.

## Next improvement

Read new emails from Gmail every day, and send a reminder three days before each payment.
