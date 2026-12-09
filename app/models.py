from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_serializer

# strict=True: only real JSON integers are accepted (not "5" and not true).
PositiveId = Annotated[int, Field(gt=0, strict=True)]


class TransferCreate(BaseModel):
    """Body of POST /transfers."""

    # extra="forbid": a misspelt or unexpected field is an error, not silently ignored.
    model_config = ConfigDict(extra="forbid")

    customer_id: PositiveId = Field(alias="customerId")
    recipient_id: PositiveId = Field(alias="recipientId")
    amount: Decimal = Field(ge=Decimal("10.00"), le=Decimal("1000.00"), decimal_places=2)


class TransferOut(BaseModel):
    """A transfer as returned to the client (camelCase, money as strings)."""

    # populate_by_name: database rows use snake_case keys, the client sees camelCase aliases.
    model_config = ConfigDict(populate_by_name=True)

    id: int
    customer_id: int = Field(alias="customerId")
    recipient_id: int = Field(alias="recipientId")
    amount: Decimal
    fee: Decimal
    total: Decimal
    status: Literal["PENDING", "PAID", "FAILED", "CANCELLED"]
    created_at: datetime = Field(alias="createdAt")

    @field_serializer("amount", "fee", "total")
    def money_as_string(self, value: Decimal) -> str:
        # A string like "12.00" can never be turned into a float by the client's JSON parser.
        return f"{value:.2f}"


class CustomerOut(BaseModel):
    """A customer as shown in the demo page's dropdown."""

    id: int
    name: str


class RecipientOut(BaseModel):
    """A recipient as shown in the demo page's dropdown."""

    id: int
    name: str


class ErrorOut(BaseModel):
    """The one error shape used by every error response."""

    error: str
    field: str | None = None
