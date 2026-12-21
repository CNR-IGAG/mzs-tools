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

"""Data access for the survey dashboard: reads via plain SQL, writes via the project vector layers."""

import re
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from qgis.core import (
    NULL,
    QgsFeature,
    QgsFeatureRequest,
    QgsField,
    QgsFieldConstraints,
    QgsGeometry,
    QgsProject,
    QgsVectorLayer,
    QgsVectorLayerUtils,
)
from qgis.PyQt.QtCore import QCoreApplication

from ...plugin_utils.misc import project_file_path
from .log_model import (
    GRAIN_SIZE_TYPES,
    LITHOLOGY_PARAM_TYPES,
    MARKER_PARAM_TYPES,
    WATER_TABLE_PARAM_TYPE,
    LogIssue,
    Stratum,
    SurveyLogData,
    build_grain_size,
    build_markers,
    build_profile,
    check_strata,
    parse_float,
)
from .schema import ID_PLACEHOLDER, TableSpec

if TYPE_CHECKING:
    from ...core.mzs_project_manager import MzSProjectManager

SiteKind = Literal["puntuale", "lineare"]

# parameter tables and type columns per survey kind
_PARAM_TABLES = {"puntuale": "parametri_puntuali", "lineare": "parametri_lineari"}
_PARAM_TYPE_FIELDS = {"parametri_puntuali": "tipo_parpu", "parametri_lineari": "tipo_parln"}
_SURVEY_KINDS = {"indagini_puntuali": "puntuale", "indagini_lineari": "lineare"}
_SUFFIX = {"puntuale": "p", "lineare": "l"}


class LayerEditError(Exception):
    """Raised when a write through a project layer cannot be performed or fails."""


@dataclass(frozen=True)
class NodeRef:
    table: str
    pkuid: int


@dataclass(frozen=True)
class CurveRow:
    pkuid: int | None
    cond_curve: float | None
    varx: float | None
    vary: float | None


def _is_null(value: Any) -> bool:
    return value is None or value == NULL


def _constraint_field(error: str, names: set[str]) -> str:
    """Field to flag for a DB constraint error ('' when unknown).

    CHECK constraints are named after their field ('<field>_verify'); NOT NULL errors report 'table.field'.
    """
    match = re.search(r"constraint failed: (?:\w+\.)?(\w+)", error)
    if match is None:
        return ""
    name = match.group(1).removesuffix("_verify")
    if name == "spessore":
        # computed by the triggers from the depths
        return "prof_bot"
    return name if name in names else ""


