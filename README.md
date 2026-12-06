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
nbi-backend/
├── app.py
├── models/
├── routes/
├── requirements.txt
├── .env
└── .gitignore