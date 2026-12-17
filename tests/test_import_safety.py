import copy
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch


arcpy_stub = MagicMock()
pyodbc_stub = types.ModuleType("pyodbc")
pyodbc_stub.Error = type("OdbcError", (Exception,), {})
pyodbc_stub.connect = MagicMock()
config_stub = types.ModuleType("config")
config_stub.SDE_CONNECTION = "test.sde"
config_stub.SQL_CONNECTIONS_BY_SDE = {"test.sde": "test"}
config_stub.CHELKOT_SQL_SERVER = "test-server"
config_stub.CHELKOT_SQL_DATABASE = "test-db"
config_stub.CHELKOT_SQL_TABLE = "dbo.test"
config_stub.CHELKOT_DB_USER = "test"
config_stub.CHELKOT_DB_PASSWORD = "test"


def load_module(name):
    path = Path(__file__).resolve().parent.parent / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"_import_safety_{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


with patch.dict(sys.modules, {"arcpy": arcpy_stub, "pyodbc": pyodbc_stub, "config": config_stub}):
    database_updater = load_module("database_updater")
    database_writer = load_module("database_writer")
    with patch.dict(sys.modules, {"database_updater": database_updater}):
        parcel_writer = load_module("parcel_writer")


class FakeConnection:
    def __init__(self, data, fail_on=None):
        self.data = data
        self.pending = copy.deepcopy(data)
        self.fail_on = fail_on
        self.committed = False
        self.rolled_back = False

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        self.data.clear()
        self.data.update(self.pending)
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def close(self):
        pass


class FakeCursor:
    def __init__(self, connection):
        self.connection = connection
        self.result = []

    def execute(self, sql, params):
        if self.connection.fail_on and self.connection.fail_on in sql:
            raise RuntimeError("simulated SQL failure")
        db = self.connection.pending
        if sql.startswith("SELECT id_teina,"):
            self.result = [
                (r["id_teina"], r["real_version"], r["version"])
                for r in db["tracking"]
                if (r["id_hesder"], r["k_sug_mapa"]) == params
            ]
        elif sql.startswith("SELECT COUNT(*)"):
            table = sql.split(" FROM ")[1].split()[0]
            self.result = [(sum(
                (r["id_hesder"], r["k_sug_mapa"], r["id_teina"], r["version"]) == params
                for r in db[table]
            ),)]
        elif sql.startswith("SELECT ISNULL"):
            table = sql.split(" FROM ")[1].split()[0]
            values = [
                r["version"] for r in db[table]
                if (r["id_hesder"], r["k_sug_mapa"]) == params and r["version"] > 0
            ]
            self.result = [(max(values, default=0),)]
        elif sql.startswith("UPDATE dbo.nh_t_teinat_mapot_hesder"):
            for row in db["tracking"]:
                if (row["id_hesder"], row["k_sug_mapa"]) != params[:2]:
                    continue
                if "real_version" in sql:
                    if row["version"] == 0 and row["id_teina"] != params[2]:
                        row["version"] = row["real_version"]
                elif row["id_teina"] == params[2]:
                    row["version"] = 0
        elif sql.startswith("UPDATE "):
            table = sql.split()[1]
            for row in db[table]:
                if "SET version = ?" in sql:
                    if (row["id_hesder"], row["k_sug_mapa"]) == params[1:] and row["version"] == 0:
                        row["version"] = params[0]
                elif (row["id_hesder"], row["k_sug_mapa"], row["id_teina"], row["version"]) == params:
                    row["version"] = 0
        elif sql.startswith("DELETE "):
            table = sql.split()[2]
            db[table] = [r for r in db[table] if (r["id_teina"], r["version"]) != params]
        else:
            raise AssertionError(f"Unexpected SQL: {sql}")
        return self

    def fetchone(self):
        return self.result[0]

    def fetchall(self):
        return self.result

    def close(self):
        pass


