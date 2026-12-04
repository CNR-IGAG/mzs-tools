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


"""End-to-end import of a shapefile in a different CRS into a real MzS project."""

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsProject,
    QgsVectorFileWriter,
    QgsVectorLayer,
)

from mzs_tools.tasks.import_shapefile_task import ImportShapefileTask


def test_import_shapefile_in_other_crs_is_reprojected_to_32633(
    plugin,
    qgis_iface,
    prj_manager,
    base_project_path_current,
    standard_project_path,
    tmp_path,
):
    plugin_instance = plugin(qgis_iface)
    project = QgsProject.instance()
    project.read(str(base_project_path_current / "progetto_MS.qgz"))
    plugin_instance.check_project()

    original = QgsVectorLayer(str(standard_project_path / "GeoTec" / "Elineari.shp"), "Elineari", "ogr")
    assert original.isValid() and original.featureCount() > 0
    crs_32633 = QgsCoordinateReferenceSystem("EPSG:32633")
    crs_4326 = QgsCoordinateReferenceSystem("EPSG:4326")

    # same data in geographic coordinates
    options = QgsVectorFileWriter.SaveVectorOptions()
    options.driverName = "ESRI Shapefile"
    options.fileEncoding = "UTF-8"
    options.ct = QgsCoordinateTransform(original.crs(), crs_4326, project.transformContext())
    shp_4326 = tmp_path / "Elineari.shp"
    error, message, *_ = QgsVectorFileWriter.writeAsVectorFormatV3(
        original, str(shp_4326), project.transformContext(), options
    )
    assert error == QgsVectorFileWriter.WriterError.NoError, message
    assert QgsVectorLayer(str(shp_4326), "check", "ogr").crs() == crs_4326

    paths = {"Elineari.shp": {"parent": "GeoTec", "path": shp_4326, "checkbox": None, "table": "elineari"}}
    task = ImportShapefileTask(paths, "Elineari.shp")
    assert task.run() is True, task.exception

    dest_layer = project.mapLayer(prj_manager.find_layer_by_table_name_role("elineari", "editing"))
    assert dest_layer.crs() == crs_32633
    assert dest_layer.featureCount() == original.featureCount()
    expected = original.extent()
    dest_layer.updateExtents()
    imported = dest_layer.extent()
    tolerance = 1.0  # meters
    assert abs(imported.xMinimum() - expected.xMinimum()) < tolerance
    assert abs(imported.yMinimum() - expected.yMinimum()) < tolerance
    assert abs(imported.xMaximum() - expected.xMaximum()) < tolerance
    assert abs(imported.yMaximum() - expected.yMaximum()) < tolerance
