"""MongoDB persistence for the matrix analysis application."""

import os
from datetime import datetime, timezone

from bson import ObjectId
from pymongo import MongoClient, ReturnDocument
from pymongo.errors import DuplicateKeyError

LABELS = {
    "study": "Учебный расчёт",
    "control": "Контрольный пример",
    "experiment": "Эксперимент",
}
SORTS = {
    "new": [("created_at", -1), ("_id", -1)],
    "old": [("created_at", 1), ("_id", 1)],
    "count": [("result.positive_count", -1), ("_id", -1)],
}


def open_database():
    client = MongoClient(
        os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017"),
        serverSelectionTimeoutMS=3000,
        tz_aware=True,
    )
    return client[os.getenv("MONGO_DB", "matrix_lab")]


def utc_now():
    now = datetime.now(timezone.utc)
    return now.replace(microsecond=now.microsecond // 1000 * 1000)


class MatrixStore:
    def __init__(self, database):
        self.database = database

    def dimension(self, rows, columns):
        key = {"rows": rows, "columns": columns}
        try:
            document = self.database.dimensions.find_one_and_update(
                key,
                {"$setOnInsert": key},
                upsert=True,
                return_document=ReturnDocument.AFTER,
            )
        except DuplicateKeyError:
            document = self.database.dimensions.find_one(key)
            if document is None:
                raise
        return document["_id"]

    def pack(self, document, dimension):
        return {
            "id": str(document["_id"]),
            "title": document["title"],
            "rows": dimension["rows"],
            "columns": dimension["columns"],
            "positive_count": document["result"]["positive_count"],
            "labels": document["label_ids"],
            "created_at": document["created_at"].isoformat(),
        }

    def query(self, filters):
        query = {}
        if filters.get("label"):
            query["label_ids"] = filters["label"]
        dimension_filter = {key: filters[key] for key in ("rows", "columns") if filters.get(key)}
        if dimension_filter:
            query["dimension_id"] = {
                "$in": list(self.database.dimensions.distinct("_id", dimension_filter)),
            }
        return query

    def list(self, filters, limit=None):
        cursor = self.database.runs.find(self.query(filters)).sort(
            SORTS[filters["sort"]],
        )
        if limit is not None:
            cursor = cursor.limit(limit)
        documents = list(cursor)
        ids = {document["dimension_id"] for document in documents}
        dimensions = {
            document["_id"]: document
            for document in self.database.dimensions.find({"_id": {"$in": list(ids)}})
        }
        return [self.pack(doc, dimensions[doc["dimension_id"]]) for doc in documents]

    def get(self, identifier):
        if not ObjectId.is_valid(identifier):
            return None
        document = self.database.runs.find_one({"_id": ObjectId(identifier)})
        if document is None:
            return None
        dimension = self.database.dimensions.find_one({"_id": document["dimension_id"]})
        return self.pack(document, dimension)

    def save(self, data, positive_count, identifier=None):
        if identifier is not None:
            if not ObjectId.is_valid(identifier):
                return None
            key = {"_id": ObjectId(identifier)}
            if self.database.runs.find_one(key, {"_id": 1}) is None:
                return None
        document = {
            "title": data["title"],
            "dimension_id": self.dimension(data["rows"], data["columns"]),
            "label_ids": data["labels"],
            "result": {"positive_count": positive_count},
        }
        if identifier is None:
            document["created_at"] = utc_now()
            document["_id"] = self.database.runs.insert_one(document).inserted_id
            return self.pack(document, data)
        result = self.database.runs.find_one_and_update(
            key,
            {"$set": document},
            return_document=ReturnDocument.AFTER,
        )
        return None if result is None else self.pack(result, data)

    def delete(self, identifier):
        return ObjectId.is_valid(identifier) and (
            self.database.runs.delete_one({"_id": ObjectId(identifier)}).deleted_count == 1
        )