def make_data():
    def row(job, version, dossier="42"):
        return {"id_hesder": dossier, "k_sug_mapa": 1, "id_teina": job, "version": version}

    data = {
        table: [row(10, 0), row(11, -1), row(30, 0, "other")]
        for table in database_updater._SPATIAL_TABLES
    }
    data["tracking"] = [
        dict(row(10, 0), real_version=1),
        dict(row(11, 2), real_version=2),
    ]
    return data


class PromotionTests(unittest.TestCase):
    def setUp(self):
        self.data = make_data()
        self.connection = FakeConnection(self.data)
        self.conn_string = patch.object(database_updater, "get_connection_string_from_sde", return_value="test")
        self.connect = patch.object(pyodbc_stub, "connect", return_value=self.connection)
        self.conn_string.start()
        self.connect.start()
        self.addCleanup(self.conn_string.stop)
        self.addCleanup(self.connect.stop)

    def promote(self):
        database_updater.promote_staged_versions("test.sde", "42", 1, 11, 1)

    def test_promotes_all_tables_and_tracking_together(self):
        self.data[database_updater._SPATIAL_TABLES[2]].pop(1)
        self.connection.pending = copy.deepcopy(self.data)
        self.promote()
        self.assertTrue(self.connection.committed)
        for table in database_updater._SPATIAL_TABLES[:2]:
            self.assertEqual([r["version"] for r in self.data[table]], [1, 0, 0])
        self.assertEqual([r["version"] for r in self.data[database_updater._SPATIAL_TABLES[2]]], [1, 0])
        self.assertEqual([r["version"] for r in self.data["tracking"]], [1, 0])

    def test_rolls_back_if_later_table_fails(self):
        original = copy.deepcopy(self.data)
        self.connection.fail_on = "UPDATE DBO.NH_TG_HESDERIM SET"
        with self.assertRaises(RuntimeError):
            self.promote()
        self.assertTrue(self.connection.rolled_back)
        self.assertFalse(self.connection.committed)
        self.assertEqual(self.data, original)

    def test_missing_staged_boundary_rolls_back(self):
        self.connection.pending[database_updater._SPATIAL_TABLES[1]].pop(1)
        with self.assertRaisesRegex(RuntimeError, "staged row count"):
            self.promote()
        self.assertTrue(self.connection.rolled_back)
        self.assertEqual(self.data[database_updater._SPATIAL_TABLES[0]][0]["version"], 0)

    def test_partial_parcel_write_cannot_be_promoted(self):
        with self.assertRaisesRegex(RuntimeError, "staged row count"):
            database_updater.promote_staged_versions("test.sde", "42", 1, 11, 2)
        self.assertTrue(self.connection.rolled_back)

    def test_older_job_cannot_replace_newer_current_submission(self):
        self.connection.pending["tracking"][0]["real_version"] = 3
        with self.assertRaisesRegex(RuntimeError, "newer submission"):
            self.promote()
        self.assertTrue(self.connection.rolled_back)

    def test_equal_real_versions_use_submission_id_to_prevent_stale_promotion(self):
        self.connection.pending["tracking"][0]["id_teina"] = 12
        self.connection.pending["tracking"][0]["real_version"] = 2
        with self.assertRaisesRegex(RuntimeError, "newer submission"):
            self.promote()

    def test_cleanup_deletes_only_this_jobs_staged_rows(self):
        database_updater.discard_staged_rows("test.sde", 11)
        for table in database_updater._SPATIAL_TABLES:
            self.assertEqual([(r["id_teina"], r["version"]) for r in self.data[table]], [(10, 0), (30, 0)])


