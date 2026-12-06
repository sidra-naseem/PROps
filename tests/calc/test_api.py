import pytest

from calculator.app import create_app


@pytest.fixture
def client(tmp_path):
    return create_app(tmp_path / "api.db").test_client()


def calc(client, **body):
    return client.post("/api/calculate", json=body)


def test_calculate_success(client):
    r = calc(client, operation="add", a=2, b=3)
    assert r.status_code == 200
    assert r.get_json()["result"] == 5


def test_api_float_precision(client):
    assert calc(client, operation="add", a=0.1, b=0.2).get_json()["result"] == 0.3


def test_api_percentage(client):
    assert calc(client, operation="percentage", a=200, b=10).get_json()["result"] == 20


def test_api_power(client):
    assert calc(client, operation="power", a=2, b=8).get_json()["result"] == 256


def test_api_division_by_zero_is_422(client):
    r = calc(client, operation="divide", a=1, b=0)
    assert r.status_code == 422
    assert "zero" in r.get_json()["error"].lower()


def test_api_negative_sqrt_is_422(client):
    assert calc(client, operation="sqrt", a=-1).status_code == 422


def test_api_unknown_operation_is_400(client):
    assert calc(client, operation="teleport", a=1, b=2).status_code == 400


def test_api_missing_operand_is_400(client):
    assert calc(client, operation="add", a=1).status_code == 400


@pytest.mark.parametrize("bad", ["5", "abc", True, None, [1]])
def test_api_wrong_type_is_400(client, bad):
    assert calc(client, operation="add", a=bad, b=1).status_code == 400


def test_api_malformed_json_is_400_json(client):
    r = client.post("/api/calculate", data="{not json", content_type="application/json")
    assert r.status_code == 400
    assert "error" in r.get_json()


def test_api_missing_body_is_400(client):
    assert client.post("/api/calculate").status_code == 400


def test_api_non_object_json_is_400(client):
    assert client.post("/api/calculate", json=[1, 2]).status_code == 400


def test_unknown_route_and_method_return_json_errors(client):
    r = client.get("/api/nope")
    assert r.status_code == 404 and "error" in r.get_json()
    r = client.get("/api/calculate")
    assert r.status_code == 405 and "error" in r.get_json()


def test_history_records_each_calculation_once(client):
    calc(client, operation="add", a=1, b=2)
    rows = client.get("/api/history").get_json()["history"]
    assert len(rows) == 1


def test_history_two_calculations_two_rows(client):
    calc(client, operation="add", a=1, b=2)
    calc(client, operation="multiply", a=3, b=4)
    rows = client.get("/api/history").get_json()["history"]
    assert [r["operation"] for r in rows] == ["multiply", "add"]


def test_failed_calculations_are_not_recorded(client):
    calc(client, operation="divide", a=1, b=0)
    calc(client, operation="add", a="x", b=1)
    assert client.get("/api/history").get_json()["history"] == []


def test_history_limit_validation_and_clear(client):
    assert client.get("/api/history?limit=abc").status_code == 400
    assert client.get("/api/history?limit=0").status_code == 400
    calc(client, operation="add", a=1, b=2)
    assert client.delete("/api/history").status_code == 200
    assert client.get("/api/history").get_json()["history"] == []


def test_database_failure_does_not_break_calculation(tmp_path):
    client = create_app(tmp_path / "missing_dir" / "x.db").test_client()
    r = calc(client, operation="add", a=1, b=2)
    assert r.status_code == 200
    assert r.get_json()["result"] == 3
    assert r.get_json()["history_saved"] is False
    h = client.get("/api/history")
    assert h.status_code == 503 and "error" in h.get_json()


def test_index_page_and_operations_list(client):
    assert client.get("/").status_code == 200
    names = [o["name"] for o in client.get("/api/operations").get_json()["operations"]]
    assert {"add", "subtract", "multiply", "divide", "percentage", "sqrt", "power"} <= set(names)
