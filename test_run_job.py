"""
One-off test job to run the full DWG→SDE workflow without starting the API server.
"""
import importlib
import logging
import sys
import os

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s — %(message)s",
    stream=sys.stdout,
)

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)

import parcel_writer
importlib.reload(parcel_writer)

from config import (
    CHELKOT_DB_PASSWORD,
    CHELKOT_DB_USER,
    CHELKOT_SQL_DATABASE,
    CHELKOT_SQL_SERVER,
    CHELKOT_SQL_TABLE,
    DWG_ROOT,
    SDE_CONNECTION,
)
from database_writer import write_to_mapot_hesder, verify_inserted_record
from database_updater import update_status_teina
ID_HESDER    = "102030"
K_SUG_MAPA   = 2
DWG_PATH     = DWG_ROOT + "\\" + r"80117.dwg"
MISHTAMESH   = None

def main():
    print("=" * 60)
    print(f"id_hesder  : {ID_HESDER}")
    print(f"k_sug_mapa : {K_SUG_MAPA}")
    print(f"dwg_path   : {DWG_PATH}")
    print("=" * 60)

    # Step 1: insert submission record
    new_id_teina = write_to_mapot_hesder(
        sde_connection=SDE_CONNECTION,
        id_hesder=ID_HESDER,
        k_sug_mapa=K_SUG_MAPA,
        dwg_path=DWG_PATH,
        mishtamesh=MISHTAMESH,
    )
    if new_id_teina is None:
        print("FAILED: could not insert submission record")
        sys.exit(1)

    print(f"Submission record created — id_teina={new_id_teina}")

    # Step 2: process DWG → SDE
    try:
        success = parcel_writer.process_dwg_to_sde(
            dwg_path=DWG_PATH,
            id_hesder=ID_HESDER,
            k_sug_mapa=K_SUG_MAPA,
            sde_connection=SDE_CONNECTION,
            chelkot_sql_server=CHELKOT_SQL_SERVER,
            chelkot_sql_database=CHELKOT_SQL_DATABASE,
            chelkot_sql_table=CHELKOT_SQL_TABLE,
            chelkot_db_user=CHELKOT_DB_USER,
            chelkot_db_password=CHELKOT_DB_PASSWORD,
            id_teina=new_id_teina,
        )
    except Exception as exc:
        import traceback
        full_trace = traceback.format_exc()
        sql_error_msg = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
        print(f"EXCEPTION during processing:\n{full_trace}")
        logging.getLogger(__name__).error("DWG processing failed for id_teina=%s\n%s", new_id_teina, full_trace)
        update_status_teina(SDE_CONNECTION, new_id_teina, 5, error_msg=sql_error_msg)
        sys.exit(1)

    if success:
        update_status_teina(SDE_CONNECTION, new_id_teina, 4)
        print(f"\n{'='*60}")
        print(f"SUCCESS — id_teina={new_id_teina}")
        print(f"{'='*60}")
    else:
        err_msg = "DWG processing failed — see server logs for details"
        logging.getLogger(__name__).error("DWG processing failed for id_teina=%s: %s", new_id_teina, err_msg)
        update_status_teina(SDE_CONNECTION, new_id_teina, 5, error_msg=err_msg)
        print(f"\n{'='*60}")
        print(f"FAILED — id_teina={new_id_teina}, status set to 5 (Error)")
        print(f"{'='*60}")
        sys.exit(1)

if __name__ == "__main__":
    main()
