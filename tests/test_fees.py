from decimal import Decimal

import pytest

from app.fees import calculate_fee


@pytest.mark.parametrize(
    "amount, expected_fee",
    [
        ("10.00", "2.00"),
        ("50.00", "2.00"),
        ("66.67", "2.00"),
        ("100.00", "3.00"),
        ("1000.00", "30.00"),
    ],
)
def test_brief_cases(amount, expected_fee):
    assert calculate_fee(Decimal(amount)) == Decimal(expected_fee)


def test_just_below_and_at_the_minimum_point():
    # 66.66 x 3% = 1.9998 and 66.67 x 3% = 2.0001: both round to 2.00.
    assert calculate_fee(Decimal("66.66")) == Decimal("2.00")
    assert calculate_fee(Decimal("66.67")) == Decimal("2.00")


def test_minimum_fee_is_applied_when_rounded_fee_is_lower():
    # 66.49 x 3% = 1.9947, rounds to 1.99, so the 2.00 minimum must kick in.
    assert calculate_fee(Decimal("66.49")) == Decimal("2.00")


def test_fee_above_minimum_is_not_raised():
    # 66.84 x 3% = 2.0052 rounds to 2.01, which is above the minimum.
    assert calculate_fee(Decimal("66.84")) == Decimal("2.01")


def test_rounds_half_up():
    # 101.50 x 3% = 3.045 exactly. Half up gives 3.05; Python's round() would give 3.04.
    assert calculate_fee(Decimal("101.50")) == Decimal("3.05")


def test_float_raises_type_error():
    with pytest.raises(TypeError):
        calculate_fee(100.0)
