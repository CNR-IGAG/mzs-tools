# -----------------------------------------------------------------------------
# Copyright (C) 2018-2026, CNR-IGAG LabGIS <labgis@igag.cnr.it>
# Copyright (C) 2027, F. Pennica, G. Cosentino
# This file is part of MzS Tools.
#
# MzS Tools is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# MzS Tools is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with MzS Tools.  If not, see <https://www.gnu.org/licenses/>.
# -----------------------------------------------------------------------------

"""Unit tests of the batch inserts and of the Java lookup of AccessDbConnection."""

from unittest.mock import MagicMock

import pytest

from mzs_tools.tasks.access_db_connection import AccessDbConnection, find_latest_java
from mzs_tools.tasks.import_siti_common import normalize_decimal


@pytest.fixture
def conn():
    """AccessDbConnection with a mocked JDBC connection."""
    conn = AccessDbConnection.__new__(AccessDbConnection)
    conn.log = MagicMock()
    conn.logger = MagicMock()
    conn.connection = MagicMock()
    conn.cursor = MagicMock()
    return conn


def _curva(i):
    return (i, i, 1.0, 0.5, 1.5)


def test_rows_are_committed_once_per_table(conn):
    """UCanAccess rewrites the .mdb file on every commit."""
    errors = conn.insert_curve([_curva(i) for i in range(5)])

    assert errors == []
    assert conn.cursor.execute.call_count == 5
    conn.connection.commit.assert_called_once()


def test_failing_rows_are_reported_and_do_not_stop_the_batch(conn):
    conn.cursor.execute.side_effect = [None, RuntimeError("duplicate"), None]

    errors = conn.insert_curve([_curva(i) for i in range(3)])

    assert [(row_id, str(e)) for row_id, e in errors] == [(1, "duplicate")]
    assert conn.cursor.execute.call_count == 3
    conn.connection.commit.assert_called_once()


def test_dates_are_validated_before_insert(conn):
    row = (1, "099999P1", "099", "999", "Via", 1.0, 2.0, "A", "B", "", "C", "06/11/2024", "note")

    conn.insert_siti_puntuali([row])

    sql, values = conn.cursor.execute.call_args.args
    assert sql.startswith("INSERT INTO [Sito_Puntuale]")
    assert values[11] == "2024-11-06"


def test_failed_commit_is_rolled_back(conn):
    conn.connection.commit.side_effect = RuntimeError("disk full")

    with pytest.raises(RuntimeError):
        conn.insert_curve([_curva(1)])

    conn.connection.rollback.assert_called_once()


def test_long_free_text_is_truncated_to_the_mdb_column_size(conn):
    """A note longer than the MDB column must not discard the site (and, with it, all its surveys)."""
    note = "[MzS Tools] import note\n" + "x" * 300
    row = (1, "099999P1", "099", "999", "Via", 1.0, 2.0, "A", "B", "", "C", "", note)

    errors = conn.insert_siti_puntuali([row])

    assert errors == []
    _sql, values = conn.cursor.execute.call_args.args
    assert values[12] == note[:255]
    message = conn.logger.warning.call_args.args[0]
    assert "099999P1" in message and "note_sito" in message


def test_codes_and_short_text_are_not_changed(conn):
    """Only free-text columns are truncated: a too long ID must still fail, not be cut."""
    row = (1, "099999P1" * 3, "099", "999", "Via", 1.0, 2.0, "A", "B", "", "C", "", "short note")

    conn.insert_siti_puntuali([row])

    _sql, values = conn.cursor.execute.call_args.args
    assert values[1] == "099999P1" * 3
    assert values[12] == "short note"
    conn.logger.warning.assert_not_called()


def test_find_latest_java_handles_absolute_patterns(tmp_path):
    """Path().glob() raises NotImplementedError on absolute patterns."""
    for version in ("jdk-11.0.2", "jdk-17.0.1", "jdk-8"):
        exe = tmp_path / version / "bin" / "java.exe"
        exe.parent.mkdir(parents=True)
        exe.touch()

    assert find_latest_java(str(tmp_path / "jdk*" / "bin" / "java.exe")) == str(
        tmp_path / "jdk-8" / "bin" / "java.exe"
    )
    assert find_latest_java(str(tmp_path / "jre*" / "bin" / "java.exe")) is None


@pytest.mark.parametrize(
    "text, expected",
    [("1,5", "1.5"), ("1.5", "1.5"), ("0", "0.0"), ("1.234,5", "1234.5"), ("1,234.5", "1234.5"), ("abc", None)],
)
def test_normalize_decimal(text, expected):
    assert normalize_decimal(text) == expected