class SurveyRepository:
    """Reads survey data with SQL on the plugin DB connection and writes through the project layers,
    so that the DB triggers generate the IDs."""

    def __init__(self, prj_manager: "MzSProjectManager", specs: dict[str, TableSpec]) -> None:
        self.prj_manager = prj_manager
        self.specs = specs
        self._lookup_cache: dict = {}

    def tr(self, message: str) -> str:
        return QCoreApplication.translate(self.__class__.__name__, message)

    def clear_cache(self) -> None:
        self._lookup_cache.clear()

    # ------------------------------------------------------------------ reads

    def _query(self, sql: str, params: tuple | list | None = None, fetch_mode: str = "all"):
        return self.prj_manager.db.execute_query(sql, params, fetch_mode)  # type: ignore[call-overload]

    def _columns(self, table: str) -> list[str]:
        return [f.name for f in self.specs[table].fields]

    def _select_sql(self, table: str) -> str:
        return "SELECT pkuid, " + ", ".join(self._columns(table)) + f" FROM {table}"

    def list_sites(self, kind: SiteKind, search: str = "") -> list[tuple[int, str, str | None, int]]:
        """Return (pkuid, site id, indirizzo or None, number of surveys) for each site, optionally filtered."""
        if kind == "puntuale":
            sql = """
                SELECT s.pkuid, s.id_spu, s.indirizzo, COUNT(i.pkuid) FROM sito_puntuale s
                LEFT JOIN indagini_puntuali i ON i.id_spu = s.id_spu
                WHERE (? = '' OR s.id_spu LIKE ? OR EXISTS
                    (SELECT 1 FROM indagini_puntuali i2 WHERE i2.id_spu = s.id_spu AND i2.id_indpu LIKE ?))
                GROUP BY s.pkuid ORDER BY s.pkuid
            """
        else:
            sql = """
                SELECT s.pkuid, s.id_sln, NULL, COUNT(i.pkuid) FROM sito_lineare s
                LEFT JOIN indagini_lineari i ON i.id_sln = s.id_sln
                WHERE (? = '' OR s.id_sln LIKE ? OR EXISTS
                    (SELECT 1 FROM indagini_lineari i2 WHERE i2.id_sln = s.id_sln AND i2.id_indln LIKE ?))
                GROUP BY s.pkuid ORDER BY s.pkuid
            """
        rows = self._query(sql, (search, f"%{search}%", f"%{search}%"))
        return [tuple(row) for row in rows]  # type: ignore[misc]

    def get_record(self, table: str, pkuid: int) -> dict | None:
        row = self._query(self._select_sql(table) + " WHERE pkuid = ?", (pkuid,), "one")
        if row is None:
            return None
        return dict(zip(["pkuid", *self._columns(table)], row, strict=True))

    def list_children(self, child_table: str, parent_id: str) -> list[dict]:
        spec = self.specs[child_table]
        sql = self._select_sql(child_table) + f" WHERE {spec.parent_fk} = ? ORDER BY {spec.order_by}"
        names = ["pkuid", *self._columns(child_table)]
        return [dict(zip(names, row, strict=True)) for row in self._query(sql, (parent_id,))]

    def count_descendants(self, ref: NodeRef) -> int:
        """Count all records below a node (used for the delete confirmation)."""
        spec = self.specs[ref.table]
        if not spec.children or spec.id_field is None:
            return 0
        record = self.get_record(ref.table, ref.pkuid)
        if record is None:
            return 0
        parent_id = record[spec.id_field]
        total = 0
        for child_table in spec.children:
            for child in self.list_children(child_table, parent_id):
                total += 1 + self.count_descendants(NodeRef(child_table, child["pkuid"]))
        return total

    def _subtree_records(self, ref: NodeRef) -> list[tuple[str, dict]]:
        """(table, record) of a record and all its descendants."""
        record = self.get_record(ref.table, ref.pkuid)
        if record is None:
            return []
        result = [(ref.table, record)]
        spec = self.specs[ref.table]
        if spec.id_field is not None:
            for child_table in spec.children:
                for child in self.list_children(child_table, record[spec.id_field]):
                    result.extend(self._subtree_records(NodeRef(child_table, child["pkuid"])))
        return result

    def resolve_file(self, value) -> Path | None:
        """Absolute path of a stored file value, None when empty or outside the project folder."""
        project_path = self.prj_manager.project_path
        text = "" if _is_null(value) else str(value).strip()
        if project_path is None or not text:
            return None
        path = project_file_path(project_path, text).resolve()
        return path if path.is_relative_to(project_path.resolve()) else None

    def count_file_references(self, value: str, exclude: set[tuple[str, int]]) -> int:
        """Count the records, except the excluded (table, pkuid) ones, whose file fields link the same file."""
        target = self.resolve_file(value)
        if target is None:
            return 0
        count = 0
        for table, spec in self.specs.items():
            for field in spec.fields:
                if field.kind != "file":
                    continue
                rows = self._query(f"SELECT pkuid, {field.name} FROM {table} WHERE {field.name} IS NOT NULL")  # nosec B608
                for pkuid, stored in rows:
                    if (table, pkuid) not in exclude and self.resolve_file(stored) == target:
                        count += 1
        return count

    def deletable_attachments(self, ref: NodeRef) -> list[Path]:
        """Existing files linked by a record or its descendants and by no other record."""
        records = self._subtree_records(ref)
        exclude = {(table, record["pkuid"]) for table, record in records}
        paths: set[Path] = set()
        for table, record in records:
            for field in self.specs[table].fields:
                if field.kind != "file":
                    continue
                path = self.resolve_file(record.get(field.name))
                if path is not None and path.is_file() and not self.count_file_references(str(path), exclude):
                    paths.add(path)
        return sorted(paths)

    def lookup(self, view: str) -> list[tuple[str, str]]:
        key = ("lookup", view)
        if key not in self._lookup_cache:
            # view, table and field names in these queries come from the table specs and constants, never from input
            rows = self._query(f"SELECT cod, descrizione FROM {view} ORDER BY descrizione")  # nosec B608
            self._lookup_cache[key] = [(row[0], row[1]) for row in rows]
        return self._lookup_cache[key]

    def tipo_ind_options(self, kind: SiteKind, classe: str | None) -> list[tuple[str, str]]:
        if classe is None:
            return []
        key = ("tipo_ind", kind, classe)
        if key not in self._lookup_cache:
            rows = self._query(
                f"SELECT cod, descrizione FROM vw_tipo_ind_{_SUFFIX[kind]} "  # nosec B608
                "WHERE cod_classe = ? ORDER BY descrizione",
                (classe,),
            )
            self._lookup_cache[key] = [(row[0], row[1]) for row in rows]
        return self._lookup_cache[key]

    def param_type_options(self, kind: SiteKind, tipo_ind: str | None) -> list[tuple[str, str, str]]:
        """Return (cod, descrizione, unita_mis) of the parameter types allowed for a survey type."""
        if tipo_ind is None:
            return []
        key = ("param_type", kind, tipo_ind)
        if key not in self._lookup_cache:
            rows = self._query(
                "SELECT cod, descrizione, trim(coalesce(unita_mis, '')) "  # nosec B608
                f"FROM vw_param_{_SUFFIX[kind]} WHERE cod_ind = ? ORDER BY descrizione",
                (tipo_ind,),
            )
            self._lookup_cache[key] = [(row[0], row[1], row[2]) for row in rows]
        return self._lookup_cache[key]

    def lithology_labels(self) -> dict[str, str]:
        return dict(self.lookup("vw_tipo_gt"))

    def _resolve_survey(self, ref: NodeRef) -> tuple[NodeRef, int | None]:
        """Resolve a parametri_* ref to its indagine; return (indagine ref, highlighted param pkuid)."""
        if ref.table in _SURVEY_KINDS:
            return ref, None
        if ref.table not in _PARAM_TYPE_FIELDS:
            raise ValueError(f"Not a survey or parameter table: {ref.table}")
        spec = self.specs[ref.table]
        param = self.get_record(ref.table, ref.pkuid)
        if param is None or spec.parent_table is None or spec.parent_fk is None:
            raise LayerEditError(self.tr("Record not found"))
        parent_spec = self.specs[spec.parent_table]
        pkuid = self._query(
            f"SELECT pkuid FROM {spec.parent_table} WHERE {parent_spec.id_field} = ?",  # nosec B608
            (param[spec.parent_fk],),
            "value",
        )
        if pkuid is None:
            raise LayerEditError(self.tr("Record not found"))
        return NodeRef(spec.parent_table, pkuid), ref.pkuid

    def build_log_data(self, ref: NodeRef) -> SurveyLogData:
        """Build the survey log of an indagine (parametri refs resolve to their indagine)."""
        return self._build_log_data(ref, borrow_strata=True)

    def _build_log_data(self, ref: NodeRef, borrow_strata: bool) -> SurveyLogData:
        """Build the survey log; with borrow_strata, a survey without lithology gets the site's (see _site_strata)."""
        survey_ref, highlight = self._resolve_survey(ref)
        kind: SiteKind = _SURVEY_KINDS[survey_ref.table]  # type: ignore[assignment]
        survey_spec = self.specs[survey_ref.table]
        survey = self.get_record(survey_ref.table, survey_ref.pkuid)
        if survey is None:
            raise LayerEditError(self.tr("Record not found"))
        survey_id = survey[survey_spec.id_field]  # type: ignore[index]
        tipo_ind = survey.get("tipo_ind")
        survey_top = parse_float(survey.get("prof_top"))
        survey_bot = parse_float(survey.get("prof_bot"))

        param_table = _PARAM_TABLES[kind]
        type_field = _PARAM_TYPE_FIELDS[param_table]
        params = self.list_children(param_table, survey_id)
        options = self.param_type_options(kind, tipo_ind)

        strata: list[Stratum] = []
        water_depths: list[float] = []
        profile_rows: dict[str, list[tuple[int, float | None, float | None, object]]] = {}
        for param in params:
            code = param[type_field]
            top = parse_float(param["prof_top"])
            bot = parse_float(param["prof_bot"])
            valore = param["valore"]
            if kind == "puntuale" and code in LITHOLOGY_PARAM_TYPES:
                litho = str(valore).strip() if valore is not None else ""
                strata.append(Stratum(param["pkuid"], litho or None, top, bot))
            elif code == WATER_TABLE_PARAM_TYPE:
                depth = parse_float(valore)
                if depth is None:
                    depth = top
                if depth is not None:
                    water_depths.append(depth)
            else:
                profile_rows.setdefault(code, []).append((param["pkuid"], top, bot, valore))

        profiles = {
            code: build_markers(rows) if code in MARKER_PARAM_TYPES else build_profile(rows)
            for code, rows in profile_rows.items()
        }
        profiles = {code: samples for code, samples in profiles.items() if samples}
        units = {code: unit for code, _descr, unit in options}
        profile_units = {code: units.get(code, "") for code in profiles}

        labels = self.lithology_labels()
        issues: list[LogIssue] = []
        strata_source: str | None = None
        if kind == "puntuale":
            expects_strata = any(code in LITHOLOGY_PARAM_TYPES for code, *_ in options)
            issues = check_strata(strata, survey_top, survey_bot, set(labels), expects_strata)
            if not strata and borrow_strata:
                strata_source, strata = self._site_strata(survey["id_spu"], survey_ref.pkuid)
        else:
            strata = []

        return SurveyLogData(
            title=str(survey_id),
            survey_top=survey_top,
            survey_bot=survey_bot,
            strata=strata,
            lithology_labels=labels,
            water_depths=water_depths,
            profiles=profiles,
            profile_units=profile_units,
            issues=issues,
            highlight_pkuid=highlight,
            strata_source=strata_source,
            grain_size=build_grain_size(
                [(code, *row) for code, rows in profile_rows.items() if code in GRAIN_SIZE_TYPES for row in rows]
            ),
        )

    def _site_strata(self, id_spu: str, exclude_pkuid: int) -> tuple[str | None, list[Stratum]]:
        """Lithology strata of another survey of the same point site: the one with most strata, else none.

        Used to show the lithology next to the parameters of surveys that have no own lithology (e.g. a
        down-hole or SPT test in the same site as a borehole). Consistency checks never use these strata.
        """
        placeholders = ", ".join("?" for _ in LITHOLOGY_PARAM_TYPES)
        rows = self._query(
            "SELECT i.id_indpu, p.pkuid, p.prof_top, p.prof_bot, p.valore FROM parametri_puntuali p "  # nosec B608
            "JOIN indagini_puntuali i ON i.id_indpu = p.id_indpu "
            f"WHERE i.id_spu = ? AND i.pkuid <> ? AND p.tipo_parpu IN ({placeholders}) "
            "ORDER BY i.pkuid, p.prof_top, p.pkuid",
            (id_spu, exclude_pkuid, *LITHOLOGY_PARAM_TYPES),
        )
        by_survey: dict[str, list[Stratum]] = {}
        for id_indpu, pkuid, top, bot, valore in rows:
            litho = str(valore).strip() if valore is not None else ""
            by_survey.setdefault(id_indpu, []).append(
                Stratum(pkuid, litho or None, parse_float(top), parse_float(bot))
            )
        if not by_survey:
            return None, []
        # dicts keep insertion order (survey pkuid), so max() keeps the oldest survey on ties
        source = max(by_survey, key=lambda key: len(by_survey[key]))
        return source, by_survey[source]

    def indagine_issues(self, ref: NodeRef) -> list[LogIssue]:
        """Return the consistency issues of an indagine: log issues, missing document, missing parameters."""
        issues = list(self._build_log_data(ref, borrow_strata=False).issues)
        kind: SiteKind = _SURVEY_KINDS[ref.table]  # type: ignore[assignment]
        spec = self.specs[ref.table]
        survey = self.get_record(ref.table, ref.pkuid)
        if survey is None:
            return issues
        doc_ind = survey.get("doc_ind")
        project_path = self.prj_manager.project_path
        if doc_ind and project_path is not None and not project_file_path(project_path, str(doc_ind)).exists():
            issues.append(LogIssue("missing_file", "warning"))
        if self.param_type_options(kind, survey.get("tipo_ind")):
            param_table = _PARAM_TABLES[kind]
            n_params = self._query(
                f"SELECT COUNT(*) FROM {param_table} WHERE {self.specs[param_table].parent_fk} = ?",  # nosec B608
                (survey[spec.id_field],),  # type: ignore[index]
                "value",
            )
            if not n_params:
                issues.append(LogIssue("no_parameters", "warning"))
        return issues

    def site_issues(self, kind: SiteKind, site_id: str) -> dict[str, list[LogIssue]]:
        """Return the issues of the surveys of a site that have any, keyed by survey id (in survey order)."""
        survey_table = next(table for table, survey_kind in _SURVEY_KINDS.items() if survey_kind == kind)
        id_field = self.specs[survey_table].id_field
        result: dict[str, list[LogIssue]] = {}
        for survey in self.list_children(survey_table, site_id):
            issues = self.indagine_issues(NodeRef(survey_table, survey["pkuid"]))
            if issues:
                result[str(survey[id_field])] = issues  # type: ignore[index]
        return result

    # ----------------------------------------------------------------- writes

    def _get_layer(self, table: str) -> QgsVectorLayer:
        layer_id = self.prj_manager.find_layer_by_table_name_role(table, "editing")
        layer = QgsProject.instance().mapLayer(layer_id) if layer_id else None
        if layer is None:
            raise LayerEditError(
                self.tr(
                    "Editing layer for table '{}' not found: use 'Replace/repair default MzS Tools project layers'"
                ).format(table)
            )
        return layer  # type: ignore[return-value]

    def _unsaved_edits_error(self, layer: QgsVectorLayer) -> LayerEditError:
        return LayerEditError(
            self.tr("Layer '{}' has unsaved edits: save or discard them before editing from the dashboard").format(
                layer.name()
            )
        )

    def _edit(self, table: str, edit_fn: Callable[[QgsVectorLayer], None]) -> None:
        """Run edit_fn on the project layer of a table inside an edit session, and commit."""
        layer = self._get_layer(table)
        was_editing = layer.isEditable()
        if was_editing and layer.isModified():
            raise self._unsaved_edits_error(layer)
        if not was_editing and not layer.startEditing():
            raise LayerEditError(self.tr("Cannot start editing layer '{}'").format(layer.name()))

        def rollback() -> None:
            layer.rollBack(not was_editing)
            if was_editing and not layer.isEditable():
                # keep the layer in the editing state the user left it
                layer.startEditing()

        try:
            edit_fn(layer)
        except Exception as e:
            rollback()
            if isinstance(e, LayerEditError):
                raise
            raise LayerEditError(str(e)) from e

        if not layer.commitChanges(not was_editing):
            errors = layer.commitErrors()
            rollback()
            raise LayerEditError("\n".join(errors))

    @staticmethod
    def _feature_by_pkuid(layer: QgsVectorLayer, pkuid: int) -> QgsFeature:
        feat = next(layer.getFeatures(QgsFeatureRequest().setFilterExpression(f'"pkuid" = {int(pkuid)}')), None)
        if feat is None:
            raise LayerEditError(
                QCoreApplication.translate("SurveyRepository", "Record {} not found in layer '{}'").format(
                    pkuid, layer.name()
                )
            )
        return feat

    @staticmethod
    def _coerce(field: QgsField, value: Any) -> Any:
        """Convert a value to the type of the layer field."""
        if _is_null(value):
            return None
        if field.isNumeric():
            number = parse_float(value)
            if number is None:
                raise LayerEditError(
                    QCoreApplication.translate("SurveyRepository", "Invalid numeric value for field '{}': {}").format(
                        field.name(), value
                    )
                )
            if "int" in field.typeName().lower() and number.is_integer():
                return int(number)
            return number
        return value if isinstance(value, str) else str(value)

    def _normalize(self, table: str, values: dict, current: dict | None) -> dict:
        """Normalize values to write: empty strings to None and, for parametri_puntuali, the valore/valore_appoggio
        pair (the upd_data_p_point trigger restores a stale valore_appoggio over a new valore)."""
        result = {k: (None if isinstance(v, str) and not v.strip() else v) for k, v in values.items()}
        if table == "parametri_puntuali" and ("valore" in result or current is None):
            tipo = result.get("tipo_parpu", (current or {}).get("tipo_parpu"))
            valore = result.get("valore")
            if tipo in LITHOLOGY_PARAM_TYPES:
                result["valore_appoggio"] = valore
            else:
                if isinstance(valore, str) and parse_float(valore) is not None:
                    result["valore"] = valore.strip().replace(",", ".")
                result["valore_appoggio"] = None
        return result

    def create_record(self, table: str, values: dict, geometry: QgsGeometry | None = None) -> int:
        """Create a record through the project layer and return its pkuid."""
        spec = self.specs[table]
        values = self._normalize(table, values, None)

        def add(layer: QgsVectorLayer) -> None:
            fields = layer.fields()
            feat = QgsFeature(fields)
            if geometry is not None:
                feat.setGeometry(geometry)
            for name, value in values.items():
                idx = fields.indexOf(name)
                if idx < 0:
                    raise LayerEditError(self.tr("Field '{}' not found in layer '{}'").format(name, layer.name()))
                feat.setAttribute(idx, self._coerce(fields.at(idx), value))
            if spec.id_field:
                feat.setAttribute(spec.id_field, ID_PLACEHOLDER)
            # QgsVectorLayerUtils.createFeature is not used: the default expressions of the layer
            # (applyOnUpdate) would overwrite the ID placeholder
            if not layer.addFeature(feat):
                raise LayerEditError(self.tr("Cannot add a feature to layer '{}'").format(layer.name()))

        self._edit(table, add)
        return self._query(f"SELECT max(pkuid) FROM {table}", fetch_mode="value")  # nosec B608

    def update_record(self, table: str, pkuid: int, values: dict) -> None:
        """Update the changed fields of a record through the project layer."""
        current = self.get_record(table, pkuid)
        if current is None:
            raise LayerEditError(self.tr("Record {} not found in table '{}'").format(pkuid, table))
        values = self._normalize(table, values, current)

        def change(layer: QgsVectorLayer) -> None:
            fields = layer.fields()
            feat = self._feature_by_pkuid(layer, pkuid)
            new_values: dict[int, Any] = {}
            old_values: dict[int, Any] = {}
            for name, value in values.items():
                idx = fields.indexOf(name)
                if idx < 0:
                    raise LayerEditError(self.tr("Field '{}' not found in layer '{}'").format(name, layer.name()))
                new = self._coerce(fields.at(idx), value)
                old = feat.attribute(idx)
                if _is_null(old) and new is None:
                    continue
                if not _is_null(old) and new is not None and old == new:
                    continue
                new_values[idx] = new
                old_values[idx] = old
            if new_values:
                layer.changeAttributeValues(feat.id(), new_values, old_values)

        self._edit(table, change)

    def delete_record(self, ref: NodeRef) -> None:
        """Delete a record through the project layer; the DB triggers cascade to the descendants."""
        for table in self._descendant_tables(ref.table):
            layer = self._get_layer(table)
            if layer.isEditable() and layer.isModified():
                raise self._unsaved_edits_error(layer)

        def delete(layer: QgsVectorLayer) -> None:
            feat = self._feature_by_pkuid(layer, ref.pkuid)
            if not layer.deleteFeature(feat.id()):
                raise LayerEditError(
                    self.tr("Cannot delete record {} from layer '{}'").format(ref.pkuid, layer.name())
                )

        self._edit(ref.table, delete)

    def _descendant_tables(self, table: str) -> list[str]:
        result: list[str] = []
        for child in self.specs[table].children:
            result.append(child)
            result.extend(self._descendant_tables(child))
        return result

    def save_curves(self, id_parpu: str, rows: list[CurveRow]) -> None:
        """Replace the curve points of a parameter in one edit session."""

        def save(layer: QgsVectorLayer) -> None:
            fields = layer.fields()
            kept = {row.pkuid for row in rows if row.pkuid is not None}
            existing = self._query("SELECT pkuid FROM curve WHERE id_parpu = ?", (id_parpu,))
            for (pk,) in existing:
                if pk not in kept:
                    layer.deleteFeature(self._feature_by_pkuid(layer, pk).id())
            for row in rows:
                data = {"cond_curve": row.cond_curve, "varx": row.varx, "vary": row.vary}
                if row.pkuid is not None:
                    feat = self._feature_by_pkuid(layer, row.pkuid)
                    new_values: dict[int, Any] = {}
                    old_values: dict[int, Any] = {}
                    for name, new in data.items():
                        idx = fields.indexOf(name)
                        old = feat.attribute(idx)
                        if (_is_null(old) and new is None) or (not _is_null(old) and new is not None and old == new):
                            continue
                        new_values[idx] = new
                        old_values[idx] = old
                    if new_values:
                        layer.changeAttributeValues(feat.id(), new_values, old_values)
                else:
                    feat = QgsFeature(fields)
                    feat.setAttribute("id_parpu", id_parpu)
                    for name, new in data.items():
                        feat.setAttribute(name, new)
                    if not layer.addFeature(feat):
                        raise LayerEditError(self.tr("Cannot add a feature to layer '{}'").format(layer.name()))

        statements: list[tuple[str, tuple]] = []
        for row in rows:
            if row.pkuid is not None:
                sql = "UPDATE curve SET cond_curve = ?, varx = ?, vary = ? WHERE pkuid = ?"
                statements.append((sql, (row.cond_curve, row.varx, row.vary, row.pkuid)))
            else:
                sql = "INSERT INTO curve (id_parpu, cond_curve, varx, vary) VALUES (?, ?, ?, ?)"
                statements.append((sql, (id_parpu, row.cond_curve, row.varx, row.vary)))
        error = self._dry_run(statements)
        if error:
            raise LayerEditError(error)
        self._edit("curve", save)

    # ------------------------------------------------------------- validation

    def validate(
        self, table: str, values: dict, pkuid: int | None
    ) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
        """Validate values with the constraints of the project layer: return (hard errors, soft warnings) by field."""
        spec = self.specs[table]
        layer = self._get_layer(table)
        fields = layer.fields()
        current = self.get_record(table, pkuid) if pkuid is not None else None
        values = self._normalize(table, values, current)

        feat = self._feature_by_pkuid(layer, pkuid) if pkuid is not None else QgsFeature(fields)
        for name, value in values.items():
            idx = fields.indexOf(name)
            if idx >= 0:
                feat.setAttribute(idx, self._coerce(fields.at(idx), value))

        hard: dict[str, list[str]] = {}
        soft: dict[str, list[str]] = {}
        tipo_field = _PARAM_TYPE_FIELDS.get(table)
        tipo = feat.attribute(tipo_field) if tipo_field and fields.indexOf(tipo_field) >= 0 else None
        for field_spec in spec.fields:
            name = field_spec.name
            idx = fields.indexOf(name)
            if idx < 0:
                continue
            value = feat.attribute(idx)
            if field_spec.kind == "file":
                project_path = self.prj_manager.project_path
                if (
                    not _is_null(value)
                    and project_path is not None
                    and not project_file_path(project_path, str(value)).exists()
                ):
                    soft.setdefault(name, []).append(self.tr("File not found"))
                continue
            if field_spec.kind == "readonly":
                continue
            if name == "valore" and tipo in LITHOLOGY_PARAM_TYPES:
                continue
            has_not_null = bool(
                fields.field(idx).constraints().constraints() & QgsFieldConstraints.Constraint.ConstraintNotNull
            )
            if _is_null(value) and not has_not_null:
                continue
            ok, errors = QgsVectorLayerUtils.validateAttribute(
                layer, feat, idx, QgsFieldConstraints.ConstraintStrength.ConstraintStrengthHard
            )
            if not ok:
                hard.setdefault(name, []).extend(errors)
            ok, errors = QgsVectorLayerUtils.validateAttribute(
                layer, feat, idx, QgsFieldConstraints.ConstraintStrength.ConstraintStrengthSoft
            )
            if not ok:
                soft.setdefault(name, []).extend(errors)

        if fields.indexOf("prof_top") >= 0 and fields.indexOf("prof_bot") >= 0:
            top, bot = feat.attribute("prof_top"), feat.attribute("prof_bot")
            if not _is_null(top) and not _is_null(bot) and float(top) > float(bot):
                hard.setdefault("prof_bot", []).append(self.tr("Bottom depth is less than top depth"))

        if not hard:
            # columns as stored by the layer commit (coerced to the field types)
            stored = {
                name: (None if _is_null(feat.attribute(name)) else feat.attribute(name))
                for name in values
                if fields.indexOf(name) >= 0
            }
            if pkuid is None:
                # as in create_record: the triggers replace the placeholder with the generated ID
                if spec.id_field and fields.indexOf(spec.id_field) >= 0:
                    stored[spec.id_field] = ID_PLACEHOLDER
                sql = f"INSERT INTO {table} ({', '.join(stored)}) VALUES ({', '.join('?' for _ in stored)})"  # nosec B608
                params: tuple = tuple(stored.values())
            else:
                sql = f"UPDATE {table} SET {', '.join(f'{n} = ?' for n in stored)} WHERE pkuid = ?"  # nosec B608
                params = (*stored.values(), pkuid)
            error = self._dry_run([(sql, params)]) if stored else None
            if error:
                hard.setdefault(_constraint_field(error, set(stored)), []).append(error)
        return hard, soft

    def _dry_run(self, statements: list[tuple[str, tuple]]) -> str | None:
        """Run write statements on the plugin connection and roll them back: return the DB error, if any.

        A DB error during a layer commit leaves the SpatiaLite provider connection in an open transaction
        (QGIS rolls back to its savepoint without releasing it), which locks the database for every other
        connection and silently discards all the later edits of the layers when QGIS is closed. Writes are
        therefore tried here first, so that the layer commit does not fail on DB constraints and triggers.
        """
        connection = self.prj_manager.db.connection
        if connection is None or connection.in_transaction:
            return None
        try:
            cursor = connection.cursor()
            try:
                for sql, params in statements:
                    cursor.execute(sql, params)
            finally:
                cursor.close()
        except sqlite3.Error as e:
            return str(e)
        finally:
            connection.rollback()
        return None
