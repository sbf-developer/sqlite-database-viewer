"""Read SQLite data and schema without changing the source database."""

import re
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from time import monotonic


PAGE_SIZE = 200
MAX_PAGE_SIZE = 5_000
NUMBER_TEXT = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


@dataclass(frozen=True)
class Relation:
    name: str
    kind: str
    without_rowid: bool


@dataclass(frozen=True)
class Column:
    name: str
    declared_type: str
    not_null: bool
    default: str | None
    primary_key: int
    hidden: int


@dataclass(frozen=True)
class ForeignKey:
    key: int
    position: int
    source: str
    target_table: str
    target_column: str | None


@dataclass(frozen=True)
class TableInfo:
    columns: tuple[Column, ...]
    foreign_keys: tuple[ForeignKey, ...]
    definition: str


@dataclass(frozen=True)
class Page:
    columns: tuple[str, ...]
    rows: tuple[tuple, ...]
    has_next: bool


@dataclass(frozen=True)
class RowFilter:
    column: str
    value: str


def quote_identifier(name):
    return '"' + name.replace('"', '""') + '"'


class SQLiteSource:
    def __init__(self, path):
        self.path = Path(path).resolve(strict=True)

    @contextmanager
    def connect(self):
        connection = sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True, timeout=2)
        try:
            connection.execute("PRAGMA query_only = ON")
            connection.execute("PRAGMA trusted_schema = OFF")
            connection.text_factory = lambda value: value.decode("utf-8", errors="surrogateescape")
            deadline = monotonic() + 10
            connection.set_progress_handler(lambda: monotonic() > deadline, 10_000)
            yield connection
        finally:
            connection.close()

    def relations(self):
        with self.connect() as db:
            relations = [
                Relation(name, kind, bool(without_rowid))
                for _, name, kind, _, without_rowid, _ in db.execute("PRAGMA main.table_list")
                if not name.startswith("sqlite_") and kind != "shadow"
            ]
        return tuple(sorted(relations, key=lambda relation: relation.name.casefold()))

    def schema(self, relation):
        with self.connect() as db:
            columns = tuple(
                Column(name, declared_type, bool(not_null), default, pk, hidden)
                for _, name, declared_type, not_null, default, pk, hidden in db.execute(
                    "SELECT * FROM pragma_table_xinfo(?, 'main')", (relation.name,)
                )
            )
            foreign_keys = tuple(
                ForeignKey(key, seq, source, table, target)
                for key, seq, table, source, target, *_ in db.execute(
                    "SELECT * FROM pragma_foreign_key_list(?, 'main')", (relation.name,)
                )
            )
            record = db.execute(
                "SELECT sql FROM main.sqlite_schema WHERE name = ? AND type IN ('table', 'view')",
                (relation.name,),
            ).fetchone()
        if not record or not columns:
            raise sqlite3.OperationalError("This object is no longer available. Reopen the database to refresh the list.")
        return TableInfo(columns, foreign_keys, record[0] or "")

    def page(self, relation, info, index, size=PAGE_SIZE, row_filter=None):
        names = {column.name.lower() for column in info.columns}
        primary_key = sorted((column for column in info.columns if column.primary_key), key=lambda column: column.primary_key)
        rowid = next((name for name in ("_rowid_", "rowid", "oid") if name not in names), None)

        if relation.kind == "table" and not relation.without_rowid and rowid:
            order_by = "entry." + quote_identifier(rowid)
        elif relation.kind == "table" and relation.without_rowid:
            order_by = ", ".join(quote_identifier(column.name) for column in primary_key)
        else:
            visible_count = sum(column.hidden != 1 for column in info.columns)
            order_by = ", ".join(f"{position} COLLATE BINARY" for position in range(1, visible_count + 1))

        where = ""
        parameters = (size + 1, index * size)
        if row_filter is not None:
            column = next(column for column in info.columns if column.name == row_filter.column)
            reference = f"entry.{quote_identifier(column.name)}"
            where = f"WHERE {reference} = ? "
            parameters = (row_filter.value, *parameters)
            declared_type = column.declared_type.upper()
            has_no_affinity = not declared_type or (
                "BLOB" in declared_type
                and not any(part in declared_type for part in ("INT", "CHAR", "CLOB", "TEXT"))
            )
            numeric = row_filter.value.strip(" \t\n\r\f\v")
            if has_no_affinity and NUMBER_TEXT.fullmatch(numeric):
                # With no column affinity, SQLite does not compare the text parameter as a number.
                where += f"OR (typeof({reference}) IN ('integer', 'real') AND {reference} = CAST(? AS NUMERIC)) "
                parameters = (row_filter.value, numeric, size + 1, index * size)

        with self.connect() as db:
            cursor = db.execute(
                f"SELECT * FROM main.{quote_identifier(relation.name)} AS entry "
                f"{where}ORDER BY {order_by} LIMIT ? OFFSET ?",
                parameters,
            )
            columns = tuple(item[0] for item in cursor.description)
            rows = cursor.fetchall()
        return Page(columns, tuple(rows[:size]), len(rows) > size)


def text_for_screen(value):
    return "".join(
        character if character.isprintable() else repr(character)[1:-1]
        for character in value
    )


def preview(value):
    if value is None:
        return "NULL"
    if isinstance(value, bytes):
        return f"BLOB ({len(value):,} bytes)"
    if isinstance(value, str):
        if not value:
            return '""'
        return text_for_screen(value[:240]) + ("…" if len(value) > 240 else "")
    return str(value)


def inspect_value(value):
    if value is None:
        return "NULL", "NULL"
    if isinstance(value, bytes):
        return f"BLOB · {len(value):,} bytes · hexadecimal", value.hex(" ")
    if isinstance(value, str):
        return "TEXT · quoted with escapes", repr(value)
    if isinstance(value, int):
        return "INTEGER", str(value)
    return "REAL", repr(value)
