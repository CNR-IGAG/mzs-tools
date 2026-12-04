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

"""Integration tests of the import of survey data (siti, indagini, parametri, curve) from CSV files.

The tasks run on a copy of the database of a sample project, with its real constraints and triggers.
"""

import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest
from qgis.core import QgsFeature, QgsGeometry, QgsVectorFileWriter, QgsVectorLayer

from mzs_tools.tasks.import_siti_lineari_task import ImportSitiLineariTask
from mzs_tools.tasks.import_siti_puntuali_task import ImportSitiPuntualiTask


def _write_shapefile(path: Path, geometry_type: str, id_field: str, features: dict[str, str]) -> Path:
    layer = QgsVectorLayer(f"{geometry_type}?crs=EPSG:32633&field={id_field}:string(20)", "source", "memory")
    to_add = []
    for site_id, wkt in features.items():
        feature = QgsFeature(layer.fields())
        feature.setGeometry(QgsGeometry.fromWkt(wkt))
        feature[id_field] = site_id
        to_add.append(feature)
    layer.dataProvider().addFeatures(to_add)
    options = QgsVectorFileWriter.SaveVectorOptions()
    options.driverName = "ESRI Shapefile"
    options.fileEncoding = "UTF-8"
    error, message, *_ = QgsVectorFileWriter.writeAsVectorFormatV3(layer, str(path), layer.transformContext(), options)
    assert error == QgsVectorFileWriter.WriterError.NoError, message
    return path


def _write_csv(path: Path, header: list[str], rows: list[list], encoding: str = "utf-8-sig") -> Path:
    """Excel style CSV: UTF-8 with BOM by default, ; delimited, decimal comma."""
    lines = [";".join(header)] + [";".join(str(cell) for cell in row) for row in rows]
    path.write_text("\n".join(lines) + "\n", encoding=encoding)
    return path


@pytest.fixture
def project_db(base_project_path_current) -> Path:
    return base_project_path_current / "db" / "indagini.sqlite"


@pytest.fixture
def make_task(tmp_path, base_project_path_current, project_db):
    def _make(task_class, shapefile: Path, csv_files: dict, documents: Path | None = None):
        # a plain namespace: the task must only read the paths from the project manager
        prj_manager = SimpleNamespace(db_path=project_db, project_path=base_project_path_current)
        proj_paths = {
            "CdI_Tabelle.mdb": {"path": None},
            "CdI_Tabelle.sqlite": {"path": None},
            shapefile.name: {"path": shapefile},
            "Documenti": {"path": documents},
        }
        return task_class(proj_paths, data_source="csv", csv_files=csv_files, prj_manager=prj_manager)

    return _make


def _query(db_path: Path, sql: str) -> list[tuple]:
    conn = sqlite3.connect(str(db_path))
    try:
        return conn.execute(sql).fetchall()
    finally:
        conn.close()


def _puntuali_dataset(tmp_path: Path, failing_site: int | None = None) -> tuple[Path, dict]:
    """Three sites, each one with an indagine, a parametro and a curve.

    The sources have another municipality in their IDs, and no quota_slm column: the BOM, the decimal commas and
    the missing optional column are part of the dataset.
    """
    shapefile = _write_shapefile(
        tmp_path / "Ind_pu.shp",
        "Point",
        "ID_SPU",
        {f"099999P{i}": f"POINT({366000 + i * 10} 4727000)" for i in (1, 2, 3)},
    )
    csv_dir = tmp_path / "csv"
    csv_dir.mkdir()
    sites = _write_csv(
        csv_dir / "Sito_Puntuale.txt",
        ["pkey_spu", "ID_SPU", "ubicazione_prov", "ubicazione_com", "indirizzo", "note_sito"],
        [[i, f"099999P{i}", "099", "999", f"Via {i}", f"nota {i}"] for i in (1, 2, 3)],
    )
    indagini_rows = [[1, 1, "CP", "CPT", "099999P1CPT1", "1,5", "3,5"]]
    if failing_site == 2:
        indagini_rows.append([2, 2, "CP", "CPT", "099999P2CPT2", "0", "1"])
        # prof_top out of range: violates the CHECK constraint of the database
        indagini_rows.append([2, 3, "CP", "CPT", "099999P2CPT3", "20000", ""])
    else:
        indagini_rows.append([2, 2, "CP", "CPT", "099999P2CPT2", "0", "1"])
    indagini_rows.append([3, 4, "CP", "CPT", "099999P3CPT4", "2", "4"])
    indagini = _write_csv(
        csv_dir / "Indagini_Puntuali.txt",
        ["pkey_spu", "pkey_indpu", "classe_ind", "tipo_ind", "ID_INDPU", "prof_top", "prof_bot"],
        indagini_rows,
    )
    parametri = _write_csv(
        csv_dir / "Parametri_Puntuali.txt",
        ["pkey_indpu", "pkey_parpu", "tipo_parpu", "ID_PARPU", "prof_top", "prof_bot", "valore"],
        [[row[1], row[1], "VS", f"{row[4]}VS{row[1]}", "0", "1", "2,5"] for row in indagini_rows if row[1] != 3],
    )
    curve = _write_csv(
        csv_dir / "Curve.txt",
        ["pkey_parpu", "pkey_curve", "cond_curve", "varx", "vary"],
        [[row[1], row[1], "1", "0,5", "1,5"] for row in indagini_rows if row[1] != 3],
    )
    csv_files = {
        "puntuali": {
            "sito_puntuale": sites,
            "indagini_puntuali": indagini,
            "parametri_puntuali": parametri,
            "curve": curve,
        },
        "lineari": {},
    }
    return shapefile, csv_files


