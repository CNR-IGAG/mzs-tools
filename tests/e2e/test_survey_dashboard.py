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

import pytest
from qgis.core import QgsGeometry, QgsPointXY, QgsProject

from mzs_tools.gui.survey_dashboard.repository import CurveRow, LayerEditError, NodeRef, SurveyRepository
from mzs_tools.gui.survey_dashboard.schema import get_table_specs


@pytest.fixture
def opened_project(prj_manager, base_project_path_current_imported) -> Path:
    """Open the imported sample project, initialize the project manager and return the project path."""
    QgsProject.instance().read(str(base_project_path_current_imported / "progetto_MS.qgz"))
    prj_manager.init_manager()
    assert prj_manager.is_mzs_project is True
    return base_project_path_current_imported


@pytest.fixture
def repo(prj_manager, opened_project) -> SurveyRepository:
    return SurveyRepository(prj_manager, get_table_specs())


def _create_survey(repo: SurveyRepository, prj_manager) -> tuple[int, str]:
    pk = repo.create_record(
        "indagini_puntuali",
        {"id_spu": "057001P1", "classe_ind": "GG", "tipo_ind": "S", "prof_top": 0.0, "prof_bot": 10.0},
    )
    id_indpu = prj_manager.db.execute_query("SELECT id_indpu FROM indagini_puntuali WHERE pkuid = ?", (pk,), "value")
    return pk, id_indpu


def _create_param(repo: SurveyRepository, id_indpu: str) -> tuple[int, str]:
    pk = repo.create_record(
        "parametri_puntuali",
        {"id_indpu": id_indpu, "tipo_parpu": "L", "prof_top": 0, "prof_bot": 3, "valore": "GW"},
    )
    return pk, repo.get_record("parametri_puntuali", pk)["id_parpu"]  # type: ignore[index]


def test_list_sites(repo):
    sites = repo.list_sites("puntuale")
    assert len(sites) == 8
    assert "057001P1" in [site[1] for site in sites]
    assert [site[1] for site in repo.list_sites("puntuale", "057001P1")][0] == "057001P1"
    assert len(repo.list_sites("lineare")) == 4


def test_build_log_data_point_survey(repo):
    data = repo.build_log_data(NodeRef("indagini_puntuali", 1))
    assert [(s.code, s.top, s.bot) for s in data.strata] == [("RI", 0, 2.1), ("SM", 2.1, 4.7), ("ALS", 4.7, 5.0)]
    assert data.issues == []


def test_build_log_data_borrows_site_lithology(repo, prj_manager):
    """A survey without own lithology shows the strata of another survey of the same site."""
    pk, _ = _create_survey(repo, prj_manager)
    data = repo.build_log_data(NodeRef("indagini_puntuali", pk))
    assert data.strata_source == "057001P1SS1"
    assert [(s.code, s.top, s.bot) for s in data.strata] == [("RI", 0, 2.1), ("SM", 2.1, 4.7), ("ALS", 4.7, 5.0)]
    # the borrowed strata are not checked against this survey
    assert [issue.kind for issue in data.issues] == ["no_strata"]

    own = repo.build_log_data(NodeRef("indagini_puntuali", 1))
    assert own.strata_source is None


def test_site_issues_include_survey_issues(repo, prj_manager):
    _, id_indpu = _create_survey(repo, prj_manager)
    for top, bot in ((0, 2), (3, 10)):
        repo.create_record(
            "parametri_puntuali",
            {"id_indpu": id_indpu, "tipo_parpu": "L", "prof_top": top, "prof_bot": bot, "valore": "GW"},
        )
    issues = repo.site_issues("puntuale", "057001P1")
    assert [(issue.kind, issue.depth) for issue in issues[id_indpu]] == [("gap", 2)]
    assert "057001P1SS1" not in issues


def test_build_log_data_line_survey(repo):
    surveys = repo.list_children("indagini_lineari", "057001L2")
    pk = next(s["pkuid"] for s in surveys if s["id_indln"] == "057001L2MASW2")
    data = repo.build_log_data(NodeRef("indagini_lineari", pk))
    assert len(data.profiles["VS"]) == 3
    assert data.strata == []
    assert data.issues == []


def test_create_survey(repo, prj_manager):
    pk, id_indpu = _create_survey(repo, prj_manager)
    assert id_indpu == f"057001P1S{pk}"
    spessore = prj_manager.db.execute_query("SELECT spessore FROM indagini_puntuali WHERE pkuid = ?", (pk,), "value")
    assert spessore == 10


