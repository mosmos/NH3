import logging
import traceback
import pyodbc
import arcpy
from typing import Optional

from config import DB_PASSWORD, DB_USER

logger = logging.getLogger(__name__)

_STATUS_TEXT = {1: "Job Started", 4: "Completed Successfully", 5: "Error"}


def get_connection_string_from_sde(
    sde_connection: str,
    db_user: str = DB_USER,
    db_password: str = DB_PASSWORD,
) -> Optional[str]:
    try:
        desc = arcpy.Describe(sde_connection)
        props = desc.connectionProperties
        conn_str = (
            f"Driver={{ODBC Driver 17 for SQL Server}};"
            f"Server={props.server};"
            f"Database={props.database};"
            f"UID={db_user};PWD={db_password};"
        )
        logger.info("[ODBC] Connection string built for server=%s database=%s", props.server, props.database)
        return conn_str
    except Exception as e:
        logger.error("[ODBC] Error getting connection string: %s\n%s", e, traceback.format_exc())
        return None


def update_status_teina(
    sde_connection: str,
    id_teina: int,
    status_value: int,
    error_msg: Optional[str] = None,
    table_name: str = "dbo.nh_t_teinat_mapot_hesder",
) -> bool:
    status_text = _STATUS_TEXT.get(status_value, f"Status {status_value}")
    logger.info(
        "[ODBC] Updating k_status_teina=%s (%s) for id_teina=%s",
        status_value, status_text, id_teina,
    )

    conn = None
    cursor = None
    try:
        conn_str = get_connection_string_from_sde(sde_connection)
        if not conn_str:
            logger.error("[ODBC] Failed to get connection string")
            return False

        conn = pyodbc.connect(conn_str)
        cursor = conn.cursor()

        if error_msg is not None:
            safe_error_msg = error_msg[:4000]
            logger.error("[ODBC] Writing error message to SQL for id_teina=%s: %s", id_teina, safe_error_msg)
            sql = f"UPDATE {table_name} SET k_status_teina = ?, error_msg_gis = ? WHERE id_teina = ?"
            cursor.execute(sql, (status_value, safe_error_msg, id_teina))
        else:
            sql = f"UPDATE {table_name} SET k_status_teina = ? WHERE id_teina = ?"
            cursor.execute(sql, (status_value, id_teina))

        rows_affected = cursor.rowcount
        conn.commit()

        if rows_affected > 0:
            logger.info("[ODBC] Updated %s row(s) — k_status_teina=%s (%s)", rows_affected, status_value, status_text)
            return True
        else:
            logger.warning("[ODBC] No record found with id_teina=%s", id_teina)
            return False

    except pyodbc.Error as e:
        logger.error("[ODBC] Database error: %s", e)
        if conn:
            conn.rollback()
        return False
    except Exception as e:
        logger.error("[ODBC] Error updating status: %s\n%s", e, traceback.format_exc())
        if conn:
            conn.rollback()
        return False
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


STAGING_VERSION = -1
_SPATIAL_TABLES = (
    "DBO.NH_TG_HESDERIM_MUTSAOT",
    "DBO.NH_TG_HESDERIM",
    "DBO.NH_TG_HESDER_MUTSAOT_SHUMA",
)


def promote_staged_versions(
    sde_connection: str, id_hesder: str, k_sug_mapa: int, id_teina: int,
    expected_parcel_count: int,
) -> None:
    """Replace current spatial rows only after the whole import has succeeded."""
    conn_str = get_connection_string_from_sde(sde_connection)
    if not conn_str:
        raise RuntimeError("Failed to get connection string for spatial promotion")

    conn = pyodbc.connect(conn_str)
    cursor = None
    try:
        cursor = conn.cursor()
        # Serialize promotions for the same dossier and map type.
        cursor.execute(
            "SELECT id_teina, real_version, version "
            "FROM dbo.nh_t_teinat_mapot_hesder WITH (UPDLOCK, HOLDLOCK) "
            "WHERE id_hesder = ? AND k_sug_mapa = ?",
            (id_hesder, k_sug_mapa),
        )
        submissions = cursor.fetchall()
        current = next((row for row in submissions if row[0] == id_teina), None)
        if current is None or current[1] is None:
            raise RuntimeError(f"Submission {id_teina} does not match the dossier and map type")
        if any(row[2] == 0 and row[1] is None for row in submissions):
            raise RuntimeError("Cannot determine the current submission's real_version")
        if any(
            row[2] == 0 and (row[1], row[0]) > (current[1], current[0])
            for row in submissions
        ):
            raise RuntimeError(f"A newer submission is already current for id_teina={id_teina}")

        for index, table in enumerate(_SPATIAL_TABLES):
            if index < 2:
                cursor.execute(
                    f"SELECT COUNT(*) FROM {table} "
                    "WHERE id_hesder = ? AND k_sug_mapa = ? AND id_teina = ? AND version = ?",
                    (id_hesder, k_sug_mapa, id_teina, STAGING_VERSION),
                )
                expected_count = expected_parcel_count if index == 0 else 1
                if cursor.fetchone()[0] != expected_count or expected_count < 1:
                    raise RuntimeError(f"Unexpected staged row count in {table} for id_teina={id_teina}")
            cursor.execute(
                f"SELECT ISNULL(MAX(version), 0) FROM {table} "
                "WHERE id_hesder = ? AND k_sug_mapa = ? AND version > 0",
                (id_hesder, k_sug_mapa),
            )
            next_version = cursor.fetchone()[0] + 1
            cursor.execute(
                f"UPDATE {table} SET version = ? "
                "WHERE id_hesder = ? AND k_sug_mapa = ? AND version = 0",
                (next_version, id_hesder, k_sug_mapa),
            )
            cursor.execute(
                f"UPDATE {table} SET version = 0 "
                "WHERE id_hesder = ? AND k_sug_mapa = ? AND id_teina = ? AND version = ?",
                (id_hesder, k_sug_mapa, id_teina, STAGING_VERSION),
            )

        cursor.execute(
            "UPDATE dbo.nh_t_teinat_mapot_hesder SET version = real_version "
            "WHERE id_hesder = ? AND k_sug_mapa = ? AND version = 0 AND id_teina <> ?",
            (id_hesder, k_sug_mapa, id_teina),
        )
        cursor.execute(
            "UPDATE dbo.nh_t_teinat_mapot_hesder SET version = 0 "
            "WHERE id_hesder = ? AND k_sug_mapa = ? AND id_teina = ?",
            (id_hesder, k_sug_mapa, id_teina),
        )
        conn.commit()
        logger.info("Promoted staged spatial rows for id_teina=%s", id_teina)
    except Exception:
        conn.rollback()
        raise
    finally:
        if cursor is not None:
            cursor.close()
        conn.close()


def discard_staged_rows(sde_connection: str, id_teina: int) -> None:
    """Delete only the failed job's staged spatial rows."""
    conn_str = get_connection_string_from_sde(sde_connection)
    if not conn_str:
        raise RuntimeError("Failed to get connection string for staged-row cleanup")

    conn = pyodbc.connect(conn_str)
    cursor = None
    try:
        cursor = conn.cursor()
        for table in _SPATIAL_TABLES:
            cursor.execute(
                f"DELETE FROM {table} WHERE id_teina = ? AND version = ?",
                (id_teina, STAGING_VERSION),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        if cursor is not None:
            cursor.close()
        conn.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    from config import SDE_CONNECTION
    update_status_teina(sde_connection=SDE_CONNECTION, id_teina=3, status_value=4)
