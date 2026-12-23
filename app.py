"""
NH DWG to SDE — FastAPI entry point.
Run: uvicorn app:app --host 0.0.0.0 --port 8000
"""
import importlib
import logging
import ntpath
import os
import time
import traceback
from datetime import date
from typing import Literal, Optional

import pyodbc
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

import parcel_writer

importlib.reload(parcel_writer)

from config import ACTIVE_ENVIRONMENT_NAME, ENVIRONMENTS
from database_updater import get_connection_string_from_sde, update_status_teina
from database_writer import verify_inserted_record, write_to_mapot_hesder

__VERSION__ = "0.9.9"  

class DailyDateFileHandler(logging.Handler):
    def __init__(self, log_dir: str, encoding: str = "utf-8"):
        super().__init__()
        self.log_dir = log_dir
        self.encoding = encoding
        self.current_date = date.today()
        self._file_handler = logging.FileHandler(
            self._build_log_path(self.current_date),
            encoding=self.encoding,
        )

    def _build_log_path(self, day: date) -> str:
        return os.path.join(self.log_dir, f"{day.isoformat()}.log")

    def setFormatter(self, fmt):
        super().setFormatter(fmt)
        self._file_handler.setFormatter(fmt)

    def emit(self, record):
        today = date.today()
        if today != self.current_date:
            self._file_handler.close()
            self.current_date = today
            self._file_handler = logging.FileHandler(
                self._build_log_path(self.current_date),
                encoding=self.encoding,
            )
            if self.formatter:
                self._file_handler.setFormatter(self.formatter)

        self._file_handler.emit(record)

    def close(self):
        try:
            self._file_handler.close()
        finally:
            super().close()


LOG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")
os.makedirs(LOG_DIR, exist_ok=True)
file_handler = DailyDateFileHandler(LOG_DIR)
stream_handler = logging.StreamHandler()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s — %(message)s",
    handlers=[stream_handler, file_handler],
)
logger = logging.getLogger(__name__)

app = FastAPI(title="NH DWG to SDE", version=__VERSION__)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    start_time = time.perf_counter()
    client_host = request.client.host if request.client else "unknown"

    logger.info(
        "Request started method=%s path=%s client=%s",
        request.method,
        request.url.path,
        client_host,
    )

    try:
        response = await call_next(request)
    except Exception:
        duration_ms = (time.perf_counter() - start_time) * 1000
        logger.exception(
            "Request failed method=%s path=%s duration_ms=%.2f",
            request.method,
            request.url.path,
            duration_ms,
        )
        raise

    duration_ms = (time.perf_counter() - start_time) * 1000
    logger.info(
        "Request completed method=%s path=%s status_code=%s duration_ms=%.2f",
        request.method,
        request.url.path,
        response.status_code,
        duration_ms,
    )
    return response


class ProcessRequest(BaseModel):
    id_hesder: str
    k_sug_mapa: int          # 0, 1, or 2
    dwg_file_name: str
    mishtamesh: Optional[str] = None


class ProcessResponse(BaseModel):
    success: bool
    id_teina: Optional[int] = None
    message: str


def _check_sql_connection(sde_connection: str) -> dict:
    try:
        conn_str = get_connection_string_from_sde(sde_connection)
        if not conn_str:
            raise RuntimeError("Could not find a configured SQL connection for SDE file")
        conn = pyodbc.connect(conn_str, timeout=5)
        conn.close()
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _check_direct_sql_connection(server: str, database: str, db_user: str, db_password: str) -> dict:
    try:
        conn_str = (
            f"Driver={{ODBC Driver 17 for SQL Server}};"
            f"Server=tcp:{server},1433;"
            f"Database={database};"
            f"UID={db_user};PWD={db_password};"
        )
        conn = pyodbc.connect(conn_str, timeout=5)
        conn.close()
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _check_dwg_root(path: str) -> dict:
    try:
        if not os.path.isdir(path):
            raise RuntimeError("path not accessible")
        os.listdir(path)
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "error": str(e)}


@app.get("/health")
def health(env: Literal["ppr", "prod"] = ACTIVE_ENVIRONMENT_NAME):
    settings = ENVIRONMENTS[env]
    checks = {
        "sql_server": _check_sql_connection(settings["SDE_CONNECTION"]),
        "chelkot_sql_server": _check_direct_sql_connection(
            settings["CHELKOT_SQL_SERVER"], settings["CHELKOT_SQL_DATABASE"],
            settings["CHELKOT_DB_USER"], settings["CHELKOT_DB_PASSWORD"],
        ),
        "dwg_folder": _check_dwg_root(settings["DWG_ROOT"]),
    }
    status = "ok" if all(c["ok"] for c in checks.values()) else "degraded"
    return {"environment": env, "status": status, "checks": checks}


