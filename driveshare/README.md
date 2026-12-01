# DriveShare

A peer-to-peer car rental platform, modeled on Turo. Owners list their cars for short-term rental, and renters search, watch, book, and pay for them. The project demonstrates six classic design patterns working together in a small full-stack app.

## Features

- **Accounts:** register with email and password, plus three security questions
- **Password recovery:** reset a forgotten password by answering all three questions
- **Listings (owners):** create and manage cars with model, year, mileage, pickup location, price, and an availability window
- **Search (renters):** filter by location, dates, max price, seats, features, and transmission
- **Watchlist:** get alerted when a watched car's price drops to your target or your dates become available
- **Booking:** reserve a car for a time range; overlapping bookings for the same car are rejected
- **Payment:** simulated payment that moves balances and notifies both parties
- **Messaging and notifications:** renter-owner messages and in-app alerts

## Design Patterns

| Pattern | Where | Purpose |
|---|---|---|
| Singleton | `patterns/session.py` | One shared `SessionManager` for secure sessions |
| Builder | `patterns/builder.py` | Build car listings with optional attributes and validation |
| Observer | `patterns/observer.py` | Alert renters when a watched car meets their criteria |
| Mediator | `patterns/mediator.py`, frontend event bus | Decouple UI components |
| Proxy | `patterns/payment_proxy.py` | Validate and audit payments before the real processor runs |
| Chain of Responsibility | `patterns/recovery.py` | Verify three security answers in sequence |

## Tech Stack

- **Backend:** Python, FastAPI, Pydantic
- **Frontend:** single-page React app (loaded via CDN) in `templates/index.html`
- **Storage:** in-memory (data resets when the server restarts)

## Project Structure

```
.
├── main.py              # FastAPI app and routes
├── models.py            # Domain models and request schemas
├── security.py          # Hashing and answer normalization helpers
├── store.py             # In-memory data store and seed data
├── patterns/
│   ├── builder.py
│   ├── mediator.py
│   ├── observer.py
│   ├── payment_proxy.py
│   ├── recovery.py
│   └── session.py
└── templates/
    └── index.html       # React frontend
```

## Getting Started

**Requirements:** Python 3.10+ and an internet connection (the frontend loads React and Babel from a CDN).

```bash
pip install fastapi uvicorn pydantic
uvicorn main:app --port 8000
```

Open http://localhost:8000.

> Because data lives in memory, avoid `--reload` and `--workers` while testing. Reloading wipes registered users and sessions, and multiple workers would each hold separate data.

## Demo Accounts

| Email | Password | Role in seed data |
|---|---|---|
| `owner@driveshare.test` | `password123` | Owns two listed cars |
| `renter@driveshare.test` | `password123` | Has a $600 balance |

Security answers for recovery testing:

- owner: `milo`, `detroit`, `toyota`
- renter: `luna`, `chicago`, `honda`

## API Overview

| Area | Endpoints |
|---|---|
| Auth | `POST /auth/register`, `POST /auth/login`, `POST /auth/logout`, `GET /auth/session` |
| Recovery | `GET /auth/recovery-questions`, `POST /auth/recover-password` |
| Cars | `POST /cars`, `GET /cars`, `PATCH /cars/{id}`, `GET /cars/search` |
| Watchlist | `POST /watchlist` |
| Bookings | `POST /bookings`, `GET /bookings` |
| Payment | `POST /payments` |
| Messages | `POST /messages`, `GET /messages` |
| Notifications | `GET /notifications`, `POST /notifications/read` |
| UI | `GET /dashboard` |

Interactive API docs are available at http://localhost:8000/docs.

## Security Notes

- Passwords and security answers are stored as PBKDF2 hashes, never in plain text
- Sessions use unguessable tokens in HTTP-only cookies and expire after 12 hours
- Password recovery locks after 5 failed attempts in 15 minutes
- A successful password reset signs the user out of all sessions
- Payments are simulated; no real payment system is involved
