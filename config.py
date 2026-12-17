import os

try:
    from config_local import ENVIRONMENT_CREDENTIALS
except ModuleNotFoundError as error:
    if error.name != "config_local":
        raise
    ENVIRONMENT_CREDENTIALS = {}

_PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
_SQL_DRIVER = "ODBC Driver 17 for SQL Server"


def _environment_credential(environment, name):
    local_credentials = ENVIRONMENT_CREDENTIALS.get(environment, {})
    environment_variable = f"NH_{environment.upper()}_{name}"
    return local_credentials.get(name, os.getenv(environment_variable, ""))


def _build_sql_connection_string(server, database, user, password):
    return (
        f"Driver={{{_SQL_DRIVER}}};"
        f"Server={server};"
        f"Database={database};"
        f"UID={user};PWD={password};"
    )

# Set the active environment here. Change this single value to move the app
# and scripts between PPR and production.
ACTIVE_ENVIRONMENT_NAME = "ppr"
API_BASE_URL = os.getenv("NH_API_BASE_URL", "http://127.0.0.1:8009").rstrip("/")

ENVIRONMENTS = {
    "ppr": {
        "SDE_CONNECTION": os.path.join(_PROJECT_DIR, "SDE_TEST01_730_3_ppr.sde"),
        "SDE_DATABASE": "db730_3",
        "SQL_SERVER": "SDE-TEST01",
        "SQL_DATABASE": "db730_3",
        "DWG_ROOT": r"\\nas01\niNechasim\MimshakTeinatMapotPPR",
        "DB_USER": _environment_credential("ppr", "DB_USER"),
        "DB_PASSWORD": _environment_credential("ppr", "DB_PASSWORD"),
        "CHELKOT_SQL_SERVER": "dgt-sde02",
        "CHELKOT_SQL_DATABASE": "db720",
        "CHELKOT_SQL_TABLE": "dbo.KD_TG_CHELKOT",
        "CHELKOT_DB_USER": _environment_credential("ppr", "CHELKOT_DB_USER"),
        "CHELKOT_DB_PASSWORD": _environment_credential("ppr", "CHELKOT_DB_PASSWORD"),
        "AGS_REST_SOURCE": r"https://dgt-ags02/arcgis/rest/services/WM/IView2WM/MapServer/524",
    },
    "prod": {
        "SDE_CONNECTION": os.path.join(_PROJECT_DIR, "SDE01_730_3_prod.sde"),
        "SDE_DATABASE": "db730_3",
        "SQL_SERVER": "SDE01",
        "SQL_DATABASE": "db730_3",
        "DWG_ROOT": r"\\nas01\niNechasim\MimshakTeinatMapotPROD",
        "DB_USER": _environment_credential("prod", "DB_USER"),
        "DB_PASSWORD": _environment_credential("prod", "DB_PASSWORD"),
        "CHELKOT_SQL_SERVER": "dgt-sde02",
        "CHELKOT_SQL_DATABASE": "db720",
        "CHELKOT_SQL_TABLE": "dbo.KD_TG_CHELKOT",
        "CHELKOT_DB_USER": _environment_credential("prod", "CHELKOT_DB_USER"),
        "CHELKOT_DB_PASSWORD": _environment_credential("prod", "CHELKOT_DB_PASSWORD"),
        "AGS_REST_SOURCE": r"https://dgt-ags02/arcgis/rest/services/WM/IView2WM/MapServer/524",
    },
}

for _environment in ENVIRONMENTS.values():
    _environment["SQL_CONNECTION_STRING"] = _build_sql_connection_string(
        _environment["SQL_SERVER"],
        _environment["SQL_DATABASE"],
        _environment["DB_USER"],
        _environment["DB_PASSWORD"],
    )

if ACTIVE_ENVIRONMENT_NAME not in ENVIRONMENTS:
    raise ValueError(
        f"Unknown active environment: {ACTIVE_ENVIRONMENT_NAME}. "
        "Expected 'ppr' or 'prod'."
    )

ACTIVE_ENVIRONMENT = ENVIRONMENTS[ACTIVE_ENVIRONMENT_NAME]
SQL_CONNECTIONS_BY_SDE = {
    environment["SDE_CONNECTION"]: environment["SQL_CONNECTION_STRING"]
    for environment in ENVIRONMENTS.values()
}

SDE_CONNECTION = ACTIVE_ENVIRONMENT["SDE_CONNECTION"]
SDE_DATABASE = ACTIVE_ENVIRONMENT["SDE_DATABASE"]
DWG_ROOT = ACTIVE_ENVIRONMENT["DWG_ROOT"]
DB_USER = ACTIVE_ENVIRONMENT["DB_USER"]
DB_PASSWORD = ACTIVE_ENVIRONMENT["DB_PASSWORD"]
SQL_CONNECTION_STRING = ACTIVE_ENVIRONMENT["SQL_CONNECTION_STRING"]
CHELKOT_SQL_SERVER = ACTIVE_ENVIRONMENT["CHELKOT_SQL_SERVER"]
CHELKOT_SQL_DATABASE = ACTIVE_ENVIRONMENT["CHELKOT_SQL_DATABASE"]
CHELKOT_SQL_TABLE = ACTIVE_ENVIRONMENT["CHELKOT_SQL_TABLE"]
CHELKOT_DB_USER = ACTIVE_ENVIRONMENT["CHELKOT_DB_USER"]
CHELKOT_DB_PASSWORD = ACTIVE_ENVIRONMENT["CHELKOT_DB_PASSWORD"]
AGS_REST_SOURCE = ACTIVE_ENVIRONMENT["AGS_REST_SOURCE"]

# python runtime environment
PYTHON_RUNTIME_ENV =  r"C:\Program Files\ArcGIS\Pro\bin\Python\envs\arcgispro-py3\python.exe"
PYTHON_EXE = r"C:\Program Files\ArcGIS\Pro\bin\Python\envs\arcgispro-py3\python.exe"
