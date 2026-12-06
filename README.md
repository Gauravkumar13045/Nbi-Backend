# NBI Bank Backend

Backend API for the NBI Bank application.

## Tech Stack

- Python
- Flask
- PostgreSQL
- SQLAlchemy
- Neon
- JWT Authentication
- OTP Verification

## Project Structure

```text
nbi-backend/
├── app.py
├── models/
├── routes/
├── services/
├── requirements.txt
└── .env
```

## Transaction analytics

The authenticated `GET /api/transactions/analytics` endpoint returns income,
expense, net cash flow, trend buckets, and an expense category breakdown.
Select `period=30d`, `period=90d`, or `period=12m`. Internal transfers between
accounts owned by the same user are excluded; categories are inferred from
transaction descriptions and may be reported as `Other`.

## Demo cards

The authenticated `/api/cards` endpoints list and create demo cards and freeze
or unfreeze them. Cards are linked to active accounts, and the database stores
only the last four digits; no PAN or CVV is issued. These demo cards cannot
make real payments.

## Mobile recharge plans

The authenticated `GET /api/mobile-recharge/plans` endpoint returns current
prepaid plans from the NxtBytes Plans API. Pass `operator` (`airtel`, `jio`,
`vi` or `bsnl`) and an optional `circle` query parameter. Configure
`NXTBYTES_API_KEY` in the backend environment before starting the Flask app;
the key must never be added to the frontend.

The authenticated `POST /api/mobile-recharge/pay` endpoint verifies a signed,
short-lived plan quote and the user's transaction PIN, then records a simulated
debit in the account, transactions, and `mobile_recharges` tables. This is a
local application simulation only: it does not submit a recharge to a telecom
operator. A production recharge requires a separate provider integration.