# Slaw Budget

A private household budget. Slaw Budget is a focused fork of `family-app`:
it keeps the budget, bank import, SimpleFIN sync, and merchant rule engine,
and drops the family, calendar, food, mortgage, and vacation features.

- **iOS app** (`ios/`): SwiftUI, iOS 16+, iPhone. One screen for the month,
  with sheets for transactions, bills, income, accounts, imports, and rules.
- **Server** (`server/`): FastAPI + SQLite. One budget per household, bearer
  tokens, atomic saves on disk.
- **SimpleFIN Bridge**: pulls bank transactions into the ledger and re-runs
  merchant rules on every import.

## What is in the app

| Area | What it does |
| --- | --- |
| Budget | Monthly budget per category, pace, safe-to-spend, projected leftover |
| Transactions | Add, edit, delete, filter by month and category |
| Merchant rules | Match merchant text, pick a category, re-sort every existing match |
| Bills | Recurring or one-time, paid state, due-date rollover |
| Income | Expected and received amounts per month |
| Accounts | Manual balances; SimpleFIN imports still land in the ledger |
| Imports | CSV and XLSX column mapping with duplicate detection |
| Settings | Names, server URL, join code, SimpleFIN connect/sync/disconnect |

Out of scope on purpose: marriage and household boards, chores, notes,
calendar feeds, trips, packing lists, food logging, mortgage and home value,
and Gemini prompts. The server routes and iOS screens for those are gone.

## Merchant rules

A rule matches text inside the merchant or description. Rules are scoped to
one budget, run on every import, and can reclassify transactions that already
exist. Longer patterns win; flow and kind keep rules from crossing directions.

1. Open a transaction and tap **Always categorize "Merchant"**.
2. Choose the type and category. The editor previews how many existing
   transactions match.
3. Save. The server re-runs classification for the new rule and for the old
   pattern if you renamed it.

API:

```bash
# How many rows would this rule touch?
curl -H "Authorization: Bearer $TOKEN" \
  "https://budget.example.com/v1/transaction-rules/preview?pattern=acme%20hardware&flow_direction=outflow&kind=expense"

# Create the rule. All 50 matching rows are re-sorted immediately.
curl -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"pattern":"acme hardware","kind":"expense","flow_direction":"outflow","category_id":"<id>"}' \
  https://budget.example.com/v1/transaction-rules

# Change a rule's category or pattern; every match is re-sorted again.
curl -X PATCH -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"category_id":"<id>"}' \
  https://budget.example.com/v1/transaction-rules/<rule-id>
```

Expense rules only sort money out; income rules only sort money in. A
`transfer` rule keeps card payments and account moves out of spending.

## Run the server

Docker:

```bash
docker compose up -d --build
```

The API listens on `127.0.0.1:8000` behind Caddy. Create a budget with
`POST /v1/families` and keep the returned token.

Systemd:

```bash
sudo mkdir -p /opt/slaw-budget /var/lib/slaw-budget /home/ubuntu/.config/slaw-budget
sudo cp -a server /opt/slaw-budget/server
sudo cp deploy/slaw-budget.service /etc/systemd/system/
cd /opt/slaw-budget/server
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
sudo systemctl enable --now slaw-budget caddy
```

### Environment

| Variable | Purpose |
| --- | --- |
| `DB_PATH` | SQLite file. Defaults to `server/data/slaw-budget.db` |
| `PORT` | Uvicorn port. Defaults to `8000` |
| `SLAW_BUDGET_SECRETS` | Compose env file path (defaults to `/home/ubuntu/.config/slaw-budget/secrets.env`) |
| `SIMPLEFIN_ENCRYPTION_KEY` | Fernet key for SimpleFIN Access URLs. Generate once and keep a backup |
| `JOIN_CODE_TTL_HOURS` | Join code lifetime (default 24) |
| `SESSION_DAYS` | Bearer token lifetime (default 400) |

`SIMPLEFIN_ENCRYPTION_KEY` is the only required secret for bank sync. Do not
put it in the iOS app.

## Run the iOS app

```bash
cd ios
xcodegen generate
open SlawBudget.xcodeproj
```

Bundle id: `com.colemcclintock.slawbudget`. Sign with a personal team, then
set the server URL on the first screen. The default server is a placeholder;
use the host you deployed.

Unsigned IPA builds run in GitHub Actions (`.github/workflows/ios-ipa.yml`)
and upload `SlawBudget-unsigned.ipa`.

## Tests

```bash
cd server
python3 -m pip install -r requirements.txt -r requirements-dev.txt
python3 -m pytest -q
```

Coverage includes auth, budget math, imports, category reassignment, rule
precedence, rule flow, and bulk reclassification of existing transactions.

## Repository layout

```
ios/            SwiftUI app and XcodeGen project
server/app/     FastAPI routes, SQLite schema, classifier, SimpleFIN
server/tests/   pytest suite
deploy/         systemd unit and Caddyfile
docs/           SimpleFIN source notes
```

## License

Private household project. No warranty.
