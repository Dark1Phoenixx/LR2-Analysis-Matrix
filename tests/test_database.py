"""Exercise PyMongo and Flask against an isolated database on a real MongoDB server."""

import os
import unittest
from uuid import uuid4

if os.getenv("MONGO_TEST_URI"):
    from pymongo import MongoClient
    from pymongo.errors import DuplicateKeyError, OperationFailure

    from src.database import MatrixStore, utc_now
    from src.database_migrations import migrate, seed
    from src.database_web import create_app


@unittest.skipUnless(os.getenv("MONGO_TEST_URI"), "MONGO_TEST_URI is required")
class DatabaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mongo = MongoClient(
            os.environ["MONGO_TEST_URI"], serverSelectionTimeoutMS=5000, tz_aware=True
        )
        cls.addClassCleanup(cls.mongo.close)
        cls.mongo.admin.command("ping")

    def setUp(self):
        self.db = self.mongo[f"matrix_test_{uuid4().hex}"]
        self.addCleanup(self.mongo.drop_database, self.db.name)
        self.payload = {
            "title": "Матрица 2 × 3",
            "rows": 2,
            "columns": 3,
            "labels": ["study", "control"],
        }

    def api(self):
        migrate(self.db)
        return create_app(self.db).test_client()

    def test_seed_and_read(self):
        client = self.api()
        self.assertEqual(seed(self.db), 6)
        self.assertEqual(seed(self.db), 0)
        history = client.get("/api/runs").json
        self.assertEqual(len(history), 6)
        results = {(r["rows"], r["columns"]): r["positive_count"] for r in history}
        self.assertEqual([results[(1, 1)], results[(2, 3)], results[(5, 1)]], [0, 5, 3])

    def test_create_read_replace_delete(self):
        client = self.api()
        created = client.post("/api/runs", json=self.payload)
        self.assertEqual(created.status_code, 201)
        location = created.headers["Location"]
        self.assertEqual(created.json["positive_count"], 5)
        self.assertEqual(client.get(location).json, created.json)
        updated = client.put(location, json={**self.payload, "rows": 5, "columns": 1})
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json["positive_count"], 3)
        self.assertEqual(updated.json["created_at"], created.json["created_at"])
        self.assertEqual(self.db.runs.count_documents({}), 1)
        self.assertEqual(client.delete(location).status_code, 204)
        self.assertEqual(client.get(location).status_code, 404)
        self.assertEqual(client.delete(location).status_code, 404)

    def test_dimensions_unique_and_reused(self):
        client = self.api()
        for _ in range(2):
            self.assertEqual(client.post("/api/runs", json=self.payload).status_code, 201)
        self.assertEqual(self.db.dimensions.count_documents({}), 1)
        self.assertEqual(len(self.db.runs.distinct("dimension_id")), 1)
        with self.assertRaises(DuplicateKeyError):
            self.db.dimensions.insert_one({"rows": 2, "columns": 3})

    def test_invalid_inputs_do_not_write(self):
        client = self.api()
        for change in (
            {"rows": True},
            {"rows": 0},
            {"rows": 201},
            {"columns": 2.5},
            {"title": " "},
            {"labels": ["unknown"]},
            {"labels": "study"},
        ):
            with self.subTest(change=change):
                response = client.post("/api/runs", json={**self.payload, **change})
                self.assertEqual(response.status_code, 400)
        self.assertEqual(client.post("/api/runs", json=[]).status_code, 400)
        self.assertEqual(client.post("/api/runs", data="text").status_code, 415)
        self.assertEqual(client.get("/api/runs?sort=invalid").status_code, 400)
        self.assertEqual(client.get("/api/runs?rows=abc").status_code, 400)
        self.assertEqual(client.get("/api/runs/bad-id").status_code, 404)
        self.assertEqual(self.db.runs.count_documents({}), 0)

    def test_filter_and_sort(self):
        client = self.api()
        seed(self.db)
        history = client.get("/api/runs?label=control&sort=count").json
        self.assertEqual([record["positive_count"] for record in history], [5, 3, 0])
        self.assertEqual(len(client.get("/api/runs?rows=2&columns=3&label=control").json), 1)
        self.assertEqual(client.get("/api/runs?rows=2&label=experiment").json, [])

    def test_statistics_and_empty_selection(self):
        client = self.api()
        seed(self.db)
        stats = client.get("/api/statistics?label=control").json
        self.assertEqual(
            [stats[key] for key in ("runs", "elements", "positive", "share")], [3, 12, 8, 66.67]
        )
        self.assertEqual(stats["mean_positive"], 2.67)
        self.assertEqual(len(stats["groups"]), 3)
        empty = client.get("/api/statistics?rows=200").json
        self.assertEqual((empty["runs"], empty["share"], empty["groups"]), (0, None, []))

    def test_preview_and_grid_limit(self):
        client = self.api()
        saved = client.post("/api/runs", json=self.payload)
        path = saved.headers["Location"] + "/preview"
        result = client.get(path).json
        self.assertEqual([len(row) for row in result["cells"]], [3, 3])
        self.assertFalse(result["cells"][0][0]["positive"])
        self.assertEqual(sum(cell["positive"] for row in result["cells"] for cell in row), 5)
        large = client.post("/api/runs", json={**self.payload, "rows": 200, "columns": 200})
        self.assertEqual(large.status_code, 201)
        result = client.get(large.headers["Location"] + "/preview").json
        self.assertTrue(result["clipped"])
        self.assertEqual([len(row) for row in result["cells"]], [12] * 12)

    def test_record_persists_between_apps(self):
        created = self.api().post("/api/runs", json=self.payload)
        second_client = self.api()
        self.assertEqual(second_client.get(created.headers["Location"]).json, created.json)

    def test_migrate_existing_data_twice(self):
        self.assertEqual(migrate(self.db, 1), 1)
        dimension_id = MatrixStore(self.db).dimension(2, 3)
        key = self.db.runs.insert_one(
            {
                "dimension_id": dimension_id,
                "title": "Версия 1",
                "positive_count": 5,
                "created_at": utc_now(),
            }
        ).inserted_id
        self.assertEqual(migrate(self.db), 3)
        self.assertEqual(migrate(self.db), 3)
        result = self.db.runs.find_one({"_id": key})
        self.assertEqual(result["result"], {"positive_count": 5})
        self.assertEqual(result["label_ids"], [])
        self.assertNotIn("positive_count", result)
        self.assertIn("label_ids_1", self.db.runs.index_information())
        self.assertEqual(self.api().get(f"/api/runs/{key}").status_code, 200)

    def test_v3_schema_blocks_malformed_documents(self):
        self.assertEqual(migrate(self.db, 2), 2)
        bad = self.db.dimensions.insert_one({"rows": "2", "columns": 3}).inserted_id
        with self.assertRaisesRegex(RuntimeError, "dimensions"):
            migrate(self.db)
        self.assertEqual(self.db.schema_migrations.find_one({"_id": "matrix"})["version"], 2)
        self.db.dimensions.delete_one({"_id": bad})
        self.assertEqual(migrate(self.db), 3)
        with self.assertRaises(OperationFailure) as error:
            self.db.dimensions.insert_one({"rows": "2", "columns": 3})
        self.assertEqual(error.exception.code, 121)
        with self.assertRaises(OperationFailure) as error:
            self.db.runs.insert_one({"title": "Без результата"})
        self.assertEqual(error.exception.code, 121)

    def test_estimate_and_validation_size(self):
        client = self.api()
        seed(self.db)
        response = client.get("/api/estimate?label=control&target_rows=4&target_columns=1")
        self.assertEqual(response.status_code, 200)
        result = response.json
        self.assertEqual(result["distinct_sizes"], 3)
        self.assertEqual(result["positive_estimate"], 2.67)
        self.assertEqual(result["validation_size"], 6)
        self.assertEqual(result["validation_absolute_error"], 1.25)
        self.assertFalse(result["extrapolation"])
        self.assertIsNone(client.get("/api/estimate?rows=2&target_rows=4&target_columns=1").json)
        self.assertTrue(
            client.get("/api/estimate?label=control&target_rows=9&target_columns=1").json[
                "extrapolation"
            ]
        )
        self.assertEqual(
            client.get("/api/estimate?target_rows=0&target_columns=1").status_code, 400
        )

    def test_missing_update_does_not_add_dimensions(self):
        client = self.api()
        for identifier in ("invalid", "abcabcabcabcabcabcabcabc"):
            self.assertEqual(
                client.put(f"/api/runs/{identifier}", json=self.payload).status_code, 404
            )
        self.assertEqual(self.db.dimensions.count_documents({}), 0)

    def test_openapi_and_swagger(self):
        client = self.api()
        spec = client.get("/openapi.json")
        self.addCleanup(spec.close)
        self.assertEqual(spec.status_code, 200)
        self.assertEqual(
            set(spec.json["paths"]["/api/runs/{identifier}"]), {"get", "put", "delete"}
        )
        self.assertEqual(client.get("/swagger/").status_code, 200)
        self.assertEqual(client.get("/").status_code, 200)
