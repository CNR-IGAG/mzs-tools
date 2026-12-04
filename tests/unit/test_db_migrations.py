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

"""Tests for the atomic, re-runnable database migrations (MzSProjectManager.update_db)."""

import zipfile
from pathlib import Path

import pytest

from mzs_tools.core import mzs_project_manager as mpm
from mzs_tools.core.constants import DB_MIGRATION_SCRIPTS
from mzs_tools.core.db_manager import DatabaseError, DatabaseManager
from mzs_tools.core.mzs_project_manager import MzSProjectManager

ARCHIVES_DIR = Path(__file__).parents[1] / "data" / "mzs_projects"
SCRIPTS_DIR = Path(mpm.DIR_PLUGIN_ROOT) / "data" / "sql_scripts"

ARCHIVES = {
    "0.7": "057001_Accumoli_v0.7_new.zip",
    "1.9.4": "057001_Accumoli_v1.9.4_imported.zip",
    "2.0.0": "057001_Accumoli_v2.0.0_new.zip",
    "2.0.5": "057001_Accumoli_v2.0.5_new.zip",
}


def extract_db(version: str, tmp_path: Path) -> Path:
    """Extract the project database of the test project of the given version."""
    with zipfile.ZipFile(ARCHIVES_DIR / ARCHIVES[version]) as zf:
        member = next(n for n in zf.namelist() if n.endswith("db/indagini.sqlite"))
        return Path(zf.extract(member, tmp_path))


@pytest.fixture
def make_manager(tmp_path):
    """Return a factory of detached project managers connected to the database of a test project."""
    managers = []

    def _make(version: str) -> MzSProjectManager:
        manager = MzSProjectManager()
        manager.is_detached = True
        manager.project_version = version
        manager.db_path = extract_db(version, tmp_path)
        manager.db_manager = DatabaseManager(manager.db_path)
        manager.db_manager.connect()
        managers.append(manager)
        return manager

    yield _make
    for manager in managers:
        manager.db_manager.disconnect()


def schema_snapshot(db: DatabaseManager) -> list[tuple]:
    return db.execute_query("SELECT type, name, sql FROM sqlite_master ORDER BY type, name")


def data_snapshot(db: DatabaseManager) -> dict[str, int]:
    # virtual tables are skipped: SpatiaLite's KNN2 needs a module that SpatiaLite < 5.1 (QGIS 3.34) does not have
    tables = [
        name
        for (name,) in db.execute_query(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND sql NOT LIKE 'CREATE VIRTUAL TABLE%'"
        )
        if not name.startswith("sqlite_") and name != "spatialite_history"  # SpatiaLite's own operations log
    ]
    return {name: db.get_row_count(name) for name in tables}


def scripts_after(version: str) -> list[str]:
    return [script for v, script in DB_MIGRATION_SCRIPTS.items() if mpm.is_version_older(version, v)]


@pytest.mark.parametrize("version", ["0.7", "1.9.4", "2.0.5"])
def test_each_migration_script_can_be_executed_twice(make_manager, version):
    """Running a script again (e.g. after an interrupted update) neither fails nor changes the database."""
    db = make_manager(version).db
    for script in scripts_after(version):
        db.execute_script_file(SCRIPTS_DIR / script)
        schema, data = schema_snapshot(db), data_snapshot(db)

        db.execute_script_file(SCRIPTS_DIR / script)

        assert schema_snapshot(db) == schema, script
        assert data_snapshot(db) == data, script


def test_update_db_can_be_repeated_after_the_project_update_failed(make_manager):
    """The DB update succeeded but the project update failed: versione.txt still holds the old version."""
    manager = make_manager("0.7")
    manager.update_db()
    schema, data = schema_snapshot(manager.db), data_snapshot(manager.db)
    n_history = manager.db.get_row_count("mzs_tools_update_history")
    assert manager.project_version == "0.7"

    manager.update_db()

    assert schema_snapshot(manager.db) == schema
    assert data_snapshot(manager.db) == {**data, "mzs_tools_update_history": n_history}


@pytest.fixture
def failing_script_dir(tmp_path, monkeypatch):
    """Patch the migrations: v2.0.1 (real script) followed by a script failing half-way."""
    scripts_dir = tmp_path / "plugin" / "data" / "sql_scripts"
    scripts_dir.mkdir(parents=True)
    (scripts_dir / "query_v201.sql").write_text((SCRIPTS_DIR / "query_v201.sql").read_text())
    bad_script = scripts_dir / "query_bad.sql"
    bad_script.write_text(
        """
        CREATE TABLE half_done (id INTEGER);
        INSERT INTO half_done VALUES (1);
        UPDATE tbl_tipo_gt SET descrizione = 'changed' WHERE cod = 'IS';
        INSERT INTO table_that_does_not_exist VALUES (1);
        """
    )
    monkeypatch.setattr(mpm, "DIR_PLUGIN_ROOT", tmp_path / "plugin")
    monkeypatch.setattr(mpm, "DB_MIGRATION_SCRIPTS", {"2.0.1": "query_v201.sql", "2.0.3": "query_bad.sql"})
    return bad_script


def test_failed_db_update_leaves_the_db_unchanged_and_can_be_repeated(make_manager, failing_script_dir):
    manager = make_manager("2.0.0")
    db = manager.db
    schema, data = schema_snapshot(db), data_snapshot(db)
    description = db.execute_query("SELECT descrizione FROM tbl_tipo_gt WHERE cod = 'IS'", fetch_mode="value")
    db_version = db.execute_query("SELECT db_version FROM mzs_tools_version", fetch_mode="value")

    with pytest.raises(DatabaseError):
        manager.update_db()

    assert schema_snapshot(db) == schema
    assert data_snapshot(db) == data
    assert db.execute_query("SELECT descrizione FROM tbl_tipo_gt WHERE cod = 'IS'", fetch_mode="value") == description
    assert db.execute_query("SELECT db_version FROM mzs_tools_version", fetch_mode="value") == db_version
    # the failure must not leave an open transaction behind
    assert not db.connection.in_transaction

    # fix the script: the update can be repeated
    failing_script_dir.write_text("CREATE TABLE IF NOT EXISTS half_done (id INTEGER);")
    manager.update_db()

    assert db.table_exists("half_done")
    assert db.execute_query("SELECT db_version FROM mzs_tools_version", fetch_mode="value") == mpm.__base_version__
    notes = [n for (n,) in db.execute_query("SELECT notes FROM mzs_tools_update_history")]
    assert notes == ["executed script query_v201.sql", "executed script query_bad.sql"]


def test_update_db_reads_the_schema_version_recorded_in_the_db(make_manager):
    manager = make_manager("2.0.5")
    assert manager._get_db_schema_version() == "2.0.5"
    manager.db.execute_update("INSERT OR REPLACE INTO mzs_tools_version (id, db_version) VALUES (1, '2.0.10')")
    assert manager._get_db_schema_version() == "2.0.10"