def test_children_follow_the_id_rewritten_by_the_triggers(qgis_app, tmp_path, project_db, make_task):
    """The sites of another municipality get a new ID from the DB: their children must be linked to it."""
    shapefile, csv_files = _puntuali_dataset(tmp_path)
    task = make_task(ImportSitiPuntualiTask, shapefile, csv_files)

    assert task.run() is True
    assert task.sites_imported == 3
    assert task.sites_failed == 0

    site_ids = [r[0] for r in _query(project_db, "SELECT id_spu FROM sito_puntuale ORDER BY pkuid")]
    # the source IDs (099999P1...) have been replaced by those of the project municipality
    assert len(site_ids) == 3
    assert not any(site_id.startswith("099999") for site_id in site_ids)

    assert _query(project_db, "SELECT COUNT(*) FROM indagini_puntuali") == [(3,)]
    assert _query(
        project_db, "SELECT COUNT(*) FROM indagini_puntuali WHERE id_spu NOT IN (SELECT id_spu FROM sito_puntuale)"
    ) == [(0,)]
    assert _query(
        project_db,
        "SELECT COUNT(*) FROM parametri_puntuali WHERE id_indpu NOT IN (SELECT id_indpu FROM indagini_puntuali)",
    ) == [(0,)]
    assert _query(
        project_db, "SELECT COUNT(*) FROM curve WHERE id_parpu NOT IN (SELECT id_parpu FROM parametri_puntuali)"
    ) == [(0,)]
    assert _query(project_db, "SELECT COUNT(*) FROM parametri_puntuali") == [(3,)]
    assert _query(project_db, "SELECT COUNT(*) FROM curve") == [(3,)]


def test_csv_with_bom_decimal_comma_and_missing_optional_column_is_imported(qgis_app, tmp_path, project_db, make_task):
    shapefile, csv_files = _puntuali_dataset(tmp_path)
    task = make_task(ImportSitiPuntualiTask, shapefile, csv_files)

    assert task.run() is True

    assert _query(project_db, "SELECT COUNT(*) FROM sito_puntuale") == [(3,)]
    # decimal commas are numbers, not text
    assert _query(
        project_db,
        "SELECT prof_top, prof_bot, typeof(prof_top) FROM indagini_puntuali WHERE pkuid = 1",
    ) == [(1.5, 3.5, "real")]
    assert _query(project_db, "SELECT varx, vary FROM curve WHERE pkuid = 1") == [(0.5, 1.5)]
    # the site without quota_slm column has a NULL quota
    assert _query(project_db, "SELECT COUNT(*) FROM sito_puntuale WHERE quota_slm IS NULL") == [(3,)]


def test_original_note_comes_first_followed_by_the_import_note(qgis_app, tmp_path, project_db, make_task):
    shapefile, csv_files = _puntuali_dataset(tmp_path)
    task = make_task(ImportSitiPuntualiTask, shapefile, csv_files)

    assert task.run() is True

    note = _query(project_db, "SELECT note_sito FROM sito_puntuale WHERE pkuid = 1")[0][0]
    assert note.startswith("nota 1\n[MzS Tools] Dati del sito, indagini e parametri correlati importati da csv")


