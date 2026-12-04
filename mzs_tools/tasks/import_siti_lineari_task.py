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

from qgis.core import QgsGeometry

from .import_siti_common import SurveyImportTask, TableSpec

_DEPTHS = ("prof_top", "prof_bot", "spessore", "quota_slm_top", "quota_slm_bot")


class ImportSitiLineariTask(SurveyImportTask):
    """Import of siti lineari with their indagini and parametri."""

    TASK_DESCRIPTION = "Import siti lineari (siti, indagini, parametri)"
    SHAPEFILE = "Ind_ln.shp"
    CSV_GROUP = "lineari"

    SITE = TableSpec(
        name="sito_lineare",
        mdb_name="Sito_Lineare",
        pkey="pkey_sln",
        id_field="ID_SLN",
        id_column="id_sln",
        columns=(
            "pkey_sln",
            "ID_SLN",
            "mod_identcoord",
            "desc_modcoord",
            "Aquota",
            "Bquota",
            "data_sito",
            "note_sito",
        ),
        numeric=("pkey_sln", "Aquota", "Bquota"),
        aliases={"pkuid": "pkey_sln"},
        null_if_empty=("Aquota", "Bquota"),
        insert_sql="""INSERT INTO sito_lineare (pkuid, id_sln, mod_identcoord, desc_modcoord, aquota, bquota,
            data_sito, note_sito, geom)
            VALUES(:pkey_sln, :ID_SLN, :mod_identcoord, :desc_modcoord, :Aquota, :Bquota, :data_sito,
            :note_sito, GeomFromText(:geom, 32633))""",
    )

    LEVELS = (
        TableSpec(
            name="indagini_lineari",
            mdb_name="Indagini_Lineari",
            parent_pkey="pkey_sln",
            pkey="pkey_indln",
            id_field="ID_INDLN",
            id_column="id_indln",
            id_infix="tipo_ind",
            columns=(
                "pkey_sln",
                "pkey_indln",
                "classe_ind",
                "tipo_ind",
                "ID_INDLN",
                "id_indlnex",
                "arch_ex",
                "note_indln",
                "data_ind",
                "doc_pag",
                "doc_ind",
            ),
            numeric=("pkey_sln", "pkey_indln"),
            attachment="doc_ind",
            insert_sql="""INSERT INTO indagini_lineari (pkuid, id_sln, classe_ind, tipo_ind, id_indln, id_indlnex,
                arch_ex, note_indln, data_ind, doc_pag, doc_ind)
                VALUES(:pkey_indln, :parent_id, :classe_ind, :tipo_ind, :ID_INDLN, :id_indlnex, :arch_ex,
                :note_indln, :data_ind, :doc_pag, :doc_ind)""",
        ),
        TableSpec(
            name="parametri_lineari",
            mdb_name="Parametri_Lineari",
            parent_pkey="pkey_indln",
            pkey="pkey_parln",
            id_field="ID_PARLN",
            id_column="id_parln",
            id_infix="tipo_parln",
            columns=(
                "pkey_indln",
                "pkey_parln",
                "tipo_parln",
                "ID_PARLN",
                *_DEPTHS,
                "valore",
                "attend_mis",
                "note_par",
                "data_par",
            ),
            numeric=("pkey_indln", "pkey_parln", *_DEPTHS, "valore"),
            check_depths=True,
            insert_sql="""INSERT INTO parametri_lineari (pkuid, id_indln, tipo_parln, id_parln, prof_top, prof_bot,
                spessore, quota_slm_top, quota_slm_bot, valore, attend_mis, note_par, data_par)
                VALUES(:pkey_parln, :parent_id, :tipo_parln, :ID_PARLN, :prof_top, :prof_bot, :spessore,
                :quota_slm_top, :quota_slm_bot, :valore, :attend_mis, :note_par, :data_par)""",
        ),
    )

    def _site_geometry(self, geometry: QgsGeometry, site_id: str) -> QgsGeometry:
        geometry = super()._site_geometry(geometry, site_id)
        if geometry.isMultipart():
            parts = geometry.asGeometryCollection()
            if len(parts) > 1:
                self.logger.warning(f"Feature {site_id} is multipart, taking first part only.")
            geometry = parts[0]
        return geometry