def test_count_file_references_matches_equivalent_paths(repo, prj_manager):
    pk_a, _ = _create_survey(repo, prj_manager)
    pk_b, _ = _create_survey(repo, prj_manager)
    repo.update_record("indagini_puntuali", pk_a, {"doc_ind": "./Allegati/Documenti/shared.pdf"})
    repo.update_record("indagini_puntuali", pk_b, {"doc_ind": "Allegati/Documenti/shared.pdf"})

    assert repo.count_file_references("./Allegati/Documenti/shared.pdf", {("indagini_puntuali", pk_a)}) == 1
    assert repo.count_file_references("./Allegati/Documenti/shared.pdf", set()) == 2
    assert repo.count_file_references("./Allegati/Documenti/other.pdf", set()) == 0


def test_deletable_attachments_skips_files_shared_outside_subtree(repo, prj_manager, opened_project):
    docs = opened_project / "Allegati" / "Documenti"
    docs.mkdir(parents=True, exist_ok=True)
    for name in ("own.pdf", "shared.pdf", "curves.txt"):
        (docs / name).write_text("x")
    pk_a, id_a = _create_survey(repo, prj_manager)
    pk_b, _ = _create_survey(repo, prj_manager)
    pk_param, _ = _create_param(repo, id_a)
    repo.update_record("indagini_puntuali", pk_a, {"doc_ind": "./Allegati/Documenti/own.pdf"})
    repo.update_record("parametri_puntuali", pk_param, {"tab_curve": "./Allegati/Documenti/curves.txt"})
    repo.update_record("indagini_puntuali", pk_b, {"doc_ind": "./Allegati/Documenti/shared.pdf"})
    # shared.pdf is also linked by the parameter of survey A, but survey B keeps it
    other_param, _ = _create_param(repo, id_a)
    repo.update_record("parametri_puntuali", other_param, {"tab_curve": "./Allegati/Documenti/shared.pdf"})

    paths = repo.deletable_attachments(NodeRef("indagini_puntuali", pk_a))

    assert [p.name for p in paths] == ["curves.txt", "own.pdf"]


def test_create_and_update_lithology_param(repo, prj_manager):
    _, id_indpu = _create_survey(repo, prj_manager)
    pk = repo.create_record(
        "parametri_puntuali",
        {"id_indpu": id_indpu, "tipo_parpu": "L", "prof_top": 0, "prof_bot": 3, "valore": "GW"},
    )
    query = "SELECT id_parpu, valore, valore_appoggio FROM parametri_puntuali WHERE pkuid = ?"
    id_parpu, valore, appoggio = prj_manager.db.execute_query(query, (pk,), "one")
    assert id_parpu == f"{id_indpu}L{pk}"
    assert valore == appoggio == "GW"

    # regression: the update trigger must not restore a stale valore_appoggio
    repo.update_record("parametri_puntuali", pk, {"valore": "SM", "tipo_parpu": "L"})
    _, valore, appoggio = prj_manager.db.execute_query(query, (pk,), "one")
    assert valore == appoggio == "SM"


def test_update_numeric_param_value_clears_valore_appoggio(repo, prj_manager):
    _, id_indpu = _create_survey(repo, prj_manager)
    pk = repo.create_record(
        "parametri_puntuali", {"id_indpu": id_indpu, "tipo_parpu": "L", "prof_top": 0, "prof_bot": 3, "valore": "GW"}
    )
    repo.update_record("parametri_puntuali", pk, {"tipo_parpu": "SPT", "valore": "12,5"})
    query = "SELECT valore, valore_appoggio FROM parametri_puntuali WHERE pkuid = ?"
    assert prj_manager.db.execute_query(query, (pk,), "one") == ("12.5", None)


def test_save_curves(repo, prj_manager):
    _, id_indpu = _create_survey(repo, prj_manager)
    _, id_parpu = _create_param(repo, id_indpu)

    def curve_rows():
        return prj_manager.db.execute_query("SELECT pkuid FROM curve WHERE id_parpu = ?", (id_parpu,))

    repo.save_curves(id_parpu, [CurveRow(None, 100, 0.1, 0.9), CurveRow(None, 100, 1, 0.5)])
    assert len(curve_rows()) == 2

    first = repo.list_children("curve", id_parpu)[0]
    repo.save_curves(id_parpu, [CurveRow(first["pkuid"], 100, 0.1, 0.8)])
    rows = repo.list_children("curve", id_parpu)
    assert len(rows) == 1
    assert rows[0]["pkuid"] == first["pkuid"]
    assert rows[0]["vary"] == 0.8


