# transfers-service

[![CI](https://github.com/samSignal/transfers-service/actions/workflows/ci.yml/badge.svg)](https://github.com/samSignal/transfers-service/actions/workflows/ci.yml)

First version of a simple money-transfer service (FastAPI + PostgreSQL).

## Quick start

Needs Docker Desktop. In PowerShell, from the project folder:

```
Copy-Item .env.example .env
docker compose up --build
```

Before the second command, open `.env` and replace `change-me` with a password of your own, in both `POSTGRES_PASSWORD` and `DATABASE_URL`. Use only letters and digits so it is safe inside the URL.

When the logs show the API running, open any of these:

- http://127.0.0.1:8000/ (the demo web page)
- http://127.0.0.1:8000/docs (interactive API docs)
- http://127.0.0.1:8000/redoc (read-only API docs)
- http://127.0.0.1:8000/health (service and database check)

Stop with Ctrl+C, then `docker compose down`.

## Web page

With the service running, open http://127.0.0.1:8000/. The page lets you pick a customer and one of their recipients from dropdowns, send a transfer (with a live fee preview) and list, filter and cancel a customer's transfers. It is a small demo client for the API: one HTML file, plain JavaScript and Pico.css. My focus is the backend, so the page is deliberately simple.

## Focus

I focused on backend (a clean, validated API with thorough tests) because it's my strongest area.

## Project structure

- `db/schema.sql` - the brief's `schema.sql` (tables, constraints, indexes).
- `db/seed.sql` - sample data.
- `queries.sql` - the brief's `queries.sql`, kept in the repo root.
- `app/fees.py` - the fixed fee calculation.
- `app/config.py` - settings read from environment variables (`DATABASE_URL`).
- `app/db.py` - opens a database connection for one request.
- `app/models.py` - Pydantic models for requests, responses and errors.
- `app/transfers.py` - the database logic (create, get, cancel, list), as plain functions.
- `app/main.py` - the FastAPI app: thin routes and error handlers.
- `app/static/index.html` - the demo web page, served at `/`.
- `tests/test_fees.py` - fee unit tests. API tests are not written yet.
- `requirements.txt` / `requirements-dev.txt` - pinned dependencies (app / development).
- `docker-compose.yml` - starts the API and the PostgreSQL database.
- `Dockerfile` - builds the API image (non-root user, no dev tools).
- `.dockerignore` - keeps `.env`, `.git`, tests and the venv out of the image.
- `.env.example` - template for the settings in `.env` (fake values only).
- `pyproject.toml` - Ruff (lint and format) and pytest settings.
- `.github/workflows/ci.yml` - the CI workflow.

## Sample data

`db/seed.sql` loads 3 customers, 4 recipients and 10 transfers. They cover all four statuses (PENDING, PAID, FAILED, CANCELLED) and edge cases: the minimum amount 10.00, the maximum 1000.00, the 2.00 minimum fee, half-up rounding (250.50 gives a fee of 7.52) and one customer with no transfers.

## Database design

- **NUMERIC(12,2) for money**, never float, so amounts are exact to the cent.
- **CHECK constraints** make the database reject bad data even if the API has a bug: amount between 10.00 and 1000.00, fee >= 0, total = amount + fee, and status limited to PENDING, PAID, FAILED or CANCELLED.
- **Composite foreign key** on `transfers (recipient_id, customer_id)` proves the recipient belongs to the customer making the transfer.
- **ON DELETE RESTRICT** on every foreign key, so a customer or recipient with transfers cannot be deleted and financial history is kept.

## API design

- **Atomic cancel:** cancelling is one SQL statement, `UPDATE transfers SET status = 'CANCELLED' WHERE id = %s AND status = 'PENDING'`. The status check and the change happen together, so two requests at the same time cannot both cancel the same transfer, and a transfer that has just been paid cannot be cancelled. If no row is updated, a second lookup tells "not found" (404) from "not PENDING" (409).
- **Plain functions:** `app/transfers.py` holds the database logic and raises `NotFound`, `Conflict` or `ValidationFailed`. The routes turn these into 404, 409 and 400.

## Endpoints

| Method | Path | What it does | Success | Errors |
|---|---|---|---|---|
| GET | `/health` | Checks the service and runs `SELECT 1` on the database | 200 | 503 |
| POST | `/transfers` | Creates a PENDING transfer with fee and total | 201 | 400 |
| GET | `/transfers/{id}` | Returns one transfer | 200 | 400, 404 |
| PATCH | `/transfers/{id}/cancel` | Cancels a PENDING transfer | 200 | 400, 404, 409 |
| GET | `/customers/{id}/transfers?status=` | Lists a customer's transfers, newest first | 200 | 400, 404 |
| GET | `/customers` | Extra: lists customers (`id`, `name`) | 200 | none |
| GET | `/customers/{id}/recipients` | Extra: lists that customer's recipients (`id`, `name`) | 200 | 400, 404 |

The last two rows are extras beyond the brief. They are read-only and exist only so the demo web page can show names in dropdowns instead of asking for ids. The page still sends ids to the API.

Interactive docs with examples are at `/docs` when the service is running.

## Error format

Every error uses the same JSON shape. `field` names the bad input, or is `null`.

```json
{"error": "amount: Input should be greater than or equal to 10", "field": "amount"}
```

- **400** - invalid input: bad body, bad id, bad `status`, unknown customer, or a recipient that is not the customer's.
- **404** - the transfer or customer does not exist (or the URL is unknown).
- **409** - the transfer is not PENDING, so it cannot be cancelled.
- **503** - `/health` only: the database cannot be reached.
- **500** - unexpected error. The client only sees `{"error": "internal error", "field": null}`; the details go to the server log.

## Assumptions

- Customers and recipients have a name only (the brief lists no other details).
- USD is the only currency, so there is no currency column.
- Ids are BIGINT identity columns generated by the database.
- No cascading deletes: nothing is removed automatically when a parent row is deleted.
- Query (b) counts only PENDING and PAID transfers, because FAILED and CANCELLED moved no money.
- `GET /customers` returns every customer with no paging, which is fine at demo size.
- Names are not unique, so two customers with the same name would look identical in the demo page's dropdown.
- A customer with no recipients shows "No saved recipients" in the dropdown, which stays enabled but empty.
- No login in v1; in production the customer comes from the authenticated session, and `GET /customers` would not be public.

## Fee calculation fix

The colleague's `calculate_fee` had these bugs. The new `app/fees.py` fixes each one:

- `amount * 0.3` charged 30%. Fixed: `FEE_RATE = Decimal("0.03")`.
- A float rate and float amounts are inexact. Fixed: Decimal only, and a float raises `TypeError`.
- `fee == 2` compared instead of assigning, so the minimum was never applied. Fixed: `max(fee, MINIMUM_FEE)`.
- `round(fee)` rounded to whole dollars. Fixed: `quantize` to cents.
- Python's `round` is half-to-even. Fixed: `ROUND_HALF_UP`.
- No type check. Fixed: a clear `TypeError` for non-Decimal input.

The 10 to 1000 range check is not in `calculate_fee`. It lives in the API.

## How to run the tests

From the project folder, in PowerShell (Python 3.12):

```
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt -r requirements-dev.txt
Copy-Item .env.example .env
docker compose up -d db
python -m pytest
```

- Use `python -m pytest` (not plain `pytest`) so Python can find the `app` package.
- Start the database first (see "Run the database"). The API tests run against the real PostgreSQL on `127.0.0.1` and read `DATABASE_URL` from `.env`. If the database cannot be reached they are skipped with a message, and the fee tests still run.
- Each API test creates its own customer, recipient and transfers, and deletes them afterwards, so the sample data is left untouched.

## Continuous integration

On every push and pull request, GitHub Actions starts a PostgreSQL 16 database, loads `db/schema.sql` and `db/seed.sql`, runs `ruff check .` and `ruff format --check .`, then runs the full pytest suite.

## Run the database

Needs Docker Desktop. In PowerShell, from the project folder:

```
Copy-Item .env.example .env
```

Open `.env` and replace `change-me` with a password of your own (in both `POSTGRES_PASSWORD` and `DATABASE_URL`). `.env` is not committed.

```
docker compose up -d db
docker compose ps
```

Wait until `db` shows `healthy`. On the first start the database runs `db/schema.sql` and then `db/seed.sql`. To run the three queries:

```
Get-Content queries.sql | docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

The schema and sample data load only when the data volume is new. To wipe the database and load them again: `docker compose down -v`, then `docker compose up -d db`.

## What I'd do next

- Add a customer-facing transfer reference (date + random code, e.g. TR-20261209-K7Q2) stored in a unique column, so internal sequential ids aren't exposed.

## Not finished yet

_To be filled in._