@pytest.mark.parametrize(
    ("original", "expected_prefix", "with_import_note"),
    [
        ("short note", "short note\n", True),
        # the import note would exceed the CdI_Tabelle note size (255): the original note is kept whole, alone
        ("N" * 200, "N" * 200, False),
        ("", "[MzS Tools]", True),
        (None, "[MzS Tools]", True),
    ],
)
def test_import_note_is_added_only_if_it_fits(
    qgis_app, tmp_path, make_task, original, expected_prefix, with_import_note
):
    shapefile, csv_files = _puntuali_dataset(tmp_path)
    task = make_task(ImportSitiPuntualiTask, shapefile, csv_files)

    note = task._site_note(original)

    assert note.startswith(expected_prefix)
    assert ("[MzS Tools]" in note) is with_import_note
    assert len(note) <= 255


def test_failing_child_is_skipped_keeping_its_site(qgis_app, tmp_path, project_db, make_task):
    """An indagine violating a constraint is skipped with its descendants; its site and siblings are imported."""
    shapefile, csv_files = _puntuali_dataset(tmp_path, failing_site=2)
    task = make_task(ImportSitiPuntualiTask, shapefile, csv_files)

    assert task.run() is True
    assert task.sites_imported == 3
    assert task.sites_failed == 0
    assert task.children_failed == 1

    # site 2 is imported with its valid indagine (2), without the failing one (3)
    assert _query(project_db, "SELECT pkuid FROM sito_puntuale ORDER BY pkuid") == [(1,), (2,), (3,)]
    assert _query(project_db, "SELECT pkuid FROM indagini_puntuali ORDER BY pkuid") == [(1,), (2,), (4,)]
    assert _query(project_db, "SELECT pkuid FROM parametri_puntuali ORDER BY pkuid") == [(1,), (2,), (4,)]
    assert _query(project_db, "SELECT pkuid FROM curve ORDER BY pkuid") == [(1,), (2,), (4,)]


class _BusyOnFirstRelease:
    """A connection whose first RELEASE (the commit of the first site) fails as if the database were locked."""

    def __init__(self, connection: sqlite3.Connection):
        self._connection = connection
        self.busy_releases = 1

    def execute(self, sql, *args):
        if sql.startswith("RELEASE") and self.busy_releases:
            self.busy_releases -= 1
            raise sqlite3.OperationalError("database is locked")
        return self._connection.execute(sql, *args)

    def __getattr__(self, name):
        return getattr(self._connection, name)


def test_site_is_retried_after_a_busy_commit(qgis_app, tmp_path, project_db, make_task, monkeypatch):
    """A failed commit (RELEASE) must not leave the transaction open: the retried site and the next ones persist."""
    from mzs_tools.tasks import import_siti_common

    connections = []
    spatialite_connect = import_siti_common.spatialite_connect

    def busy_connect(*args, **kwargs):
        connections.append(_BusyOnFirstRelease(spatialite_connect(*args, **kwargs)))
        return connections[-1]

    monkeypatch.setattr(import_siti_common, "spatialite_connect", busy_connect)
    monkeypatch.setattr("time.sleep", lambda _delay: None)
    shapefile, csv_files = _puntuali_dataset(tmp_path)
    task = make_task(ImportSitiPuntualiTask, shapefile, csv_files)

    assert task.run() is True
    assert connections[0].busy_releases == 0
    assert task.sites_imported == 3
    assert task.sites_failed == 0

    # committed: visible from another connection after the task closed its own
    assert _query(project_db, "SELECT COUNT(*) FROM sito_puntuale") == [(3,)]
    assert _query(project_db, "SELECT COUNT(*) FROM indagini_puntuali") == [(3,)]


class _BusyOnFirstIndagine(_BusyOnFirstRelease):
    """A connection whose first insert of an indagine fails as if the database were locked."""

    def execute(self, sql, *args):
        if self.busy_releases and sql.lstrip().upper().startswith("INSERT") and "indagini_puntuali" in sql:
            self.busy_releases -= 1
            raise sqlite3.OperationalError("database is locked")
        return self._connection.execute(sql, *args)


