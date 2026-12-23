import asyncio
import importlib.util
import json
import logging
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.parse import urlencode


def load_app():
    path = Path(__file__).resolve().parent.parent / "app.py"
    spec = importlib.util.spec_from_file_location("_environment_test_app", path)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"arcpy": MagicMock()}), patch(
        "logging.FileHandler", return_value=logging.NullHandler()
    ):
        spec.loader.exec_module(module)
    return module


class EnvironmentApiTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load_app()

    async def request(self, method, path, query=None, body=None):
        content = json.dumps(body).encode() if body is not None else b""
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method,
            "scheme": "http",
            "path": path,
            "raw_path": path.encode(),
            "query_string": urlencode(query or {}).encode(),
            "headers": [(b"host", b"test"), (b"content-type", b"application/json")],
            "client": ("test", 1234),
            "server": ("test", 80),
        }
        messages = []
        request_sent = False
        response_finished = asyncio.Event()

        async def receive():
            nonlocal request_sent
            if not request_sent:
                request_sent = True
                return {"type": "http.request", "body": content, "more_body": False}
            await response_finished.wait()
            return {"type": "http.disconnect"}

        async def send(message):
            messages.append(message)
            if message["type"] == "http.response.body" and not message.get("more_body", False):
                response_finished.set()

        await self.module.app(scope, receive, send)
        status = next(m["status"] for m in messages if m["type"] == "http.response.start")
        payload = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
        return status, json.loads(payload)

    async def test_health_uses_selected_environment_and_default(self):
        module = self.module
        with patch.object(module, "_check_sql_connection", return_value={"ok": True}) as sql, \
             patch.object(module, "_check_direct_sql_connection", return_value={"ok": True}) as chelkot, \
             patch.object(module, "_check_dwg_root", return_value={"ok": True}) as dwg:
            for env in ("ppr", "prod", None):
                status, body = await self.request("GET", "/health", {"env": env} if env else None)
                settings = module.ENVIRONMENTS[env or module.ACTIVE_ENVIRONMENT_NAME]
                self.assertEqual((status, body["status"]), (200, "ok"))
                self.assertEqual(body["environment"], env or module.ACTIVE_ENVIRONMENT_NAME)
                sql.assert_called_with(settings["SDE_CONNECTION"])
                chelkot.assert_called_with(
                    settings["CHELKOT_SQL_SERVER"], settings["CHELKOT_SQL_DATABASE"],
                    settings["CHELKOT_DB_USER"], settings["CHELKOT_DB_PASSWORD"],
                )
                dwg.assert_called_with(settings["DWG_ROOT"])

    async def test_invalid_environment_is_rejected(self):
        for method, path, body in (
            ("GET", "/health", None),
            ("GET", "/api/status/1", None),
            ("POST", "/api/process-dwg", {"id_hesder": "1", "k_sug_mapa": 1, "dwg_file_name": "a.dwg"}),
        ):
            status, _ = await self.request(method, path, {"env": "invalid"}, body)
            self.assertEqual(status, 422)

    async def test_submission_uses_one_environment_throughout(self):
        module = self.module
        body = {"id_hesder": "1", "k_sug_mapa": 1, "dwg_file_name": "a.dwg"}
        with patch.object(module.os.path, "exists", return_value=True), \
             patch.object(module, "write_to_mapot_hesder", return_value=123) as create, \
             patch.object(module.parcel_writer, "process_dwg_to_sde", return_value=True) as process, \
             patch.object(module, "update_status_teina") as update:
            for env in ("ppr", "prod"):
                status, result = await self.request("POST", "/api/process-dwg", {"env": env}, body)
                settings = module.ENVIRONMENTS[env]
                self.assertEqual((status, result["success"]), (200, True))
                self.assertEqual(create.call_args.kwargs["sde_connection"], settings["SDE_CONNECTION"])
                self.assertEqual(
                    create.call_args.kwargs["dwg_path"],
                    module.os.path.join(settings["DWG_ROOT"], "a.dwg"),
                )
                arguments = process.call_args.kwargs
                self.assertEqual(arguments["sde_connection"], settings["SDE_CONNECTION"])
                for key in ("SQL_SERVER", "SQL_DATABASE", "SQL_TABLE", "DB_USER", "DB_PASSWORD"):
                    self.assertEqual(arguments["chelkot_" + key.lower()], settings["CHELKOT_" + key])
                update.assert_called_with(settings["SDE_CONNECTION"], 123, 4)

    async def test_failed_production_job_updates_production_status(self):
        module = self.module
        body = {"id_hesder": "1", "k_sug_mapa": 1, "dwg_file_name": "a.dwg"}
        with patch.object(module.os.path, "exists", return_value=True), \
             patch.object(module, "write_to_mapot_hesder", return_value=123), \
             patch.object(module.parcel_writer, "process_dwg_to_sde") as process, \
             patch.object(module, "update_status_teina") as update:
            process.return_value = False
            status, result = await self.request("POST", "/api/process-dwg", {"env": "prod"}, body)
            self.assertEqual((status, result["success"]), (200, False))
            self.assertEqual(update.call_args.args, (module.ENVIRONMENTS["prod"]["SDE_CONNECTION"], 123, 5))

            process.side_effect = RuntimeError("processing failed")
            status, _ = await self.request("POST", "/api/process-dwg", {"env": "prod"}, body)
            self.assertEqual(status, 500)
            self.assertEqual(update.call_args.args, (module.ENVIRONMENTS["prod"]["SDE_CONNECTION"], 123, 5))

    async def test_paths_cannot_bypass_selected_dwg_folder(self):
        body = {"id_hesder": "1", "k_sug_mapa": 1}
        with patch.object(self.module, "write_to_mapot_hesder") as create:
            for filename in ("../a.dwg", r"C:\other\a.dwg", r"..\a.dwg", "C:a.dwg"):
                status, _ = await self.request(
                    "POST", "/api/process-dwg", {"env": "prod"}, dict(body, dwg_file_name=filename)
                )
                self.assertEqual(status, 422)
            create.assert_not_called()

    async def test_status_uses_selected_environment(self):
        module = self.module
        with patch.object(module, "verify_inserted_record", return_value={"k_status_teina": 4}) as verify:
            for env in ("ppr", "prod"):
                status, body = await self.request("GET", "/api/status/123", {"env": env})
                self.assertEqual((status, body["k_status_teina"]), (200, 4))
                self.assertEqual(body["environment"], env)
                verify.assert_called_with(module.ENVIRONMENTS[env]["SDE_CONNECTION"], 123)


if __name__ == "__main__":
    unittest.main()
