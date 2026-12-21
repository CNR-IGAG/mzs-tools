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

from pathlib import Path
from unittest.mock import Mock

import pytest
from qgis.core import QgsProject

from mzs_tools.gui.project_dashboard.checks import META_REQUIRED_FIELDS, ProjectChecker, get_check_definitions
from mzs_tools.gui.project_dashboard.repository import ProjectStatsRepository
from mzs_tools.gui.project_dashboard.stats_model import category_areas

META_FIELDS_MISSING = {
    "proprieta_dato_nome",
    "proprieta_dato_email",
    "proprieta_dato_sito",
    "data_dato",
    "desc_dato",
    "precisione",
    "genealogia",
    "contatto_dato_nome",
    "contatto_dato_email",
    "contatto_dato_sito",
    "scala",
}


@pytest.fixture
def opened_project(prj_manager, base_project_path_current_imported) -> Path:
    """Open the imported sample project, initialize the project manager and return the project path."""
    QgsProject.instance().read(str(base_project_path_current_imported / "progetto_MS.qgz"))
    prj_manager.init_manager()
    assert prj_manager.is_mzs_project is True
    return base_project_path_current_imported


@pytest.fixture
def checker(prj_manager, opened_project) -> ProjectChecker:
    return ProjectChecker(prj_manager, get_check_definitions())


def _by_id(results) -> dict:
    return {r.definition.check_id: r for r in results}


def test_collect_stats(prj_manager, opened_project):
    stats = ProjectStatsRepository(prj_manager).collect()

    expected_counts = {
        "sito_puntuale": 8,
        "sito_lineare": 4,
        "indagini_puntuali": 11,
        "indagini_lineari": 4,
        "parametri_puntuali": 41,
        "parametri_lineari": 20,
        "stab_l1": 5,
        "instab_l1": 5,
        "stab_l23": 5,
        "instab_l23": 5,
    }
    assert {t: stats.table_counts[t] for t in expected_counts} == expected_counts
    assert dict((c, n) for c, _, n in stats.surveys_by_class) == {"GF": 6, "GS": 5, "GG": 4}
    assert stats.surveys_by_year == [("2017", 1), ("n.d.", 14)]

    areas = category_areas(stats.zones_l1)
    assert {c for c, _ in areas} == {"amplification", "FR"}
    assert all(area > 0 for _, area in areas)
    assert stats.l23_levels == {3: 10}
    assert stats.comune_area > 0


def test_collect_stats_project_info_and_completeness(prj_manager, opened_project):
    stats = ProjectStatsRepository(prj_manager).collect()

    assert stats.comuni and stats.comuni[0][0] == "Accumoli"
    assert stats.project_version == prj_manager.project_version
    assert stats.db_modified is not None
    assert stats.metadata_required == len(META_REQUIRED_FIELDS)
    assert stats.metadata_filled == len(META_REQUIRED_FIELDS) - len(META_FIELDS_MISSING)
    assert set(stats.metadata) == set(META_REQUIRED_FIELDS) - META_FIELDS_MISSING

    completeness = {key: (n, total) for key, n, total in stats.completeness}
    assert list(completeness) == ["doc_attached", "doc_found", "with_params", "known_date", "depth_range"]
    assert completeness["known_date"] == (1, 15)
    assert completeness["doc_attached"][1] == 15
    doc_found, doc_attached = completeness["doc_found"]
    assert doc_attached - doc_found == 2
    assert all(0 <= n <= total for n, total in completeness.values())


def test_sql_checks_results(checker):
    definitions = checker.definitions
    results = checker.run_sql_checks()

    assert [r.definition.check_id for r in results] == [d.check_id for d in definitions.values() if not d.geometric]
    by_id = _by_id(results)

    docs = by_id["IND_DOC_NOT_FOUND"]
    assert docs.status == "fail"
    assert len(docs.items) == 2
    assert {item.label.split(":")[0] for item in docs.items} == {"057001P238DN287", "057001L5MASW5"}

    assert by_id["IND_DATE"].status == "fail"
    assert len(by_id["IND_DATE"].items) == 14

    for check_id in ("MS23_FA", "MS23_CAT", "MS3_FA_PERIODS"):
        assert by_id[check_id].status == "fail", check_id
        assert len(by_id[check_id].items) == 5, check_id
        assert {item.table for item in by_id[check_id].items} == {"stab_l23"}, check_id

    meta_fields = by_id["META_FIELDS"]
    assert meta_fields.status == "fail"
    assert {item.label for item in meta_fields.items} == META_FIELDS_MISSING

    for check_id in (
        "IND_CODES",
        "IND_IDS",
        "IND_SITE_ISTAT",
        "MS_TIPO_Z",
        "MS_TIPO_I",
        "MS1_PRESENT",
        "CGT_CODES",
        "MS3_SPECTRA",
    ):
        assert by_id[check_id].status == "pass", (check_id, by_id[check_id].items)
        assert by_id[check_id].items == []


