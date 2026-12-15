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
from qgis.core import QgsApplication, QgsProcessingContext, QgsProcessingFeedback, QgsProject

from mzs_tools.core.survey_report.model import prepare
from mzs_tools.core.survey_report.reader import SurveyReportError, read_report_input
from mzs_tools.core.survey_report.report import SurveyReportOptions, generate_survey_report
from mzs_tools.gui.survey_dashboard.repository import SurveyRepository
from mzs_tools.gui.survey_dashboard.schema import get_table_specs

# (site, Tipo_z of the site in stab_l1, [(lithology, top, bottom)], survey bottom)
SMS_SURVEYS = [
    ("057001P1", "2006", [("SM", 0, 3), ("ALS", 3, 12)], 12),
    ("057001P237", "2006", [("SM", 0, 4), ("GM", 4, 20)], 20),
    ("057001P238", "2007", [("CL", 0, 5), ("SM", 5, 15), ("LP", 15, 25)], 25),
    ("057001P209", "2002", [("CL", 0, 5.3), ("SM", 5.3, 15.3), ("LP", 15.3, 25.3)], 25.3),
]


@pytest.fixture
def opened_project(prj_manager, base_project_path_current_imported) -> Path:
    """Open the imported sample project, initialize the project manager and return the project path."""
    QgsProject.instance().read(str(base_project_path_current_imported / "progetto_MS.qgz"))
    prj_manager.init_manager()
    assert prj_manager.is_mzs_project is True
    return base_project_path_current_imported


@pytest.fixture
def sms_ids(prj_manager, opened_project) -> dict[str, str]:
    """Add SMS surveys with lithology strata to four sites; return {site id: SMS survey id}."""
    repo = SurveyRepository(prj_manager, get_table_specs())
    ids = {}
    for site, _zone, strata, bottom in SMS_SURVEYS:
        pk = repo.create_record(
            "indagini_puntuali",
            {"id_spu": site, "classe_ind": "EL", "tipo_ind": "SMS", "prof_top": 0.0, "prof_bot": float(bottom)},
        )
        survey_id = prj_manager.db.execute_query(
            "SELECT id_indpu FROM indagini_puntuali WHERE pkuid = ?", (pk,), "value"
        )
        for code, top, bot in strata:
            repo.create_record(
                "parametri_puntuali",
                {"id_indpu": survey_id, "tipo_parpu": "L", "prof_top": top, "prof_bot": bot, "valore": code},
            )
        ids[site] = survey_id
    return ids


def test_sms_report(prj_manager, sms_ids, tmp_path):
    html = tmp_path / "r.html"
    folder = tmp_path / "col"
    options = SurveyReportOptions("SMS", html, identical_tolerance=0.5, columns_folder=folder)

    result = generate_survey_report(prj_manager.db, options)

    assert result.surveys == 4
    assert result.html_path == html
    page = html.read_text(encoding="utf-8")
    for anchor in ('id="sms-zone"', 'id="vs-category"', 'id="identical"'):
        assert anchor in page
    assert result.columns == 3
    assert sorted(p.name for p in folder.iterdir()) == [
        f"sms_stratigrafia_mops_{zone}.{ext}" for zone in ("2002", "2006", "2007") for ext in ("pdf", "png")
    ]
    assert all(p.stat().st_size > 0 for p in folder.iterdir())


def test_sms_report_model(prj_manager, sms_ids):
    report = prepare(read_report_input(prj_manager.db, "SMS"), 0.5)

    # one SMS per Tipo_z: the one intercepting the bedrock is kept, though shallower
    status = {r.survey_id: (r.zone, r.status) for r in report.sms_rows}
    assert status[sms_ids["057001P1"]] == ("2006", "keep")
    assert status[sms_ids["057001P237"]] == ("2006", "excess")

    vs = report.vs_rows
    surveys = {r.survey_id: r for r in vs if r.kind == "survey"}
    assert surveys["057001L2MASW2"].category == "E"
    assert surveys["057001L2MASW2"].vs_eq == pytest.approx(246.6, abs=0.1)
    assert surveys["057001L3MASW3"].category == "B"
    assert surveys["057001L3MASW3"].vs_eq == pytest.approx(400.5, abs=0.1)
    assert surveys["057001P237DH286"].h_used == pytest.approx(13)
    assert surveys["057001P237DH286"].vs_eq == pytest.approx(405.5, abs=0.1)
    zones = {r.zone: r for r in vs if r.kind == "zone"}
    assert zones["2007"].discordant == ("B", "E")
    assert zones["2007"].category is None
    assert zones["2006"].category == "B"
    assert zones["2002"].missing is True

    # P238 and P209: same sequence, contacts 0.3 m apart
    assert report.n_identical_groups == 1
    assert {row[4] for row in report.identical_rows} == {sms_ids["057001P238"], sms_ids["057001P209"]}


def test_unknown_survey_type(prj_manager, opened_project, tmp_path):
    with pytest.raises(SurveyReportError) as exc:
        generate_survey_report(prj_manager.db, SurveyReportOptions("XYZ", tmp_path / "x.html"))
    assert exc.value.note.kind == "no_surveys"
    assert not (tmp_path / "x.html").exists()


def test_dialog(prj_manager, sms_ids, qgis_iface):
    from mzs_tools.gui.dlg_survey_report import DlgSurveyReport

    dlg = DlgSurveyReport(None)
    dlg.refresh()
    codes = [dlg.cmb_survey_type.itemData(i) for i in range(dlg.cmb_survey_type.count())]
    assert "SMS" in codes
    assert dlg.cmb_survey_type.currentData() == "SMS"
    assert dlg.grp_columns.isEnabled()

    dlg._load_preview(True)
    assert dlg.grid_columns.count() == 3
    dlg.close()


def test_processing_algorithm(mzs_provider, base_project_path_current_imported, tmp_path):
    alg = QgsApplication.processingRegistry().createAlgorithmById("mzs_tools:survey_report")
    assert alg is not None
    params = {
        "INPUT": str(base_project_path_current_imported / "progetto_MS.qgz"),
        "SURVEY_TYPE": "S",
        "OUTPUT": str(tmp_path / "s.html"),
    }
    results, ok = alg.run(params, QgsProcessingContext(), QgsProcessingFeedback(), catchExceptions=False)

    assert ok
    assert results["SURVEYS"] == 1
    assert Path(results["OUTPUT"]).is_file()
    assert results["COLUMNS_FOLDER"] == ""
