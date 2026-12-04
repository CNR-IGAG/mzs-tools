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

import pytest
from qgis.core import (
    QgsApplication,
    QgsFeature,
    QgsGeometry,
    QgsProcessingContext,
    QgsProcessingException,
    QgsProcessingFeedback,
    QgsProcessingUtils,
    QgsVectorLayer,
)

# ---------------------------------------------------------------------------
# Processing algorithm mzs_tools:clean_polygons
# ---------------------------------------------------------------------------

STAB_WKT = "Polygon((0 0, 10 0, 10 10, 0 10, 0 0))"
INSTAB_WKT = "Polygon((8 0, 18 0, 18 10, 8 10, 8 0))"
SMALL_WKT = "Polygon((0 0, 6 0, 6 6, 0 6, 0 0))"  # inside STAB_WKT


def make_polygon_layer(name: str, wkt: str, label: str, crs: str = "EPSG:32633") -> QgsVectorLayer:
    layer = QgsVectorLayer(f"Polygon?crs={crs}&field=label:string", name, "memory")
    assert layer.isValid()
    feature = QgsFeature(layer.fields())
    feature.setAttributes([label])
    feature.setGeometry(QgsGeometry.fromWkt(wkt))
    assert layer.dataProvider().addFeature(feature)
    return layer


def run_clean_algorithm(params: dict, context: QgsProcessingContext) -> dict:
    alg = QgsApplication.processingRegistry().createAlgorithmById("mzs_tools:clean_polygons")
    assert alg is not None
    results, ok = alg.run(params, context, QgsProcessingFeedback(), catchExceptions=False)
    assert ok
    return results


def test_clean_polygons_algorithm_two_layers(mzs_provider):
    stab = make_polygon_layer("stab", STAB_WKT, "stab-1")
    instab = make_polygon_layer("instab", INSTAB_WKT, "instab-1")
    context = QgsProcessingContext()

    results = run_clean_algorithm(
        {
            "INPUT": stab,
            "INPUT_2": instab,
            "OUTPUT": "memory:",
            "OUTPUT_2": "memory:",
            "OUTPUT_MERGED": "memory:",
            "OUTPUT_CHANGES": "memory:",
        },
        context,
    )

    out_stab = QgsProcessingUtils.mapLayerFromString(results["OUTPUT"], context)
    out_instab = QgsProcessingUtils.mapLayerFromString(results["OUTPUT_2"], context)
    out_merged = QgsProcessingUtils.mapLayerFromString(results["OUTPUT_MERGED"], context)
    out_changes = QgsProcessingUtils.mapLayerFromString(results["OUTPUT_CHANGES"], context)

    stab_features = list(out_stab.getFeatures())
    instab_features = list(out_instab.getFeatures())
    assert len(stab_features) == 1
    assert len(instab_features) == 1
    # attributes are preserved, areas are resolved in favour of the first layer
    assert stab_features[0]["label"] == "stab-1"
    assert instab_features[0]["label"] == "instab-1"
    assert abs(stab_features[0].geometry().area() - 100) < 1e-6
    assert abs(instab_features[0].geometry().area() - 80) < 1e-6
    assert stab_features[0].geometry().isMultipart()

    merged = {f["LAYER_SRC"]: f for f in out_merged.getFeatures()}
    assert set(merged) == {"stab", "instab"}
    assert merged["instab"]["label"] == "instab-1"

    changes = list(out_changes.getFeatures())
    assert len(changes) == 1
    assert changes[0]["layer"] == "instab"
    assert changes[0]["fid"] == 1
    assert changes[0]["change"] == "removed"
    assert abs(changes[0]["area"] - 20) < 1e-6
    assert abs(changes[0].geometry().area() - 20) < 1e-6

    # the inputs are not modified
    assert abs(next(instab.getFeatures()).geometry().area() - 100) < 1e-6


def test_clean_polygons_algorithm_second_layer_priority_and_optional_outputs(mzs_provider):
    stab = make_polygon_layer("stab", STAB_WKT, "stab-1")
    instab = make_polygon_layer("instab", INSTAB_WKT, "instab-1")
    context = QgsProcessingContext()

    results = run_clean_algorithm(
        {"INPUT": stab, "INPUT_2": instab, "PRIORITY": 1, "OUTPUT": "memory:", "OUTPUT_2": "memory:"},
        context,
    )

    # optional outputs are not created unless requested
    assert "OUTPUT_MERGED" not in results
    assert "OUTPUT_CHANGES" not in results
    out_stab = QgsProcessingUtils.mapLayerFromString(results["OUTPUT"], context)
    out_instab = QgsProcessingUtils.mapLayerFromString(results["OUTPUT_2"], context)
    assert abs(next(out_stab.getFeatures()).geometry().area() - 80) < 1e-6
    assert abs(next(out_instab.getFeatures()).geometry().area() - 100) < 1e-6


