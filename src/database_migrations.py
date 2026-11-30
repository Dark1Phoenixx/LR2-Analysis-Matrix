"""Ordered, repeatable migrations for an empty or existing MongoDB database."""

import argparse

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING

from src.database import LABELS, MatrixStore, open_database, utc_now
from src.processing_module import process

VERSION = 2


def migrate(database, target=VERSION):
    if target not in (1, 2):
        raise ValueError("Версия миграции должна быть 1 или 2")
    registered = database.schema_migrations.find_one({"_id": "matrix"})
    current = registered["version"] if registered else 0
    if current > VERSION:
        raise RuntimeError("Версия базы новее версии приложения")
    if target < current:
        raise RuntimeError("Обратная миграция не поддерживается")
    if current < 1:
        for collection in ("dimensions", "labels", "runs"):
            if collection not in database.list_collection_names():
                database.create_collection(collection)
        database.dimensions.create_index(
            [("rows", ASCENDING), ("columns", ASCENDING)],
            unique=True,
        )
        database.runs.create_index("dimension_id")
        for code, name in LABELS.items():
            database.labels.update_one({"_id": code}, {"$set": {"name": name}}, upsert=True)
        database.schema_migrations.update_one(
            {"_id": "matrix"},
            {"$set": {"version": 1}},
            upsert=True,
        )
    if target == 2 and current < 2:
        database.runs.update_many(
            {"positive_count": {"$exists": True}, "result": {"$exists": False}},
            [
                {"$set": {"result": {"positive_count": "$positive_count"}}},
                {"$unset": "positive_count"},
            ],
        )
        database.runs.update_many(
            {"label_ids": {"$exists": False}},
            {"$set": {"label_ids": []}},
        )
        database.runs.create_index([("created_at", DESCENDING), ("_id", DESCENDING)])
        database.runs.create_index([("result.positive_count", DESCENDING), ("_id", DESCENDING)])
        database.runs.create_index("label_ids")
        database.schema_migrations.update_one({"_id": "matrix"}, {"$set": {"version": 2}})
    return target


def seed(database):
    store = MatrixStore(database)
    examples = [
        ("Минимальная матрица", 1, 1, ["control"]),
        ("Прямоугольный пример", 2, 3, ["study", "control"]),
        ("Смена знака в столбце", 5, 1, ["control"]),
        ("Квадратная матрица", 3, 3, ["study"]),
        ("Прямоугольная матрица", 4, 6, ["experiment"]),
        ("Матрица 8 на 8", 8, 8, ["experiment", "study"]),
    ]
    added = 0
    for code, (title, rows, columns, labels) in enumerate(examples, 1):
        identifier = ObjectId(f"{code:024x}")
        result = database.runs.update_one(
            {"_id": identifier},
            {
                "$setOnInsert": {
                    "title": title,
                    "dimension_id": store.dimension(rows, columns),
                    "label_ids": labels,
                    "created_at": utc_now(),
                    "result": {"positive_count": process(rows, columns)["positive_count"]},
                }
            },
            upsert=True,
        )
        added += result.upserted_id is not None
    return added


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", type=int, choices=(1, 2), default=VERSION)
    parser.add_argument("--seed", action="store_true")
    arguments = parser.parse_args()
    if arguments.seed and arguments.target != VERSION:
        parser.error("--seed требует схему версии 2")
    database = open_database()
    try:
        print(f"Схема {database.name}: v{migrate(database, arguments.target)}")
        if arguments.seed:
            print(f"Добавлено демонстрационных расчётов: {seed(database)}")
    finally:
        database.client.close()


if __name__ == "__main__":
    main()
