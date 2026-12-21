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

"""Styles the MS3 planning GeoPackage layers and loads them into the QGIS project.

MAIN THREAD ONLY: these functions use project, layer tree and layer styling objects.

The planning algorithms are those of Porchia et al. (2026), "Python modules for GIS-based planning of Level 3
Seismic Microzonation investigation campaigns", doi:10.5281/zenodo.18214590.
"""

import os
from pathlib import Path

from qgis.core import (
    Qgis,
    QgsCategorizedSymbolRenderer,
    QgsMessageLog,
    QgsProject,
    QgsRendererCategory,
    QgsRuleBasedRenderer,
    QgsSymbol,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QCoreApplication
from qgis.PyQt.QtGui import QColor

from .model import PARAMS_TABLE, TABLES

PC_COLORS = {"1": "#C0392B", "2": "#2980B9", "3": "#27AE60"}
QUALITY_COLORS = {"Alta": "#27AE60", "Media": "#F1C40F", "Bassa": "#E74C3C", "ND": "#95A5A6"}
COLOR_SCALE = {
    0: "#E74C3C",
    1: "#F39C12",
    2: "#F1C40F",
    3: "#27AE60",
    4: "#2980B9",  # > 3
    "NULL": "#D5D8DC",
}

STYLE_DESCRIPTION = "MzS Tools – MS3 planning"

# loading order in the layer tree, from the top
LOAD_ORDER = (
    "pc_associati_tipo1",
    "pc_associati_tipo2",
    "pc_tipo1",
    "pc_tipo2",
    "indagini_puntuali_complete",
    "indagini_lineari_complete",
    "zone_instabili_report",
    "zone_stabili_report",
    "report_mops",
    "report_instab",
)
HIDDEN_LAYERS = (
    "pc_tipo1",
    "pc_tipo2",
    "indagini_lineari_complete",
    "indagini_puntuali_complete",
    "pc_associati_tipo2",
)


def tr(message: str) -> str:
    # pylupdate5 files module-level tr() calls under the "@default" context
    return QCoreApplication.translate("@default", message)


def _layer_name(source: str) -> str:
    for part in source.split("|")[1:]:
        if part.startswith("layername="):
            return part.split("=", 1)[1]
    return ""


def remove_gpkg_layers(project: QgsProject, gpkg: Path) -> int:
    """Removes from the project the layers pointing to the tables of the GeoPackage that will be rewritten."""
    target = os.path.normcase(os.path.abspath(gpkg))
    to_remove = []
    for layer_id, layer in project.mapLayers().items():
        source = layer.source()
        if os.path.normcase(os.path.abspath(source.split("|")[0])) != target:
            continue
        name = _layer_name(source)
        if not name or name in TABLES or name == PARAMS_TABLE:
            to_remove.append(layer_id)
    if to_remove:
        project.removeMapLayers(to_remove)
    return len(to_remove)


def _categorized(layer: QgsVectorLayer, field: str, colors: dict[str, str], size: float) -> None:
    categories = []
    for value, color in colors.items():
        symbol = QgsSymbol.defaultSymbol(layer.geometryType())
        symbol.setColor(QColor(color))
        if layer.geometryType() == Qgis.GeometryType.Point:
            symbol.setSize(size)
        categories.append(QgsRendererCategory(value, symbol, str(value)))
    layer.setRenderer(QgsCategorizedSymbolRenderer(field, categories))


def rule_renderer(field: str, geometry_type, point_size: float = 4.0) -> QgsRuleBasedRenderer:
    """Symbology 0 / 1 / 2 / 3 / >3 / no data on a count field."""
    root = QgsRuleBasedRenderer.Rule(None)
    for expression, color, label in (
        (f'"{field}" IS NULL', COLOR_SCALE["NULL"], tr("No data")),
        (f'"{field}" = 0', COLOR_SCALE[0], "0"),
        (f'"{field}" = 1', COLOR_SCALE[1], "1"),
        (f'"{field}" = 2', COLOR_SCALE[2], "2"),
        (f'"{field}" = 3', COLOR_SCALE[3], "3"),
        (f'"{field}" > 3', COLOR_SCALE[4], ">3"),
    ):
        symbol = QgsSymbol.defaultSymbol(geometry_type)
        symbol.setColor(QColor(color))
        if geometry_type == Qgis.GeometryType.Point:
            symbol.setSize(point_size)
        if geometry_type == Qgis.GeometryType.Polygon:
            symbol.symbolLayer(0).setStrokeColor(QColor("#333333"))
            symbol.symbolLayer(0).setStrokeWidth(0.1)
        rule = QgsRuleBasedRenderer.Rule(symbol)
        rule.setFilterExpression(expression)
        rule.setLabel(label)
        root.appendChild(rule)
    return QgsRuleBasedRenderer(root)


def _save_style(layer: QgsVectorLayer, name: str, default: bool) -> None:
    """Saves the current style in the layer_styles table of the GeoPackage."""
    if hasattr(layer, "saveStyleToDatabaseV2"):
        layer.saveStyleToDatabaseV2(name, STYLE_DESCRIPTION, default, "")
    else:
        layer.saveStyleToDatabase(name, STYLE_DESCRIPTION, default, "")


def _count_style(layer: QgsVectorLayer, field: str) -> None:
    layer.setRenderer(rule_renderer(field, layer.geometryType()))
    layer.triggerRepaint()


def _style_layer(layer: QgsVectorLayer, name: str, types: list[str], style_field: str, save_styles: bool) -> None:
    if name in ("pc_tipo1", "pc_tipo2"):
        _categorized(layer, "Tipo_PC", PC_COLORS, 2.6)
        if save_styles:
            _save_style(layer, tr("Control point type"), True)
    elif name.startswith("indagini_"):
        _categorized(layer, "qualita_label", QUALITY_COLORS, 2.2)
        if save_styles:
            _save_style(layer, tr("Quality (attend_mis)"), True)
    elif name.startswith("pc_associati_") or name.startswith("zone_"):
        fields = [f"n{t}" for t in types if layer.fields().indexOf(f"n{t}") >= 0]
        if layer.fields().indexOf("nTOT") >= 0:
            fields.append("nTOT")
        default = style_field if style_field in fields else (fields[0] if fields else None)
        if save_styles:
            for field in fields:
                if field != default:
                    _count_style(layer, field)
                    _save_style(layer, field, False)
        if default:
            _count_style(layer, default)
            if save_styles:
                _save_style(layer, default, True)


def style_and_save(
    gpkg: Path, tables: tuple[str, ...], types: list[str], style_field: str, save_styles: bool
) -> dict[str, QgsVectorLayer]:
    """Opens the written tables, applies their styles (saved in the GeoPackage if requested), returns the layers."""
    layers: dict[str, QgsVectorLayer] = {}
    for name in tables:
        layer = QgsVectorLayer(f"{gpkg}|layername={name}", name, "ogr")
        if not layer.isValid():
            QgsMessageLog.logMessage(f"Cannot open layer {name} from {gpkg}", "MzS Tools", Qgis.MessageLevel.Warning)
            continue
        _style_layer(layer, name, types, style_field, save_styles)
        layers[name] = layer
    return layers


def group_name(comuni: list[str]) -> str:
    if not comuni:
        return "MS3"
    return "MS3 – " + ", ".join(comuni[:3]) + ("…" if len(comuni) > 3 else "")


def load_into_project(layers: dict[str, QgsVectorLayer], name: str, prj_manager) -> None:
    """Loads the layers in a new group at the top of the layer tree, replacing a group with the same name."""
    project = QgsProject.instance()
    root = project.layerTreeRoot()
    old = root.findGroup(name)
    if old is not None:
        prj_manager._remove_group_with_layers(root, old)
    group = root.insertGroup(0, name)
    for table in LOAD_ORDER:
        layer = layers.get(table)
        if layer is None:
            continue
        project.addMapLayer(layer, False)
        node = group.addLayer(layer)
        if table in HIDDEN_LAYERS:
            node.setItemVisibilityChecked(False)
