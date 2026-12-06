import pytest

from calculator.validation import ValidationError, parse_request


def test_valid_binary_and_unary():
    assert parse_request({"operation": "add", "a": 1, "b": 2.5}) == ("add", [1, 2.5])
    assert parse_request({"operation": "sqrt", "a": 16}) == ("sqrt", [16])


def test_missing_operand_rejected():
    with pytest.raises(ValidationError):
        parse_request({"operation": "add", "a": 1})


def test_missing_operation_rejected():
    with pytest.raises(ValidationError):
        parse_request({"a": 1, "b": 2})


def test_unknown_operation_rejected():
    with pytest.raises(ValidationError):
        parse_request({"operation": "teleport", "a": 1, "b": 2})


@pytest.mark.parametrize("bad", ["5", "abc", True, None, [1]])
def test_wrong_operand_types_rejected(bad):
    with pytest.raises(ValidationError):
        parse_request({"operation": "add", "a": bad, "b": 1})


@pytest.mark.parametrize("payload", [[], "text", 5, None])
def test_non_object_payload_rejected(payload):
    with pytest.raises(ValidationError):
        parse_request(payload)


def test_nan_and_infinity_rejected():
    with pytest.raises(ValidationError):
        parse_request({"operation": "add", "a": float("nan"), "b": 1})
    with pytest.raises(ValidationError):
        parse_request({"operation": "add", "a": float("inf"), "b": 1})
