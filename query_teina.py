"""View the submission and result rows for an id_teina without modifying them."""

import argparse
import logging
import os
import shutil

from config import ACTIVE_ENVIRONMENT_NAME, ENVIRONMENTS


TABLES = (
    "dbo.nh_t_teinat_mapot_hesder",
    "DBO.NH_TG_HESDERIM_MUTSAOT",
    "DBO.NH_TG_HESDERIM",
    "DBO.NH_TG_HESDER_MUTSAOT_SHUMA",
)


def prompt_for_id(arcpy, sde_connection):
    table_path = os.path.join(sde_connection, TABLES[0])
    if not arcpy.Exists(table_path):
        raise RuntimeError(f"Table not found or inaccessible: {table_path}")

    print("\nLatest 10 submission IDs (highest id_teina first):")
    with arcpy.da.SearchCursor(
        table_path, ["id_teina"], sql_clause=("TOP 10", "ORDER BY id_teina DESC")
    ) as cursor:
        found = False
        for (id_teina,) in cursor:
            print(f"  {id_teina}")
            found = True
    if not found:
        print("  No submissions found.")

    while True:
        value = input("\nEnter id_teina to inspect: ")
        try:
            return int(value)
        except ValueError:
            print("Invalid ID. Enter a whole number.")


def print_table(names, rows):
    if not rows:
        print("No rows found.")
        return

    text_rows = [[str(value) if value is not None else "NULL" for value in row] for row in rows]
    terminal_width = shutil.get_terminal_size(fallback=(120, 24)).columns
    row_width = max(3, len(str(len(rows))))
    max_width = max(1, min(32, terminal_width - row_width - 7))
    widths = [
        min(max_width, max(len(name), *(len(line) for row in text_rows for line in row[i].split("\n"))))
        for i, name in enumerate(names)
    ]

    groups = []
    current = []
    used = row_width + 4
    for i, width in enumerate(widths):
        if current and used + width + 3 > terminal_width:
            groups.append(current)
            current = []
            used = row_width + 4
        current.append(i)
        used += width + 3
    groups.append(current)

    def wrapped(value, width):
        return [
            line[start:start + width]
            for line in value.split("\n")
            for start in range(0, max(1, len(line)), width)
        ]

    for group in groups:
        column_widths = [row_width] + [widths[i] for i in group]
        border = "+" + "+".join("-" * (width + 2) for width in column_widths) + "+"

        def print_row(values):
            lines = [wrapped(value, width) for value, width in zip(values, column_widths)]
            for line_number in range(max(map(len, lines))):
                cells = [
                    (cell[line_number] if line_number < len(cell) else "").ljust(width)
                    for cell, width in zip(lines, column_widths)
                ]
                print("| " + " | ".join(cells) + " |")

        print(border)
        print_row(["Row"] + [names[i] for i in group])
        print(border)
        for row_number, row in enumerate(text_rows, 1):
            print_row([str(row_number)] + [row[i] for i in group])
            print(border)


def table_fields(arcpy, sde_connection, table):
    table_path = os.path.join(sde_connection, table)
    if not arcpy.Exists(table_path):
        raise RuntimeError(f"Table not found or inaccessible: {table_path}")
    fields = arcpy.ListFields(table_path)
    excluded = [field.name for field in fields if field.type in ("Geometry", "Blob", "Raster")]
    names = [field.name for field in fields if field.type not in ("Geometry", "Blob", "Raster")]
    id_field = next((name for name in names if name.lower() == "id_teina"), None)
    if id_field is None:
        raise RuntimeError(f"No id_teina field in {table_path}")
    names = [id_field] + [name for name in names if name != id_field]
    return table_path, names, excluded, id_field


def query_recent_submissions(arcpy, sde_connection):
    table = TABLES[0]
    table_path, names, excluded, id_field = table_fields(arcpy, sde_connection, table)
    order_field = arcpy.AddFieldDelimiters(table_path, id_field)
    with arcpy.da.SearchCursor(
        table_path, names, sql_clause=("TOP 10", f"ORDER BY {order_field} DESC")
    ) as cursor:
        rows = list(cursor)
    return table, names, excluded, rows