def test_lock_on_a_child_retries_the_whole_site(qgis_app, tmp_path, project_db, make_task, monkeypatch):
    """A lock is not a broken child: the site is retried and imported complete, nothing is skipped."""
    from mzs_tools.tasks import import_siti_common

    connections = []
    spatialite_connect = import_siti_common.spatialite_connect

    def busy_connect(*args, **kwargs):
        connections.append(_BusyOnFirstIndagine(spatialite_connect(*args, **kwargs)))
        return connections[-1]

    monkeypatch.setattr(import_siti_common, "spatialite_connect", busy_connect)
    monkeypatch.setattr("time.sleep", lambda _delay: None)
    shapefile, csv_files = _puntuali_dataset(tmp_path)
    task = make_task(ImportSitiPuntualiTask, shapefile, csv_files)

    assert task.run() is True
    assert connections[0].busy_releases == 0
    assert (task.sites_imported, task.sites_failed, task.children_failed) == (3, 0, 0)
    assert _query(project_db, "SELECT COUNT(*) FROM sito_puntuale") == [(3,)]
    assert _query(project_db, "SELECT COUNT(*) FROM indagini_puntuali") == [(3,)]
    assert _query(project_db, "SELECT COUNT(*) FROM curve") == [(3,)]


def test_linear_sites_keep_zero_quota_and_link_children(qgis_app, tmp_path, project_db, make_task):
    shapefile = _write_shapefile(
        tmp_path / "Ind_ln.shp",
        "LineString",
        "ID_SLN",
        {"099999L1": "LINESTRING(366000 4727000, 366100 4727100)"},
    )
    csv_dir = tmp_path / "csv"
    csv_dir.mkdir()
    csv_files = {
        "puntuali": {},
        "lineari": {
            "sito_lineare": _write_csv(
                csv_dir / "Sito_Lineare.txt",
                ["pkey_sln", "ID_SLN", "Aquota", "Bquota", "note_sito"],
                [[1, "099999L1", "0", "12,5", "nota"]],
            ),
            "indagini_lineari": _write_csv(
                csv_dir / "Indagini_Lineari.txt",
                ["pkey_sln", "pkey_indln", "classe_ind", "tipo_ind", "ID_INDLN"],
                [[1, 1, "SL", "MASW", "099999L1MASW1"]],
            ),
            "parametri_lineari": _write_csv(
                csv_dir / "Parametri_Lineari.txt",
                ["pkey_indln", "pkey_parln", "tipo_parln", "ID_PARLN", "valore"],
                [[1, 1, "VS", "099999L1MASW1VS1", "350,5"]],
            ),
        },
    }
    task = make_task(ImportSitiLineariTask, shapefile, csv_files)

    assert task.run() is True

    # a quota of 0 m is a valid value
    assert _query(project_db, "SELECT aquota, bquota FROM sito_lineare") == [(0.0, 12.5)]
    site_id = _query(project_db, "SELECT id_sln FROM sito_lineare")[0][0]
    indagine_id = _query(project_db, f"SELECT id_indln FROM indagini_lineari WHERE id_sln = '{site_id}'")
    assert len(indagine_id) == 1
    # ID_PARLN is built from the ID of the indagine
    assert _query(
        project_db, f"SELECT id_parln, valore FROM parametri_lineari WHERE id_indln = '{indagine_id[0][0]}'"
    ) == [(f"{indagine_id[0][0]}VS1", 350.5)]


def test_copy_attachment_never_returns_a_name_that_was_not_copied(
    qgis_app, tmp_path, base_project_path_current, make_task
):
    documents = tmp_path / "Documenti"
    (documents / "sub").mkdir(parents=True)
    (documents / "sub" / "doc.pdf").write_bytes(b"source")
    dest = base_project_path_current / "Allegati" / "Documenti"
    dest.mkdir(parents=True, exist_ok=True)
    # a file with the original name is already in the project (e.g. from a previous import)
    (dest / "doc.pdf").write_bytes(b"other")

    shapefile = _write_shapefile(tmp_path / "Ind_pu.shp", "Point", "ID_SPU", {"A": "POINT(366000 4727000)"})
    task = make_task(ImportSitiPuntualiTask, shapefile, {"puntuali": {}}, documents=documents)

    # the survey got a new ID: the file is renamed, and must really be there
    name = task.copy_attachment("sub\\doc.pdf", "OLD1", "NEW1")
    assert name == "NEW1_[doc].pdf"
    assert (dest / name).read_bytes() == b"source"
    # an already existing target is not overwritten
    assert task.copy_attachment("sub\\doc.pdf", "OLD1", "NEW1") == name
    # without a new ID the existing file is referenced, and left alone
    assert task.copy_attachment("doc.pdf", "SAME", "SAME") == "doc.pdf"
    assert (dest / "doc.pdf").read_bytes() == b"other"
    assert task.copy_attachment("missing.pdf", "A", "B") is None
