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

"""Tests for the backup naming of MzSProjectManager: quick consecutive backups never collide."""

from datetime import datetime
from unittest.mock import Mock

import pytest

from mzs_tools.core import mzs_project_manager as mpm
from mzs_tools.core.mzs_project_manager import MzSProjectManager


class FrozenDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 12, 4, 10, 30, 15)


@pytest.fixture
def manager(tmp_path, monkeypatch):
    monkeypatch.setattr(mpm, "datetime", FrozenDatetime)
    project_path = tmp_path / "057001_Accumoli"
    (project_path / "db").mkdir(parents=True)
    (project_path / "db" / "indagini.sqlite").write_bytes(b"db")
    (project_path / "progetto_MS.qgz").write_bytes(b"qgz")

    manager = MzSProjectManager()
    manager.project_path = project_path
    manager.db_path = project_path / "db" / "indagini.sqlite"
    manager.project_version = "2.0.8"
    manager.current_project = Mock(
        baseName=Mock(return_value="progetto_MS"),
        absoluteFilePath=Mock(return_value=str(project_path / "progetto_MS.qgz")),
    )
    return manager


def test_backup_project_twice_in_the_same_minute(manager):
    first = manager.backup_project()
    second = manager.backup_project()
    third = manager.backup_project()

    assert first.name == "057001_Accumoli_backup_v2.0.8_2026_12_04_10_30"
    assert second.name == f"{first.name}_1"
    assert third.name == f"{first.name}_2"
    assert all((path / "progetto_MS.qgz").exists() for path in (first, second, third))


def test_backup_database_twice_in_the_same_second(manager):
    first = manager.backup_database()
    second = manager.backup_database()

    assert first.name == "indagini_backup_v2.0.8_2026_12_04_10_30_15.sqlite"
    assert second.name == "indagini_backup_v2.0.8_2026_12_04_10_30_15_1.sqlite"
    assert first.read_bytes() == second.read_bytes() == b"db"


def test_backup_qgis_project_twice_in_the_same_minute(manager):
    first = manager.backup_qgis_project()
    second = manager.backup_qgis_project()

    assert first.name == "progetto_MS_backup_v2.0.8_2026_12_04-10_30.qgz"
    assert second.name == "progetto_MS_backup_v2.0.8_2026_12_04-10_30_1.qgz"
    assert first.exists() and second.exists()
