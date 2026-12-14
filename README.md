# Wallet Session Billing

A Django REST API for paid one-to-one consultations. Users top up a prepaid wallet, book a session with a provider and are charged per minute while the session runs. If the wallet can't pay for the next minute, the session ends automatically.

Stack: Python 3.11, Django 5.2, Django REST Framework, Simple JWT, PostgreSQL (SQLite for local development) and pytest.

The state diagram, the ER diagram and notes on the main design decisions are in [docs/design.md](docs/design.md).

## Getting started

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env
python manage.py migrate
python manage.py runserver
```

The API runs at http://127.0.0.1:8000/api/ and Swagger UI at http://127.0.0.1:8000/api/docs/.

SQLite is used unless `DATABASE_URL` is set. To use PostgreSQL, create a database and add its URL to `.env`:

```
DATABASE_URL=postgres://postgres:postgres@localhost:5432/wallet_billing
```

Settings are read from the environment or from `.env`:

| Variable | Default | Notes |
|---|---|---|
| `DEBUG` | `false` | `.env.example` turns it on for local development |
| `SECRET_KEY` | none | Required unless `DEBUG` is on |
| `PAYMENT_WEBHOOK_SECRET` | none | Key for signing payment callbacks. Required unless `DEBUG` is on |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1` | Comma-separated |
| `DATABASE_URL` | empty (SQLite) | |
| `LOG_LEVEL` | `INFO` | |

## Running the tests

With the `.env` from the setup step in place:

```bash
pytest
```

The six scenarios from the assignment are in `tests/test_required_scenarios.py`:

| Scenario | Test |
|---|---|
| Insufficient balance | `test_user_with_less_than_five_minutes_of_balance_cannot_start` |
| Happy path | `test_happy_path_bills_two_minutes_and_debits_the_wallet` |
| Balance runs out | `test_session_ends_automatically_when_balance_cannot_cover_next_minute` |
| Invalid state transition | `test_ending_a_session_before_it_starts_returns_400` |
| Duplicate recharge callback | `test_duplicate_success_callback_credits_the_wallet_once` |
| Duplicate billing | `test_billing_the_same_minute_twice_charges_once` |

The other test files cover the state machine, permissions, billing edge cases, recharges and authentication. `tests/test_concurrency.py` sends parallel requests to check the row locking, so it only runs on PostgreSQL:

```bash
DATABASE_URL=postgres://postgres:postgres@localhost:5432/wallet_billing pytest
```

Linting uses ruff (`ruff check .` and `ruff format --check .`). The GitHub Actions workflow runs ruff and the full test suite against PostgreSQL on every push.

## How billing works

- When a session starts, the provider's current rate is saved on the session and stays fixed. Starting requires a balance of at least five minutes at that rate.
- `POST /api/sessions/{id}/bill/` charges every full minute since the start that hasn't been charged yet. Each minute is its own ledger entry, so calling it again for the same minute charges nothing.
- If the balance left after billing is less than one minute's rate, the system ends the session with `ended_by=system` and `end_reason=insufficient_balance`. The wallet is never charged more than it holds.
- When the user or provider ends the session, the minute in progress is charged too, so a session of 2 minutes 30 seconds costs 3 minutes. If the wallet can't pay for every started minute at that point, the session is recorded as ended by the system for insufficient balance.
- `python manage.py bill_active_sessions` bills all sessions in progress once, and `--interval 10` repeats it every 10 seconds. In production this would run from a scheduler such as cron or Celery beat.

## API

Every endpoint except registration, login and the payment callback needs an `Authorization: Bearer <access token>` header.

| Method | Path | Caller | Purpose |
|---|---|---|---|
| POST | `/api/auth/register/` | anyone | Create a user or provider account |
| POST | `/api/auth/token/` | anyone | Get an access and refresh token |
| POST | `/api/auth/token/refresh/` | anyone | Get a new access token |
| GET | `/api/auth/me/` | any account | Current account |
| GET | `/api/providers/` | any account | Providers and their per-minute rates |
| GET, PATCH | `/api/providers/me/` | provider | View or change own rate |
| GET | `/api/wallet/` | user | Current balance |
| GET | `/api/wallet/ledger/` | user | Credits and per-minute charges |
| GET, POST | `/api/wallet/recharges/` | user | List recharges or start one |
| POST | `/api/payments/callback/` | payment gateway | Settle a recharge (signed) |
| GET | `/api/sessions/` | any account | Sessions the caller is part of |
| POST | `/api/sessions/` | user | Book a session, optionally with `provider_id` |
| GET | `/api/sessions/{id}/` | participant | Session details |
| POST | `/api/sessions/{id}/assign/` | user | Assign a provider |
| POST | `/api/sessions/{id}/accept/` | provider | Accept the session |
| POST | `/api/sessions/{id}/start/` | user | Start the session |
| POST | `/api/sessions/{id}/bill/` | participant | Charge the minutes used so far |
| POST | `/api/sessions/{id}/end/` | participant | End the session and charge the final minute |
| POST | `/api/sessions/{id}/cancel/` | participant | Cancel before the session starts |

