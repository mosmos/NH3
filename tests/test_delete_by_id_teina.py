import argparse
import contextlib
import io
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import Delete_By_ID_TEINA as delete


class DeleteByIdTeinaTests(unittest.TestCase):
    def setUp(self):
        self.arcpy = MagicMock()
        self.arcpy.Exists.return_value = True
        self.arcpy.ListFields.return_value = [SimpleNamespace(name="ID_TEINA")]
        self.arcpy.AddFieldDelimiters.return_value = "[ID_TEINA]"
        self.arcpy.Describe.return_value.isVersioned = False

    def test_query_requires_table_and_id_field(self):
        self.arcpy.Exists.return_value = False
        with self.assertRaisesRegex(RuntimeError, "not found or inaccessible"):
            delete.prepare_query(self.arcpy, "test.sde", "dbo.test", 42)
        self.arcpy.Exists.return_value = True
        self.arcpy.ListFields.return_value = [SimpleNamespace(name="other")]
        with self.assertRaisesRegex(RuntimeError, "No id_teina field"):
            delete.prepare_query(self.arcpy, "test.sde", "dbo.test", 42)

    def test_delete_uses_id_filter_and_versioned_edit_session(self):
        self.arcpy.Describe.return_value.isVersioned = True
        path, field, where = delete.prepare_query(self.arcpy, "test.sde", "dbo.test", 42)
        cursor = self.arcpy.da.UpdateCursor.return_value.__enter__.return_value
        cursor.__iter__.return_value = iter([(42,), (42,)])
        self.assertEqual(delete.delete_rows(self.arcpy, "test.sde", path, field, where), 2)
        self.arcpy.da.Editor.assert_called_once_with("test.sde", True)
        self.arcpy.da.UpdateCursor.assert_called_once_with(path, ["ID_TEINA"], "[ID_TEINA] = 42")
        self.assertEqual(cursor.deleteRow.call_count, 2)

    def test_preview_counts_only_rows_matching_id(self):
        cursor = self.arcpy.da.SearchCursor.return_value.__enter__.return_value
        cursor.__iter__.return_value = iter([(42,), (42,)])
        self.assertEqual(delete.count_rows(self.arcpy, "table", "ID_TEINA", "[ID_TEINA] = 42"), 2)
        self.arcpy.da.SearchCursor.assert_called_once_with("table", ["ID_TEINA"], "[ID_TEINA] = 42")

    def test_exception_is_passed_to_editor_for_rollback(self):
        cursor = self.arcpy.da.UpdateCursor.return_value.__enter__.return_value
        cursor.__iter__.return_value = iter([(42,)])
        cursor.deleteRow.side_effect = RuntimeError("delete failed")
        with self.assertRaisesRegex(RuntimeError, "delete failed"):
            delete.delete_rows(self.arcpy, "test.sde", "table", "ID_TEINA", "[ID_TEINA] = 42")
        exit_args = self.arcpy.da.Editor.return_value.__exit__.call_args.args
        self.assertIs(exit_args[0], RuntimeError)

    def test_confirmation_is_required_and_empty_results_are_skipped(self):
        for count, confirmation, expected in [(2, "no", False), (2, "DELETE 42", True), (0, "", False)]:
            with self.subTest(count=count, confirmation=confirmation), \
                 patch.object(sys, "argv", ["Delete_By_ID_TEINA.py", "dbo.test", "42", "--environment", "ppr"]), \
                 patch.dict(sys.modules, {"arcpy": self.arcpy}), \
                 patch.object(delete, "count_rows", return_value=count), \
                 patch.object(delete, "delete_rows", return_value=2) as remove, \
                 patch("builtins.input", return_value=confirmation) as prompt, \
                 contextlib.redirect_stdout(io.StringIO()):
                delete.main()
                self.assertEqual(remove.called, expected)
                self.assertEqual(prompt.called, bool(count))

    def test_invalid_table_name_is_rejected(self):
        with self.assertRaises(argparse.ArgumentTypeError) as error:
            delete.table_name(r"..\other.sde\table")
        self.assertIn("table name", str(error.exception))


if __name__ == "__main__":
    unittest.main()
