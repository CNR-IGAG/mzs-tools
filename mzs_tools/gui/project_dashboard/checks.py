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

"""Check catalog and SQL/attribute checks of the project dashboard (Standard MS 4.2 compliance)."""

from typing import TYPE_CHECKING

from qgis.PyQt.QtCore import QCoreApplication

from ...core.db_manager import DatabaseError, DatabaseManager
from ...core.project_structure import ProjectIssue
from ...plugin_utils.logging import MzSToolsLogger
from ...plugin_utils.misc import project_file_path
from .stats_model import (
    AMPLIFICATION_FIELDS,
    COVER_SOIL_CODES,
    NON_STANDARD_EL_CODES,
    NON_STANDARD_INSTAB_CODES,
    CheckDef,
    CheckItem,
    CheckResult,
)

if TYPE_CHECKING:
    from ...core.mzs_project_manager import MzSProjectManager

# copy of the required fields of gui/dlg_metadata_edit.py, in the same order
META_REQUIRED_FIELDS = (
    "id_metadato",
    "liv_gerarchico",
    "resp_metadato_nome",
    "resp_metadato_email",
    "data_metadato",
    "srs_dati",
    "proprieta_dato_nome",
    "proprieta_dato_email",
    "proprieta_dato_sito",
    "data_dato",
    "ruolo",
    "desc_dato",
    "precisione",
    "genealogia",
    "formato",
    "tipo_dato",
    "contatto_dato_nome",
    "contatto_dato_email",
    "contatto_dato_sito",
    "keywords",
    "keywords_inspire",
    "limitazione",
    "vincoli_accesso",
    "vincoli_fruibilita",
    "vincoli_sicurezza",
    "scala",
    "categoria_iso",
    "estensione_ovest",
    "estensione_est",
    "estensione_sud",
    "estensione_nord",
)

ID_FIELDS = {
    "sito_puntuale": "id_spu",
    "sito_lineare": "id_sln",
    "indagini_puntuali": "id_indpu",
    "indagini_lineari": "id_indln",
    "parametri_puntuali": "id_parpu",
    "parametri_lineari": "id_parln",
}

# table -> (join SQL, table of the feature to locate on the map); the locate pkuid is s.pkuid when there is a join
SITE_JOINS = {
    "sito_puntuale": ("", "sito_puntuale"),
    "sito_lineare": ("", "sito_lineare"),
    "indagini_puntuali": ("LEFT JOIN sito_puntuale s ON s.id_spu = t.id_spu", "sito_puntuale"),
    "indagini_lineari": ("LEFT JOIN sito_lineare s ON s.id_sln = t.id_sln", "sito_lineare"),
    "parametri_puntuali": (
        "LEFT JOIN indagini_puntuali i ON i.id_indpu = t.id_indpu LEFT JOIN sito_puntuale s ON s.id_spu = i.id_spu",
        "sito_puntuale",
    ),
    "parametri_lineari": (
        "LEFT JOIN indagini_lineari i ON i.id_indln = t.id_indln LEFT JOIN sito_lineare s ON s.id_sln = i.id_sln",
        "sito_lineare",
    ),
}

_AMP_SET = "(" + " OR ".join(f'COALESCE(t."{f}", 0) <> 0' for f in AMPLIFICATION_FIELDS) + ")"
_BASE = "(CASE WHEN t.Tipo_i >= 10000 THEN t.Tipo_i / 10000 ELSE t.Tipo_i END)"
_SURVEY_TABLES = ("indagini_puntuali", "indagini_lineari")
_L23_AMPLIFICATION = "t.LIVELLO = 3 AND t.Tipo_z BETWEEN 2001 AND 2099"


class _NotRun(Exception):
    """Raised by a check that cannot be evaluated (status not_run); the message explains why."""


