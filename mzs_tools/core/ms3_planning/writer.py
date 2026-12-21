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

"""Writes the results of the MS3 planning to a GeoPackage and to CSV files (safe to run in a worker thread).

The planning algorithms are those of Porchia et al. (2026), "Python modules for GIS-based planning of Level 3
Seismic Microzonation investigation campaigns", doi:10.5281/zenodo.18214590.
"""

import csv
import json
import sqlite3
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransformContext,
    QgsFeature,
    QgsField,
    QgsGeometry,
    QgsVectorFileWriter,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import QCoreApplication

from ...__about__ import __version__
from ...plugin_utils.qt_compat import QVariantCompat
from .model import (
    ALGORITHM_CITATION,
    ALGORITHM_DOI,
    PARAMS_TABLE,
    TABLES,
    PlanningContext,
    PlanningError,
    PlanningOutputOptions,
    PlanningResult,
    ZoneSummary,
)


def tr(message: str) -> str:
    # pylupdate5 files module-level tr() calls under the "@default" context
    return QCoreApplication.translate("@default", message)


def _str(name: str) -> QgsField:
    return QgsField(name, QVariantCompat.String)


def _int(name: str) -> QgsField:
    return QgsField(name, QVariantCompat.Int)


def _memory_layer(
    geometry: str, crs: QgsCoordinateReferenceSystem | None, name: str, fields: list[QgsField]
) -> QgsVectorLayer:
    uri = geometry
    if crs is not None and crs.isValid() and crs.authid():
        uri += "?crs=" + crs.authid()
    layer = QgsVectorLayer(uri, name, "memory")
    layer.dataProvider().addAttributes(fields)
    layer.updateFields()
    return layer


def _add_features(layer: QgsVectorLayer, rows: list[tuple[QgsGeometry | None, list]]) -> None:
    features = []
    for geometry, attributes in rows:
        feature = QgsFeature(layer.fields())
        if geometry is not None:
            feature.setGeometry(geometry)
        feature.setAttributes(attributes)
        features.append(feature)
    layer.dataProvider().addFeatures(features)
    layer.updateExtents()


def _survey_layer(result: PlanningResult, name: str) -> QgsVectorLayer:
    point = name == "indagini_puntuali_complete"
    surveys = result.point_surveys if point else result.line_surveys
    geometry = (
        QgsWkbTypes.displayString(surveys[0].survey.geom.wkbType())
        if surveys
        else ("Point" if point else "LineString")
    )
    site_field, survey_field = ("id_spu", "id_indpu") if point else ("id_sln", "id_indln")
    layer = _memory_layer(
        geometry,
        result.input.crs,
        name,
        [
            _str(site_field),
            _str(survey_field),
            _str("tipo_ind"),
            _int("qualita_nu"),
            _str("qualita_label"),
            _str("Tipo_z"),
            _str("Tipo_i"),
            _str("Zona_Lv1"),
        ],
    )
    _add_features(
        layer,
        [
            (
                s.survey.geom,
                [
                    s.survey.site_id,
                    s.survey.survey_id,
                    s.survey.type,
                    s.quality,
                    s.quality_label,
                    s.tipo_z,
                    s.tipo_i,
                    s.zone,
                ],
            )
            for s in surveys
        ],
    )
    return layer


def _control_point_layer(result: PlanningResult, name: str) -> QgsVectorLayer:
    points = result.pc1 if name == "pc_tipo1" else result.pc2
    layer = _memory_layer(
        "Point", result.input.crs, name, [_str("Tipo_PC"), _str("Tipo_z"), _str("Tipo_i"), _str("zona_flag")]
    )
    _add_features(layer, [(p.geom, [p.pc_type, p.tipo_z, p.tipo_i, p.zone_flag]) for p in points])
    return layer


def _associated_layer(result: PlanningResult, name: str) -> QgsVectorLayer:
    first = name == "pc_associati_tipo1"
    associated = result.assoc1 if first else result.assoc2
    types = result.types_pc1 if first else result.types_pc2
    layer = _memory_layer(
        "Point",
        result.input.crs,
        name,
        [_str("Tipo_z"), _str("Tipo_i"), _str("Tipo_PC")]
        + [_int(f"n{t}") for t in types]
        + [_str("id_indagini"), _int("qualita_num"), _str("qualita_label")],
    )
    _add_features(
        layer,
        [
            (
                a.point.geom,
                [a.point.tipo_z, a.point.tipo_i, a.point.pc_type]
                + [a.counts.get(t, 0) for t in types]
                + [",".join(a.survey_ids), a.quality, a.quality_label],
            )
            for a in associated
        ],
    )
    return layer


def _summary_fields(zone_field: str, types: list[str]) -> list[QgsField]:
    return [_str(zone_field)] + [_int(f"n{t}") for t in types] + [_int("nTOT"), _str("id_indagini")]


