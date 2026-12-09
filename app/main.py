import logging
import pathlib
from typing import Annotated, Any

import psycopg
from fastapi import Body, FastAPI, HTTPException, Path, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import transfers
from app.db import get_connection
from app.models import CustomerOut, ErrorOut, RecipientOut, TransferCreate, TransferOut

logger = logging.getLogger(__name__)

app = FastAPI(
    title="Transfers Service",
    version="0.1.0",
    description="Send USD to saved recipients. Fee: 3% of the amount, minimum 2.00. "
    'Money values are strings such as "12.00". All errors look like '
    '{"error": "...", "field": "..."}.',
)

# ---------- Examples shown in /docs ----------

EXAMPLE_TRANSFER = {
    "id": 11,
    "customerId": 1,
    "recipientId": 1,
    "amount": "100.00",
    "fee": "3.00",
    "total": "103.00",
    "status": "PENDING",
    "createdAt": "2026-12-09T08:30:00Z",
}

# One id type for every path parameter: a whole number greater than 0.
PositiveId = Annotated[int, Path(gt=0, examples=[1])]


def success_doc(description: str, example: Any) -> dict[str, Any]:
    return {"description": description, "content": {"application/json": {"example": example}}}


def error_doc(description: str, message: str, field: str | None = None) -> dict[str, Any]:
    example = {"error": message, "field": field}
    return {
        "model": ErrorOut,
        "description": description,
        "content": {"application/json": {"example": example}},
    }


BAD_ID_DOC = error_doc(
    "Id is not a positive whole number",
    "transfer_id: Input should be greater than 0",
    "transfer_id",
)
EXAMPLE_CANCELLED = {**EXAMPLE_TRANSFER, "status": "CANCELLED"}


# ---------- Routes (thin: open a connection, call app/transfers.py) ----------


@app.get("/", include_in_schema=False)  # the demo web page; not part of the API docs
def home() -> FileResponse:
    return FileResponse(pathlib.Path(__file__).parent / "static" / "index.html")


@app.get(
    "/health",
    summary="Check the service and its database",
    responses={
        200: success_doc("Service and database are up", {"status": "ok"}),
        503: error_doc("Database cannot be reached", "database unavailable"),
    },
)
def health() -> dict[str, str]:
    try:
        with get_connection() as conn:
            conn.execute("SELECT 1")
    except psycopg.Error as error:
        logger.error("Health check failed, database unreachable: %s", error)
        raise HTTPException(status_code=503, detail="database unavailable") from error
    return {"status": "ok"}


@app.post(
    "/transfers",
    status_code=201,
    response_model=TransferOut,
    summary="Create a transfer",
    responses={
        201: success_doc("Transfer saved as PENDING, with fee and total", EXAMPLE_TRANSFER),
        400: error_doc(
            "Invalid input (bad amount, unknown customer, recipient not theirs)",
            "amount: Input should be greater than or equal to 10",
            "amount",
        ),
    },
)
def create_transfer(
    body: Annotated[
        TransferCreate,
        Body(examples=[{"customerId": 1, "recipientId": 1, "amount": "100.00"}]),
    ],
) -> dict[str, Any]:
    with get_connection() as conn:
        return transfers.create_transfer(conn, body.customer_id, body.recipient_id, body.amount)


@app.get(
    "/transfers/{transfer_id}",
    response_model=TransferOut,
    summary="Get one transfer",
    responses={
        200: success_doc("The transfer", EXAMPLE_TRANSFER),
        400: BAD_ID_DOC,
        404: error_doc("No transfer with this id", "Transfer not found"),
    },
)
def get_transfer(transfer_id: PositiveId) -> dict[str, Any]:
    with get_connection() as conn:
        transfer = transfers.get_transfer(conn, transfer_id)
    if transfer is None:
        raise transfers.NotFound("Transfer not found")
    return transfer