@pytest.mark.parametrize(
    "overlap_rule, expected_large, expected_small",
    [(0, 64.0, 36.0), (1, 100.0, 0.0)],
)
def test_clean_polygons_algorithm_single_layer(mzs_provider, overlap_rule, expected_large, expected_small):
    layer = make_polygon_layer("geotec", STAB_WKT, "large")
    feature = QgsFeature(layer.fields())
    feature.setAttributes(["small"])
    feature.setGeometry(QgsGeometry.fromWkt(SMALL_WKT))
    assert layer.dataProvider().addFeature(feature)
    context = QgsProcessingContext()

    results = run_clean_algorithm(
        {"INPUT": layer, "OVERLAP_RULE": overlap_rule, "OUTPUT": "memory:", "OUTPUT_CHANGES": "memory:"}, context
    )

    # no second layer: no second output
    assert "OUTPUT_2" not in results
    out = QgsProcessingUtils.mapLayerFromString(results["OUTPUT"], context)
    areas = {f["label"]: f.geometry().area() for f in out.getFeatures()}
    if expected_small:
        # the smaller polygon prevails: it is cut out of the larger one
        assert abs(areas["large"] - expected_large) < 1e-6
        assert abs(areas["small"] - expected_small) < 1e-6
    else:
        # the larger polygon prevails: the smaller one is entirely covered and removed
        assert abs(areas["large"] - expected_large) < 1e-6
        assert "small" not in areas
    changes = list(QgsProcessingUtils.mapLayerFromString(results["OUTPUT_CHANGES"], context).getFeatures())
    assert {c["layer"] for c in changes} == {"geotec"}


def test_clean_polygons_algorithm_second_layer_requires_second_output(mzs_provider):
    stab = make_polygon_layer("stab", STAB_WKT, "stab-1")
    instab = make_polygon_layer("instab", INSTAB_WKT, "instab-1")
    alg = QgsApplication.processingRegistry().createAlgorithmById("mzs_tools:clean_polygons")

    with pytest.raises(QgsProcessingException):
        alg.run(
            {"INPUT": stab, "INPUT_2": instab, "OUTPUT": "memory:"},
            QgsProcessingContext(),
            QgsProcessingFeedback(),
            catchExceptions=False,
        )


def test_clean_polygons_algorithm_reprojects_to_working_crs(mzs_provider):
    stab = make_polygon_layer("stab", STAB_WKT, "stab-1")
    instab = make_polygon_layer("instab", INSTAB_WKT, "instab-1", crs="EPSG:32633")
    context = QgsProcessingContext()

    results = run_clean_algorithm(
        {
            "INPUT": stab,
            "INPUT_2": instab,
            "WORK_CRS": "EPSG:32632",
            "OUTPUT": "memory:",
            "OUTPUT_2": "memory:",
        },
        context,
    )

    out_stab = QgsProcessingUtils.mapLayerFromString(results["OUTPUT"], context)
    assert out_stab.crs().authid() == "EPSG:32632"
    # areas are computed in the working CRS (UTM zones are almost isometric near their central meridians)
    assert 90 < next(out_stab.getFeatures()).geometry().area() < 110


def test_clean_polygons_algorithm_geographic_crs_raises(mzs_provider):
    stab = make_polygon_layer("stab", STAB_WKT, "stab-1")
    instab = make_polygon_layer("instab", INSTAB_WKT, "instab-1")
    alg = QgsApplication.processingRegistry().createAlgorithmById("mzs_tools:clean_polygons")

    with pytest.raises(QgsProcessingException):
        alg.run(
            {
                "INPUT": stab,
                "INPUT_2": instab,
                "WORK_CRS": "EPSG:4326",
                "OUTPUT": "memory:",
                "OUTPUT_2": "memory:",
            },
            QgsProcessingContext(),
            QgsProcessingFeedback(),
            catchExceptions=False,
        )


class WarningFeedback(QgsProcessingFeedback):
    def __init__(self):
        super().__init__()
        self.warnings: list[str] = []

    def pushWarning(self, warning):
        self.warnings.append(warning)
        super().pushWarning(warning)


def test_clean_polygons_algorithm_keeps_features_with_unusable_geometry(mzs_provider):
    layer = QgsVectorLayer("Polygon?crs=EPSG:32633&field=label:string", "mixed", "memory")
    wkts = {
        "valid": "Polygon((0 0, 10 0, 10 10, 0 10, 0 0))",
        "bowtie": "Polygon((20 0, 30 10, 30 0, 20 10, 20 0))",  # invalid, repaired
        "null": None,
        "degenerate": "Polygon((40 0, 41 0, 42 0, 40 0))",  # collinear: nothing left after the repair
    }
    for label, wkt in wkts.items():
        feature = QgsFeature(layer.fields())
        feature.setAttributes([label])
        if wkt:
            feature.setGeometry(QgsGeometry.fromWkt(wkt))
        assert layer.dataProvider().addFeature(feature)
    context = QgsProcessingContext()
    feedback = WarningFeedback()
    alg = QgsApplication.processingRegistry().createAlgorithmById("mzs_tools:clean_polygons")

    results, ok = alg.run({"INPUT": layer, "OUTPUT": "memory:"}, context, feedback, catchExceptions=False)

    assert ok
    out = {f["label"]: f for f in QgsProcessingUtils.mapLayerFromString(results["OUTPUT"], context).getFeatures()}
    # no feature is lost
    assert set(out) == set(wkts)
    assert abs(out["valid"].geometry().area() - 100) < 1e-6
    assert out["bowtie"].geometry().area() > 0
    assert out["null"].geometry().isNull()
    assert abs(out["degenerate"].geometry().area()) < 1e-9
    assert not out["degenerate"].geometry().isNull()
    # the unprocessed features are reported
    assert any("2 features" in w for w in feedback.warnings)
