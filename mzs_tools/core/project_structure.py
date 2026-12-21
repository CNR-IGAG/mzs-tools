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

"""Checks of the structure of a MzS Tools project: version, database, layers and relations."""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from packaging.version import InvalidVersion
from qgis.core import QgsProviderRegistry, QgsValueRelationFieldFormatter, QgsVectorLayer
from qgis.PyQt.QtCore import QCoreApplication

from ..__about__ import __base_version__
from .constants import (
    DEFAULT_BASE_LAYERS,
    DEFAULT_EDITING_LAYERS,
    DEFAULT_RELATIONS,
    DEFAULT_TABLE_LAYERS_NAMES,
    is_version_older,
)
from .db_manager import DatabaseError

if TYPE_CHECKING:
    from .mzs_project_manager import ComuneData, MzSProjectManager

STRUCTURE_CHECK_IDS = ("PRJ_VERSION", "PRJ_DB", "PRJ_LAYERS", "PRJ_RELATIONS")


@dataclass(frozen=True)
class ProjectIssue:
    """A problem found in the project structure."""

    check_id: str  # one of STRUCTURE_CHECK_IDS
    code: str  # stable identifier (tests, logs)
    message: str  # translated, user-facing


def required_layers() -> list[tuple[str, str]]:
    """(table, role) of every layer the project must contain, in report order."""
    layers = [
        (table, "editing")
        for table, data in DEFAULT_EDITING_LAYERS.items()
        if data["role"] == "editing" and data["type"] not in ("group", "service_group")
    ]
    layers += [(table, "editing") for table in DEFAULT_TABLE_LAYERS_NAMES]
    layers += [
        (table, "base")
        for table, data in DEFAULT_BASE_LAYERS.items()
        if data["role"] == "base" and data["type"] not in ("group", "service_group")
    ]
    return layers


