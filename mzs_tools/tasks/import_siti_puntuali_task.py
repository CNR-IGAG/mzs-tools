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

from .import_siti_common import SurveyImportTask, TableSpec

_DEPTHS = ("prof_top", "prof_bot", "spessore", "quota_slm_top", "quota_slm_bot")


class ImportSitiPuntualiTask(SurveyImportTask):
    """Import of siti puntuali with their indagini, parametri and curve."""

    TASK_DESCRIPTION = "Import siti puntuali (siti, indagini, parametri, curve)"
    SHAPEFILE = "Ind_pu.shp"
    CSV_GROUP = "puntuali"

    SITE = TableSpec(
        name="sito_puntuale",
        mdb_name="Sito_Puntuale",
        pkey="pkey_spu",
        id_field="ID_SPU",
        id_column="id_spu",
        columns=(
            "pkey_spu",
            "ID_SPU",
            "indirizzo",
            "mod_identcoord",
            "desc_modcoord",
            "quota_slm",
            "modo_quota",
            "data_sito",
            "note_sito",
        ),
        numeric=("pkey_spu", "quota_slm"),
        aliases={"pkuid": "pkey_spu"},
        null_if_empty=("quota_slm",),
        insert_sql="""INSERT INTO sito_puntuale (pkuid, id_spu, indirizzo, mod_identcoord, desc_modcoord,
            quota_slm, modo_quota, data_sito, note_sito, geom)
            VALUES(:pkey_spu, :ID_SPU, :indirizzo, :mod_identcoord, :desc_modcoord,
            :quota_slm, :modo_quota, :data_sito, :note_sito, GeomFromText(:geom, 32633))""",
    )

    LEVELS = (
        TableSpec(
            name="indagini_puntuali",
            mdb_name="Indagini_Puntuali",
            parent_pkey="pkey_spu",
            pkey="pkey_indpu",
            id_field="ID_INDPU",
            id_column="id_indpu",
            id_infix="tipo_ind",
            columns=(
                "pkey_spu",
                "pkey_indpu",
                "classe_ind",
                "tipo_ind",
                "ID_INDPU",
                "id_indpuex",
                "arch_ex",
                "note_ind",
                *_DEPTHS,
                "data_ind",
                "doc_pag",
                "doc_ind",
            ),
            numeric=("pkey_spu", "pkey_indpu", *_DEPTHS),
            attachment="doc_ind",
            check_depths=True,
            insert_sql="""INSERT INTO indagini_puntuali (pkuid, id_spu, classe_ind, tipo_ind, id_indpu, id_indpuex,
                arch_ex, note_ind, prof_top, prof_bot, spessore, quota_slm_top, quota_slm_bot, data_ind, doc_pag,
                doc_ind)
                VALUES(:pkey_indpu, :parent_id, :classe_ind, :tipo_ind, :ID_INDPU, :id_indpuex, :arch_ex,
                :note_ind, :prof_top, :prof_bot, :spessore, :quota_slm_top, :quota_slm_bot, :data_ind,
                :doc_pag, :doc_ind)""",
        ),
        TableSpec(
            name="parametri_puntuali",
            mdb_name="Parametri_Puntuali",
            parent_pkey="pkey_indpu",
            pkey="pkey_parpu",
            id_field="ID_PARPU",
            id_column="id_parpu",
            id_infix="tipo_parpu",
            columns=(
                "pkey_indpu",
                "pkey_parpu",
                "tipo_parpu",
                "ID_PARPU",
                *_DEPTHS,
                "valore",
                "attend_mis",
                "tab_curve",
                "note_par",
                "data_par",
            ),
            numeric=("pkey_indpu", "pkey_parpu", *_DEPTHS),
            attachment="tab_curve",
            check_depths=True,
            valore_appoggio=True,
            insert_sql="""INSERT INTO parametri_puntuali (pkuid, id_indpu, tipo_parpu, id_parpu, prof_top, prof_bot,
                spessore, quota_slm_top, quota_slm_bot, valore, attend_mis, tab_curve, note_par, data_par,
                valore_appoggio)
                VALUES(:pkey_parpu, :parent_id, :tipo_parpu, :ID_PARPU, :prof_top, :prof_bot, :spessore,
                :quota_slm_top, :quota_slm_bot, :valore, :attend_mis, :tab_curve, :note_par, :data_par,
                :valore_appoggio)""",
        ),
        TableSpec(
            name="curve",
            mdb_name="Curve",
            parent_pkey="pkey_parpu",
            pkey="pkey_curve",
            columns=("pkey_parpu", "pkey_curve", "cond_curve", "varx", "vary"),
            numeric=("pkey_parpu", "pkey_curve", "cond_curve", "varx", "vary"),
            insert_sql="""INSERT INTO curve (pkuid, id_parpu, cond_curve, varx, vary)
                VALUES(:pkey_curve, :parent_id, :cond_curve, :varx, :vary)""",
        ),
    )
