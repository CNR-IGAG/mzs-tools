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

"""Statistics collection of the project dashboard (read-only SQL on the project database)."""

from datetime import datetime
from typing import TYPE_CHECKING

from ...__about__ import __version__
from ...plugin_utils.misc import project_file_path
from .checks import META_REQUIRED_FIELDS
from .stats_model import ProjectStats, ZoneArea, year_histogram

if TYPE_CHECKING:
    from ...core.db_manager import DatabaseManager
    from ...core.mzs_project_manager import MzSProjectManager

COUNTED_TABLES = (
    "sito_puntuale",
    "sito_lineare",
    "indagini_puntuali",
    "indagini_lineari",
    "parametri_puntuali",
    "parametri_lineari",
    "curve",
    "hvsr",
    "stab_l1",
    "instab_l1",
    "isosub_l1",
    "stab_l23",
    "instab_l23",
    "isosub_l23",
    "geotec",
    "forme",
    "elineari",
    "epuntuali",
    "geoidr",
    "instab_geotec",
)

_SURVEY_TABLES = ("indagini_puntuali", "indagini_lineari")


class ProjectStatsRepository:
    """Collects the statistics shown by the project dashboard. Errors of the database layer propagate."""

    def __init__(self, prj_manager: "MzSProjectManager"):
        self.prj_manager = prj_manager

    @property
    def db(self) -> "DatabaseManager":
        # resolved on every access: the project manager replaces its DatabaseManager when another project is opened
        return self.prj_manager.db

    def collect(self) -> ProjectStats:
        stats = ProjectStats()
        self._collect_project_info(stats)
        self._collect_counts_and_files(stats)
        self._collect_surveys(stats)
        self._collect_zones(stats)
        self._collect_metadata(stats)
        return stats

    # ------------------------------------------------------------- sections

    def _collect_project_info(self, stats: ProjectStats) -> None:
        prj = self.prj_manager
        stats.comuni = [(c.comune, c.provincia, c.regione, c.cod_istat) for c in prj.comuni_progetto]
        stats.project_version = prj.project_version
        stats.plugin_version = __version__
        if self.db.table_exists("mzs_tools_version"):
            stats.db_version = self.db.execute_query(
                "SELECT db_version FROM mzs_tools_version WHERE id = 1", fetch_mode="value"
            )
        if self.db.table_exists("mzs_tools_update_history"):
            stats.last_update = self.db.execute_query(
                "SELECT MAX(update_timestamp) FROM mzs_tools_update_history", fetch_mode="value"
            )
        if prj.db_path is not None:
            stats.db_modified = datetime.fromtimestamp(prj.db_path.stat().st_mtime).strftime("%Y-%m-%d %H:%M")

    def _collect_counts_and_files(self, stats: ProjectStats) -> None:
        stats.table_counts = {t: self.db.get_row_count(t) if self.db.table_exists(t) else 0 for t in COUNTED_TABLES}
        project_path = self.prj_manager.project_path
        if project_path is None:
            return
        documents = project_path / "Allegati" / "Documenti"
        if documents.is_dir():
            stats.attachments = sum(1 for p in documents.rglob("*") if p.is_file())
        plots = project_path / "Allegati" / "Plot"
        if plots.is_dir():
            stats.plot_pdfs = sum(1 for p in plots.rglob("*") if p.is_file() and p.suffix.lower() == ".pdf")

    def _distribution(self, column_p: str, column_l: str, table_p: str, table_l: str, lookup_p: str, lookup_l: str):
        """Return (code, description, count) rows over a point/line pair of tables, sorted by count desc, then code."""
        counts = self.db.execute_query(
            f"SELECT code, COUNT(*) FROM (SELECT {column_p} AS code FROM {table_p} "  # nosec B608
            f"UNION ALL SELECT {column_l} AS code FROM {table_l}) GROUP BY code"
        )
        descriptions = dict(
            self.db.execute_query(
                f"SELECT cod, descrizione FROM {lookup_p} UNION SELECT cod, descrizione FROM {lookup_l}"  # nosec B608
            )
        )
        rows = [(code, descriptions.get(code) or code, n) if code is not None else ("", "?", n) for code, n in counts]
        return sorted(rows, key=lambda r: (-r[2], r[0]))

    def _survey_docs(self) -> list[str]:
        """Return the (non-blank) doc_ind values of all surveys."""
        docs: list[str] = []
        for table in _SURVEY_TABLES:
            rows = self.db.execute_query(
                f"SELECT trim(doc_ind) FROM {table} WHERE COALESCE(trim(doc_ind), '') <> ''"  # nosec B608
            )
            docs += [row[0] for row in rows]
        return docs

    def _collect_surveys(self, stats: ProjectStats) -> None:
        db = self.db
        stats.surveys_by_class = self._distribution(
            "classe_ind",
            "classe_ind",
            "indagini_puntuali",
            "indagini_lineari",
            "tbl_classe_ind_p",
            "tbl_classe_ind_l",
        )
        stats.surveys_by_type = self._distribution(
            "tipo_ind", "tipo_ind", "indagini_puntuali", "indagini_lineari", "tbl_tipo_ind_p", "tbl_tipo_ind_l"
        )
        stats.params_by_type = self._distribution(
            "tipo_parpu", "tipo_parln", "parametri_puntuali", "parametri_lineari", "tbl_tipo_par_p", "tbl_tipo_par_l"
        )

        dates = [
            row[0]
            for table in _SURVEY_TABLES
            for row in db.execute_query(f"SELECT data_ind FROM {table}")  # nosec B608
        ]
        stats.surveys_by_year = year_histogram(dates)

        total = len(dates)
        unknown = sum(1 for d in dates if d is None or str(d).startswith("1900-01-01"))
        docs = self._survey_docs()
        project_path = self.prj_manager.project_path
        found = sum(1 for doc in docs if project_path is not None and project_file_path(project_path, doc).exists())

        with_params = 0
        expecting_params = 0
        for table, param_table, id_field, view in (
            ("indagini_puntuali", "parametri_puntuali", "id_indpu", "vw_param_p"),
            ("indagini_lineari", "parametri_lineari", "id_indln", "vw_param_l"),
        ):
            expecting = f"EXISTS (SELECT 1 FROM {view} v WHERE v.cod_ind = t.tipo_ind)"  # nosec B608
            expecting_params += db.execute_query(
                f"SELECT COUNT(*) FROM {table} t WHERE {expecting}",  # nosec B608
                fetch_mode="value",
            )
            with_params += db.execute_query(
                f"SELECT COUNT(*) FROM {table} t WHERE {expecting} "  # nosec B608
                f"AND EXISTS (SELECT 1 FROM {param_table} x WHERE x.{id_field} = t.{id_field})",
                fetch_mode="value",
            )
        depth_known = db.get_row_count("indagini_puntuali", "prof_top IS NOT NULL AND prof_bot IS NOT NULL")

        stats.completeness = [
            ("doc_attached", len(docs), total),
            ("doc_found", found, len(docs)),
            ("with_params", with_params, expecting_params),
            ("known_date", total - unknown, total),
            ("depth_range", depth_known, db.get_row_count("indagini_puntuali")),
        ]

    def _zones(self, table: str, code_field: str) -> list[ZoneArea]:
        if not self.db.table_exists(table):
            return []
        rows = self.db.execute_query(
            f"SELECT {code_field}, COUNT(*), COALESCE(SUM(ST_Area(geom)), 0) FROM {table} "  # nosec B608
            f"GROUP BY {code_field} ORDER BY {code_field}"
        )
        return [ZoneArea(table, code, count, float(area)) for code, count, area in rows]

    def _collect_zones(self, stats: ProjectStats) -> None:
        db = self.db
        stats.zones_l1 = self._zones("stab_l1", "Tipo_z") + self._zones("instab_l1", "Tipo_i")
        stats.zones_l23 = self._zones("stab_l23", "Tipo_z") + self._zones("instab_l23", "Tipo_i")
        if db.table_exists("stab_l23") and db.table_exists("instab_l23"):
            rows = db.execute_query(
                "SELECT LIVELLO, COUNT(*) FROM (SELECT LIVELLO FROM stab_l23 UNION ALL SELECT LIVELLO FROM instab_l23) "
                "GROUP BY LIVELLO"
            )
            stats.l23_levels = {level: n for level, n in rows}
        if db.table_exists("stab_l23"):
            stats.fa_values = [
                float(row[0]) for row in db.execute_query("SELECT FA FROM stab_l23 WHERE FA IS NOT NULL AND FA > 0")
            ]
        if db.table_exists("comune_progetto"):
            stats.comune_area = float(
                db.execute_query("SELECT COALESCE(SUM(ST_Area(geom)), 0) FROM comune_progetto", fetch_mode="value")
            )

    def _collect_metadata(self, stats: ProjectStats) -> None:
        stats.metadata_required = len(META_REQUIRED_FIELDS)
        if not self.db.table_exists("metadati"):
            return
        rows = self.db.execute_query(
            f"SELECT {', '.join(META_REQUIRED_FIELDS)} FROM metadati ORDER BY rowid"  # nosec B608
        )
        if not rows:
            return
        # one record per municipality: the totals add up all of them, the displayed fields are those of the first
        stats.metadata_required = len(META_REQUIRED_FIELDS) * len(rows)
        for index, row in enumerate(rows):
            filled = {
                name: str(value).strip()
                for name, value in zip(META_REQUIRED_FIELDS, row, strict=True)
                if value is not None and str(value).strip()
            }
            if index == 0:
                stats.metadata = filled
            stats.metadata_filled += len(filled)