# fmt: off
# pylupdate5 skips translate() calls split with a trailing comma: keep each call on one line
class ProjectStructureChecker:
    """Checks of the project managed by a ``MzSProjectManager`` (always its ``current_project``)."""

    def __init__(self, prj_manager: "MzSProjectManager"):
        if prj_manager.project_path is None or prj_manager.db_path is None or prj_manager.current_project is None:
            raise RuntimeError("ProjectStructureChecker requires an initialized MzS Tools project")
        self.prj = prj_manager
        self.project_path = prj_manager.project_path
        self.db_path = prj_manager.db_path
        self.project = prj_manager.current_project

    def check_version(self) -> tuple[str | None, bool, list[ProjectIssue]]:
        """Return ``(version, updateable, issues)`` from the project version file."""
        version_file = self.project_path / "progetto" / "versione.txt"
        try:
            version = version_file.read_text(encoding="utf-8").strip()
        except OSError as e:
            msg = QCoreApplication.translate("ProjectStructure", "Cannot read the project version file {0}: {1}").format(version_file, e)
            return None, False, [ProjectIssue("PRJ_VERSION", "version_file_unreadable", msg)]
        if not version:
            msg = QCoreApplication.translate("ProjectStructure", "The project version file {0} is empty").format(
                version_file
            )
            return None, False, [ProjectIssue("PRJ_VERSION", "version_empty", msg)]
        try:
            newer = is_version_older(__base_version__, version)
            updateable = is_version_older(version, __base_version__)
        except InvalidVersion:
            msg = QCoreApplication.translate("ProjectStructure", "Invalid project version '{0}' in {1}").format(
                version, version_file
            )
            return version, False, [ProjectIssue("PRJ_VERSION", "version_invalid", msg)]
        if newer:
            msg = QCoreApplication.translate("ProjectStructure", "The project was saved with MzS Tools {0}, newer than the installed version {1}: update the plugin before editing the project").format(version, __base_version__)  # noqa: E501
            return version, False, [ProjectIssue("PRJ_VERSION", "version_newer", msg)]
        return version, updateable, []

    def load_comuni(self) -> tuple[list["ComuneData"], list[ProjectIssue]]:
        """Return the project municipalities and the issues found reading them."""
        try:
            comuni = self.prj.get_project_comuni_data()
        except (DatabaseError, RuntimeError) as e:
            msg = QCoreApplication.translate("ProjectStructure", "Cannot read the municipality data from the project database: {0}").format(e)
            return [], [ProjectIssue("PRJ_DB", "db_unreadable", msg)]
        if not comuni:
            msg = QCoreApplication.translate("ProjectStructure", "The project database contains no municipality (table comune_progetto is empty)")
            return [], [ProjectIssue("PRJ_DB", "comune_missing", msg)]
        return comuni, []

    def check_tables(self) -> list[ProjectIssue]:
        """Check that the project database contains the tables and views of the required layers."""
        try:
            rows = self.prj.db.execute_query("SELECT name FROM sqlite_master WHERE type IN ('table', 'view')")
        except (DatabaseError, RuntimeError) as e:
            msg = QCoreApplication.translate("ProjectStructure", "Cannot read the project database: {0}").format(e)
            return [ProjectIssue("PRJ_DB", "db_unreadable", msg)]
        existing = {row[0] for row in rows}
        return [
            ProjectIssue(
                "PRJ_DB",
                "table_missing",
                QCoreApplication.translate("ProjectStructure", "Table '{0}' not found in the project database").format(
                    table
                ),
            )
            for table, _role in required_layers()
            if table not in existing
        ]

    def check_layers(self) -> tuple[dict[str, QgsVectorLayer], list[ProjectIssue]]:
        """Check the required layers and the value lists of the editing layers.

        Returns the valid editing layers by table and the issues found.
        """
        project = self.project
        registry = QgsProviderRegistry.instance()
        index: dict[tuple[str, str], list[tuple[QgsVectorLayer, str]]] = {}
        for layer in project.mapLayers().values():
            if not isinstance(layer, QgsVectorLayer):
                continue
            role = layer.customProperty("mzs_tools/layer_role")
            if role not in ("editing", "base"):
                continue
            uri = registry.decodeUri(layer.providerType(), layer.source())
            index.setdefault((uri.get("layerName"), role), []).append((layer, uri.get("path") or ""))

        db_path = os.path.normcase(str(self.db_path.resolve()))
        editing_layers: dict[str, QgsVectorLayer] = {}
        issues: list[ProjectIssue] = []
        for table, role in required_layers():
            entries = index.get((table, role), [])
            if not entries:
                msg = QCoreApplication.translate("ProjectStructure", "No layer found for table '{0}'").format(table)
                issues.append(ProjectIssue("PRJ_LAYERS", "layer_missing", msg))
                continue
            if len(entries) > 1:
                names = ", ".join(layer.name() for layer, _path in entries)
                msg = QCoreApplication.translate("ProjectStructure", "Several layers found for table '{0}': {1}").format(table, names)
                issues.append(ProjectIssue("PRJ_LAYERS", "layer_duplicated", msg))
                continue
            layer, path = entries[0]
            if not layer.isValid():
                msg = QCoreApplication.translate("ProjectStructure", "Layer '{0}' (table '{1}') is not valid: its data source cannot be read").format(layer.name(), table)
                issues.append(ProjectIssue("PRJ_LAYERS", "layer_invalid", msg))
            elif not path or os.path.normcase(str(Path(path).resolve())) != db_path:
                msg = QCoreApplication.translate("ProjectStructure", "Layer '{0}' (table '{1}') does not read the project database: {2}").format(layer.name(), table, path)
                issues.append(ProjectIssue("PRJ_LAYERS", "layer_wrong_db", msg))
            elif role == "editing":
                editing_layers[table] = layer

        for table, data in DEFAULT_EDITING_LAYERS.items():
            layer = editing_layers.get(table)
            if layer is None:
                continue
            for field, rel in data.get("value_relations", {}).items():
                idx = layer.fields().indexOf(field)
                if idx < 0:
                    continue
                target = editing_layers.get(rel["relation_table"])
                if target is None:
                    continue
                setup = layer.editorWidgetSetup(idx)
                resolved = (
                    # the stubs type the config keys as optional strings: the keys are always strings
                    QgsValueRelationFieldFormatter.resolveLayer(cast(dict[str | None, Any], setup.config()), project)
                    if setup.type() == "ValueRelation"
                    else None
                )
                if resolved is None or resolved.id() != target.id():
                    msg = QCoreApplication.translate("ProjectStructure", "Field '{0}' of layer '{1}': the value list does not use the layer of table '{2}'").format(field, layer.name(), rel["relation_table"])  # noqa: E501
                    issues.append(ProjectIssue("PRJ_LAYERS", "value_relation_broken", msg))
        return editing_layers, issues

    def check_relations(self, editing_layers: dict[str, QgsVectorLayer]) -> list[ProjectIssue]:
        """Check the standard relations between the editing layers (relations of missing layers are skipped)."""
        rel_manager = self.project.relationManager()
        issues: list[ProjectIssue] = []
        for name, data in DEFAULT_RELATIONS.items():
            parent = editing_layers.get(data["parent"])
            child = editing_layers.get(data["child"])
            if parent is None or child is None:
                continue
            rels = rel_manager.relationsByName(name)
            if not rels:
                msg = QCoreApplication.translate("ProjectStructure", "Relation '{0}' not found").format(name)
                issues.append(ProjectIssue("PRJ_RELATIONS", "relation_missing", msg))
                continue
            if len(rels) > 1:
                msg = QCoreApplication.translate("ProjectStructure", "Relation '{0}' is defined {1} times").format(
                    name, len(rels)
                )
                issues.append(ProjectIssue("PRJ_RELATIONS", "relation_duplicated", msg))
                continue
            rel = rels[0]
            if not rel.isValid():
                msg = QCoreApplication.translate("ProjectStructure", "Relation '{0}' is not valid: {1}").format(
                    name, rel.validationError()
                )
                issues.append(ProjectIssue("PRJ_RELATIONS", "relation_invalid", msg))
                continue
            if rel.referencedLayerId() != parent.id() or rel.referencingLayerId() != child.id():
                msg = QCoreApplication.translate("ProjectStructure", "Relation '{0}' does not link the layers of tables '{1}' and '{2}'").format(name, data["parent"], data["child"])
                issues.append(ProjectIssue("PRJ_RELATIONS", "relation_wrong_layers", msg))
                continue
            pairs = list(rel.fieldPairs().items())  # (referencing field, referenced field)
            if pairs != [(data["child_key"], data["parent_key"])]:
                msg = QCoreApplication.translate("ProjectStructure", "Relation '{0}' must link field '{1}' of '{2}' to field '{3}' of '{4}'").format(name, data["child_key"], data["child"], data["parent_key"], data["parent"])
                issues.append(ProjectIssue("PRJ_RELATIONS", "relation_wrong_fields", msg))
        return issues