@app.post("/api/process-dwg", response_model=ProcessResponse)
def process_dwg(req: ProcessRequest, env: Literal["ppr", "prod"] = ACTIVE_ENVIRONMENT_NAME):
    settings = ENVIRONMENTS[env]
    sde_connection = settings["SDE_CONNECTION"]
    # --- input validation ---
    try:
        int(req.id_hesder)
    except ValueError:
        raise HTTPException(status_code=422, detail="id_hesder must be numeric")

    if req.k_sug_mapa not in (0, 1, 2):
        raise HTTPException(status_code=422, detail="k_sug_mapa must be 0, 1, or 2")

    if (
        not req.dwg_file_name
        or req.dwg_file_name in (".", "..")
        or ntpath.basename(req.dwg_file_name) != req.dwg_file_name
    ):
        raise HTTPException(status_code=422, detail="dwg_file_name must be a filename, not a path")

    dwg_path = os.path.join(settings["DWG_ROOT"], req.dwg_file_name)
    if not os.path.exists(dwg_path):
        raise HTTPException(status_code=422, detail=f"DWG file not found: {dwg_path}")

    logger.info(
        "Starting job — app_version=%s env=%s id_hesder=%s k_sug_mapa=%s dwg=%s",
        __VERSION__, env, req.id_hesder, req.k_sug_mapa, dwg_path,
    )

    # --- insert submission record (status=1 Started) ---
    new_id_teina = write_to_mapot_hesder(
        sde_connection=sde_connection,
        id_hesder=req.id_hesder,
        k_sug_mapa=req.k_sug_mapa,
        dwg_path=dwg_path,
        mishtamesh=req.mishtamesh,
    )
    if new_id_teina is None:
        raise HTTPException(status_code=500, detail="Failed to create submission record")

    logger.info("Submission record created — id_teina=%s", new_id_teina)

    # --- process DWG → SDE ---
    try:
        success = parcel_writer.process_dwg_to_sde(
            dwg_path=dwg_path,
            id_hesder=req.id_hesder,
            k_sug_mapa=req.k_sug_mapa,
            sde_connection=sde_connection,
            chelkot_sql_server=settings["CHELKOT_SQL_SERVER"],
            chelkot_sql_database=settings["CHELKOT_SQL_DATABASE"],
            chelkot_sql_table=settings["CHELKOT_SQL_TABLE"],
            chelkot_db_user=settings["CHELKOT_DB_USER"],
            chelkot_db_password=settings["CHELKOT_DB_PASSWORD"],
            id_teina=new_id_teina,
        )
    except Exception as exc:
        full_trace = traceback.format_exc()
        sql_error_msg = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
        logger.exception(
            "DWG processing raised an exception for id_teina=%s\n%s",
            new_id_teina,
            full_trace,
        )
        update_status_teina(sde_connection, new_id_teina, 5, error_msg=sql_error_msg)
        raise HTTPException(status_code=500, detail=f"DWG processing error: {sql_error_msg}")

    if success:
        update_status_teina(sde_connection, new_id_teina, 4)
        logger.info("Job completed — id_teina=%s", new_id_teina)
        return ProcessResponse(
            success=True,
            id_teina=new_id_teina,
            message="Processing completed successfully",
        )

    err_msg = "DWG processing failed — see server logs for details"
    logger.error("DWG processing failed for id_teina=%s: %s", new_id_teina, err_msg)
    update_status_teina(sde_connection, new_id_teina, 5, error_msg=err_msg)
    return ProcessResponse(
        success=False,
        id_teina=new_id_teina,
        message=err_msg,
    )


@app.get("/api/status/{id_teina}")
def get_status(id_teina: int, env: Literal["ppr", "prod"] = ACTIVE_ENVIRONMENT_NAME):
    record = verify_inserted_record(ENVIRONMENTS[env]["SDE_CONNECTION"], id_teina)
    if record is None:
        raise HTTPException(status_code=404, detail=f"No record for id_teina={id_teina}")

    status_text = {1: "Job Started", 4: "Completed Successfully", 5: "Error"}
    status_val = record.get("k_status_teina")
    return {
        "environment": env,
        "id_teina": id_teina,
        "k_status_teina": status_val,
        "status_text": status_text.get(status_val, str(status_val)),
        "id_hesder": record.get("id_hesder"),
        "k_sug_mapa": record.get("k_sug_mapa"),
        "version": record.get("version"),
        "dwg_path": record.get("dwg_path"),
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=False)
