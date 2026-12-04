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

import sqlite3
from contextlib import closing
from pathlib import PureWindowsPath
from types import SimpleNamespace

import pytest

from mzs_tools.tasks.attachments_task import AttachmentsTask, project_relative_posix


def test_project_relative_posix_windows_paths():
    project = PureWindowsPath("C:\\Progetti\\057001_Accumoli")
    path = project / "Allegati" / "Documenti" / "x.pdf"

    assert project_relative_posix(path, project) == "./Allegati/Documenti/x.pdf"


@pytest.fixture
def attachments_task(qgis_app, tmp_path):
    db_path = tmp_path / "indagini.sqlite"
    with closing(sqlite3.connect(db_path)) as conn:
        conn.execute("CREATE TABLE indagini_puntuali (pkuid INTEGER PRIMARY KEY, id_spu TEXT, doc_ind TEXT)")
        conn.execute("INSERT INTO indagini_puntuali VALUES (1, '057001P1', ?)", ("Allegati\\Altro\\x.pdf",))
        conn.execute("INSERT INTO indagini_puntuali VALUES (2, '057001P2', ?)", ("Allegati/Documenti/y.pdf",))
        conn.commit()
    for folder, name in (("Altro", "x.pdf"), ("Documenti", "y.pdf")):
        (tmp_path / "Allegati" / folder).mkdir(parents=True)
        (tmp_path / "Allegati" / folder / name).write_text(name)

    task = AttachmentsTask(prepend_ids=False)
    task.prj_manager = SimpleNamespace(project_path=tmp_path, db_path=db_path)
    yield task
    task.spatialite_db_connection.close()


def stored_path(task, pkuid):
    cursor = task.get_spatialite_db_connection().cursor()
    try:
        cursor.execute("SELECT doc_ind FROM indagini_puntuali WHERE pkuid = ?", (pkuid,))
        return cursor.fetchone()[0]
    finally:
        cursor.close()


def test_moved_attachment_with_windows_separators_is_stored_as_relative_posix(attachments_task, tmp_path):
    # the stored path uses backslashes (as written on Windows) and has no "./" prefix
    attachments_task.process_attachment(
        "indagini_puntuali", 1, "057001P1", None, "Allegati\\Altro\\x.pdf", "Documenti"
    )

    assert (tmp_path / "Allegati" / "Documenti" / "x.pdf").read_text() == "x.pdf"
    assert stored_path(attachments_task, 1) == "./Allegati/Documenti/x.pdf"


def test_attachment_already_in_place_gets_normalised_path(attachments_task):
    attachments_task.process_attachment(
        "indagini_puntuali", 2, "057001P2", None, "Allegati/Documenti/y.pdf", "Documenti"
    )

    assert stored_path(attachments_task, 2) == "./Allegati/Documenti/y.pdf"
