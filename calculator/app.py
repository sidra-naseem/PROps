"""Flask app: REST API + minimal web page."""
import logging
import os
from pathlib import Path

from flask import Flask, jsonify, render_template, request
from werkzeug.exceptions import HTTPException

from . import history
from .operations import OPERATIONS, CalcError, arity, compute
from .validation import ValidationError, parse_request

log = logging.getLogger("calculator")


def _error(message, status):
    return jsonify({"error": message}), status


def _record(app, op, operands, result):
    try:
        history.add_record(app.config["DB_PATH"], op, operands, result)
        return True
    except history.HistoryError:
        log.exception("Could not save history")
        return False


def create_app(db_path=None):
    app = Flask(__name__)
    default_db = Path(__file__).resolve().parent.parent / "data" / "calculator.db"
    chosen = db_path or os.environ.get("CALC_DB")
    if not chosen:
        default_db.parent.mkdir(exist_ok=True)
    app.config["DB_PATH"] = str(chosen or default_db)

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/api/operations")
    def operations():
        return jsonify({"operations": [{"name": n, "operands": arity(n)} for n in OPERATIONS]})

    @app.post("/api/calculate")
    def calculate():
        payload = request.get_json(silent=True)
        if payload is None:
            return _error("Malformed or missing JSON body", 400)
        try:
            op, operands = parse_request(payload)
            result = compute(op, *operands)
        except ValidationError as exc:
            return _error(str(exc), 400)
        except CalcError as exc:
            return _error(str(exc), 422)
        saved = _record(app, op, operands, result)
        return jsonify({"operation": op, "operands": operands, "result": result, "history_saved": saved})

    @app.get("/api/history")
    def get_history():
        try:
            limit = int(request.args.get("limit", 50))
        except ValueError:
            return _error("'limit' must be an integer", 400)
        if not 1 <= limit <= 500:
            return _error("'limit' must be between 1 and 500", 400)
        try:
            rows = history.list_records(app.config["DB_PATH"], limit)
        except history.HistoryError as exc:
            return _error(str(exc), 503)
        return jsonify({"history": rows})

    @app.delete("/api/history")
    def delete_history():
        try:
            history.clear_records(app.config["DB_PATH"])
        except history.HistoryError as exc:
            return _error(str(exc), 503)
        return jsonify({"cleared": True})

    @app.errorhandler(HTTPException)
    def http_error(exc):
        return _error(exc.description, exc.code)

    @app.errorhandler(Exception)
    def unexpected(exc):
        log.exception("Unhandled error")
        return _error("Internal server error", 500)

    return app