class ImportTests(unittest.TestCase):
    def test_validation_rejects_partial_matches(self):
        polygon = MagicMock()
        polygon.contains.side_effect = lambda point: point == "inside"
        points = {
            1: {"geometry": "inside", "PARCEL_NAME": 1, "GUSH": 2, "calc_area": 3, "legal_area": 4, "docname": "x"},
            2: {"geometry": "outside"},
        }
        self.assertEqual(parcel_writer.validate_polygon_point_pairs({1: {"geometry": polygon}}, points), [])

    def test_processing_promotes_only_after_all_writes_and_cleans_up_on_failure(self):
        patches = {
            "read_dwg_polygons": MagicMock(return_value=[{"oid": 1, "geometry": "polygon"}]),
            "read_dwg_points": MagicMock(return_value=[{"oid": 2, "geometry": "point"}]),
            "validate_polygon_point_pairs": MagicMock(return_value=[{"polygon_geom": "polygon"}]),
            "write_parcels_to_SDE": MagicMock(),
            "dissolve_and_write_hesder_boundary": MagicMock(return_value=True),
            "write_shuma_intersections": MagicMock(return_value=True),
            "promote_staged_versions": MagicMock(),
            "discard_staged_rows": MagicMock(),
        }
        with patch.multiple(parcel_writer, **patches):
            self.assertTrue(parcel_writer.process_dwg_to_sde("test.dwg", "42", 1, "test.sde", id_teina=11))
            patches["promote_staged_versions"].assert_called_once_with("test.sde", "42", 1, 11, 1)
            self.assertEqual(patches["write_parcels_to_SDE"].call_args.args[3], -1)
            patches["discard_staged_rows"].assert_not_called()

            patches["promote_staged_versions"].reset_mock()
            patches["write_shuma_intersections"].side_effect = RuntimeError("SQL failed")
            self.assertFalse(parcel_writer.process_dwg_to_sde("test.dwg", "42", 1, "test.sde", id_teina=11))
            patches["promote_staged_versions"].assert_not_called()
            patches["discard_staged_rows"].assert_called_once_with("test.sde", 11)

    def test_sql_read_failure_is_not_treated_as_no_overlaps(self):
        with patch.object(pyodbc_stub, "connect", side_effect=pyodbc_stub.Error("offline")):
            with self.assertRaises(pyodbc_stub.Error):
                parcel_writer.read_chelkot_from_sql("server", "db", "table", "user", "password", MagicMock())

    def test_parcel_insert_failure_is_not_ignored(self):
        cursor = MagicMock()
        cursor.__enter__.return_value = cursor
        cursor.insertRow.side_effect = RuntimeError("insert failed")
        pair = {"gush": 1, "parcel_name": 2, "calc_area": 3, "legal_area": 4, "polygon_geom": "polygon"}
        with patch.object(arcpy_stub.da, "InsertCursor", return_value=cursor):
            with self.assertRaisesRegex(RuntimeError, "insert failed"):
                parcel_writer.write_parcels_to_SDE("target", "42", 1, -1, "test.dwg", [pair], 11)

    def test_submission_is_not_current_until_promoted(self):
        cursor = MagicMock()
        cursor.__enter__.return_value = cursor
        fields = [types.SimpleNamespace(name="real_version")]
        with patch.object(arcpy_stub, "Exists", return_value=True), \
             patch.object(arcpy_stub, "ListFields", return_value=fields), \
             patch.object(arcpy_stub.da, "InsertCursor", return_value=cursor), \
             patch.object(database_writer, "calculate_next_id_teina", return_value=11), \
             patch.object(database_writer, "calculate_next_version", return_value=2):
            self.assertEqual(database_writer.write_to_mapot_hesder("test.sde", "42", 1, "test.dwg"), 11)
        self.assertEqual(cursor.insertRow.call_args.args[0][5], 2)


class ConfigTests(unittest.TestCase):
    def test_ppr_and_prod_use_distinct_sql_connections(self):
        config = load_module("config")
        ppr = config.ENVIRONMENTS["ppr"]
        prod = config.ENVIRONMENTS["prod"]

        self.assertNotEqual(ppr["SQL_CONNECTION_STRING"], prod["SQL_CONNECTION_STRING"])
        self.assertEqual(
            config.SQL_CONNECTIONS_BY_SDE[ppr["SDE_CONNECTION"]],
            ppr["SQL_CONNECTION_STRING"],
        )
        self.assertEqual(
            config.SQL_CONNECTIONS_BY_SDE[prod["SDE_CONNECTION"]],
            prod["SQL_CONNECTION_STRING"],
        )


if __name__ == "__main__":
    unittest.main()
