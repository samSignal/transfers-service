from decimal import ROUND_HALF_UP, Decimal

FEE_RATE = Decimal("0.03")
MINIMUM_FEE = Decimal("2.00")
CENT = Decimal("0.01")


def calculate_fee(amount: Decimal) -> Decimal:
    """Return the fee: 3% of amount, rounded to cents (half up), but at least 2.00."""
    # The 10 to 1000 range check belongs to the API, not here.
    if not isinstance(amount, Decimal):
        raise TypeError("amount must be a Decimal (floats are not allowed for money)")
    fee = (amount * FEE_RATE).quantize(CENT, rounding=ROUND_HALF_UP)
    return max(fee, MINIMUM_FEE)
