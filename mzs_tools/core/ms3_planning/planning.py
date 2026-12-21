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

"""Orchestrates the MS3 planning: database -> modules 1-4 -> GeoPackage, CSV and HTML report.

The algorithms are those of Porchia et al. (2026), "Python modules for GIS-based planning of Level 3
Seismic Microzonation investigation campaigns", doi:10.5281/zenodo.18214590.
"""

import time
from collections.abc import Callable

from qgis.core import QgsFeedback
from qgis.PyQt.QtCore import QCoreApplication

from ..db_manager import DatabaseManager
from .html_report import write_html_report
from .model import (
    PlanningArea,
    PlanningContext,
    PlanningError,
    PlanningOutputOptions,
    PlanningParams,
    PlanningResult,
    associate,
    complete_surveys,
    control_points,
    search_radius,
    summarize,
    warn_unknown_types,
)
from .reader import read_planning_input
from .writer import write_csv, write_geopackage


def tr(message: str) -> str:
    # pylupdate5 files module-level tr() calls under the "@default" context
    return QCoreApplication.translate("@default", message)


def run_planning(
    db: DatabaseManager,
    area: PlanningArea,
    params: PlanningParams,
    output: PlanningOutputOptions,
    feedback: QgsFeedback | None = None,
    log: Callable[[str, int], None] | None = None,
) -> PlanningResult:
    """Runs the whole planning; raises PlanningError for invalid input and PlanningCanceled when canceled."""
    ctx = PlanningContext(feedback, log)
    start = time.time()

    def step(progress: int) -> None:
        ctx.check_cancel()
        ctx.progress(progress)

    step(2)
    ctx.info(tr("=== READING THE DATABASE ==="))
    data = read_planning_input(db, params.zone_level)
    if data.crs.isValid() and data.crs.isGeographic():
        raise PlanningError(
            tr(
                "The database coordinate reference system ({0}) is geographic: grid steps and radii are in meters, "
                "a projected CRS is required"
            ).format(data.crs.authid())
        )
    if not (params.types_pc1 or params.types_pc2):
        raise PlanningError(tr("No survey type selected for the control points"))
    ctx.info(
        tr("Zones: {0} ({1}), {2} ({3}); study area: {4} ({5})").format(
            data.zone_tables[0],
            len(data.stab_zones),
            data.zone_tables[1],
            len(data.instab_zones),
            area.name,
            data.crs.authid(),
        )
    )
    warn_unknown_types(data, params, ctx)

    step(5)
    point_surveys, line_surveys = complete_surveys(data, params, ctx)

    step(25)
    pc1, pc2, clipped_stab, clipped_instab = control_points(
        area.geom, data.stab_zones, data.instab_zones, params, data.crs, ctx
    )

    step(45)
    all_surveys = point_surveys + line_surveys
    ctx.info(tr("=== MODULE 3 - Survey association ==="))
    assoc1 = associate(
        pc1,
        all_surveys,
        params.types_pc1,
        search_radius(params.cell1, params.use_diagonal, params.tolerance),
        params,
        ctx,
    )
    assoc2 = associate(
        pc2,
        all_surveys,
        params.types_pc2,
        search_radius(params.cell2, params.use_diagonal, params.tolerance),
        params,
        ctx,
    )

    step(65)
    types, style_field, report_mops, report_instab, zones_stab, zones_instab = summarize(
        assoc1, assoc2, all_surveys, data.stab_zones, data.instab_zones, area.geom, params, ctx
    )

    result = PlanningResult(
        params=params,
        area=area,
        input=data,
        point_surveys=point_surveys,
        line_surveys=line_surveys,
        pc1=pc1,
        pc2=pc2,
        clipped_stab=clipped_stab,
        clipped_instab=clipped_instab,
        assoc1=assoc1,
        assoc2=assoc2,
        types_pc1=sorted(params.types_pc1),
        types_pc2=sorted(params.types_pc2),
        types=types,
        style_field=style_field,
        report_mops=report_mops,
        report_instab=report_instab,
        zones_stab=zones_stab,
        zones_instab=zones_instab,
        messages=ctx.messages,
    )

    step(80)
    ctx.info(tr("=== WRITING THE GEOPACKAGE ==="))
    result.gpkg_path, result.tables_written = write_geopackage(result, output, ctx)
    ctx.info(tr("GeoPackage: {0}").format(result.gpkg_path))
    if output.csv:
        for name, rows, zone_field in (
            ("report_mops", report_mops, "Tipo_z"),
            ("report_instab", report_instab, "Tipo_i"),
        ):
            path = result.gpkg_path.with_name(f"{result.gpkg_path.stem}_{name}.csv")
            result.csv_paths.append(write_csv(rows, zone_field, types, path))
            ctx.info(tr("[OK] CSV exported: {0}").format(path))

    if output.html_report:
        step(94)
        ctx.info(tr("=== HTML REPORT ==="))
        report_path = result.gpkg_path.with_name(f"{result.gpkg_path.stem}_report.html")
        result.duration_s = time.time() - start
        result.report_path = write_html_report(result, report_path)
        ctx.info(tr("[OK] Report: {0}").format(result.report_path))

    result.duration_s = time.time() - start
    ctx.progress(100)
    ctx.info(tr("=== COMPLETED in {0} s ===").format(f"{result.duration_s:.1f}"))
    return result
