# transfers-service

[![CI](https://github.com/samSignal/transfers-service/actions/workflows/ci.yml/badge.svg)](https://github.com/samSignal/transfers-service/actions/workflows/ci.yml)

First version of a money-transfer service: customers send USD to their saved recipients. FastAPI + PostgreSQL, with a small demo web page.

## Quick start

Needs Docker Desktop. In PowerShell, from the project folder:

```
Copy-Item .env.example .env
docker compose up --build
```

Before the second command, open `.env` and replace `change-me` with a password of your own, in both `POSTGRES_PASSWORD` and `DATABASE_URL`. Use only letters and digits so it is safe inside the URL. `.env` is not committed.

On the first start the database loads `db/schema.sql` and then `db/seed.sql` (3 customers, 4 recipients, 10 transfers). When the logs show the API running, open:

- http://127.0.0.1:8000/ (demo web page)
- http://127.0.0.1:8000/docs (interactive API docs)
- http://127.0.0.1:8000/redoc (read-only API docs)
- http://127.0.0.1:8000/health (service and database check)

Stop with Ctrl+C, then `docker compose down`. To go back to clean seed data, run `docker compose down -v` (this deletes the database volume), then `docker compose up --build` again.

To run the three queries in `queries.sql` against the running database (in a second PowerShell window):

```
Get-Content queries.sql | docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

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
- The API tests run against the real PostgreSQL on `127.0.0.1` and read `DATABASE_URL` from `.env`. If the database cannot be reached they are skipped with a message; the fee tests still run.
- Each API test creates its own customer, recipient and transfers and deletes them afterwards, so the sample data is left untouched.
- **CI:** on every push and pull request, GitHub Actions starts PostgreSQL 16, loads the schema and seed data, runs `ruff check .` and `ruff format --check .`, then the full pytest suite.

## Focus and why

I focused on **backend**: a clean, validated API with thorough tests, because it is my strongest area. I added a small web page (one HTML file, plain JavaScript, Pico.css) so the API can be demoed: pick a customer and recipient, send a transfer with a live fee preview, then list, filter and cancel transfers. The page is deliberately simple.

## Project structure

- `db/schema.sql`, `db/seed.sql` - tables, constraints, indexes and sample data.
- `queries.sql` - the three queries from the brief (repo root).
- `app/` - the API: `main.py` (routes, error handlers), `transfers.py` (database logic), `fees.py`, `models.py`, `db.py`, `config.py`; `static/index.html` is the demo page.
- `tests/` - `test_fees.py` and `test_api.py`, with shared setup in `conftest.py`.
- `Dockerfile`, `docker-compose.yml`, `.env.example` - run it anywhere.
- `.github/workflows/ci.yml` - the CI workflow.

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

The last two rows are extras beyond the brief. They are read-only and exist only so the demo page can show names in dropdowns; the page still sends ids to the API. Money is returned as strings such as `"12.00"`.

### Error format

Every error uses the same JSON shape. `field` names the bad input, or is `null`.

```json
{"error": "amount: Input should be greater than or equal to 10", "field": "amount"}
```

- **400** - invalid input: bad body, bad id, bad `status`, unknown customer, or a recipient that is not the customer's.
- **404** - the transfer or customer in the URL does not exist (or the URL is unknown).
- **409** - the transfer is not PENDING, so it cannot be cancelled.
- **503** - `/health` only: the database cannot be reached.
- **500** - unexpected error. The client only sees `{"error": "internal error", "field": null}`; the details go to the server log.

## Database design

Files: `db/schema.sql`, `db/seed.sql` and `queries.sql` (in the repo root).

- **NUMERIC(12,2) for money**, never float, so amounts are exact to the cent.
- **CHECK constraints** make the database reject bad data even if the API has a bug: amount between 10.00 and 1000.00, fee >= 0, total = amount + fee, and status limited to PENDING, PAID, FAILED or CANCELLED.
- **Composite foreign key** on `transfers (recipient_id, customer_id)` proves the recipient belongs to the customer making the transfer.
- **ON DELETE RESTRICT** on every foreign key, so a customer or recipient with transfers cannot be deleted and financial history is kept.
- **Indexes** match the queries: a partial index on PENDING transfers by `created_at` (query a), an index on `created_at` (query b) and one on `(customer_id, created_at DESC)` (query c and the customer's transfer list).
- **Sample data** covers all four statuses and edge cases: the minimum amount 10.00, the maximum 1000.00, the 2.00 minimum fee, half-up rounding (250.50 gives a fee of 7.52) and one customer with no transfers.

## Fee calculation fix

The colleague's `calculate_fee` had these bugs. `app/fees.py` fixes each one:

- `amount * 0.3` charged 30%. Fixed: `FEE_RATE = Decimal("0.03")`.
- A float rate and float amounts are inexact. Fixed: Decimal only, and a float raises `TypeError`.
- `fee == 2` compared instead of assigning, so the minimum was never applied. Fixed: `max(fee, MINIMUM_FEE)`.
- `round(fee)` rounded to whole dollars. Fixed: `quantize` to cents.
- Python's `round` is half-to-even. Fixed: `ROUND_HALF_UP`.
- No type check. Fixed: a clear `TypeError` for non-Decimal input.

The 10 to 1000 range check is not in `calculate_fee`. It lives in the API (and in the database CHECK).

## Key decisions

- **Atomic cancel:** cancelling is one SQL statement, `UPDATE transfers SET status = 'CANCELLED' WHERE id = %s AND status = 'PENDING' RETURNING *`. The status check and the change happen together, so two requests at the same time cannot both cancel the same transfer, and a transfer that has just been paid cannot be cancelled. If no row is updated, a second lookup tells "not found" (404) from "not PENDING" (409).
- **Decimal in Python, NUMERIC in SQL:** money never touches a float, and the API returns it as strings.
- **Ownership checked twice:** the API looks up the recipient with `WHERE id = %s AND customer_id = %s`, and the composite foreign key makes the database refuse a mismatch even if the API has a bug.
- **400 vs 404:** an unknown customer or recipient inside the request body of `POST /transfers` is a 400, because the input is invalid. An unknown id in the URL (`/transfers/{id}`, `/customers/{id}/...`) is a 404, because the thing you asked for is missing. A recipient that is missing and one that belongs to someone else give the same message, so the API does not reveal other customers' recipients.
- **One error shape** for every failure, with no stack traces or database details.
- **Plain SQL, no ORM:** `app/transfers.py` holds the database logic as plain functions with parameterised queries (`%s`). The routes in `app/main.py` stay thin.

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

## What I'd do next

- **Idempotency-Key** on `POST /transfers`, so a retry after a dropped mobile connection cannot create a second transfer.
- A customer-facing **transfer reference** (date + random code, e.g. TR-20261209-K7Q2) stored in a unique column, so internal sequential ids aren't exposed.
- **Authentication**, so the customer comes from the session instead of the request.
- **Pagination** for the transfer and customer lists.
- A **connection pool** instead of one connection per request.
- **mypy and test coverage** in CI.

## Not finished

- Nothing moves a PENDING transfer to PAID or FAILED. The API only creates and cancels; those statuses exist in the data and the database rules, but there is no payment step.
- No authentication, no pagination, no idempotency and no connection pool (see above).
- mypy, coverage and pre-commit are not set up. CI runs ruff and pytest only.
- The web page has one automated test (it is served and hidden from `/docs`). Its JavaScript is not tested automatically.

## Time spent

About 5 hours.
