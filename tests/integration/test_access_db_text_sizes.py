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

"""Export of long free-text values into the real CdI_Tabelle MDB template (UCanAccess)."""

import logging
import shutil

import pytest

from mzs_tools.__about__ import DIR_PLUGIN_ROOT
from mzs_tools.tasks.access_db_connection import AccessDbConnection


@pytest.fixture
def mdb_connection(qgis_app, tmp_path):
    mdb_path = tmp_path / "CdI_Tabelle.mdb"
    shutil.copy(DIR_PLUGIN_ROOT / "data" / "CdI_Tabelle_4.2.mdb", mdb_path)
    connection = AccessDbConnection(str(mdb_path), logger=logging.getLogger("test_access_db_text_sizes"))
    connection.open()
    yield connection
    connection.close()


def test_site_with_a_note_longer_than_the_mdb_column_is_exported_with_its_surveys(mdb_connection, caplog):
    """The project database has no size limit: a long note (e.g. after the import note) is truncated, not lost."""
    note = (
        "[MzS Tools] Dati del sito, indagini e parametri correlati importati da mdb in data 2026-12-04\n" + "N" * 255
    )
    site = (1, "087004P1", "087", "004", "Via", 500000, 4200000, "GPS", "desc", 10.0, "GPS", "", note)
    indagine = (1, 1, "CP", "CPT", "087004P1CPT1", "", "", "", 0.0, 1.0, None, None, None, "", None, "")

    with caplog.at_level(logging.WARNING):
        assert mdb_connection.insert_siti_puntuali([site]) == []
        assert mdb_connection.insert_indagini_puntuali([indagine]) == []

    stored = mdb_connection.execute("SELECT [note_sito] FROM [Sito_Puntuale] WHERE [ID_SPU] = '087004P1'")
    assert stored[0][0] == note[:255]
    assert mdb_connection.execute("SELECT COUNT(*) FROM [Indagini_Puntuali]")[0][0] == 1
    assert "087004P1: note_sito truncated to 255 characters" in caplog.text