def test_structure_checks_rerun_on_refresh(prj_manager, checker):
    structure_ids = ("PRJ_VERSION", "PRJ_DB", "PRJ_LAYERS", "PRJ_RELATIONS")
    by_id = _by_id(checker.run_sql_checks())
    assert [by_id[i].status for i in structure_ids] == ["pass"] * 4

    QgsProject.instance().relationManager().removeRelation("siti_indagini_puntuali")
    by_id = _by_id(checker.run_sql_checks())
    assert by_id["PRJ_RELATIONS"].status == "fail"
    assert len(by_id["PRJ_RELATIONS"].items) == 1


def test_missing_table_is_not_run(prj_manager, checker):
    prj_manager.db.execute_update("DROP TABLE curve")
    by_id = _by_id(checker.run_sql_checks())
    assert by_id["IND_ORPHANS"].status == "not_run"
    assert "curve" in by_id["IND_ORPHANS"].items[0].label
    assert by_id["PRJ_DB"].status == "fail"


def test_doc_paths_with_windows_separators(prj_manager, checker):
    for table in ("indagini_puntuali", "indagini_lineari"):
        prj_manager.db.execute_update(f"UPDATE {table} SET doc_ind = replace(doc_ind, '/', '\\')")
    docs = _by_id(checker.run_sql_checks())["IND_DOC_NOT_FOUND"]
    assert docs.status == "fail"
    assert len(docs.items) == 2
    assert {item.label.split(":")[0] for item in docs.items} == {"057001P238DN287", "057001L5MASW5"}


def test_sql_checks_all_run(checker):
    """No SQL check fails to execute on a valid project (a broken query would show up as not_run)."""
    not_run = [(r.definition.check_id, r.items) for r in checker.run_sql_checks() if r.status == "not_run"]
    assert not_run == []


def test_site_items_can_be_located(checker):
    by_id = _by_id(checker.run_sql_checks())
    # survey rows are located on their site
    for item in by_id["IND_DATE"].items:
        assert item.table in ("sito_puntuale", "sito_lineare")
        assert item.pkuid is not None


def test_not_run_geometry_results(checker):
    results = checker.not_run_geometry_results()

    assert {r.definition.check_id for r in results} == {
        "GEO_INVALID",
        "GEO_OVERLAP_SELF",
        "GEO_OVERLAP_STAB_INSTAB",
        "GEO_SITES_OUTSIDE",
        "GEO_SMS_ZONES",
        "GEO_L23_OUTSIDE_L1",
    }
    assert all(r.status == "not_run" and r.items == [] for r in results)


def test_sms_site_ids(prj_manager, checker):
    assert checker.sms_site_ids() == set()

    prj_manager.db.execute_update(
        "UPDATE indagini_puntuali SET tipo_ind = 'SMS' WHERE pkuid = (SELECT MIN(pkuid) FROM indagini_puntuali)"
    )
    expected = prj_manager.db.execute_query(
        "SELECT id_spu FROM indagini_puntuali WHERE tipo_ind = 'SMS'", fetch_mode="value"
    )

    assert expected is not None
    assert checker.sms_site_ids() == {expected}


def test_meta_srs_check(prj_manager, checker):
    assert _by_id(checker.run_sql_checks())["META_SRS"].status == "pass"

    prj_manager.db.execute_update("UPDATE metadati SET srs_dati = '4326'")
    result = _by_id(checker.run_sql_checks())["META_SRS"]

    assert result.status == "fail"
    assert [item.label for item in result.items] == ["srs_dati = 4326"]