def test_validate_rejects_bottom_above_top(repo, prj_manager):
    _, id_indpu = _create_survey(repo, prj_manager)
    pk, _ = _create_param(repo, id_indpu)

    hard, _soft = repo.validate("parametri_puntuali", {"prof_top": 5.0, "prof_bot": 3.0}, pk)

    assert "prof_bot" in hard
    assert prj_manager.db.connection.in_transaction is False


def test_db_constraint_error_is_caught_before_layer_commit(repo, prj_manager):
    _, id_indpu = _create_survey(repo, prj_manager)
    _, id_parpu = _create_param(repo, id_indpu)

    # varx_verify CHECK (0-10000) is only enforced by the DB
    with pytest.raises(LayerEditError, match="varx_verify"):
        repo.save_curves(id_parpu, [CurveRow(None, 100, 20000, 0.5)])

    # the provider connection is not left in an open transaction: later writes are committed and visible
    repo.save_curves(id_parpu, [CurveRow(None, 100, 1, 0.5)])
    rows = prj_manager.db.execute_query("SELECT varx FROM curve WHERE id_parpu = ?", (id_parpu,))
    assert rows == [(1,)]
    prj_manager.db.execute_update("UPDATE curve SET vary = 0.6 WHERE id_parpu = ?", (id_parpu,))


def test_delete_survey_cascades(repo, prj_manager):
    pk, id_indpu = _create_survey(repo, prj_manager)
    _, id_parpu = _create_param(repo, id_indpu)
    repo.save_curves(id_parpu, [CurveRow(None, 100, 0.1, 0.9)])
    assert repo.count_descendants(NodeRef("indagini_puntuali", pk)) == 2

    repo.delete_record(NodeRef("indagini_puntuali", pk))

    query = "SELECT COUNT(*) FROM {} WHERE {} = ?"
    db = prj_manager.db
    assert db.execute_query(query.format("indagini_puntuali", "id_indpu"), (id_indpu,), "value") == 0
    assert db.execute_query(query.format("parametri_puntuali", "id_indpu"), (id_indpu,), "value") == 0
    assert db.execute_query(query.format("curve", "id_parpu"), (id_parpu,), "value") == 0


def test_update_refuses_layer_with_unsaved_edits(repo, prj_manager):
    layer = QgsProject.instance().mapLayer(prj_manager.find_layer_by_table_name_role("indagini_puntuali", "editing"))
    assert layer.startEditing()
    try:
        fid = next(layer.getFeatures()).id()
        layer.changeAttributeValue(fid, layer.fields().indexOf("note_ind"), "x")
        with pytest.raises(LayerEditError):
            repo.update_record("indagini_puntuali", 1, {"note_ind": "y"})
    finally:
        layer.rollBack()


def test_create_site(repo):
    pk = repo.create_record("sito_puntuale", {}, QgsGeometry.fromPointXY(QgsPointXY(356676, 4728371)))
    record = repo.get_record("sito_puntuale", pk)
    assert record is not None
    assert record["id_spu"].startswith("057001P")


def test_validate_requires_survey_class(repo):
    hard, _soft = repo.validate("indagini_puntuali", {"id_spu": "057001P1", "prof_top": 0.0}, None)
    assert "classe_ind" in hard
    assert "tipo_ind" in hard


def test_validate_accepts_valid_new_records_without_writing(repo, prj_manager):
    _, id_indpu = _create_survey(repo, prj_manager)
    count = "SELECT COUNT(*) FROM {}"
    n_surveys = prj_manager.db.execute_query(count.format("indagini_puntuali"), fetch_mode="value")
    n_params = prj_manager.db.execute_query(count.format("parametri_puntuali"), fetch_mode="value")

    survey = {"id_spu": "057001P1", "classe_ind": "GG", "tipo_ind": "S", "prof_top": 0.0, "prof_bot": 10.0}
    param = {"id_indpu": id_indpu, "tipo_parpu": "L", "prof_top": 0.0, "prof_bot": 3.0, "valore": "GW"}

    assert repo.validate("indagini_puntuali", survey, None)[0] == {}
    assert repo.validate("parametri_puntuali", param, None)[0] == {}
    assert prj_manager.db.execute_query(count.format("indagini_puntuali"), fetch_mode="value") == n_surveys
    assert prj_manager.db.execute_query(count.format("parametri_puntuali"), fetch_mode="value") == n_params