@app.patch(
    "/transfers/{transfer_id}/cancel",
    response_model=TransferOut,
    summary="Cancel a PENDING transfer",
    responses={
        200: success_doc("The transfer, now CANCELLED", EXAMPLE_CANCELLED),
        400: BAD_ID_DOC,
        404: error_doc("No transfer with this id", "Transfer not found"),
        409: error_doc("Transfer is not PENDING", "Only PENDING transfers can be cancelled"),
    },
)
def cancel_transfer(transfer_id: PositiveId) -> dict[str, Any]:
    with get_connection() as conn:
        return transfers.cancel_transfer(conn, transfer_id)


# Extras beyond the brief: read-only lists that feed the demo page's dropdowns.
@app.get(
    "/customers",
    response_model=list[CustomerOut],
    summary="List customers (id and name)",
    responses={200: success_doc("All customers, by name", [{"id": 1, "name": "Tendai Sample"}])},
)
def list_customers() -> list[dict[str, Any]]:
    with get_connection() as conn:
        return transfers.list_customers(conn)


@app.get(
    "/customers/{customer_id}/recipients",
    response_model=list[RecipientOut],
    summary="List a customer's saved recipients (id and name)",
    responses={
        200: success_doc("The customer's recipients, by name", [{"id": 1, "name": "Chipo Demo"}]),
        400: error_doc(
            "Id is not a positive whole number",
            "customer_id: Input should be greater than 0",
            "customer_id",
        ),
        404: error_doc("No customer with this id", "Customer not found"),
    },
)
def list_customer_recipients(customer_id: PositiveId) -> list[dict[str, Any]]:
    with get_connection() as conn:
        return transfers.list_recipients(conn, customer_id)


@app.get(
    "/customers/{customer_id}/transfers",
    response_model=list[TransferOut],
    summary="List a customer's transfers, newest first",
    responses={
        200: success_doc("Transfers, newest first (empty list if none)", [EXAMPLE_TRANSFER]),
        400: error_doc(
            "Bad id or bad status filter",
            "Status must be one of: PENDING, PAID, FAILED, CANCELLED",
            "status",
        ),
        404: error_doc("No customer with this id", "Customer not found"),
    },
)
def list_customer_transfers(
    customer_id: PositiveId,
    status: Annotated[
        str | None,
        Query(
            description="Only this status: PENDING, PAID, FAILED or CANCELLED",
            examples=["PENDING"],
        ),
    ] = None,
) -> list[dict[str, Any]]:
    with get_connection() as conn:
        return transfers.list_customer_transfers(conn, customer_id, status)


# ---------- Error handlers: every error leaves as {"error": ..., "field": ...} ----------


def error_response(status_code: int, message: str, field: str | None = None) -> JSONResponse:
    body = ErrorOut(error=message, field=field)
    return JSONResponse(status_code=status_code, content=body.model_dump())


@app.exception_handler(RequestValidationError)
async def handle_invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
    """FastAPI says 422 for bad input; this API says 400 and names the first bad field."""
    first = exc.errors()[0]
    location = first["loc"]  # for example ("body", "amount") or ("path", "transfer_id")
    if first["type"] == "json_invalid":
        return error_response(400, "Request body is not valid JSON")
    if location == ("body",):
        return error_response(400, "Request body is required")
    field = str(location[1]) if len(location) > 1 else None
    message = f"{field}: {first['msg']}" if field else first["msg"]
    return error_response(400, message, field)


@app.exception_handler(transfers.NotFound)
async def handle_not_found(request: Request, exc: transfers.NotFound) -> JSONResponse:
    return error_response(404, str(exc))


@app.exception_handler(transfers.Conflict)
async def handle_conflict(request: Request, exc: transfers.Conflict) -> JSONResponse:
    return error_response(409, str(exc))


@app.exception_handler(transfers.ValidationFailed)
async def handle_validation_failed(
    request: Request, exc: transfers.ValidationFailed
) -> JSONResponse:
    return error_response(400, str(exc), exc.field)


@app.exception_handler(StarletteHTTPException)
async def handle_http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """Covers 503 from /health, plus unknown URLs (404) and wrong methods (405)."""
    return error_response(exc.status_code, str(exc.detail))


@app.exception_handler(Exception)
async def handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
    # The details go to the server log only; the client never sees a stack trace.
    logger.error("Unexpected error on %s %s", request.method, request.url.path, exc_info=exc)
    return error_response(500, "internal error")
