"""Delete rows for one id_teina from a specified SDE table or feature class.

Example:
    python Delete_By_ID_TEINA.py DBO.NH_TG_HESDERIM 42 --environment ppr
"""

import argparse
import os
import re

from config import ACTIVE_ENVIRONMENT_NAME, ENVIRONMENTS


def table_name(value):
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)?", value):
        raise argparse.ArgumentTypeError("Enter a table name, optionally prefixed by its schema.")
    return value


def prepare_query(arcpy, sde_connection, table, id_teina):
    table_path = os.path.join(sde_connection, table)
    if not arcpy.Exists(table_path):
        raise RuntimeError(f"Table not found or inaccessible: {table_path}")
    field = next(
        (field.name for field in arcpy.ListFields(table_path) if field.name.lower() == "id_teina"),
        None,
    )
    if field is None:
        raise RuntimeError(f"No id_teina field in {table_path}")
    where = f"{arcpy.AddFieldDelimiters(table_path, field)} = {int(id_teina)}"
    return table_path, field, where


def count_rows(arcpy, table_path, field, where):
    with arcpy.da.SearchCursor(table_path, [field], where) as cursor:
        return sum(1 for _ in cursor)


def delete_rows(arcpy, sde_connection, table_path, field, where):
    count = 0
    versioned = arcpy.Describe(table_path).isVersioned
    with arcpy.da.Editor(sde_connection, versioned):
        with arcpy.da.UpdateCursor(table_path, [field], where) as cursor:
            for _ in cursor:
                cursor.deleteRow()
                count += 1
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("table", type=table_name, help="Table or feature class, e.g. dbo.table")
    parser.add_argument("id_teina", type=int, help="Submission ID to delete")
    parser.add_argument(
        "--environment",
        choices=sorted(ENVIRONMENTS),
        default=ACTIVE_ENVIRONMENT_NAME,
        help="Database environment (default: active environment in config.py)",
    )
    args = parser.parse_args()

    import arcpy

    connection = ENVIRONMENTS[args.environment]["SDE_CONNECTION"]
    table_path, field, where = prepare_query(arcpy, connection, args.table, args.id_teina)
    count = count_rows(arcpy, table_path, field, where)
    print(f"Environment: {args.environment}")
    print(f"Connection: {connection}")
    print(f"Table: {args.table}")
    print(f"id_teina: {args.id_teina}")
    print(f"Matching rows at preview: {count}")
    if not count:
        print("Nothing to delete.")
        return

    confirmation = f"DELETE {args.id_teina}"
    if input(f"Type {confirmation} to delete these rows: ") != confirmation:
        print("Deletion cancelled.")
        return

    deleted = delete_rows(arcpy, connection, table_path, field, where)
    print(f"Deleted {deleted} row(s).")


if __name__ == "__main__":
    main()