def _summary_row(row: ZoneSummary, types: list[str]) -> list:
    return [row.value] + [row.counts.get(t, 0) for t in types] + [row.total, ",".join(row.survey_ids)]


def _report_layer(result: PlanningResult, name: str) -> QgsVectorLayer:
    zone_field, rows = ("Tipo_z", result.report_mops) if name == "report_mops" else ("Tipo_i", result.report_instab)
    layer = _memory_layer("None", None, name, _summary_fields(zone_field, result.types))
    _add_features(layer, [(None, _summary_row(r, result.types)) for r in rows])
    return layer


def _zone_layer(result: PlanningResult, name: str) -> QgsVectorLayer:
    zone_field, rows = (
        ("Tipo_z", result.zones_stab) if name == "zone_stabili_report" else ("Tipo_i", result.zones_instab)
    )
    layer = _memory_layer("MultiPolygon", result.input.crs, name, _summary_fields(zone_field, result.types))
    _add_features(layer, [(r.geom, _summary_row(r, result.types)) for r in rows])
    return layer


def _table_layer(result: PlanningResult, name: str) -> QgsVectorLayer:
    if name.startswith("indagini_"):
        return _survey_layer(result, name)
    if name in ("pc_tipo1", "pc_tipo2"):
        return _control_point_layer(result, name)
    if name.startswith("pc_associati_"):
        return _associated_layer(result, name)
    if name.startswith("report_"):
        return _report_layer(result, name)
    return _zone_layer(result, name)


def _params_layer(result: PlanningResult, output: PlanningOutputOptions) -> QgsVectorLayer:
    rows: dict[str, object] = {
        "plugin": f"MzS Tools {__version__}",
        "data": datetime.now().isoformat(timespec="seconds"),
        "algoritmi": f"{ALGORITHM_CITATION} {ALGORITHM_DOI}",
        "area_layer": result.area.name,
        "area_source": result.area.source,
        "zone_tabelle": ", ".join(result.input.zone_tables),
    }
    rows.update(asdict(result.params))
    rows.update({"tables": output.tables, "csv": output.csv, "html_report": output.html_report})
    layer = _memory_layer("None", None, PARAMS_TABLE, [_str("chiave"), _str("valore")])
    _add_features(
        layer,
        [
            (None, [key, value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)])
            for key, value in rows.items()
        ],
    )
    return layer


def _write_table(layer: QgsVectorLayer, path: Path, name: str) -> None:
    options = QgsVectorFileWriter.SaveVectorOptions()
    options.driverName = "GPKG"
    options.fileEncoding = "UTF-8"
    options.layerName = name
    options.actionOnExistingFile = (
        QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteLayer
        if path.exists()
        else QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteFile
    )
    res = QgsVectorFileWriter.writeAsVectorFormatV3(layer, str(path), QgsCoordinateTransformContext(), options)
    if res[0] != QgsVectorFileWriter.WriterError.NoError:
        raise PlanningError(tr("Writing table {0} to the GeoPackage failed: {1}").format(name, res[1]))


def _clear_styles(gpkg: Path, names: list[str]) -> None:
    """Removes the styles saved earlier for the rewritten tables."""
    try:
        con = sqlite3.connect(gpkg)
        try:
            if con.execute("SELECT 1 FROM sqlite_master WHERE name = 'layer_styles'").fetchone():
                con.executemany("DELETE FROM layer_styles WHERE f_table_name = ?", [(n,) for n in names])
                con.commit()
        finally:
            con.close()
    except sqlite3.Error:
        pass


def write_geopackage(
    result: PlanningResult, output: PlanningOutputOptions, ctx: PlanningContext
) -> tuple[Path, tuple[str, ...]]:
    """Writes the selected tables and the ms3_parametri table; returns the GeoPackage path and the tables written."""
    path = output.gpkg_path
    if path.suffix.lower() != ".gpkg":
        path = path.with_name(path.name + ".gpkg")
    path.parent.mkdir(parents=True, exist_ok=True)

    chosen = tuple(name for name in TABLES if name in output.tables)
    for name in chosen:
        ctx.check_cancel()
        layer = _table_layer(result, name)
        _write_table(layer, path, name)
        ctx.info(tr("[OK] {0}: {1} records").format(name, layer.featureCount()))
    _write_table(_params_layer(result, output), path, PARAMS_TABLE)
    _clear_styles(path, list(chosen))
    return path, chosen


def write_csv(rows: list[ZoneSummary], zone_field: str, types: list[str], path: Path) -> Path:
    """Writes a zone report as a ';'-separated CSV file."""
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, delimiter=";")
        writer.writerow([zone_field] + [f"n{t}" for t in types] + ["nTOT", "id_indagini"])
        for row in rows:
            writer.writerow(["" if v is None else v for v in _summary_row(row, types)])
    return path
