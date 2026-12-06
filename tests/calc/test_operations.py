import pytest

from calculator.operations import (CalcError, add, compute, divide, multiply, percentage, power,
                                   sqrt, subtract)


def test_basic_arithmetic():
    assert add(2, 3) == 5
    assert subtract(2, 3) == -1
    assert multiply(4, 2.5) == 10
    assert divide(9, 3) == 3


def test_division_by_zero_raises_calc_error():
    with pytest.raises(CalcError):
        divide(1, 0)


def test_percentage_is_b_percent_of_a():
    assert percentage(200, 10) == 20
    assert percentage(50, 0) == 0
    assert percentage(80, 12.5) == 10


def test_sqrt_valid():
    assert sqrt(9) == 3


def test_sqrt_negative_raises_calc_error():
    with pytest.raises(CalcError):
        sqrt(-4)


def test_float_precision_add():
    assert add(0.1, 0.2) == 0.3


def test_float_precision_multiply():
    assert multiply(0.1, 3) == 0.3


def test_power_valid():
    assert power(2, 10) == 1024
    assert power(9, 0.5) == 3


@pytest.mark.parametrize("a,b", [(0, -1), (-8, 0.5), (10, 10000)])
def test_power_invalid_raises_calc_error(a, b):
    with pytest.raises(CalcError):
        power(a, b)


def test_compute_unknown_operation():
    with pytest.raises(CalcError):
        compute("nope", 1, 2)