def _add_second_municipality_metadata(prj_manager, **overrides) -> None:
    """Copy the metadata record of the project as the record of a second municipality."""
    columns = [row[1] for row in prj_manager.db.execute_query("PRAGMA table_info(metadati)") if row[1] != "pkuid"]
    selected = ", ".join(f"'{overrides[c]}'" if c in overrides else (f'"{c}"') for c in columns)
    prj_manager.db.execute_update(
        f"INSERT INTO metadati ({', '.join(columns)}) SELECT {selected} FROM metadati LIMIT 1"  # nosec B608
    )


def test_metadata_checks_cover_every_municipality(prj_manager, checker):
    first_id = prj_manager.db.execute_query("SELECT id_metadato FROM metadati", fetch_mode="value")
    _add_second_municipality_metadata(prj_manager, id_metadato="057002M1", srs_dati="4326", keywords="")
    results = _by_id(checker.run_sql_checks())

    # the fields of the second record are checked, and reported with its id
    labels = {item.label for item in results["META_FIELDS"].items}
    assert "057002M1: keywords" in labels
    assert {f"{first_id}: {name}" for name in META_FIELDS_MISSING} <= labels
    assert "057002M1: srs_dati" not in labels

    assert results["META_SRS"].status == "fail"
    assert [item.label for item in results["META_SRS"].items] == ["057002M1: srs_dati = 4326"]

    stats = ProjectStatsRepository(prj_manager).collect()
    assert stats.metadata_required == 2 * len(META_REQUIRED_FIELDS)
    assert stats.metadata_filled == 2 * len(META_REQUIRED_FIELDS) - 2 * len(META_FIELDS_MISSING) - 1


def test_geometry_checks(prj_manager, checker):
    from mzs_tools.gui.project_dashboard.geometry_checks import create_geometry_checks_task

    definitions = checker.definitions
    task = create_geometry_checks_task(prj_manager, definitions, checker.sms_site_ids())
    assert task.run()
    by_id = _by_id(task.results)
    sms = by_id["GEO_SMS_ZONES"]
    assert sms.status == "fail"
    assert len(sms.items) == 4
    for code in (2002, 2003, 2006, 2007):
        assert any(str(code) in item.label for item in sms.items)
    assert all(item.table == "stab_l1" for item in sms.items)

    # duplicate a level 1 zone: the copy overlaps the original
    prj_manager.db.execute_update(
        "INSERT INTO stab_l1 (Tipo_z, geom) SELECT Tipo_z, geom FROM stab_l1 WHERE pkuid = 1"
    )
    layer = QgsProject.instance().mapLayer(prj_manager.find_layer_by_table_name_role("stab_l1", "editing"))
    layer.reload()
    task = create_geometry_checks_task(prj_manager, definitions, checker.sms_site_ids())
    assert task.run()
    overlaps = _by_id(task.results)["GEO_OVERLAP_SELF"]
    assert overlaps.status == "fail"
    assert any(item.label.startswith("stab_l1 #1 ↔ #") and item.table == "stab_l1" for item in overlaps.items)


@pytest.mark.display
def test_project_dashboard_dock(opened_project, prj_manager, qgis_iface, qtbot, tmp_path):
    from mzs_tools.gui.dock_project_dashboard import ROLE_CATEGORY, DockProjectDashboard

    dock = DockProjectDashboard(qgis_iface)
    qtbot.addWidget(dock)
    try:
        dock.on_project_changed()
        dock.refresh()
        assert dock.kpi_tiles["sites_p"].value() == "8"
        assert dock.checks_tree.topLevelItemCount() > 0

        dock.show_check_category("project")
        assert dock.tabs.currentWidget() is dock.tab_compliance
        assert dock.checks_tree.currentItem().data(0, ROLE_CATEGORY) == "project"

        dock._geometry_results = []
        dock._on_geometry_failed(dock._geometry_run_id, Mock(exception=None))
        assert dock._geometry_outdated is True

        report = tmp_path / "r.html"
        dock.export_html(report)
        content = report.read_text(encoding="utf-8")
        assert "Accumoli" in content
        assert "data:image/svg+xml;base64," in content
        assert '<div class="kpi"><b>8</b>' in content
        assert 'class="notice"' in content

        QgsProject.instance().clear()
        assert not dock.dockWidgetContents.isEnabled()
    finally:
        dock.cleanup()
