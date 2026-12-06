"""Request validation: turns an untrusted JSON payload into (operation, operands)."""
import math

from .operations import OPERATIONS, arity

OPERAND_KEYS = ("a", "b")


class ValidationError(ValueError):
    """The request is malformed (maps to HTTP 400)."""


def parse_request(payload):
    if not isinstance(payload, dict):
        raise ValidationError("JSON body must be an object")
    op = payload.get("operation")
    if not isinstance(op, str) or op not in OPERATIONS:
        raise ValidationError(f"Unknown or missing operation: {op!r}")
    operands = []
    for key in OPERAND_KEYS[: arity(op)]:
        if key not in payload:
            raise ValidationError(f"Missing operand '{key}'")
        operands.append(_number(payload[key], key))
    return op, operands


def _number(value, key):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(f"Operand '{key}' must be a number")
    if not math.isfinite(value):
        raise ValidationError(f"Operand '{key}' must be finite")
    return value
