import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from sqlite_source import RowFilter, SQLiteSource


class ExactLookupTests(unittest.TestCase):
    def test_numeric_id_in_view_with_no_column_type(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "database.sqlite"
            with closing(sqlite3.connect(path)) as db:
                db.execute(
                    "CREATE VIEW records AS "
                    "SELECT 529960 AS id UNION ALL SELECT '529960' UNION ALL "
                    "SELECT '0529960' UNION ALL SELECT 0"
                )
            source = SQLiteSource(path)
            relation, = source.relations()
            info = source.schema(relation)
            result = source.page(relation, info, 0, row_filter=RowFilter("id", "529960"))
            self.assertEqual(result.rows, ((529960,), ("529960",)))
            invalid = source.page(relation, info, 0, row_filter=RowFilter("id", "529960xyz"))
            self.assertEqual(invalid.rows, ())


if __name__ == "__main__":
    unittest.main()
