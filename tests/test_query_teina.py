import contextlib
import io
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import query_teina


class QueryTeinaTests(unittest.TestCase):
    def test_main_opens_gui_by_default(self):
        arcpy = MagicMock()
        tkinter = MagicMock()
        recent = ("table", ["id_teina"], [], [(204,)])
        with patch.object(sys, "argv", ["query_teina.py", "204"]), \
             patch.dict(sys.modules, {"arcpy": arcpy, "tkinter": tkinter}), \
             patch.object(query_teina, "query_recent_submissions", return_value=recent) as query, \
             patch.object(query_teina, "create_results_window") as create, \
             contextlib.redirect_stdout(io.StringIO()):
            query_teina.main()
        query.assert_called_once()
        self.assertEqual(create.call_args.args[1], recent)
        self.assertEqual(create.call_args.args[4], 204)
        tkinter.Tk.return_value.mainloop.assert_called_once()

    def test_gui_selection_refreshes_results_and_shows_row_details(self):
        try:
            import tkinter as tk
            from tkinter import ttk
        except ImportError as error:
            self.skipTest(f"Tkinter unavailable: {error}")
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tkinter display unavailable: {error}")
        root.withdraw()
        self.addCleanup(root.destroy)
        recent = (query_teina.TABLES[0], ["id_teina", "message", "optional"], [],
                  [(204, "line one\nline two", None), (203, "older", None)])
        def results(id_teina):
            return [(table, ["id_teina", "value"], [], [(id_teina, f"result-{id_teina}")])
                    for table in query_teina.TABLES]
        load = MagicMock(side_effect=results)
        trees = query_teina.create_results_window(root, recent, load, "ppr")
        root.update()
        self.assertEqual(len(trees), 4)
        self.assertEqual(len(trees[0].get_children()), 2)

        def descendants(widget):
            for child in widget.winfo_children():
                yield child
                yield from descendants(child)

        widgets = list(descendants(root))
        details = next(widget for widget in widgets if isinstance(widget, tk.Text))
        trees[0].selection_set("0")
        root.update()
        load.assert_called_with(204)
        for tree in trees[1:]:
            self.assertEqual(tree.item("0", "values"), ("204", "result-204"))
        self.assertIn("message: line one\nline two", details.get("1.0", "end"))
        self.assertIn("optional: NULL", details.get("1.0", "end"))
        trees[0].selection_set("1")
        root.update()
        load.assert_called_with(203)
        for tree in trees[1:]:
            self.assertEqual(tree.item("0", "values"), ("203", "result-203"))
        trees[1].selection_set("0")
        root.update()
        self.assertIn("value: result-203", details.get("1.0", "end"))
        entry = next(widget for widget in widgets if isinstance(widget, ttk.Entry))
        button = next(widget for widget in widgets if isinstance(widget, ttk.Button))
        entry.delete(0, "end")
        entry.insert(0, "12")
        button.invoke()
        root.update()
        load.assert_called_with(12)
        self.assertFalse(trees[0].selection())
        self.assertEqual(trees[1].item("0", "values"), ("12", "result-12"))
        self.assertNotIn("result-203", details.get("1.0", "end"))
        self.assertIn("value: result-12", details.get("1.0", "end"))

        load.side_effect = RuntimeError("database offline")
        with patch("tkinter.messagebox.showerror") as error, \
             patch("logging.exception"):
            trees[0].selection_set("0")
            root.update()
        error.assert_called_once()
        for tree in trees[1:]:
            self.assertEqual(tree.get_children(), ())

    def test_recent_submissions_query_uses_top_ten_descending(self):
        arcpy = MagicMock()
        arcpy.Exists.return_value = True
        arcpy.ListFields.return_value = [
            SimpleNamespace(name="version", type="Integer"),
            SimpleNamespace(name="ID_TEINA", type="Integer"),
        ]
        arcpy.AddFieldDelimiters.return_value = "[ID_TEINA]"
        cursor = arcpy.da.SearchCursor.return_value.__enter__.return_value
        cursor.__iter__.return_value = iter([(204, 0), (203, 1)])
        result = query_teina.query_recent_submissions(arcpy, "test.sde")
        self.assertEqual(result[3], [(204, 0), (203, 1)])
        self.assertEqual(arcpy.da.SearchCursor.call_args.args[1], ["ID_TEINA", "version"])
        self.assertEqual(arcpy.da.SearchCursor.call_args.kwargs["sql_clause"],
                         ("TOP 10", "ORDER BY [ID_TEINA] DESC"))

    def test_main_prompts_only_when_id_is_not_supplied(self):
        arcpy = MagicMock()
        for arguments, expected_id, should_prompt in [
            (["query_teina.py", "--console"], 42, True),
            (["query_teina.py", "7", "--console"], 7, False),
        ]:
            with self.subTest(arguments=arguments), \
                 patch.object(sys, "argv", arguments), \
                 patch.dict(sys.modules, {"arcpy": arcpy}), \
                 patch.object(query_teina, "prompt_for_id", return_value=42) as prompt, \
                 patch.object(query_teina, "print_results") as results, \
                 contextlib.redirect_stdout(io.StringIO()):
                query_teina.main()
                self.assertEqual(prompt.called, should_prompt)
                self.assertEqual(results.call_args.args[2], expected_id)

    def test_interactive_mode_lists_recent_ids_and_reprompts(self):
        arcpy = MagicMock()
        arcpy.Exists.return_value = True
        cursor = arcpy.da.SearchCursor.return_value.__enter__.return_value
        cursor.__iter__.return_value = iter([(12,), (11,)])
        output = io.StringIO()

        with contextlib.redirect_stdout(output), patch("builtins.input", side_effect=["bad", "42"]):
            selected = query_teina.prompt_for_id(arcpy, "test.sde")

        self.assertEqual(selected, 42)
        self.assertIn("  12\n  11", output.getvalue())
        self.assertIn("Invalid ID", output.getvalue())
        self.assertEqual(
            arcpy.da.SearchCursor.call_args.kwargs["sql_clause"],
            ("TOP 10", "ORDER BY id_teina DESC"),
        )

    def test_interactive_mode_handles_no_submissions(self):
        arcpy = MagicMock()
        arcpy.Exists.return_value = True
        arcpy.da.SearchCursor.return_value.__enter__.return_value.__iter__.return_value = iter([])
        output = io.StringIO()
        with contextlib.redirect_stdout(output), patch("builtins.input", return_value="42"):
            self.assertEqual(query_teina.prompt_for_id(arcpy, "test.sde"), 42)
        self.assertIn("No submissions found", output.getvalue())

    def test_queries_all_tables_and_prints_rows_and_empty_results(self):
        arcpy = MagicMock()
        arcpy.Exists.return_value = True
        arcpy.ListFields.return_value = [
            SimpleNamespace(name="ID_TEINA", type="Integer"),
            SimpleNamespace(name="version", type="Integer"),
            SimpleNamespace(name="Shape", type="Geometry"),
        ]
        cursor = arcpy.da.SearchCursor.return_value.__enter__.return_value
        cursor.__iter__.side_effect = [iter([(42, 0), (42, -1)]), iter([]), iter([]), iter([])]
        arcpy.AddFieldDelimiters.return_value = "[ID_TEINA]"
        output = io.StringIO()

        with contextlib.redirect_stdout(output):
            query_teina.print_results(arcpy, "test.sde", 42)

        self.assertEqual(arcpy.da.SearchCursor.call_count, 4)
        for call, table in zip(arcpy.da.SearchCursor.call_args_list, query_teina.TABLES):
            self.assertTrue(call.args[0].endswith(table))
            self.assertEqual(call.args[1:], (["ID_TEINA", "version"], "[ID_TEINA] = 42"))
        self.assertIn("| 2   | 42", output.getvalue())
        self.assertIn("| -1", output.getvalue())
        self.assertIn("Excluded geometry/binary fields: Shape", output.getvalue())
        self.assertIn("Total rows: 2", output.getvalue())
        self.assertEqual(output.getvalue().count("Total rows: 0"), 3)

    def test_table_wraps_values_and_splits_wide_tables_with_row_numbers(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), \
             patch("shutil.get_terminal_size", return_value=os.terminal_size((30, 24))):
            query_teina.print_table(
                ["first", "second", "third"], [(123, "x" * 25, None), (456, "abc\ndef", "last")]
            )
        lines = output.getvalue().splitlines()
        self.assertTrue(all(len(line) <= 30 for line in lines))
        self.assertIn("x" * 20, output.getvalue())
        self.assertIn("xxxxx", output.getvalue())
        self.assertIn("NULL", output.getvalue())
        self.assertIn("abc", output.getvalue())
        self.assertIn("def", output.getvalue())
        self.assertGreater(output.getvalue().count("| Row"), 1)

    def test_missing_table_is_an_error(self):
        arcpy = MagicMock()
        arcpy.Exists.return_value = False
        with self.assertRaisesRegex(RuntimeError, "not found or inaccessible"):
            query_teina.print_results(arcpy, "test.sde", 42)
        arcpy.da.SearchCursor.assert_not_called()

    def test_missing_id_field_is_an_error(self):
        arcpy = MagicMock()
        arcpy.Exists.return_value = True
        arcpy.ListFields.return_value = [SimpleNamespace(name="other", type="String")]
        with self.assertRaisesRegex(RuntimeError, "No id_teina field"):
            query_teina.print_results(arcpy, "test.sde", 42)


if __name__ == "__main__":
    unittest.main()
