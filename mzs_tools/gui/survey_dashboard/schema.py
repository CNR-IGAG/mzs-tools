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

"""Declarative specs of the survey tables edited by the dashboard (single source for forms, SQL column lists and tree)."""

from dataclasses import dataclass
from typing import Literal

from qgis.PyQt.QtCore import QCoreApplication

FieldKind = Literal["text", "multiline", "real", "int", "date", "lookup", "file", "readonly", "valore"]

# same literal as the default value of the ID fields in the layer definitions (.qlr)
ID_PLACEHOLDER = "(generato automaticamente)"
DATE_STORAGE_FORMAT = "yyyy-MM-dd HH:mm:ss"
DATE_DISPLAY_FORMAT = "dd/MM/yyyy"


@dataclass(frozen=True)
class FieldSpec:
    name: str
    label: str
    kind: FieldKind
    # name of the lookup view; None for dynamic lookups (tipo_ind, tipo_parpu, tipo_parln) and for 'valore'
    lookup: str | None = None


@dataclass(frozen=True)
class TableSpec:
    table: str
    label: str
    id_field: str | None
    parent_table: str | None
    parent_fk: str | None
    geometry: str | None
    fields: tuple[FieldSpec, ...]
    order_by: str
    children: tuple[str, ...]


def get_table_specs() -> dict[str, TableSpec]:
    """Build the table specs (inside a function so that translations are installed)."""
    F = FieldSpec

    param_order = "{tipo}, prof_top IS NOT NULL, prof_top, pkuid"

    specs = (
        TableSpec(
            table="sito_puntuale",
            label=QCoreApplication.translate("SurveySchema", "Point site"),
            id_field="id_spu",
            parent_table=None,
            parent_fk=None,
            geometry="point",
            fields=(
                F("id_spu", QCoreApplication.translate("SurveySchema", "Site ID"), "readonly"),
                F("ubicazione_prov", QCoreApplication.translate("SurveySchema", "Province code"), "readonly"),
                F("ubicazione_com", QCoreApplication.translate("SurveySchema", "Municipality code"), "readonly"),
                F("coord_x", QCoreApplication.translate("SurveySchema", "X coordinate"), "readonly"),
                F("coord_y", QCoreApplication.translate("SurveySchema", "Y coordinate"), "readonly"),
                F(
                    "mod_identcoord",
                    QCoreApplication.translate("SurveySchema", "Coordinates identification mode"),
                    "lookup",
                    "vw_mod_identcoord",
                ),
                F("desc_modcoord", QCoreApplication.translate("SurveySchema", "Coordinates mode description"), "text"),
                F("quota_slm", QCoreApplication.translate("SurveySchema", "Elevation a.s.l. (m)"), "real"),
                F(
                    "modo_quota",
                    QCoreApplication.translate("SurveySchema", "Elevation mode"),
                    "lookup",
                    "vw_modo_quota",
                ),
                F("indirizzo", QCoreApplication.translate("SurveySchema", "Address"), "text"),
                F("data_sito", QCoreApplication.translate("SurveySchema", "Site date"), "date"),
                F("note_sito", QCoreApplication.translate("SurveySchema", "Site notes"), "multiline"),
            ),
            order_by="pkuid",
            children=("indagini_puntuali",),
        ),
        TableSpec(
            table="sito_lineare",
            label=QCoreApplication.translate("SurveySchema", "Line site"),
            id_field="id_sln",
            parent_table=None,
            parent_fk=None,
            geometry="line",
            fields=(
                F("id_sln", QCoreApplication.translate("SurveySchema", "Site ID"), "readonly"),
                F("ubicazione_prov", QCoreApplication.translate("SurveySchema", "Province code"), "readonly"),
                F("ubicazione_com", QCoreApplication.translate("SurveySchema", "Municipality code"), "readonly"),
                F("acoord_x", QCoreApplication.translate("SurveySchema", "A point X coordinate"), "readonly"),
                F("acoord_y", QCoreApplication.translate("SurveySchema", "A point Y coordinate"), "readonly"),
                F("bcoord_x", QCoreApplication.translate("SurveySchema", "B point X coordinate"), "readonly"),
                F("bcoord_y", QCoreApplication.translate("SurveySchema", "B point Y coordinate"), "readonly"),
                F(
                    "mod_identcoord",
                    QCoreApplication.translate("SurveySchema", "Coordinates identification mode"),
                    "lookup",
                    "vw_mod_identcoord",
                ),
                F("desc_modcoord", QCoreApplication.translate("SurveySchema", "Coordinates mode description"), "text"),
                F("aquota", QCoreApplication.translate("SurveySchema", "A point elevation a.s.l. (m)"), "real"),
                F("bquota", QCoreApplication.translate("SurveySchema", "B point elevation a.s.l. (m)"), "real"),
                F("data_sito", QCoreApplication.translate("SurveySchema", "Site date"), "date"),
                F("note_sito", QCoreApplication.translate("SurveySchema", "Site notes"), "multiline"),
            ),
            order_by="pkuid",
            children=("indagini_lineari",),
        ),
        TableSpec(
            table="indagini_puntuali",
            label=QCoreApplication.translate("SurveySchema", "Point survey"),
            id_field="id_indpu",
            parent_table="sito_puntuale",
            parent_fk="id_spu",
            geometry=None,
            fields=(
                F("id_indpu", QCoreApplication.translate("SurveySchema", "Survey ID"), "readonly"),
                F("id_spu", QCoreApplication.translate("SurveySchema", "Site ID"), "readonly"),
                F(
                    "classe_ind",
                    QCoreApplication.translate("SurveySchema", "Survey class"),
                    "lookup",
                    "vw_classe_ind_p",
                ),
                F("tipo_ind", QCoreApplication.translate("SurveySchema", "Survey type"), "lookup"),
                F("prof_top", QCoreApplication.translate("SurveySchema", "Top depth (m)"), "real"),
                F("prof_bot", QCoreApplication.translate("SurveySchema", "Bottom depth (m)"), "real"),
                F("spessore", QCoreApplication.translate("SurveySchema", "Thickness (m)"), "readonly"),
                F("quota_slm_top", QCoreApplication.translate("SurveySchema", "Top elevation a.s.l. (m)"), "real"),
                F("quota_slm_bot", QCoreApplication.translate("SurveySchema", "Bottom elevation a.s.l. (m)"), "real"),
                F("data_ind", QCoreApplication.translate("SurveySchema", "Survey date"), "date"),
                F("id_indpuex", QCoreApplication.translate("SurveySchema", "Original survey ID"), "text"),
                F("arch_ex", QCoreApplication.translate("SurveySchema", "Original archive"), "text"),
                F("doc_pag", QCoreApplication.translate("SurveySchema", "Document page"), "int"),
                F("doc_ind", QCoreApplication.translate("SurveySchema", "Survey document"), "file"),
                F("note_ind", QCoreApplication.translate("SurveySchema", "Survey notes"), "multiline"),
            ),
            order_by="pkuid",
            children=("parametri_puntuali", "hvsr"),
        ),
        TableSpec(
            table="indagini_lineari",
            label=QCoreApplication.translate("SurveySchema", "Line survey"),
            id_field="id_indln",
            parent_table="sito_lineare",
            parent_fk="id_sln",
            geometry=None,
            fields=(
                F("id_indln", QCoreApplication.translate("SurveySchema", "Survey ID"), "readonly"),
                F("id_sln", QCoreApplication.translate("SurveySchema", "Site ID"), "readonly"),
                F(
                    "classe_ind",
                    QCoreApplication.translate("SurveySchema", "Survey class"),
                    "lookup",
                    "vw_classe_ind_l",
                ),
                F("tipo_ind", QCoreApplication.translate("SurveySchema", "Survey type"), "lookup"),
                F("data_ind", QCoreApplication.translate("SurveySchema", "Survey date"), "date"),
                F("id_indlnex", QCoreApplication.translate("SurveySchema", "Original survey ID"), "text"),
                F("arch_ex", QCoreApplication.translate("SurveySchema", "Original archive"), "text"),
                F("doc_pag", QCoreApplication.translate("SurveySchema", "Document page"), "int"),
                F("doc_ind", QCoreApplication.translate("SurveySchema", "Survey document"), "file"),
                F("note_indln", QCoreApplication.translate("SurveySchema", "Survey notes"), "multiline"),
            ),
            order_by="pkuid",
            children=("parametri_lineari",),
        ),
        TableSpec(
            table="parametri_puntuali",
            label=QCoreApplication.translate("SurveySchema", "Point parameter"),
            id_field="id_parpu",
            parent_table="indagini_puntuali",
            parent_fk="id_indpu",
            geometry=None,
            fields=(
                F("id_parpu", QCoreApplication.translate("SurveySchema", "Parameter ID"), "readonly"),
                F("id_indpu", QCoreApplication.translate("SurveySchema", "Survey ID"), "readonly"),
                F("tipo_parpu", QCoreApplication.translate("SurveySchema", "Parameter type"), "lookup"),
                F("prof_top", QCoreApplication.translate("SurveySchema", "Top depth (m)"), "real"),
                F("prof_bot", QCoreApplication.translate("SurveySchema", "Bottom depth (m)"), "real"),
                F("spessore", QCoreApplication.translate("SurveySchema", "Thickness (m)"), "readonly"),
                F("quota_slm_top", QCoreApplication.translate("SurveySchema", "Top elevation a.s.l. (m)"), "real"),
                F("quota_slm_bot", QCoreApplication.translate("SurveySchema", "Bottom elevation a.s.l. (m)"), "real"),
                F("valore", QCoreApplication.translate("SurveySchema", "Value"), "valore"),
                F(
                    "attend_mis",
                    QCoreApplication.translate("SurveySchema", "Measure reliability"),
                    "lookup",
                    "vw_attend_mis",
                ),
                F("tab_curve", QCoreApplication.translate("SurveySchema", "Curves table file"), "file"),
                F("data_par", QCoreApplication.translate("SurveySchema", "Parameter date"), "date"),
                F("note_par", QCoreApplication.translate("SurveySchema", "Parameter notes"), "multiline"),
            ),
            order_by=param_order.format(tipo="tipo_parpu"),
            children=("curve",),
        ),
        TableSpec(
            table="parametri_lineari",
            label=QCoreApplication.translate("SurveySchema", "Line parameter"),
            id_field="id_parln",
            parent_table="indagini_lineari",
            parent_fk="id_indln",
            geometry=None,
            fields=(
                F("id_parln", QCoreApplication.translate("SurveySchema", "Parameter ID"), "readonly"),
                F("id_indln", QCoreApplication.translate("SurveySchema", "Survey ID"), "readonly"),
                F("tipo_parln", QCoreApplication.translate("SurveySchema", "Parameter type"), "lookup"),
                F("prof_top", QCoreApplication.translate("SurveySchema", "Top depth (m)"), "real"),
                F("prof_bot", QCoreApplication.translate("SurveySchema", "Bottom depth (m)"), "real"),
                F("spessore", QCoreApplication.translate("SurveySchema", "Thickness (m)"), "readonly"),
                F("quota_slm_top", QCoreApplication.translate("SurveySchema", "Top elevation a.s.l. (m)"), "real"),
                F("quota_slm_bot", QCoreApplication.translate("SurveySchema", "Bottom elevation a.s.l. (m)"), "real"),
                F("valore", QCoreApplication.translate("SurveySchema", "Value"), "real"),
                F(
                    "attend_mis",
                    QCoreApplication.translate("SurveySchema", "Measure reliability"),
                    "lookup",
                    "vw_attend_mis",
                ),
                F("data_par", QCoreApplication.translate("SurveySchema", "Parameter date"), "date"),
                F("note_par", QCoreApplication.translate("SurveySchema", "Parameter notes"), "multiline"),
            ),
            order_by=param_order.format(tipo="tipo_parln"),
            children=(),
        ),
        TableSpec(
            table="hvsr",
            label=QCoreApplication.translate("SurveySchema", "HVSR record"),
            id_field=None,
            parent_table="indagini_puntuali",
            parent_fk="id_indpu",
            geometry=None,
            fields=(
                F("id_indpu", QCoreApplication.translate("SurveySchema", "Survey ID"), "readonly"),
                F("qualita", QCoreApplication.translate("SurveySchema", "Quality"), "lookup", "vw_qualita"),
                F("tipo", QCoreApplication.translate("SurveySchema", "HVSR type"), "lookup", "vw_tipo_hvsr"),
                F("f0", QCoreApplication.translate("SurveySchema", "F0"), "real"),
                F("a0", QCoreApplication.translate("SurveySchema", "A0"), "real"),
                F("f1", QCoreApplication.translate("SurveySchema", "F1"), "real"),
                F("a1", QCoreApplication.translate("SurveySchema", "A1"), "real"),
                F("f2", QCoreApplication.translate("SurveySchema", "F2"), "real"),
                F("a2", QCoreApplication.translate("SurveySchema", "A2"), "real"),
                F("f3", QCoreApplication.translate("SurveySchema", "F3"), "real"),
                F("a3", QCoreApplication.translate("SurveySchema", "A3"), "real"),
                F("fr", QCoreApplication.translate("SurveySchema", "Fr"), "real"),
                F("ar", QCoreApplication.translate("SurveySchema", "Ar"), "real"),
            ),
            order_by="pkuid",
            children=(),
        ),
        TableSpec(
            table="curve",
            label=QCoreApplication.translate("SurveySchema", "Curve point"),
            id_field=None,
            parent_table="parametri_puntuali",
            parent_fk="id_parpu",
            geometry=None,
            fields=(
                F("id_parpu", QCoreApplication.translate("SurveySchema", "Parameter ID"), "readonly"),
                F("cond_curve", QCoreApplication.translate("SurveySchema", "Curve condition"), "real"),
                F("varx", QCoreApplication.translate("SurveySchema", "X variable"), "real"),
                F("vary", QCoreApplication.translate("SurveySchema", "Y variable"), "real"),
            ),
            order_by="cond_curve, varx, pkuid",
            children=(),
        ),
    )
    return {spec.table: spec for spec in specs}
