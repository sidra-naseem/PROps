"""Pure calculator operations (no Flask, no I/O)."""
import inspect
import math

PRECISION = 10


class CalcError(ValueError):
    """A mathematically invalid request (maps to HTTP 422)."""


def _r(x):
    if isinstance(x, float) and not math.isfinite(x):
        raise CalcError("Result is out of range")
    return round(x, PRECISION)


def add(a, b):
    return _r(a + b)


def subtract(a, b):
    return _r(a - b)


def multiply(a, b):
    return _r(a * b)


def divide(a, b):
    if b == 0:
        raise CalcError("Division by zero is not allowed")
    return _r(a / b)


def percentage(a, b):
    """Return b percent of a."""
    return _r(a * b / 100)


def sqrt(a):
    if a < 0:
        raise CalcError("Cannot take the square root of a negative number")
    return _r(math.sqrt(a))


def power(a, b):
    try:
        return _r(math.pow(a, b))
    except (ValueError, OverflowError) as exc:
        raise CalcError(f"Invalid power operation: {exc}") from exc


OPERATIONS = {
    "add": add,
    "subtract": subtract,
    "multiply": multiply,
    "divide": divide,
    "percentage": percentage,
    "sqrt": sqrt,
    "power": power,
}


def arity(op):
    return len(inspect.signature(OPERATIONS[op]).parameters)


def compute(op, *operands):
    if op not in OPERATIONS:
        raise CalcError(f"Unknown operation '{op}'")
    try:
        return OPERATIONS[op](*operands)
    except OverflowError as exc:
        raise CalcError("Result is out of range") from exc