def query_results(arcpy, sde_connection, id_teina):
    for table in TABLES:
        table_path, names, excluded, id_field = table_fields(arcpy, sde_connection, table)
        where = f"{arcpy.AddFieldDelimiters(table_path, id_field)} = {int(id_teina)}"
        with arcpy.da.SearchCursor(table_path, names, where) as cursor:
            rows = list(cursor)
        yield table, names, excluded, rows


def print_results(arcpy, sde_connection, id_teina):
    for table, names, excluded, rows in query_results(arcpy, sde_connection, id_teina):
        print(f"\n=== {table} ===")
        if excluded:
            print(f"Excluded geometry/binary fields: {', '.join(excluded)}")
        print_table(names, rows)
        print(f"\nTotal rows: {len(rows)}")


def create_results_window(root, recent, load_results, environment, initial_id=None):
    import tkinter as tk
    from tkinter import messagebox, ttk

    root.title(f"Submission results - {environment}")
    root.geometry("1400x900")
    root.columnconfigure(0, weight=1)
    root.rowconfigure(1, weight=1)

    controls = ttk.Frame(root, padding=8)
    controls.grid(row=0, column=0, sticky="ew")
    ttk.Label(controls, text="id_teina:").pack(side="left")
    id_entry = ttk.Entry(controls, width=15)
    id_entry.pack(side="left", padx=5)
    status = tk.StringVar(value="Select a submission or enter an ID.")
    ttk.Label(controls, textvariable=status).pack(side="left", padx=10)

    grid = ttk.Frame(root, padding=(8, 0))
    grid.grid(row=1, column=0, sticky="nsew")
    for index in range(2):
        grid.columnconfigure(index, weight=1, uniform="tables")
        grid.rowconfigure(index, weight=1, uniform="tables")

    details_frame = ttk.LabelFrame(root, text="Selected row details", padding=5)
    details_frame.grid(row=2, column=0, sticky="ew", padx=8, pady=8)
    details_frame.columnconfigure(0, weight=1)
    details = tk.Text(details_frame, height=6, wrap="word", state="disabled")
    detail_scroll = ttk.Scrollbar(details_frame, orient="vertical", command=details.yview)
    details.configure(yscrollcommand=detail_scroll.set)
    details.grid(row=0, column=0, sticky="ew")
    detail_scroll.grid(row=0, column=1, sticky="ns")

    trees = []
    labels = []
    table_data = [None] * 4
    for index, title in enumerate(("Latest submissions", "Parcels", "Boundary", "Shuma")):
        frame = ttk.LabelFrame(grid, text=title, padding=5)
        frame.grid(row=index // 2, column=index % 2, sticky="nsew", padx=3, pady=3)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(1, weight=1)
        label = ttk.Label(frame, text="Select a submission")
        label.grid(row=0, column=0, sticky="w")
        tree = ttk.Treeview(frame, show="headings", selectmode="browse")
        vertical = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        horizontal = ttk.Scrollbar(frame, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        tree.grid(row=1, column=0, sticky="nsew")
        vertical.grid(row=1, column=1, sticky="ns")
        horizontal.grid(row=2, column=0, sticky="ew")
        trees.append(tree)
        labels.append(label)

    def set_table(index, result):
        table_data[index] = result
        tree = trees[index]
        tree.delete(*tree.get_children())
        if result is None:
            tree.configure(columns=())
            labels[index].configure(text="No results loaded")
            return
        table, names, excluded, rows = result
        columns = [f"field_{i}" for i in range(len(names))]
        tree.configure(columns=columns)
        for column, name in zip(columns, names):
            tree.heading(column, text=name)
            tree.column(column, width=max(100, min(240, len(name) * 9)), stretch=False)
        for row_index, row in enumerate(rows):
            values = [str(value) if value is not None else "NULL" for value in row]
            tree.insert("", "end", iid=str(row_index), values=values)
        description = f"{table} - {len(rows)} row(s)"
        if excluded:
            description += f" | Excluded: {', '.join(excluded)}"
        labels[index].configure(text=description)

    def show_row_details(names, rows):
        details.configure(state="normal")
        details.delete("1.0", "end")
        if not rows:
            details.insert("end", "No submission record found.\n")
        for row_index, row in enumerate(rows, 1):
            if len(rows) > 1:
                details.insert("end", f"Row {row_index}:\n")
            for name, value in zip(names, row):
                details.insert("end", f"{name}: {'NULL' if value is None else value}\n")
        details.configure(state="disabled")

    def show_details(index):
        selection = trees[index].selection()
        result = table_data[index]
        if not selection or result is None:
            return
        _, names, _, rows = result
        show_row_details(names, [rows[int(selection[0])]])

    def load_id(id_teina, show_submission=False):
        for index in range(1, 4):
            set_table(index, None)
        details.configure(state="normal")
        details.delete("1.0", "end")
        details.configure(state="disabled")
        status.set(f"Loading id_teina={id_teina}...")
        root.update_idletasks()
        try:
            results = list(load_results(id_teina))
            if len(results) != 4:
                raise RuntimeError("Expected results for four tables")
            for index, result in enumerate(results[1:], 1):
                set_table(index, result)
        except Exception as error:
            for index in range(1, 4):
                set_table(index, None)
            logging.exception("Failed to load results for id_teina=%s", id_teina)
            status.set(f"Failed to load id_teina={id_teina}")
            messagebox.showerror("Query failed", str(error), parent=root)
            return
        if show_submission:
            _, names, _, rows = results[0]
            show_row_details(names, rows)
        status.set(f"Showing results for id_teina={id_teina}")

    def select_submission(event):
        selection = trees[0].selection()
        if not selection:
            return
        _, names, _, rows = recent
        id_index = next(i for i, name in enumerate(names) if name.lower() == "id_teina")
        id_teina = int(rows[int(selection[0])][id_index])
        id_entry.delete(0, "end")
        id_entry.insert(0, str(id_teina))
        load_id(id_teina)
        show_details(0)

    def load_entered_id():
        try:
            id_teina = int(id_entry.get())
        except ValueError:
            messagebox.showerror("Invalid ID", "Enter a whole number.", parent=root)
            return
        trees[0].selection_remove(trees[0].selection())
        load_id(id_teina, show_submission=True)

    ttk.Button(controls, text="Load ID", command=load_entered_id).pack(side="left")
    id_entry.bind("<Return>", lambda event: load_entered_id())
    set_table(0, recent)
    trees[0].bind("<<TreeviewSelect>>", select_submission)
    for index in range(1, 4):
        trees[index].bind("<<TreeviewSelect>>", lambda event, index=index: show_details(index))

    if initial_id is not None:
        id_entry.insert(0, str(initial_id))
        load_entered_id()

    return trees


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("id_teina", type=int, nargs="?", help="Submission ID to inspect")
    parser.add_argument("--console", action="store_true", help="Print tables instead of opening the GUI")
    parser.add_argument(
        "--environment",
        choices=sorted(ENVIRONMENTS),
        default=ACTIVE_ENVIRONMENT_NAME,
        help="Database environment (default: active environment in config.py)",
    )
    args = parser.parse_args()

    import arcpy

    sde_connection = ENVIRONMENTS[args.environment]["SDE_CONNECTION"]
    print(f"Environment: {args.environment}")
    id_teina = args.id_teina
    if args.console:
        if id_teina is None:
            id_teina = prompt_for_id(arcpy, sde_connection)
        print(f"id_teina: {id_teina}")
        print_results(arcpy, sde_connection, id_teina)
    else:
        import tkinter as tk

        recent = query_recent_submissions(arcpy, sde_connection)
        root = tk.Tk()
        def load_results(selected_id):
            return query_results(arcpy, sde_connection, selected_id)

        create_results_window(root, recent, load_results, args.environment, id_teina)
        root.mainloop()


if __name__ == "__main__":
    main()
