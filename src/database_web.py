"""Flask API and web interface for the continuing matrix project."""

import math
from pathlib import Path

from flask import Flask, abort, jsonify, render_template, request, send_file
from flask_swagger_ui import get_swaggerui_blueprint
from pymongo.errors import PyMongoError
from werkzeug.exceptions import HTTPException

from src.database import SORTS, MatrixStore, open_database
from src.database_analysis import analyze, estimate_positive
from src.database_migrations import VERSION
from src.input_module import validate_request
from src.processing_module import process

MAX_DIMENSION = 200
HISTORY_LIMIT = 200
FILTER_FIELDS = ("rows", "columns")


def validated_data(payload, labels):
    checked = validate_request({"protocol_version": 1, "payload": payload})["payload"]
    if any(checked[key] > MAX_DIMENSION for key in FILTER_FIELDS):
        raise ValueError(f"Размеры должны быть от 1 до {MAX_DIMENSION}")
    title = payload.get("title")
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 80:
        raise ValueError("Укажите название длиной от 1 до 80 символов")
    selected = payload.get("labels", [])
    if not isinstance(selected, list) or any(
        not isinstance(code, str) or code not in labels for code in selected
    ):
        raise ValueError("Выберите метки из справочника")
    return {**checked, "title": title.strip(), "labels": list(dict.fromkeys(selected))}


def create_app(database=None):
    if database is None:
        database = open_database()
    version = database.schema_migrations.find_one({"_id": "matrix"})
    if version is None or version["version"] != VERSION:
        raise RuntimeError("Сначала выполните python -m src.database_migrations")
    store = MatrixStore(database)
    app = Flask(__name__)
    app.config.update(MAX_CONTENT_LENGTH=16384, TRUSTED_HOSTS=["127.0.0.1", "localhost"])
    app.json.ensure_ascii = False
    app.register_blueprint(
        get_swaggerui_blueprint(
            "/swagger",
            "/openapi.json",
            config={"app_name": "Анализ матрицы"},
        )
    )

    def labels():
        return {doc["_id"]: doc["name"] for doc in database.labels.find().sort("_id")}

    def filters():
        result = {}
        for field in FILTER_FIELDS:
            raw = request.args.get(field, "")
            if raw:
                value = int(raw)
                if not 1 <= value <= MAX_DIMENSION:
                    raise ValueError(f"Фильтр размера должен быть от 1 до {MAX_DIMENSION}")
                result[field] = value
        label = request.args.get("label", "")
        if label and label not in labels():
            raise ValueError("Неизвестная метка")
        sort = request.args.get("sort", "new")
        if sort not in SORTS:
            raise ValueError("Неизвестный порядок сортировки")
        return {**result, "label": label, "sort": sort}

    def write_data():
        data = validated_data(request.get_json(), labels())
        count = process(data["rows"], data["columns"])["positive_count"]
        return data, count

    def get_run(identifier):
        record = store.get(identifier)
        if record is None:
            abort(404, "Расчёт не найден")
        return record

    @app.errorhandler(ValueError)
    def invalid(error):
        return jsonify(error=str(error)), 400

    @app.errorhandler(HTTPException)
    def http_error(error):
        return jsonify(error=error.description), error.code

    @app.errorhandler(PyMongoError)
    def database_error(error):
        app.logger.error("MongoDB: %s", type(error).__name__)
        return jsonify(error="Хранилище временно недоступно"), 503

    @app.get("/")
    def index():
        return render_template("matrix.html")

    @app.get("/openapi.json")
    def schema():
        return send_file(Path(app.static_folder) / "openapi.json", mimetype="application/json")

    @app.get("/api/labels")
    def list_labels():
        return jsonify(labels())

    @app.get("/api/runs")
    def list_runs():
        return jsonify(store.list(filters(), limit=HISTORY_LIMIT))

    @app.post("/api/runs")
    def add_run():
        data, count = write_data()
        record = store.save(data, count)
        return jsonify(record), 201, {"Location": f"/api/runs/{record['id']}"}

    @app.get("/api/runs/<identifier>")
    def read_run(identifier):
        return jsonify(get_run(identifier))

    @app.put("/api/runs/<identifier>")
    def update_run(identifier):
        data, count = write_data()
        record = store.save(data, count, identifier)
        if record is None:
            abort(404, "Расчёт не найден")
        return jsonify(record)

    @app.delete("/api/runs/<identifier>")
    def delete_run(identifier):
        if not store.delete(identifier):
            abort(404, "Расчёт не найден")
        return "", 204

    @app.get("/api/runs/<identifier>/preview")
    def preview(identifier):
        record = get_run(identifier)
        rows, columns = (min(record[field], 12) for field in FILTER_FIELDS)
        values = [[math.sin(i + j / 2) for j in range(columns)] for i in range(rows)]
        return jsonify(
            record=record,
            clipped=rows < record["rows"] or columns < record["columns"],
            cells=[
                [{"value": round(value, 4), "positive": value > 0} for value in row]
                for row in values
            ],
        )

    @app.get("/api/statistics")
    def statistics():
        return jsonify(analyze(store.list(filters())))

    @app.get("/api/estimate")
    def estimate():
        target = {}
        for field in FILTER_FIELDS:
            try:
                value = int(request.args.get(f"target_{field}", ""))
            except ValueError:
                value = 0
            if not 1 <= value <= MAX_DIMENSION:
                raise ValueError(f"Размеры для оценки должны быть от 1 до {MAX_DIMENSION}")
            target[field] = value
        return jsonify(estimate_positive(store.list(filters()), **target))

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5000)