@pytest.mark.display
def test_dashboard_dock_shows_survey_log(opened_project, prj_manager, qgis_iface, qtbot, gui_timeout):
    from mzs_tools.gui.dock_survey_dashboard import ROLE_REF, DockSurveyDashboard

    dock = DockSurveyDashboard(qgis_iface)
    qtbot.addWidget(dock)
    dock.on_project_changed()
    dock.show()
    qtbot.wait(gui_timeout)

    site_pkuid = next(site[0] for site in dock.repo.list_sites("puntuale") if site[1] == "057001P1")
    site_item = dock._find_item(NodeRef("sito_puntuale", site_pkuid))
    assert site_item is not None
    dock.tree_view.setCurrentIndex(site_item.index())
    dock.tree_view.expand(site_item.index())
    qtbot.wait(gui_timeout)

    survey_item = next(
        site_item.child(row, 0)
        for row in range(site_item.rowCount())
        if site_item.child(row, 0).text() == "057001P1SS1"
    )
    assert survey_item.data(ROLE_REF).table == "indagini_puntuali"
    dock.tree_view.setCurrentIndex(survey_item.index())
    qtbot.wait(gui_timeout)

    tab_index = dock.detail_tabs.indexOf(dock.tab_log)
    assert tab_index != -1
    assert dock.detail_tabs.isTabVisible(tab_index)
    assert len(dock.log_view.scene().items()) > 0

    dock.cleanup()


@pytest.mark.display
def test_dashboard_stops_reloading_when_project_is_cleared(opened_project, prj_manager, qgis_iface, qtbot):
    from mzs_tools.gui.dock_survey_dashboard import DockSurveyDashboard

    dock = DockSurveyDashboard(qgis_iface)
    qtbot.addWidget(dock)
    dock.on_project_changed()
    assert dock.tree_model.rowCount() > 0

    # clearing removes the tracked layers (which schedules a reload) and closes the project DB connection:
    # a reload firing before check_project runs (e.g. during an authentication dialog) must not query the DB
    QgsProject.instance().clear()
    assert prj_manager.db_manager is None
    assert not dock.reload_timer.isActive()
    assert dock.tree_model.rowCount() == 0
    assert not dock.dockWidgetContents.isEnabled()
    dock._on_reload_timeout()
    dock.cleanup()


@pytest.mark.display
def test_switching_map_tool_ends_site_capture(opened_project, qgis_iface, qtbot):
    from qgis.gui import QgsMapToolPan

    from mzs_tools.gui.dock_survey_dashboard import DockSurveyDashboard

    dock = DockSurveyDashboard(qgis_iface)
    qtbot.addWidget(dock)
    dock.on_project_changed()
    canvas = qgis_iface.mapCanvas()
    pan = QgsMapToolPan(canvas)
    canvas.setMapTool(pan)

    dock._on_new_site()
    capture_tool = dock._capture_tool
    assert capture_tool is not None and canvas.mapTool() is capture_tool

    # the user picks another map tool during the capture: it stays active, the capture ends
    other = QgsMapToolPan(canvas)
    canvas.setMapTool(other)
    assert canvas.mapTool() is other
    assert dock._capture_tool is None

    # the next "New site" starts a new capture, and canceling it restores the user's tool
    dock._on_new_site()
    assert dock._capture_tool is not None and canvas.mapTool() is dock._capture_tool
    dock._capture_tool.canceled.emit()
    assert canvas.mapTool() is other
    dock.cleanup()


@pytest.mark.display
@pytest.mark.parametrize("delete_files", [True, False])
def test_dashboard_delete_record_with_attachment(
    opened_project, prj_manager, qgis_iface, qtbot, gui_timeout, monkeypatch, delete_files
):
    from qgis.PyQt.QtWidgets import QMessageBox

    from mzs_tools.gui.dock_survey_dashboard import DockSurveyDashboard

    dock = DockSurveyDashboard(qgis_iface)
    qtbot.addWidget(dock)
    dock.on_project_changed()
    attachment = opened_project / "Allegati" / "Documenti" / "to_delete.pdf"
    attachment.parent.mkdir(parents=True, exist_ok=True)
    attachment.write_text("x")
    pk, _ = _create_survey(dock.repo, prj_manager)
    dock.repo.update_record("indagini_puntuali", pk, {"doc_ind": "./Allegati/Documenti/to_delete.pdf"})
    dock._reload(select=NodeRef("indagini_puntuali", pk), refresh_editor=True)
    qtbot.wait(gui_timeout)
    assert dock._current_ref == NodeRef("indagini_puntuali", pk)

    # first question: delete the record; second question: delete the attached files
    answers = iter(
        [
            QMessageBox.StandardButton.Yes,
            QMessageBox.StandardButton.Yes if delete_files else QMessageBox.StandardButton.No,
        ]
    )
    monkeypatch.setattr(QMessageBox, "question", lambda *_a, **_k: next(answers))
    dock._on_delete()

    assert dock.repo.get_record("indagini_puntuali", pk) is None
    assert attachment.exists() is not delete_files
    dock.cleanup()