Field validation errors list the problems per field. All other errors have the same shape, for example `{"detail": "Cannot end a session that is accepted by provider.", "code": "invalid_transition"}`. The codes for business rules are:

| Code | Status | Meaning |
|---|---|---|
| `invalid_transition` | 400 | Action not allowed in the current state |
| `insufficient_balance` | 400 | Balance is below five minutes at the provider's rate |
| `active_session_exists` | 400 | The user already has a session in progress |
| `session_not_active` | 400 | Billing a session that isn't in progress |
| `action_not_allowed` | 403 | The caller isn't the right party for this action |
| `recharge_already_settled` | 409 | The callback contradicts the recharge's final status |

### Payment callback

The mock gateway confirms a recharge by posting:

```json
{"reference": "rch_...", "status": "success"}
```

`status` is `success` or `failed`. The `X-Signature` header must contain the hex HMAC-SHA256 of the raw request body, using `PAYMENT_WEBHOOK_SECRET` as the key.

## Example with curl

Run these in bash (Git Bash works on Windows) with the server started as described above.

```bash
BASE=http://127.0.0.1:8000/api
WEBHOOK_SECRET=local-webhook-secret   # PAYMENT_WEBHOOK_SECRET from .env
JSON="Content-Type: application/json"
field() { python -c "import json, sys; print(json.load(sys.stdin)['$1'])"; }

# Register a user and a provider who charges 50 per minute
curl -s -X POST $BASE/auth/register/ -H "$JSON" \
  -d '{"username": "asha", "password": "Cons-ult-2026!", "role": "user"}'
PROVIDER_ID=$(curl -s -X POST $BASE/auth/register/ -H "$JSON" \
  -d '{"username": "dr_mehta", "password": "Cons-ult-2026!", "role": "provider", "rate_per_minute": "50.00"}' | field id)

# Log in as both
USER_TOKEN=$(curl -s -X POST $BASE/auth/token/ -H "$JSON" \
  -d '{"username": "asha", "password": "Cons-ult-2026!"}' | field access)
PROVIDER_TOKEN=$(curl -s -X POST $BASE/auth/token/ -H "$JSON" \
  -d '{"username": "dr_mehta", "password": "Cons-ult-2026!"}' | field access)
AS_USER="Authorization: Bearer $USER_TOKEN"
AS_PROVIDER="Authorization: Bearer $PROVIDER_TOKEN"

# Recharge 500 and confirm it with a signed callback
REFERENCE=$(curl -s -X POST $BASE/wallet/recharges/ -H "$AS_USER" -H "$JSON" \
  -d '{"amount": "500.00"}' | field reference)
BODY="{\"reference\": \"$REFERENCE\", \"status\": \"success\"}"
SIGNATURE=$(printf '%s' "$BODY" | openssl dgst -sha256 -hmac "$WEBHOOK_SECRET" | awk '{print $NF}')
curl -s -X POST $BASE/payments/callback/ -H "$JSON" -H "X-Signature: $SIGNATURE" -d "$BODY"
curl -s $BASE/wallet/ -H "$AS_USER"

# Book, accept and start a session
SESSION_ID=$(curl -s -X POST $BASE/sessions/ -H "$AS_USER" -H "$JSON" \
  -d "{\"provider_id\": $PROVIDER_ID}" | field id)
curl -s -X POST $BASE/sessions/$SESSION_ID/accept/ -H "$AS_PROVIDER"
curl -s -X POST $BASE/sessions/$SESSION_ID/start/ -H "$AS_USER"

# A minute or two later: bill, end and look at the ledger
curl -s -X POST $BASE/sessions/$SESSION_ID/bill/ -H "$AS_USER"
curl -s -X POST $BASE/sessions/$SESSION_ID/end/ -H "$AS_USER"
curl -s $BASE/wallet/ledger/ -H "$AS_USER"
```

## Project layout

```
config/          settings and URL routing
common/          shared API error handling
accounts/        user model with roles, provider rates, registration and login
wallets/         wallet, ledger, recharges and the payment callback
consultations/   session state machine, billing and the billing command
tests/           pytest suite
docs/            design notes and diagrams
```

## AI usage

As the assignment allows, an AI coding assistant was used during development.