def get_check_definitions() -> dict[str, CheckDef]:
    """Return the full check catalog, in display order."""
    # fmt: off
    # pylupdate5 skips translate() calls split with a trailing comma: keep each call on one line
    definitions = [
        CheckDef(
            "PRJ_VERSION",
            "project",
            "error",
            "all",
            QCoreApplication.translate("ProjectChecks", "Project version"),
            QCoreApplication.translate("ProjectChecks", "The project version file (progetto/versione.txt) must contain a valid version, not newer than the installed MzS Tools."),
            "MzS Tools",
        ),
        CheckDef(
            "PRJ_DB",
            "project",
            "error",
            "all",
            QCoreApplication.translate("ProjectChecks", "Project database"),
            QCoreApplication.translate("ProjectChecks", "The project database must be readable and contain the standard tables and the project municipality data."),
            "MzS Tools",
        ),
        CheckDef(
            "PRJ_LAYERS",
            "project",
            "error",
            "all",
            QCoreApplication.translate("ProjectChecks", "Project layers"),
            QCoreApplication.translate("ProjectChecks", "The project must contain one valid layer for each standard table, reading the project database, with its value lists."),
            "MzS Tools",
        ),
        CheckDef(
            "PRJ_RELATIONS",
            "project",
            "error",
            "all",
            QCoreApplication.translate("ProjectChecks", "Project relations"),
            QCoreApplication.translate("ProjectChecks", "The project must contain the standard relations between sites, surveys, parameters, curves and HVSR records."),
            "MzS Tools",
        ),
        CheckDef(
            "IND_SITE_ISTAT",
            "surveys",
            "error",
            "all",
            QCoreApplication.translate("ProjectChecks", "Site province/municipality ISTAT codes"),
            QCoreApplication.translate("ProjectChecks", "The province and municipality ISTAT codes of every site must be filled and match a project municipality."),
            "Std 4.2 App.1 #6, p.117",
        ),
        CheckDef(
            "IND_IDS",
            "surveys",
            "error",
            "all",
            QCoreApplication.translate("ProjectChecks", "Site, survey and parameter IDs filled and unique"),
            QCoreApplication.translate("ProjectChecks", "Site, survey and parameter IDs must be filled and unique."),
            "Std 4.2 App.1 #8, p.117",
        ),
        CheckDef(
            "IND_ORPHANS",
            "surveys",
            "error",
            "all",
            QCoreApplication.translate("ProjectChecks", "Records linked to a missing parent"),
            QCoreApplication.translate("ProjectChecks", "Surveys, parameters, curves and HVSR records must refer to an existing parent record."),
            "Std 4.2 p.54–62",
        ),
        CheckDef(
            "IND_CODES",
            "surveys",
            "error",
            "all",
            QCoreApplication.translate("ProjectChecks", "Survey class/type and parameter type codes"),
            QCoreApplication.translate(
                "ProjectChecks", "Survey class, survey type and parameter type must be valid Standard 4.2 codes."
            ),
            "Std 4.2 App.1 #9, p.65–73",
        ),
        CheckDef(
            "IND_PARAM_DEPTH",
            "surveys",
            "warning",
            "all",
            QCoreApplication.translate("ProjectChecks", "Parameters deeper than their survey"),
            QCoreApplication.translate(
                "ProjectChecks", "The bottom depth of a parameter must not exceed the bottom depth of its survey."
            ),
            "Std 4.2 p.57–60",
        ),
        CheckDef(
            "IND_DECODES",
            "surveys",
            "warning",
            "all",
            QCoreApplication.translate(
                "ProjectChecks", "Coordinate/elevation methods and measurement reliability codes"
            ),
            QCoreApplication.translate("ProjectChecks", "Coordinate identification method, elevation method and measurement reliability must be valid codes."),
            "Std 4.2 p.76",
        ),
        CheckDef(
            "IND_SITE_NO_SURVEY",
            "surveys",
            "warning",
            "all",
            QCoreApplication.translate("ProjectChecks", "Sites without surveys"),
            QCoreApplication.translate("ProjectChecks", "Every site should have at least one survey."),
            "Std 4.2 p.55–56",
        ),
        CheckDef(
            "IND_NO_PARAMS",
            "surveys",
            "warning",
            "all",
            QCoreApplication.translate("ProjectChecks", "Surveys without parameters"),
            QCoreApplication.translate(
                "ProjectChecks", "Surveys whose type has parameters should have at least one parameter."
            ),
            "Std 4.2 App.1 #7, p.59",
        ),
        CheckDef(
            "IND_VALORE",
            "surveys",
            "warning",
            "all",
            QCoreApplication.translate("ProjectChecks", "Parameters without a value"),
            QCoreApplication.translate("ProjectChecks", "Every parameter must have a value."),
            "Std 4.2 App.1 #7, p.59–61",
        ),
        CheckDef(
            "IND_DOC_MISSING",
            "surveys",
            "warning",
            "all",
            QCoreApplication.translate("ProjectChecks", "Surveys without an attached document"),
            QCoreApplication.translate("ProjectChecks", "Every survey should have an attached document."),
            "Std 4.2 p.57–58",
        ),
        CheckDef(
            "IND_DOC_NOT_FOUND",
            "surveys",
            "warning",
            "all",
            QCoreApplication.translate("ProjectChecks", "Attached survey documents not found"),
            QCoreApplication.translate(
                "ProjectChecks", "The documents attached to surveys must exist in the project folder."
            ),
            "Std 4.2 p.57–58",
        ),
        CheckDef(
            "IND_DATE",
            "surveys",
            "info",
            "all",
            QCoreApplication.translate("ProjectChecks", "Surveys with unknown date"),
            QCoreApplication.translate(
                "ProjectChecks", "The survey date should be known: an unknown date is stored as 1900-01-01."
            ),
            "Std 4.2 p.57 note 21",
        ),
        CheckDef(
            "CGT_CODES",
            "cgt",
            "error",
            "all",
            QCoreApplication.translate("ProjectChecks", "CGT feature type codes"),
            QCoreApplication.translate("ProjectChecks", "The type, state and genesis codes of the geological-technical map features must be valid Standard 4.2 codes."),
            "Std 4.2 App.1 #9, p.87–97",
        ),
        CheckDef(
            "CGT_COVER_ATTRS",
            "cgt",
            "warning",
            "all",
            QCoreApplication.translate("ProjectChecks", "State/genesis only on cover soils"),
            QCoreApplication.translate("ProjectChecks", "State and genesis must be filled only for cover soil types."),
            "Std 4.2 p.96–97",
        ),
        CheckDef(
            "CGT_NONSTANDARD_CODES",
            "cgt",
            "warning",
            "all",
            QCoreApplication.translate("ProjectChecks", "Line element codes not in Standard 4.2"),
            QCoreApplication.translate(
                "ProjectChecks", "Line element codes 5401, 5411 and 5431 are not defined in Standard 4.2."
            ),
            "Std 4.2 p.87–89",
        ),
        CheckDef(
            "MS1_PRESENT",
            "zones",
            "error",
            "1",
            QCoreApplication.translate("ProjectChecks", "Level 1 (MOPS) zones present"),
            QCoreApplication.translate("ProjectChecks", "Level 1 (MOPS) zones are mandatory."),
            "Std 4.2 p.35",
        ),
        CheckDef(
            "MS_TIPO_Z",
            "zones",
            "error",
            "all",
            QCoreApplication.translate("ProjectChecks", "Stable/amplification zone codes (Tipo_z)"),
            QCoreApplication.translate(
                "ProjectChecks", "The type of stable and amplification zones must be a valid Standard 4.2 code."
            ),
            "Std 4.2 App.1 #9, p.111–112",
        ),
        CheckDef(
            "MS_TIPO_I",
            "zones",
            "error",
            "all",
            QCoreApplication.translate("ProjectChecks", "Instability zone codes (Tipo_i)"),
            QCoreApplication.translate(
                "ProjectChecks", "The type of instability zones must be a valid Standard 4.2 code."
            ),
            "Std 4.2 App.1 #9, p.101–102",
        ),
        CheckDef(
            "MS_NONSTANDARD_CODES",
            "zones",
            "warning",
            "all",
            QCoreApplication.translate("ProjectChecks", "Instability codes not in Standard 4.2"),
            QCoreApplication.translate("ProjectChecks", "Instability codes 3054, 3055, 3056, 3075, 3081, 3082, 3090, 3091 and 3092 are not defined in Standard 4.2."),
            "Std 4.2 p.101–102",
        ),
        CheckDef(
            "MS1_AMPLIF_EMPTY",
            "zones",
            "warning",
            "1",
            QCoreApplication.translate("ProjectChecks", "Level 1 zones without amplification factors"),
            QCoreApplication.translate("ProjectChecks", "Level 1 zones must leave the amplification factors empty."),
            "Std 4.2 p.110",
        ),
        CheckDef(
            "MS23_REQUIRES_L1",
            "zones",
            "error",
            "2-3",
            QCoreApplication.translate("ProjectChecks", "Level 2/3 requires level 1"),
            QCoreApplication.translate("ProjectChecks", "Level 2 and 3 zones require the level 1 zones."),
            "Std 4.2 p.52 note 19",
        ),
        CheckDef(
            "MS23_LIVELLO",
            "zones",
            "error",
            "2-3",
            QCoreApplication.translate("ProjectChecks", "Level 2/3 zones with LIVELLO 2 or 3"),
            QCoreApplication.translate("ProjectChecks", "The LIVELLO field of level 2/3 zones must be 2 or 3."),
            "Std 4.2 p.110",
        ),
        CheckDef(
            "MS23_FA",
            "zones",
            "error",
            "2-3",
            QCoreApplication.translate("ProjectChecks", "Amplification factors of level 2/3 zones"),
            QCoreApplication.translate(
                "ProjectChecks", "Level 2/3 amplification zones need at least one amplification factor."
            ),
            "Std 4.2 p.110–111",
        ),
        CheckDef(
            "MS23_CAT",
            "zones",
            "error",
            "2-3",
            QCoreApplication.translate("ProjectChecks", "Subsoil category (CAT) of level 2/3 zones"),
            QCoreApplication.translate(
                "ProjectChecks", "Level 2/3 amplification zones need a valid subsoil category (CAT)."
            ),
            "Std 4.2 p.36",
        ),
        CheckDef(
            "MS23_STABLE_ONE",
            "zones",
            "warning",
            "2-3",
            QCoreApplication.translate("ProjectChecks", "Amplification = 1.0 in stable zones"),
            QCoreApplication.translate("ProjectChecks", "The amplification factors of stable zones must be 1.0."),
            "Std 4.2 p.111",
        ),
        CheckDef(
            "MS3_FA_PERIODS",
            "zones",
            "error",
            "3",
            QCoreApplication.translate("ProjectChecks", "FA0105, FA0408, FA0711 at level 3"),
            QCoreApplication.translate(
                "ProjectChecks", "FA0105, FA0408 and FA0711 are mandatory in level 3 amplification zones."
            ),
            "Std 4.2 p.36, p.111",
        ),
        CheckDef(
            "MS3_SPECTRA",
            "zones",
            "error",
            "3",
            QCoreApplication.translate("ProjectChecks", "Representative spectra at level 3"),
            QCoreApplication.translate(
                "ProjectChecks", "Level 3 amplification zones need a representative spectrum file."
            ),
            "Std 4.2 p.53, p.82",
        ),
        CheckDef(
            "MS3_ONLY_FIELDS",
            "zones",
            "warning",
            "2-3",
            QCoreApplication.translate("ProjectChecks", "Level 3 fields filled in level 2 zones"),
            QCoreApplication.translate(
                "ProjectChecks", "Spectra and instability parameters (FRT, FRR, IL, DISL) are for level 3 zones only."
            ),
            "Std 4.2 p.100",
        ),
        CheckDef(
            "MS3_INSTAB_PARAMS",
            "zones",
            "warning",
            "3",
            QCoreApplication.translate("ProjectChecks", "Instability parameters (FRT/FRR, IL, DISL) at level 3"),
            QCoreApplication.translate("ProjectChecks", "Level 3 instability zones need the parameters of their instability type: FRT/FRR, IL or DISL."),
            "Std 4.2 p.100, p.109",
        ),
        CheckDef(
            "META_ROW",
            "metadata",
            "error",
            "all",
            QCoreApplication.translate("ProjectChecks", "Study metadata present"),
            QCoreApplication.translate("ProjectChecks", "The study metadata record must be present."),
            "Std 4.2 p.63",
        ),
        CheckDef(
            "META_FIELDS",
            "metadata",
            "warning",
            "all",
            QCoreApplication.translate("ProjectChecks", "Required metadata fields filled"),
            QCoreApplication.translate("ProjectChecks", "All the required metadata fields must be filled."),
            "Std 4.2 p.63–64",
        ),
        CheckDef(
            "META_SRS",
            "metadata",
            "warning",
            "all",
            QCoreApplication.translate("ProjectChecks", "Metadata reference system EPSG:32633"),
            QCoreApplication.translate(
                "ProjectChecks", "The reference system declared in the metadata must be EPSG:32633."
            ),
            "Std 4.2 p.9, p.64",
        ),
        CheckDef(
            "GEO_INVALID",
            "geometry",
            "error",
            "all",
            QCoreApplication.translate("ProjectChecks", "Empty or invalid geometries"),
            QCoreApplication.translate("ProjectChecks", "Geometries must not be empty or invalid."),
            "Std 4.2 p.9",
            geometric=True,
        ),
        CheckDef(
            "GEO_OVERLAP_SELF",
            "geometry",
            "error",
            "all",
            QCoreApplication.translate("ProjectChecks", "Overlapping polygons in Stab, Instab, Geotec"),
            QCoreApplication.translate(
                "ProjectChecks", "Polygons of the Stab, Instab and Geotec layers must not overlap."
            ),
            "Std 4.2 p.94, p.100, p.110",
            geometric=True,
        ),
        CheckDef(
            "GEO_OVERLAP_STAB_INSTAB",
            "geometry",
            "warning",
            "all",
            QCoreApplication.translate("ProjectChecks", "Overlaps between stable and unstable zones"),
            QCoreApplication.translate("ProjectChecks", "Stable and unstable zones should not overlap."),
            "MzS Tools",
            geometric=True,
        ),
        CheckDef(
            "GEO_SITES_OUTSIDE",
            "geometry",
            "warning",
            "all",
            QCoreApplication.translate("ProjectChecks", "Survey sites outside the municipality"),
            QCoreApplication.translate("ProjectChecks", "Survey sites must be inside the municipality."),
            "Std 4.2 App.1 #10, p.117",
            geometric=True,
        ),
        CheckDef(
            "GEO_SMS_ZONES",
            "geometry",
            "error",
            "1",
            QCoreApplication.translate("ProjectChecks", "SMS survey inside each amplification zone"),
            QCoreApplication.translate(
                "ProjectChecks", "Each homogeneous amplification zone must contain at least one SMS survey site."
            ),
            "Std 4.2 p.73 note (1)",
            geometric=True,
        ),
        CheckDef(
            "GEO_L23_OUTSIDE_L1",
            "geometry",
            "warning",
            "2-3",
            QCoreApplication.translate("ProjectChecks", "Level 2/3 zones outside level 1 zones"),
            QCoreApplication.translate("ProjectChecks", "Level 2/3 zones must be inside level 1 zones."),
            "Std 4.2 p.52 note 19",
            geometric=True,
        ),
    ]
    # fmt: on
    return {d.check_id: d for d in definitions}


