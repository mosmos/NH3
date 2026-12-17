import os

_PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))

ENVIRONMENT = os.getenv("NH_ENVIRONMENT", "ppr").strip().lower()
ENVIRONMENTS = {
    "ppr": {
        "SDE_CONNECTION": os.path.join(_PROJECT_DIR, "SDE_TEST01_730_3_ppr.sde"),
        "DWG_ROOT": r"\\nas01\niNechasim\MimshakTeinatMapotPPR",
    },
    "prod": {
        "SDE_CONNECTION": os.path.join(_PROJECT_DIR, "SDE01_730_3_prod.sde"),
        "DWG_ROOT": r"\\nas01\niNechasim\MimshakTeinatMapotPROD",
    },
}

if ENVIRONMENT not in ENVIRONMENTS:
    raise ValueError(f"Unknown NH environment: {ENVIRONMENT}. Expected 'ppr' or 'prod'.")

ACTIVE_ENVIRONMENT = ENVIRONMENTS[ENVIRONMENT]
SDE_CONNECTION = ACTIVE_ENVIRONMENT["SDE_CONNECTION"]
DWG_ROOT = ACTIVE_ENVIRONMENT["DWG_ROOT"]

DB_USER     = "nh"
DB_PASSWORD = "nh"

# python runtime environment
PYTHON_RUNTIME_ENV =  r"C:\Program Files\ArcGIS\Pro\bin\Python\envs\arcgispro-py3\python.exe"

# chelkot — read directly over SQL (no .sde connection file); Shape is SQL Server geometry,
# pulled out via Shape.STAsText() and converted to arcpy geometry with arcpy.FromWKT()
CHELKOT_SQL_SERVER = "dgt-sde02"
CHELKOT_SQL_DATABASE = "db720"
CHELKOT_SQL_TABLE = "dbo.KD_TG_CHELKOT"
CHELKOT_DB_USER = "reader"
CHELKOT_DB_PASSWORD = "reader"

PYTHON_EXE = r"C:\Program Files\ArcGIS\Pro\bin\Python\envs\arcgispro-py3\python.exe"
