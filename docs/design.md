# Design notes

## Session states

```mermaid
stateDiagram-v2
    [*] --> unassigned: user books a session
    unassigned --> assigned: provider assigned (at booking or later)
    assigned --> accepted_by_provider: provider accepts
    accepted_by_provider --> in_progress: user starts (balance at least 5 x rate)
    in_progress --> completed: user or provider ends, or system ends on low balance
    unassigned --> cancelled: user cancels
    assigned --> cancelled: user or provider cancels
    accepted_by_provider --> cancelled: user or provider cancels
    completed --> [*]
    cancelled --> [*]
```

| Action | From | To | Allowed for |
|---|---|---|---|
| assign | unassigned | assigned | the user who booked |
| accept | assigned | accepted_by_provider | the assigned provider |
| start | accepted_by_provider | in_progress | the user who booked |
| end | in_progress | completed | user or provider |
| bill, when the wallet runs out | in_progress | completed | system |
| cancel | unassigned, assigned, accepted_by_provider | cancelled | user or provider |

`completed` and `cancelled` are final states. Any other move returns 400 with the code `invalid_transition`.

The user who books picks the provider, either in the booking request or later with `assign`. A matching service or an admin tool could call the same `assign_session` function instead.

## Data model

```mermaid
erDiagram
    USER ||--o| PROVIDER_PROFILE : "has (providers)"
    USER ||--o| WALLET : "has (users)"
    USER ||--o{ RECHARGE : starts
    USER ||--o{ CONSULTATION_SESSION : books
    USER |o--o{ CONSULTATION_SESSION : provides
    WALLET ||--o{ LEDGER_ENTRY : records
    RECHARGE ||--o| LEDGER_ENTRY : "credited by"
    CONSULTATION_SESSION ||--o{ LEDGER_ENTRY : "charged by"

    USER {
        bigint id PK
        string username UK
        string role "user | provider"
    }
    PROVIDER_PROFILE {
        bigint user_id FK
        decimal rate_per_minute "greater than 0"
    }
    WALLET {
        bigint user_id FK
        decimal balance "never below 0"
    }
    RECHARGE {
        bigint user_id FK
        decimal amount
        string reference UK
        string status "pending | success | failed"
    }
    LEDGER_ENTRY {
        bigint wallet_id FK
        string entry_type "credit | debit"
        decimal amount
        decimal balance_after
        bigint recharge_id FK "unique, credits only"
        bigint session_id FK "debits only"
        int minute "unique per session"
    }
    CONSULTATION_SESSION {
        bigint user_id FK
        bigint provider_id FK
        string status
        decimal rate_per_minute "fixed at start"
        int billed_minutes
        decimal billed_amount
        int talk_time_seconds
        string ended_by "user | provider | system"
        string end_reason "requested | insufficient_balance"
    }
```

Every account with the `user` role gets a wallet when it is created, whether through the API or with `createsuperuser`. Providers have a profile with their rate instead.

## Decisions

### Where the logic lives

Each app has a `services.py` for its business rules: state transitions, balance checks, billing and recharge settlement. Views validate the request and call these functions, so the API, the `bill_active_sessions` command and the tests all use the same code. Plain create and update operations, such as starting a recharge or changing a provider's rate, go through the serializer.

### State transitions

`ALLOWED_TRANSITIONS` in `consultations/models.py` is the single list of legal moves. Every action checks, in this order, that the caller is the right party (403), that the move is allowed from the current state (400), and then the business rules such as the minimum balance or another session already in progress (400).

### Wallet and ledger

Amounts are stored as `Decimal` with two decimal places. The wallet keeps its current balance, and every change to it also writes a ledger entry with the balance after the change, so the balance can be traced back entry by entry. Besides the check in code, a database constraint (`balance >= 0`) makes a negative balance impossible.

### Billing

The provider's rate is copied to the session when it starts, so changing the rate later doesn't affect a running session. Starting needs at least five minutes of balance at that rate.

Minute n is the time between (n-1) and n minutes after the start. Each billing run charges the full minutes that have passed and haven't been charged yet, with one ledger entry per minute. After that, if the balance is less than one minute's rate, the system ends the session immediately and saves `ended_by=system`, `end_reason=insufficient_balance`, the talk time and the billed minutes.

When the user or provider ends the session, the minute in progress is charged as well, so 2 minutes 30 seconds is billed as 3 minutes. Usually the last billing run has already checked that the wallet can pay for that minute. If billing hasn't run for a while, the wallet may not cover every minute that has started. In that case it is charged as many minutes as the balance allows, never more, and the session is recorded as ended by the system for insufficient balance, whether a billing run or an end request found it. Talk time is then longer than the billed time. Running billing every few seconds keeps that rare.

### Duplicate requests

Billing uses `billed_minutes` as a cursor, so a second call for the same minute finds nothing left to charge. The ledger also has a unique constraint on (session, minute) as a safety net.

A recharge is credited only when it moves from `pending` to `success`. A repeated callback with the same result returns the same response and changes nothing, and a callback that contradicts the final status returns 409. The ledger entry has a one-to-one link to the recharge, so the database rejects a second credit.

### Concurrency

Billing, ending and starting lock the session row (`SELECT ... FOR UPDATE`) and then the wallet row. Recharges lock the recharge row and then the wallet. Parallel requests for the same session or recharge therefore run one after another, and because the locks are always taken in the same order they can't deadlock.

Starting a session locks the user's wallet before checking for another session in progress, so two starts for the same user can't both succeed. A partial unique index on `user` where `status = 'in_progress'` backs this up.

`tests/test_concurrency.py` runs these cases in parallel threads on PostgreSQL. If the row locks are removed, all three tests fail. SQLite has no row locks, so with SQLite every transaction starts with `BEGIN IMMEDIATE`, which allows only one writer at a time.

The billing command handles each session separately. If one session fails, it logs the error and moves on to the next.

### Configuration and the payment callback

`SECRET_KEY` and `PAYMENT_WEBHOOK_SECRET` have defaults only when `DEBUG` is on. Without `DEBUG`, the app refuses to start until both are set.

The callback endpoint has no user authentication, like a real gateway webhook, so it verifies an HMAC-SHA256 signature of the raw body with the shared secret. Otherwise anyone could mark their own recharge as paid.

### Testing time

Billing depends on the clock, so the tests freeze and move time with `time-machine` instead of sleeping.

## What I would add next

- Run `bill_active_sessions` from a scheduler such as Celery beat every few seconds.
- Limit providers to one session in progress at a time, with the same partial unique index used for users and a lock on the provider profile at start. The assignment only asks for this limit on users.
- Credit provider earnings and handle refunds through the same ledger.
- Expire recharges that stay pending, and check the amount sent by the gateway.
- Rate-limit the registration and login endpoints.
