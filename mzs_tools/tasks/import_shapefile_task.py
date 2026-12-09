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


import logging
import shutil

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsCoordinateTransformContext,
    QgsCsException,
    QgsFeature,
    QgsTask,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import QCoreApplication, QThread

from ..core.mzs_project_manager import MzSProjectManager

# CRS required by the MzS standard for all the geometries of the project database
TARGET_CRS_AUTHID = "EPSG:32633"


class ImportShapefileTask(QgsTask):
    """Import a shapefile of the standard project into an editing table of the project database.

    Project layers and the QgsProject must only be touched from the main thread, so the destination layer is
    only inspected in the constructor and `finished()` (both executed on the main thread). `run()` works on
    its own layers: the source shapefile and a new layer created on the data source of the destination layer,
    written through its data provider. The features are first prepared (reprojected to EPSG:32633, cleaned
    and adapted to the destination fields) and then written with a single `addFeatures()` call, which the
    provider executes in one database transaction: cancelling or failing leaves the table unchanged.
    """

    def __init__(
        self,
        proj_paths: dict,
        shapefile_name: str,
        prj_manager: MzSProjectManager | None = None,
    ):
        super().__init__(f"Import shapefile {shapefile_name}", QgsTask.Flag.CanCancel)

        self.iterations = 0
        self.exception = None

        # the logger is configured in the import data dialog module
        self.logger = logging.getLogger("mzs_tools.tasks.import_data")

        self.prj_manager = prj_manager if prj_manager is not None else MzSProjectManager.instance()
        # read in the main thread: run() works in a worker thread and must not follow the project currently
        # open in QGIS, which the user can close or replace while the task runs
        self.project_path = self.prj_manager.project_path

        self.proj_paths = proj_paths
        self.shapefile_name = shapefile_name

        # state of the destination layer, read here because the constructor runs in the main thread
        self._dest_layer_id: str | None = None
        self._dest_layer_name = ""
        self._dest_source = ""
        self._dest_provider_key = ""
        self._dest_is_editable = False
        self._transform_context = QgsCoordinateTransformContext()
        self._setup_error: Exception | None = None
        self._capture_destination_layer()

    def _capture_destination_layer(self):
        """Read the destination layer data needed by `run()` (main thread only)."""
        try:
            db_table_name = self.proj_paths[self.shapefile_name]["table"]
            project = self.prj_manager.current_project
            dest_layer_id = self.prj_manager.find_layer_by_table_name_role(db_table_name, "editing")
            dest_layer = project.mapLayer(dest_layer_id) if dest_layer_id else None

            if not dest_layer or not isinstance(dest_layer, QgsVectorLayer):
                raise Exception(f"Destination layer for table {db_table_name} not found in the project!")

            self._dest_layer_id = dest_layer.id()
            self._dest_layer_name = dest_layer.name()
            self._dest_source = dest_layer.source()
            self._dest_provider_key = dest_layer.providerType()
            self._dest_is_editable = dest_layer.isEditable()
            self._transform_context = project.transformContext()
        except Exception as e:
            self._setup_error = e

    def run(self):
        if not self.project_path:
            self.logger.error("No project is currently loaded!")
            return False

        self.logger.info(f"{'#' * 15} Starting task {self.description()}")

        self.iterations = 0

        try:
            if self._setup_error is not None:
                raise self._setup_error

            if self._dest_is_editable:
                raise Exception(
                    f"Layer {self._dest_layer_name} is in editing mode! Save or discard the changes and "
                    "stop editing before importing data."
                )

            shapefile_path = self.proj_paths[self.shapefile_name]["path"]

            if self.shapefile_name in ["MS23-Stab.shp", "MS23-Instab.shp"]:
                # copy spettri files to the project folder
                spettri_path = self.proj_paths["Spettri"]["path"]
                if spettri_path and spettri_path.exists():
                    shutil.copytree(spettri_path, self.project_path / "Allegati" / "Spettri", dirs_exist_ok=True)

            source_layer = QgsVectorLayer(str(shapefile_path), self.shapefile_name, "ogr")
            if not source_layer.isValid():
                raise Exception(f"Shapefile {shapefile_path} could not be read!")

            # layer owned by this thread, on the same data source of the project layer
            dest_layer = QgsVectorLayer(self._dest_source, self._dest_layer_name, self._dest_provider_key)
            if not dest_layer.isValid():
                raise Exception(f"Destination layer {self._dest_layer_name} could not be opened!")

            common_fields = self.attribute_adaptor(dest_layer, source_layer)
            features = self.prepare_features(source_layer, dest_layer, common_fields)
            if features is None:
                return False
            result = self.write_features(features, dest_layer)
        except Exception as e:
            self.exception = e
            return False

        if result and QThread.currentThread() == QCoreApplication.instance().thread():
            # synchronous run in the main thread: finished() is not called
            self._refresh_destination_layer()

        return result

    def finished(self, result):
        if result:
            self.logger.info(f"Task {self.description()} completed with {self.iterations} iterations")
            self._refresh_destination_layer()
        else:
            if self.exception is None:
                self.logger.warning(f"Task {self.description()} was canceled")
            else:
                self.logger.error(f"Task {self.description()} failed: {self.exception}")
                raise self.exception

    def cancel(self):
        self.logger.warning(f"Task {self.description()} was cancelled")
        super().cancel()

    def _refresh_destination_layer(self):
        """Make the project layer aware of the rows written through another provider (main thread only)."""
        dest_layer = self.prj_manager.current_project.mapLayer(self._dest_layer_id)
        if not dest_layer:
            return
        # the provider keeps a cached feature count that reload() does not refresh: changing the subset string
        # makes it count again
        subset = dest_layer.subsetString()
        dest_layer.setSubsetString(f"({subset}) AND 1=1" if subset else "1=1")
        dest_layer.setSubsetString(subset)
        dest_layer.triggerRepaint()

    def attribute_adaptor(self, targetLayer, sourceLayer):
        # Create case-insensitive mapping dictionaries
        targetLayerFieldsMap = {}  # lowercase -> actual name
        sourceLayerFieldsMap = {}  # lowercase -> actual name
        primaryKeyList = []

        for index in targetLayer.dataProvider().pkAttributeIndexes():
            primaryKeyList.append(targetLayer.dataProvider().fields().at(index).name())

        for field in sourceLayer.dataProvider().fields().toList():
            sourceLayerFieldsMap[field.name().lower()] = field.name()

        for field in targetLayer.dataProvider().fields().toList():
            targetLayerFieldsMap[field.name().lower()] = field.name()

        # Find common fields (case-insensitive) and exclude primary keys
        primaryKeyListLower = [pk.lower() for pk in primaryKeyList]
        commonFieldsLower = set(sourceLayerFieldsMap.keys()) & set(targetLayerFieldsMap.keys())
        commonFieldsLower = commonFieldsLower - set(primaryKeyListLower)

        # Return a dict mapping source field names to target field names
        commonFields = {
            sourceLayerFieldsMap[field_lower]: targetLayerFieldsMap[field_lower] for field_lower in commonFieldsLower
        }

        return commonFields

    def attribute_fill(self, qgsFeature, targetLayer, commonFields):
        featureFields = {}

        # Build a mapping of source field names (case-insensitive) for special field handling
        for field in qgsFeature.fields().toList():
            field_name_lower = field.name().lower()

            # Handle special field name mappings (case-insensitive)
            if field_name_lower == "desc_modco":
                featureFields["desc_modcoord"] = qgsFeature[field.name()]
            elif field_name_lower == "mod_identc":
                featureFields["mod_identcoord"] = qgsFeature[field.name()]
            elif field_name_lower == "ub_prov":
                featureFields["ubicazione_prov"] = qgsFeature[field.name()]
            elif field_name_lower == "ub_com":
                featureFields["ubicazione_com"] = qgsFeature[field.name()]
            else:
                featureFields[field.name()] = qgsFeature[field.name()]

        qgsFeature.setFields(targetLayer.dataProvider().fields())
        if commonFields:
            # commonFields is now a dict: {source_field_name: target_field_name}
            for source_field, target_field in commonFields.items():
                qgsFeature[target_field] = featureFields[source_field]

        return qgsFeature

    def prepare_features(
        self, source_layer: QgsVectorLayer, dest_layer: QgsVectorLayer, common_fields
    ) -> list[QgsFeature] | None:
        """Return the features of the source layer ready to be written in the destination layer.

        Features are reprojected to EPSG:32633, cleaned and mapped on the destination fields. Returns None if the
        task is cancelled.
        """
        self.logger.info(f"Preparing features from {self.shapefile_name} for {dest_layer.name()}")

        transform = self._get_crs_transform(source_layer)
        dest_is_multi = QgsWkbTypes.isMultiType(dest_layer.wkbType())
        total = source_layer.featureCount()

        feature_list: list[QgsFeature] = []
        features_are_3d = False
        for count, feature in enumerate(source_layer.getFeatures(), start=1):
            if self.isCanceled():
                self.logger.warning(f"Import of {self.shapefile_name} cancelled, no data written")
                return None
            if total > 0:
                self.setProgress(90.0 * count / total)

            geometry = feature.geometry()

            # Skip features with no geometry
            if geometry.isNull():
                self.logger.warning(f"Feature ID {feature.id()} has no geometry, skipping feature.")
                continue

            if transform is not None:
                try:
                    geometry.transform(transform)
                except QgsCsException as e:
                    self.logger.error(f"Could not reproject feature ID {feature.id()}: {e}, skipping feature.")
                    continue
                feature.setGeometry(geometry)

            # Discard polygons with area < 1
            # TODO: should be QgsWkbTypes.Polygon for QGIS >= 3.30
            if geometry.type() == QgsWkbTypes.GeometryType.PolygonGeometry and geometry.area() < 1:
                self.logger.warning(f"Polygon with area < 1 detected in feature ID {feature.id()}, skipping feature.")
                continue
            # Drop Z values if present
            if geometry.get().is3D():
                if not features_are_3d:
                    features_are_3d = True
                    self.logger.warning(f"3D features detected in {self.shapefile_name}! Z values will be dropped.")
                geometry.get().dropZValue()
                feature.setGeometry(geometry)

            # Check if geometry is valid
            if not geometry.isGeosValid():
                validation_errors = geometry.validateGeometry()
                # Try to repair the geometry
                self.logger.warning(
                    f"Invalid geometry detected in feature ID {feature.id()} - {validation_errors}, attempting to repair..."
                )
                fixed_geometry = geometry.makeValid()

                # Check if the repair was successful
                if not fixed_geometry.isGeosValid():
                    self.logger.error(f"Could not repair geometry for feature ID {feature.id()}, skipping feature.")
                    continue

                # Replace with the fixed geometry
                if geometry.type() != fixed_geometry.type():
                    self.logger.warning(
                        f"Geometry type changed from {geometry.type()} to {fixed_geometry.type()} for feature ID {feature.id()}, skipping feature."
                    )
                    continue
                self.logger.info(f"Successfully repaired geometry for feature ID {feature.id()}")
                geometry = fixed_geometry
                feature.setGeometry(geometry)

            # the provider stores the geometries as they are: single parts must be promoted to the table type
            if dest_is_multi and not geometry.isMultipart():
                geometry.convertToMultiType()
                feature.setGeometry(geometry)

            # set spettri field with relative path
            try:
                if self.shapefile_name in ["MS23-Stab.shp", "MS23-Instab.shp"]:  # noqa: SIM102
                    if "SPETTRI" in feature.attributeMap() and feature["SPETTRI"]:
                        feature["SPETTRI"] = f"./Allegati/Spettri/{feature['SPETTRI']}"
            except Exception as e:
                self.logger.warning(f"Error setting SPETTRI field for feature {feature}: {e}")

            feature_list.append(self.attribute_fill(feature, dest_layer, common_fields))

        return feature_list

    def _get_crs_transform(self, source_layer: QgsVectorLayer) -> QgsCoordinateTransform | None:
        """Return the transform of the source geometries to EPSG:32633, None if they need no reprojection."""
        source_crs = source_layer.crs()
        if not source_crs.isValid():
            self.logger.warning(
                f"{self.shapefile_name} has no valid CRS: geometries are imported as they are, assuming {TARGET_CRS_AUTHID}!"
            )
            return None

        target_crs = QgsCoordinateReferenceSystem(TARGET_CRS_AUTHID)
        if source_crs == target_crs:
            return None

        self.logger.warning(
            f"{self.shapefile_name} CRS is {source_crs.authid() or source_crs.description()}: "
            f"geometries are reprojected to {TARGET_CRS_AUTHID}."
        )
        return QgsCoordinateTransform(source_crs, target_crs, self._transform_context)

    def write_features(self, features: list[QgsFeature], dest_layer: QgsVectorLayer) -> bool:
        """Write the features in the destination table, all or nothing.

        The data provider adds all the features in a single transaction (database triggers are applied) and
        rolls it back if something goes wrong. Returns False if the task was cancelled before writing.
        """
        if self.isCanceled():
            self.logger.warning(f"Import of {self.shapefile_name} cancelled, no data written")
            return False

        self.logger.info(f"Inserting {len(features)} features from {self.shapefile_name} to {dest_layer.name()}")
        if features:
            provider = dest_layer.dataProvider()
            added, _ = provider.addFeatures(features)
            if not added:
                raise Exception(f"Could not write features to {dest_layer.name()}: {'; '.join(provider.errors())}")

        self.iterations = len(features)
        self.setProgress(100)
        return True