def category_label(category: str) -> str:
    """Return the translated label of a check category."""
    labels = {
        "project": QCoreApplication.translate("ProjectChecks", "Project"),
        "surveys": QCoreApplication.translate("ProjectChecks", "Surveys (CdI)"),
        "cgt": QCoreApplication.translate("ProjectChecks", "Geological-technical map (CGT)"),
        "zones": QCoreApplication.translate("ProjectChecks", "Seismic zonation (MS)"),
        "metadata": QCoreApplication.translate("ProjectChecks", "Metadata"),
        "geometry": QCoreApplication.translate("ProjectChecks", "Geometry"),
    }
    return labels.get(category, category)


def _code_label(table: str, code_field: str) -> str:
    return f"'{table} #' || t.pkuid || ' (' || COALESCE(CAST(t.{code_field} AS TEXT), 'NULL') || ')'"


class ProjectChecker:
    """Runs the SQL/attribute checks of the catalog on the project database."""

    def __init__(self, prj_manager: "MzSProjectManager", definitions: dict[str, CheckDef]):
        self.prj_manager = prj_manager
        self.definitions = definitions
        self._structure_issues: list[ProjectIssue] = []

    @property
    def db(self) -> "DatabaseManager":
        # resolved on every access: the project manager replaces its DatabaseManager when another project is opened
        return self.prj_manager.db

    # ------------------------------------------------------------------ API

    def run_sql_checks(self) -> list[CheckResult]:
        """Run every non-geometric check; one result per definition, in catalog order."""
        self._structure_issues = self.prj_manager.check_project_structure()
        results: list[CheckResult] = []
        for definition in self.definitions.values():
            if definition.geometric:
                continue
            method = getattr(self, f"_check_{definition.check_id.lower()}")
            try:
                items = method()
            except _NotRun as e:
                results.append(CheckResult(definition, "not_run", [CheckItem(str(e))]))
                continue
            except DatabaseError as e:
                MzSToolsLogger.log(f"Check {definition.check_id} failed: {e}", log_level=1)
                message = QCoreApplication.translate("ProjectChecks", "Check could not be run: {}").format(e)
                results.append(CheckResult(definition, "not_run", [CheckItem(message)]))
                continue
            results.append(CheckResult(definition, "fail" if items else "pass", items))
        return results

    def not_run_geometry_results(self) -> list[CheckResult]:
        """Return not_run results (no items) for the geometric checks."""
        return [CheckResult(d, "not_run") for d in self.definitions.values() if d.geometric]

    def sms_site_ids(self) -> set[str]:
        """Return the ids of the sites that have at least one SMS survey."""
        rows = self.db.execute_query(
            "SELECT DISTINCT id_spu FROM indagini_puntuali WHERE tipo_ind = 'SMS' AND id_spu IS NOT NULL"
        )
        return {row[0] for row in rows}

    # -------------------------------------------------------------- helpers

    def _require_table(self, table: str) -> None:
        if not self.db.table_exists(table):
            raise _NotRun(QCoreApplication.translate("ProjectChecks", "Table not found: {}").format(table))

    def _count(self, table: str) -> int:
        self._require_table(table)
        return self.db.get_row_count(table)

    def _select(
        self, table: str, where: str, label_sql: str | None = None, extra_sql: str = "NULL"
    ) -> list[tuple[str, str | None, int | None, object]]:
        """Return (label, locate table, locate pkuid, extra) of the rows of a table matching a WHERE clause."""
        self._require_table(table)
        join, locate_table = SITE_JOINS.get(table, ("", table))
        locate_pk = "s.pkuid" if join else "t.pkuid"
        if label_sql is None:
            if table in ID_FIELDS:
                label_sql = f"COALESCE(t.{ID_FIELDS[table]}, '{table} #' || t.pkuid)"
            else:
                label_sql = f"'{table} #' || t.pkuid"
        rows = self.db.execute_query(
            f"SELECT {label_sql}, {locate_pk}, {extra_sql} FROM {table} t {join} WHERE ({where}) ORDER BY t.pkuid"  # nosec B608
        )
        return [(label, locate_table if pk is not None else None, pk, extra) for label, pk, extra in rows]

    def _items(self, table: str, where: str, label_sql: str | None = None, extra_sql: str = "NULL") -> list[CheckItem]:
        return [CheckItem(label, tbl, pk) for label, tbl, pk, _ in self._select(table, where, label_sql, extra_sql)]

    def _metadata_rows(self) -> list[tuple]:
        """Return the required fields (see META_REQUIRED_FIELDS) of every metadata record: one per municipality."""
        return self.db.execute_query(
            f"SELECT {', '.join(META_REQUIRED_FIELDS)} FROM metadati ORDER BY rowid"  # nosec B608
        )

    # -------------------------------------------------------------- project

    def _structure_items(self, check_id: str) -> list[CheckItem]:
        return [CheckItem(i.message) for i in self._structure_issues if i.check_id == check_id]

    def _check_prj_version(self) -> list[CheckItem]:
        return self._structure_items("PRJ_VERSION")

    def _check_prj_db(self) -> list[CheckItem]:
        return self._structure_items("PRJ_DB")

    def _check_prj_layers(self) -> list[CheckItem]:
        return self._structure_items("PRJ_LAYERS")

    def _check_prj_relations(self) -> list[CheckItem]:
        return self._structure_items("PRJ_RELATIONS")

    # -------------------------------------------------------------- surveys

    def _check_ind_site_istat(self) -> list[CheckItem]:
        where = (
            "t.ubicazione_prov IS NULL OR t.ubicazione_com IS NULL OR length(t.ubicazione_prov) <> 3 "
            "OR length(t.ubicazione_com) <> 3 OR NOT EXISTS (SELECT 1 FROM comune_progetto c "
            'WHERE c.cod_prov = t.ubicazione_prov AND c."cod_com " = t.ubicazione_com)'
        )
        return self._items("sito_puntuale", where) + self._items("sito_lineare", where)

    def _check_ind_ids(self) -> list[CheckItem]:
        items: list[CheckItem] = []
        for table, f in ID_FIELDS.items():
            where = (
                f"t.{f} IS NULL OR trim(t.{f}) = '' OR t.{f} IN "  # nosec B608
                f"(SELECT {f} FROM {table} GROUP BY {f} HAVING COUNT(*) > 1)"
            )
            items += self._items(table, where)
        return items

    def _check_ind_orphans(self) -> list[CheckItem]:
        items = self._items("indagini_puntuali", "s.pkuid IS NULL")
        items += self._items("indagini_lineari", "s.pkuid IS NULL")
        items += self._items("parametri_puntuali", "i.pkuid IS NULL")
        items += self._items("parametri_lineari", "i.pkuid IS NULL")
        for table, child_id, parent_table in (
            ("curve", "id_parpu", "parametri_puntuali"),
            ("hvsr", "id_indpu", "indagini_puntuali"),
        ):
            self._require_table(table)
            rows = self.db.execute_query(
                f"SELECT '{table} #' || pkuid FROM {table} c "  # nosec B608
                f"WHERE NOT EXISTS (SELECT 1 FROM {parent_table} p WHERE p.{child_id} = c.{child_id})"
            )
            items += [CheckItem(row[0]) for row in rows]
        return items

    def _check_ind_codes(self) -> list[CheckItem]:
        items = self._items(
            "indagini_puntuali",
            "NOT EXISTS (SELECT 1 FROM tbl_tipo_ind_p x WHERE x.cod = t.tipo_ind AND x.cod_classe = t.classe_ind)",
        )
        items += self._items(
            "indagini_lineari",
            "NOT EXISTS (SELECT 1 FROM tbl_tipo_ind_l x WHERE x.cod = t.tipo_ind AND x.cod_classe = t.classe_ind)",
        )
        items += self._items(
            "parametri_puntuali",
            "i.pkuid IS NOT NULL AND NOT EXISTS "
            "(SELECT 1 FROM vw_param_p v WHERE v.cod_ind = i.tipo_ind AND v.cod = t.tipo_parpu)",
        )
        items += self._items(
            "parametri_lineari",
            "i.pkuid IS NOT NULL AND NOT EXISTS "
            "(SELECT 1 FROM vw_param_l v WHERE v.cod_ind = i.tipo_ind AND v.cod = t.tipo_parln)",
        )
        return items

    def _check_ind_param_depth(self) -> list[CheckItem]:
        return self._items(
            "parametri_puntuali",
            "i.prof_bot IS NOT NULL AND t.prof_bot IS NOT NULL AND t.prof_bot > i.prof_bot + 0.005",
        )

    def _check_ind_decodes(self) -> list[CheckItem]:
        ident = "(t.mod_identcoord IS NOT NULL AND t.mod_identcoord NOT IN (SELECT cod FROM tbl_mod_identcoord))"
        quota = "(t.modo_quota IS NOT NULL AND t.modo_quota NOT IN (SELECT cod FROM tbl_modo_quota))"
        attend = "t.attend_mis IS NOT NULL AND CAST(t.attend_mis AS TEXT) NOT IN (SELECT CAST(cod AS TEXT) FROM tbl_attend_mis)"
        items = self._items("sito_puntuale", f"{ident} OR {quota}")
        items += self._items("sito_lineare", ident)
        items += self._items("parametri_puntuali", attend)
        items += self._items("parametri_lineari", attend)
        return items

    def _check_ind_site_no_survey(self) -> list[CheckItem]:
        items = self._items(
            "sito_puntuale", "NOT EXISTS (SELECT 1 FROM indagini_puntuali x WHERE x.id_spu = t.id_spu)"
        )
        items += self._items("sito_lineare", "NOT EXISTS (SELECT 1 FROM indagini_lineari x WHERE x.id_sln = t.id_sln)")
        return items

    def _check_ind_no_params(self) -> list[CheckItem]:
        items = self._items(
            "indagini_puntuali",
            "EXISTS (SELECT 1 FROM vw_param_p v WHERE v.cod_ind = t.tipo_ind) "
            "AND NOT EXISTS (SELECT 1 FROM parametri_puntuali x WHERE x.id_indpu = t.id_indpu)",
        )
        items += self._items(
            "indagini_lineari",
            "EXISTS (SELECT 1 FROM vw_param_l v WHERE v.cod_ind = t.tipo_ind) "
            "AND NOT EXISTS (SELECT 1 FROM parametri_lineari x WHERE x.id_indln = t.id_indln)",
        )
        return items

    def _check_ind_valore(self) -> list[CheckItem]:
        items = self._items(
            "parametri_puntuali",
            "COALESCE(trim(t.valore), '') = '' AND COALESCE(trim(t.tab_curve), '') = '' "
            "AND NOT EXISTS (SELECT 1 FROM curve c WHERE c.id_parpu = t.id_parpu)",
        )
        items += self._items("parametri_lineari", "t.valore IS NULL")
        return items

    def _check_ind_doc_missing(self) -> list[CheckItem]:
        items: list[CheckItem] = []
        for table in _SURVEY_TABLES:
            items += self._items(table, "COALESCE(trim(t.doc_ind), '') = ''")
        return items

    def _check_ind_doc_not_found(self) -> list[CheckItem]:
        project_path = self.prj_manager.project_path
        if project_path is None:
            raise _NotRun(QCoreApplication.translate("ProjectChecks", "Project folder not set"))
        items: list[CheckItem] = []
        for table in _SURVEY_TABLES:
            for label, tbl, pk, doc in self._select(
                table, "COALESCE(trim(t.doc_ind), '') <> ''", extra_sql="t.doc_ind"
            ):
                if not project_file_path(project_path, str(doc)).exists():
                    items.append(CheckItem(f"{label}: {doc}", tbl, pk))
        return items

    def _check_ind_date(self) -> list[CheckItem]:
        items: list[CheckItem] = []
        for table in _SURVEY_TABLES:
            items += self._items(table, "t.data_ind IS NULL OR t.data_ind LIKE '1900-01-01%'")
        return items

    # ------------------------------------------------------------------ CGT

    def _check_cgt_codes(self) -> list[CheckItem]:
        items: list[CheckItem] = []
        for table, code_field, lookup in (
            ("elineari", "Tipo_el", "tbl_tipo_el"),
            ("epuntuali", "Tipo_ep", "tbl_tipo_ep"),
            ("forme", "Tipo_f", "tbl_tipo_f"),
            ("geoidr", "Tipo_gi", "tbl_tipo_gi"),
        ):
            where = f"t.{code_field} IS NULL OR CAST(t.{code_field} AS TEXT) NOT IN (SELECT CAST(cod AS TEXT) FROM {lookup})"  # nosec B608
            items += self._items(table, where, _code_label(table, code_field))
        where = (
            "t.Tipo_gt IS NULL OR t.Tipo_gt NOT IN (SELECT cod FROM tbl_tipo_gt) "
            "OR (COALESCE(t.Stato, 0) <> 0 AND CAST(t.Stato AS TEXT) NOT IN (SELECT CAST(cod AS TEXT) FROM tbl_stato)) "
            "OR (COALESCE(trim(t.Gen), '') <> '' AND t.Gen NOT IN (SELECT cod FROM tbl_gen))"
        )
        items += self._items("geotec", where, _code_label("geotec", "Tipo_gt"))
        return items

    def _check_cgt_cover_attrs(self) -> list[CheckItem]:
        codes = ", ".join(f"'{c}'" for c in COVER_SOIL_CODES)
        where = f"t.Tipo_gt NOT IN ({codes}) AND (COALESCE(t.Stato, 0) <> 0 OR COALESCE(trim(t.Gen), '') <> '')"
        return self._items("geotec", where, _code_label("geotec", "Tipo_gt"))

    def _check_cgt_nonstandard_codes(self) -> list[CheckItem]:
        codes = ", ".join(str(c) for c in NON_STANDARD_EL_CODES)
        return self._items("elineari", f"t.Tipo_el IN ({codes})", _code_label("elineari", "Tipo_el"))

    # ---------------------------------------------------------------- zones

    def _check_ms1_present(self) -> list[CheckItem]:
        if self._count("stab_l1") + self._count("instab_l1") == 0:
            return [CheckItem(QCoreApplication.translate("ProjectChecks", "No level 1 (MOPS) zones"))]
        return []

    def _check_ms_tipo_z(self) -> list[CheckItem]:
        where = "t.Tipo_z IS NULL OR t.Tipo_z NOT IN (SELECT cod FROM tbl_cod_stab)"
        items: list[CheckItem] = []
        for table in ("stab_l1", "stab_l23"):
            items += self._items(table, where, _code_label(table, "Tipo_z"))
        return items

    def _check_ms_tipo_i(self) -> list[CheckItem]:
        where = (
            "t.Tipo_i IS NULL OR (t.Tipo_i < 10000 AND t.Tipo_i NOT IN (SELECT cod FROM tbl_cod_instab)) "
            "OR (t.Tipo_i >= 10000 AND (t.Tipo_i / 10000 NOT IN (SELECT cod FROM tbl_cod_instab) "
            "OR t.Tipo_i % 10000 NOT IN (SELECT cod FROM tbl_cod_stab)))"
        )
        items: list[CheckItem] = []
        for table in ("instab_l1", "instab_l23"):
            items += self._items(table, where, _code_label(table, "Tipo_i"))
        return items

    def _check_ms_nonstandard_codes(self) -> list[CheckItem]:
        where = f"{_BASE} IN ({', '.join(str(c) for c in NON_STANDARD_INSTAB_CODES)})"
        items: list[CheckItem] = []
        for table in ("instab_l1", "instab_l23"):
            items += self._items(table, where, _code_label(table, "Tipo_i"))
        return items

    def _check_ms1_amplif_empty(self) -> list[CheckItem]:
        return self._items("stab_l1", _AMP_SET) + self._items("instab_l1", _AMP_SET)

    def _check_ms23_requires_l1(self) -> list[CheckItem]:
        if self._count("stab_l23") + self._count("instab_l23") > 0 and (
            self._count("stab_l1") + self._count("instab_l1") == 0
        ):
            return [CheckItem(QCoreApplication.translate("ProjectChecks", "Level 2/3 zones without level 1 zones"))]
        return []

    def _check_ms23_livello(self) -> list[CheckItem]:
        where = "t.LIVELLO IS NULL OR t.LIVELLO NOT IN (2, 3)"
        return self._items("stab_l23", where) + self._items("instab_l23", where)

    def _check_ms23_fa(self) -> list[CheckItem]:
        return self._items(
            "stab_l23", f"t.Tipo_z BETWEEN 2001 AND 2099 AND NOT {_AMP_SET}", _code_label("stab_l23", "Tipo_z")
        )

    def _check_ms23_cat(self) -> list[CheckItem]:
        return self._items(
            "stab_l23",
            "t.Tipo_z BETWEEN 2001 AND 2099 AND (t.CAT IS NULL OR t.CAT NOT IN (SELECT cod FROM tbl_cat_s))",
        )

    def _check_ms23_stable_one(self) -> list[CheckItem]:
        not_one = " OR ".join(f'(t."{f}" IS NOT NULL AND t."{f}" <> 0 AND t."{f}" <> 1)' for f in AMPLIFICATION_FIELDS)
        return self._items("stab_l23", f"t.Tipo_z BETWEEN 1011 AND 1042 AND ({not_one})")

    def _check_ms3_fa_periods(self) -> list[CheckItem]:
        return self._items(
            "stab_l23",
            f"{_L23_AMPLIFICATION} AND (COALESCE(t.FA0105, 0) = 0 OR COALESCE(t.FA0408, 0) = 0 "
            "OR COALESCE(t.FA0711, 0) = 0)",
        )

    def _check_ms3_spectra(self) -> list[CheckItem]:
        project_path = self.prj_manager.project_path
        if project_path is None:
            raise _NotRun(QCoreApplication.translate("ProjectChecks", "Project folder not set"))
        items: list[CheckItem] = []
        for label, tbl, pk, spettri in self._select("stab_l23", _L23_AMPLIFICATION, extra_sql="t.SPETTRI"):
            value = str(spettri or "").strip()
            if not value or not project_file_path(project_path, value).exists():
                missing = QCoreApplication.translate("ProjectChecks", "missing")
                items.append(CheckItem(f"{label}: {value or missing}", tbl, pk))
        return items

    def _check_ms3_only_fields(self) -> list[CheckItem]:
        items = self._items(
            "instab_l23",
            "t.LIVELLO = 2 AND (COALESCE(t.FRT, 0) <> 0 OR COALESCE(t.FRR, 0) <> 0 OR COALESCE(t.IL, 0) <> 0 "
            "OR COALESCE(t.DISL, 0) <> 0 OR COALESCE(trim(t.SPETTRI), '') <> '')",
        )
        items += self._items("stab_l23", "t.LIVELLO = 2 AND COALESCE(trim(t.SPETTRI), '') <> ''")
        return items

    def _check_ms3_instab_params(self) -> list[CheckItem]:
        where = (
            f"t.LIVELLO = 3 AND (({_BASE} IN (3001, 3002) OR {_BASE} BETWEEN 3011 AND 3045) "
            "AND COALESCE(t.FRT, 0) = 0 AND COALESCE(t.FRR, 0) = 0 "
            f"OR {_BASE} IN (3050, 3052, 3053) AND COALESCE(t.IL, 0) = 0 "
            f"OR {_BASE} IN (3060, 3061, 3062) AND COALESCE(t.DISL, 0) = 0)"
        )
        return self._items("instab_l23", where, _code_label("instab_l23", "Tipo_i"))

    # ------------------------------------------------------------- metadata

    def _check_meta_row(self) -> list[CheckItem]:
        if self.db.execute_query("SELECT COUNT(*) FROM metadati", fetch_mode="value") == 0:
            return [CheckItem(QCoreApplication.translate("ProjectChecks", "No metadata record"))]
        return []

    def _check_meta_fields(self) -> list[CheckItem]:
        rows = self._metadata_rows()
        if not rows:
            raise _NotRun(QCoreApplication.translate("ProjectChecks", "No metadata record"))
        items = []
        for row in rows:
            # with several municipalities the empty fields are reported per record
            prefix = f"{row[0]}: " if len(rows) > 1 else ""
            items += [
                CheckItem(f"{prefix}{name}")
                for name, value in zip(META_REQUIRED_FIELDS, row, strict=True)
                if value is None or not str(value).strip()
            ]
        return items

    def _check_meta_srs(self) -> list[CheckItem]:
        rows = self.db.execute_query("SELECT id_metadato, srs_dati FROM metadati ORDER BY rowid")
        return [
            CheckItem(f"{id_metadato}: srs_dati = {srs}" if len(rows) > 1 else f"srs_dati = {srs}")
            for id_metadato, srs in rows
            if str(srs or "").strip() != "32633"
        ]
