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

"""Survey report: read the survey database, write the HTML report and the drawings of the SMS columns."""

from dataclasses import dataclass, field
from pathlib import Path

from qgis.PyQt.QtCore import QCoreApplication
from qgis.PyQt.QtGui import QImage

from ..db_manager import DatabaseManager
from .column_renderer import export_columns, render_column
from .html_writer import write_html
from .model import IDENTICAL_TOL_MAX, columns_to_draw, prepare
from .reader import read_report_input
from .texts import report_title


@dataclass
class SurveyReportOptions:
    survey_type: str
    html_path: Path
    param_filter: str | None = None
    common_scale: bool = False
    identical_tolerance: float = 0.0
    columns_folder: Path | None = None


@dataclass
class SurveyReportResult:
    surveys: int
    rows: int
    anomalies: int
    charts: int
    columns: int
    html_path: Path
    messages: list[str] = field(default_factory=list)


def generate_survey_report(db: DatabaseManager, options: SurveyReportOptions) -> SurveyReportResult:
    """Write the HTML report of the surveys of a type and, optionally, the drawings of the SMS columns.

    Raises:
        SurveyReportError: if there is no survey of the requested type.
        DatabaseError, OSError: if the database cannot be read or the files cannot be written.
    """
    param_filter = (options.param_filter or "").strip().upper() or None
    tolerance = max(0.0, min(float(options.identical_tolerance or 0.0), IDENTICAL_TOL_MAX))
    html_path = Path(options.html_path)
    if html_path.suffix.lower() not in (".html", ".htm"):
        html_path = html_path.with_suffix(".html")

    data = read_report_input(db, options.survey_type, param_filter)
    report = prepare(data, tolerance)
    has_depth_charts = any(g.mode != "values" for g in report.charts)
    title = report_title(options.survey_type, param_filter, has_depth_charts, options.common_scale)
    write_html(html_path, report, title, options.common_scale)

    messages: list[str] = []
    n_columns = 0
    if options.columns_folder:
        folder = Path(options.columns_folder)
        n_columns, skipped = export_columns(report, folder, options.common_scale)
        for survey_id, zone in skipped:
            messages.append(
                QCoreApplication.translate(
                    "SurveyReport", "Stratigraphic columns: {0} skipped (Tipo_z not unique: {1})"
                ).format(survey_id, zone)
            )
        if n_columns:
            messages.append(
                QCoreApplication.translate(
                    "SurveyReport", "PDF and PNG of the stratigraphic columns: {0} columns ({1} files) written in {2}"
                ).format(n_columns, 2 * n_columns, folder)
            )
        else:
            # fmt: off
            # no trailing comma after the text in translate() calls: pylupdate5 does not extract it
            messages.append(QCoreApplication.translate(
                "SurveyReport",
                "PDF and PNG of the stratigraphic columns: no stratigraphic column to draw (the L parameter of "
                "tipo_ind SMS is needed)."
            ))
            # fmt: on

    n_charts = sum(1 if g.mode == "values" else len(g.items) for g in report.charts)
    messages.append(
        QCoreApplication.translate(
            "SurveyReport", "tipo_ind {0}: {1} surveys, {2} data rows, {3} charts -> {4}"
        ).format(options.survey_type, len(report.summary_rows), len(report.data_rows), n_charts, html_path)
    )
    if data.n_outside:
        messages.append(
            QCoreApplication.translate(
                "SurveyReport", "{0} surveys outside the stab_l1 polygons (Tipo_z = n.d.)."
            ).format(data.n_outside)
        )
    if data.multi_zone:
        listed = "; ".join(f"{sid} ({codes})" for sid, codes in data.multi_zone[:10])
        if len(data.multi_zone) > 10:
            listed += " ..."
        # fmt: off
        messages.append(QCoreApplication.translate(
            "SurveyReport",
            "{0} surveys on several polygons with different Tipo_z (all the codes are reported): {1}"
        ).format(len(data.multi_zone), listed))
        # fmt: on
    if report.identical_rows is not None:
        messages.append(
            QCoreApplication.translate(
                "SurveyReport", "Identical columns (tolerance {0:g} m): {1} groups ({2} surveys)."
            ).format(tolerance, report.n_identical_groups, len(report.identical_rows))
        )
    if report.sms_rows:
        messages.append(
            QCoreApplication.translate(
                "SurveyReport", "SMS per Tipo_z: {0} Tipo_z with several SMS, {1} surveys in excess."
            ).format(report.n_zones_with_excess, report.n_excess)
        )
    if report.vs_rows:
        messages.append(
            QCoreApplication.translate(
                "SurveyReport", "Vs profiles and NTC 2018 category: {0} rows; {1} Tipo_z without Vs profiles."
            ).format(len(report.vs_rows), report.n_vs_missing)
        )
    if report.layer_param_rows:
        messages.append(
            QCoreApplication.translate("SurveyReport", "Parameters per stratum: {0} rows.").format(
                len(report.layer_param_rows)
            )
        )
    if report.params_without_chart:
        messages.append(
            QCoreApplication.translate(
                "SurveyReport", "Parameters without chart (non-numeric values or no drawable data): {0}"
            ).format(", ".join(report.params_without_chart))
        )
    if not report.data_rows:
        if param_filter:
            messages.append(
                QCoreApplication.translate(
                    "SurveyReport", "No value of parameter {0} for these surveys: only the summary is reported."
                ).format(param_filter)
            )
        else:
            messages.append(
                QCoreApplication.translate(
                    "SurveyReport", "No parameter recorded for these surveys: only the summary is reported."
                )
            )
    if report.n_anomalies:
        messages.append(
            QCoreApplication.translate(
                "SurveyReport", "Warning: {0} surveys with anomalies (see the 'Checks' column)."
            ).format(report.n_anomalies)
        )

    return SurveyReportResult(
        surveys=len(report.summary_rows),
        rows=len(report.data_rows),
        anomalies=report.n_anomalies,
        charts=n_charts,
        columns=n_columns,
        html_path=html_path,
        messages=messages,
    )


def preview_columns(db: DatabaseManager, common_scale: bool = False) -> list[tuple[str, str, QImage]]:
    """[(Tipo_z, survey id, image)] of the SMS stratigraphic columns, one SMS per Tipo_z.

    Raises:
        SurveyReportError: if there is no SMS survey.
    """
    report = prepare(read_report_input(db, "SMS", "L"), 0.0)
    columns, _skipped = columns_to_draw(report, common_scale)
    previews = []
    for zone, item, axis_max in columns:
        image = render_column(item, axis_max, None, "image")
        if image is not None:
            previews.append((zone, item.survey_id, image))
    return previews
