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

from dataclasses import dataclass, field

from packaging.version import parse as parse_version


@dataclass
class ProjectMigrationStep:
    """Declarative descriptor for a QGIS project migration step.

    ``version`` is the plugin version that introduced the change.
    A step is applied to any project whose version is older (``project_version < step.version``).
    The layer flags mirror the keyword arguments of ``add_default_layers()``.
    ``add_print_layouts`` lists ``.qpt`` model file names (relative to ``data/print_layouts/``)
    that should be loaded into the project print layout manager during the update.
    ``remove_hidden_layers`` removes the project layers stored in the project database that have no
    node in the layer tree (left behind by layout group updates of plugin versions < 2.1.0).
    """

    version: str
    description: str
    add_base_layers: bool = False
    add_editing_layers: bool = False
    add_layout_groups: bool = False
    add_print_layouts: list[str] = field(default_factory=list)
    remove_hidden_layers: bool = False


# Ordered list of incremental QGIS project migration steps (oldest first).
# For each plugin version that changed layers or layout groups, add an entry here.
# A project needs the step applied when its version is older than ``step.version``.
# No changes to ``update_project()`` are required when adding new entries.
PROJECT_MIGRATION_STEPS: list[ProjectMigrationStep] = [
    ProjectMigrationStep(
        version="2.0.1",
        description=(
            "Editing and layout groups updated: hvsr layer now points to vw_hvsr_punti_misura "
            "view; geotec editing layer updated - DB: fixes for hvsr view and lithology codes"
        ),
        add_editing_layers=True,
        add_layout_groups=True,
    ),
    ProjectMigrationStep(
        version="2.0.2",
        description=(
            "'Cono o edificio vulcanico...' symbol in Carta Geologico-Tecnica and Carta delle MOPS "
            "updated to use embedded SVG symbol - DB: fixes for hvsr views"
        ),
        add_layout_groups=True,
    ),
    ProjectMigrationStep(
        version="2.0.4",
        description=("Multiple layout groups updated"),
        add_layout_groups=True,
    ),
    ProjectMigrationStep(
        version="2.0.5",
        description=("DB: hvsr view - handle comma as decimal separator in parametri_puntuali.valore"),
    ),
    ProjectMigrationStep(
        version="2.0.6",
        description=("Multiple layout groups updated"),
        add_layout_groups=True,
    ),
    ProjectMigrationStep(
        version="2.0.7",
        description=("DB: fixes for hvsr and indagini views"),
    ),
    ProjectMigrationStep(
        version="2.0.8",
        description=(
            "'Carta delle indagini' layout group updated; added new 'Carta di microzonazione sismica (FA)' layout group "
            "and print layout; DB: fix for Indagini deletion failing when related hvsr extended data is present"
        ),
        add_layout_groups=True,
        add_print_layouts=["carta_ms_fa.qpt"],
    ),
    # 2.0.9 was never released: its beta versions saved "2.0.9" as project version, and the step grew during the
    # beta cycle, so it is registered as 2.1.0 to be applied again to the projects updated by the betas
    ProjectMigrationStep(
        version="2.1.0",
        description=(
            "'Carta di microzonazione sismica (FA)' and 'Carta delle indagini' layout groups updated; "
            "removed hidden layers left in the project by previous layout group updates; "
            "editing layers loaded with the OGR provider instead of the SpatiaLite provider"
        ),
        add_editing_layers=True,
        add_layout_groups=True,
        remove_hidden_layers=True,
    ),
]


def is_version_older(version: str, reference: str) -> bool:
    """Return True if ``version`` precedes ``reference`` (PEP 440 ordering: "2.0.9" < "2.0.10").

    Raises:
        packaging.version.InvalidVersion: if one of the versions cannot be parsed.
    """
    return parse_version(version) < parse_version(reference)


def get_applicable_migration_steps(old_version: str) -> list[ProjectMigrationStep]:
    """Return the project migration steps to apply to a project of version ``old_version``."""
    return [step for step in PROJECT_MIGRATION_STEPS if is_version_older(old_version, step.version)]


def get_incremental_migration_flags(old_version: str, steps: list[ProjectMigrationStep] | None = None) -> dict:
    """Return the union of the flags of all applicable migration steps.

    A step is applicable when ``parse(old_version) < parse(step.version)``.
    The boolean layer flags can be unpacked directly into ``add_default_layers(**flags)`` after
    popping ``print_layouts`` and ``remove_hidden_layers``.

    Args:
        old_version: Version string of the project to be upgraded (e.g. ``"2.0.1"``).
        steps: Migration steps to evaluate; defaults to ``PROJECT_MIGRATION_STEPS``.

    Returns:
        dict with keys ``add_base_layers``, ``add_editing_layers``, ``add_layout_groups``,
        ``remove_hidden_layers`` (all bool) and ``print_layouts`` (list[str] of .qpt file names,
        deduplicated, preserving first-occurrence order).
    """
    flags: dict = {
        "add_base_layers": False,
        "add_editing_layers": False,
        "add_layout_groups": False,
        "remove_hidden_layers": False,
        "print_layouts": [],
    }
    parsed_old = parse_version(old_version)
    for step in steps if steps is not None else PROJECT_MIGRATION_STEPS:
        if parsed_old < parse_version(step.version):
            flags["add_base_layers"] = flags["add_base_layers"] or step.add_base_layers
            flags["add_editing_layers"] = flags["add_editing_layers"] or step.add_editing_layers
            flags["add_layout_groups"] = flags["add_layout_groups"] or step.add_layout_groups
            flags["remove_hidden_layers"] = flags["remove_hidden_layers"] or step.remove_hidden_layers
            for layout_file in step.add_print_layouts:
                if layout_file not in flags["print_layouts"]:
                    flags["print_layouts"].append(layout_file)
    return flags


DB_MIGRATION_SCRIPTS = {
    "0.8": "query_v08.sql",
    "0.9": "query_v09.sql",
    "1.2": "query_v10_12.sql",
    "1.9": "query_v19.sql",
    "1.9.2": "query_v192.sql",
    "1.9.3": "query_v193.sql",
    "2.0.0": "query_v200.sql",
    "2.0.1": "query_v201.sql",
    "2.0.3": "query_v202.sql",
    "2.0.5": "query_v205.sql",
    "2.0.7": "query_v207.sql",
    "2.0.8": "query_v208.sql",
}

# Trigger set applied only to multi-municipality (merged) project databases; not a migration script
MULTI_COMUNE_TRIGGERS_SCRIPT = "multi_comune_triggers.sql"

DEFAULT_BASE_LAYERS = {
    "comune_progetto": {
        "role": "base",
        "type": "vector",
        "layer_name": "Comune del progetto",
        "group": None,
        "qlr_path": "comune_progetto.qlr",
    },
    "comuni": {
        "role": "base",
        "type": "vector",
        "geom_name": "GEOMETRY",
        "subset_string": "cod_regio",
        "layer_name": "Limiti comunali",
        "group": None,
        "qlr_path": "comuni.qlr",
    },
    "basemap": {
        "role": "base",
        "type": "service_group",
        "layer_name": "Basemap",
        "group": None,
        "qlr_path": "basemap.qlr",
    },
}

DEFAULT_EDITING_LAYERS = {
    "tavole": {
        "role": "editing",
        "type": "vector",
        "geom_name": "GEOMETRY",
        "layer_name": "tavole",
        "group": None,
        "qlr_path": "tavole.qlr",
    },
    "sito_puntuale": {
        "role": "editing",
        "type": "vector",
        "layer_name": "Siti puntuali",
        "group": "Indagini",
        "qlr_path": "siti_puntuali.qlr",
        "value_relations": {
            "mod_identcoord": {
                "relation_table": "vw_mod_identcoord",
                "relation_key": "cod",
                "relation_value": "descrizione",
                "order_by_value": True,
            },
            "modo_quota": {
                "relation_table": "vw_modo_quota",
                "relation_key": "cod",
                "relation_value": "descrizione",
                "order_by_value": True,
            },
        },
    },
    "indagini_puntuali": {
        "role": "editing",
        "type": "table",
        "layer_name": "Indagini puntuali",
        "group": "Indagini",
        "qlr_path": "indagini_puntuali.qlr",
        "value_relations": {
            "id_spu": {
                "relation_table": "sito_puntuale",
                "relation_key": "id_spu",
                "relation_value": "id_spu",
                "order_by_value": True,
            },
            "classe_ind": {
                "relation_table": "vw_classe_ind_p",
                "relation_key": "cod",
                "relation_value": "descrizione",
                "order_by_value": True,
            },
            "tipo_ind": {
                "relation_table": "vw_tipo_ind_p",
                "relation_key": "cod",
                "relation_value": "descrizione",
                "order_by_value": True,
                "filter_expression": "cod_classe = current_value('classe_ind')",
            },
        },
    },
    "parametri_puntuali": {
        "role": "editing",
        "type": "table",
        "layer_name": "Parametri puntuali",
        "group": "Indagini",
        "qlr_path": "parametri_puntuali.qlr",
        "value_relations": {
            "id_indpu": {
                "relation_table": "indagini_puntuali",
                "relation_key": "id_indpu",
                "relation_value": "id_indpu",
                "order_by_value": True,
            },
            "attend_mis": {
                "relation_table": "vw_attend_mis",
                "relation_key": "cod",
                "relation_value": "descrizione",
                "order_by_value": True,
            },
            "tipo_parpu": {
                "relation_table": "vw_param_p",
                "relation_key": "cod",
                "relation_value": "descrizione",
                "order_by_value": True,
                "filter_expression": r"cod_ind = regexp_replace(substr(current_value('id_indpu'), 9), '\\d+', '')",
            },
        },
    },
    "curve": {
        "role": "editing",
        "type": "table",
        "layer_name": "Curve di riferimento",
        "group": "Indagini",
        "qlr_path": "curve.qlr",
        "value_relations": {
            "id_parpu": {
                "relation_table": "parametri_puntuali",
                "relation_key": "id_parpu",
                "relation_value": "id_parpu",
                "order_by_value": True,
            },
        },
    },
    "hvsr": {
        "role": "editing",
        "type": "table",
        "layer_name": "Indagine stazione singola (HVSR)",
        "group": "Indagini",
        "qlr_path": "hvsr.qlr",
        "value_relations": {
            "id_indpu": {
                "relation_table": "indagini_puntuali",
                "relation_key": "id_indpu",
                "relation_value": "id_indpu",
                "order_by_value": True,
            },
            "qualita": {
                "relation_table": "vw_qualita",
                "relation_key": "cod",
                "relation_value": "descrizione",
                "order_by_value": True,
            },
            "tipo": {
                "relation_table": "vw_tipo_hvsr",
                "relation_key": "cod",
                "relation_value": "descrizione",
                "order_by_value": True,
                "allow_null": True,
            },
        },
    },
    "sito_lineare": {
        "role": "editing",
        "type": "vector",
        "layer_name": "Siti lineari",
        "group": "Indagini",
        "qlr_path": "siti_lineari.qlr",
        "value_relations": {
            "mod_identcoord": {
                "relation_table": "vw_mod_identcoord",
                "relation_key": "cod",
                "relation_value": "descrizione",
                "order_by_value": True,
            },
        },
    },
    "indagini_lineari": {
        "role": "editing",
        "type": "table",
        "layer_name": "Indagini lineari",
        "group": "Indagini",
        "qlr_path": "indagini_lineari.qlr",
        "value_relations": {
            "id_sln": {
                "relation_table": "sito_lineare",
                "relation_key": "id_sln",
                "relation_value": "id_sln",
                "order_by_value": True,
            },
            "classe_ind": {
                "relation_table": "vw_classe_ind_l",
                "relation_key": "cod",
                "relation_value": "descrizione",
                "order_by_value": True,
            },
            "tipo_ind": {
                "relation_table": "vw_tipo_ind_l",
                "relation_key": "cod",
                "relation_value": "descrizione",
                "order_by_value": True,
                "filter_expression": "cod_classe = current_value('classe_ind')",
            },
        },
    },
    "parametri_lineari": {
        "role": "editing",
        "type": "table",
        "layer_name": "Parametri lineari",
        "group": "Indagini",
        "qlr_path": "parametri_lineari.qlr",
        "value_relations": {
            "id_indln": {
                "relation_table": "indagini_lineari",
                "relation_key": "id_indln",
                "relation_value": "id_indln",
                "order_by_value": True,
            },
            "attend_mis": {
                "relation_table": "vw_attend_mis",
                "relation_key": "cod",
                "relation_value": "descrizione",
                "order_by_value": True,
            },
            "tipo_parpu": {
                "relation_table": "vw_param_l",
                "relation_key": "cod",
                "relation_value": "descrizione",
                "order_by_value": True,
                "filter_expression": r"cod_ind = regexp_replace(substr(current_value('id_indln'), 9), '\\d+', '')",
            },
        },
    },
    "isosub_l23": {
        "role": "editing",
        "type": "vector",
        "layer_name": "Isobate liv 2-3",
        "group": "MS livello 2-3",
        "qlr_path": "isosub_l23.qlr",
    },
    "instab_l23": {
        "role": "editing",
        "type": "vector",
        "layer_name": "Zone instabili liv 2-3",
        "group": "MS livello 2-3",
        "qlr_path": "instab_l23.qlr",
        "value_relations": {
            "CAT": {
                "relation_table": "vw_cat_s",
                "relation_key": "cod",
                "relation_value": "descrizione",
                "order_by_value": False,
                "allow_null": True,
            },
            "AMB": {
                "relation_table": "vw_amb",
                "relation_key": "cod",
                "relation_value": "descrizione",
                "order_by_value": False,
                "allow_null": True,
            },
            "cod_instab": {
                "relation_table": "vw_cod_instab",
                "relation_key": "cod",
                "relation_value": "descrizione",
                "order_by_value": True,
            },
            "cod_stab": {
                "relation_table": "vw_cod_stab",
                "relation_key": "cod",
                "relation_value": "descrizione",
                "order_by_value": True,
                "allow_null": True,
                "filter_expression": "\"cod\" > (if( array_contains(array(3060, 3061, 3062, 3070, 3080, 3081, 3082, 3090, 3091, 3092, 3069),current_value('cod_instab')), 99999, 2000))",
            },
        },
    },
    "stab_l23": {
        "role": "editing",
        "type": "vector",
        "layer_name": "Zone stabili liv 2-3",
        "group": "MS livello 2-3",
        "qlr_path": "stab_l23.qlr",
        "value_relations": {
            "Tipo_z": {
                "relation_table": "vw_cod_stab",
                "relation_key": "cod",
                "relation_value": "descrizione",
                "order_by_value": True,
            },
            "CAT": {
                "relation_table": "vw_cat_s",
                "relation_key": "cod",
                "relation_value": "descrizione",
                "order_by_value": False,
                "allow_null": True,
            },
        },
    },
    "isosub_l1": {
        "role": "editing",
        "type": "vector",
        "layer_name": "Isobate liv 1",
        "group": "MS livello 1",
        "qlr_path": "isosub_l1.qlr",
    },
    "instab_l1": {
        "role": "editing",
        "type": "vector",
        "layer_name": "Zone instabili liv 1",
        "group": "MS livello 1",
        "qlr_path": "instab_l1.qlr",
        "value_relations": {
            "cod_instab": {
                "relation_table": "vw_cod_instab",
                "relation_key": "cod",
                "relation_value": "descrizione",
                "order_by_value": True,
                "filter_expression": '"cod" NOT IN (3001, 3002, 3052, 3053, 3055, 3056, 3061, 3062, 3081, 3082, 3091, 3092)',
            },
            "cod_stab": {
                "relation_table": "vw_cod_stab",
                "relation_key": "cod",
                "relation_value": "descrizione",
                "order_by_value": True,
                "allow_null": True,
                "filter_expression": "\"cod\" > (if( array_contains(array(3060, 3069, 3070, 3080, 3090),current_value('cod_instab')), 99999, 2000))",
            },
        },
    },
    "stab_l1": {
        "role": "editing",
        "type": "vector",
        "layer_name": "Zone stabili liv 1",
        "group": "MS livello 1",
        "qlr_path": "stab_l1.qlr",
        "value_relations": {
            "Tipo_z": {
                "relation_table": "vw_cod_stab",
                "relation_key": "cod",
                "relation_value": "descrizione",
                "order_by_value": True,
            },
        },
    },
    "nome_sezione": {
        "role": "editing",
        "type": "vector",
        "geom_name": "GEOMETRY",
        "layer_name": "Nome Sezione",
        "group": "Geologico Tecnica",
        "qlr_path": "nome_sezione.qlr",
    },
    "geoidr": {
        "role": "editing",
        "type": "vector",
        "layer_name": "Elementi geologici e idrogeologici puntuali",
        "group": "Geologico Tecnica",
        "qlr_path": "geoidr.qlr",
        "value_relations": {
            "Tipo_gi": {
                "relation_table": "vw_tipo_gi",
                "relation_key": "cod",
                "relation_value": "descrizione",
                "order_by_value": False,
            },
        },
    },
    "epuntuali": {
        "role": "editing",
        "type": "vector",
        "layer_name": "Elementi puntuali",
        "group": "Geologico Tecnica",
        "qlr_path": "epuntuali.qlr",
        "value_relations": {
            "Tipo_ep": {
                "relation_table": "vw_tipo_ep",
                "relation_key": "cod",
                "relation_value": "descrizione",
                "order_by_value": False,
            },
        },
    },
    "elineari": {
        "role": "editing",
        "type": "vector",
        "layer_name": "Elementi lineari",
        "group": "Geologico Tecnica",
        "qlr_path": "elineari.qlr",
        "value_relations": {
            "Tipo_el": {
                "relation_table": "vw_tipo_el",
                "relation_key": "cod",
                "relation_value": "descrizione",
                "order_by_value": False,
            },
        },
    },
    "forme": {
        "role": "editing",
        "type": "vector",
        "layer_name": "Forme",
        "group": "Geologico Tecnica",
        "qlr_path": "forme.qlr",
        "value_relations": {
            "Tipo_f": {
                "relation_table": "vw_tipo_f",
                "relation_key": "cod",
                "relation_value": "descrizione",
                "order_by_value": False,
            },
        },
    },
    "instab_geotec": {
        "role": "editing",
        "type": "vector",
        "layer_name": "Instabilita' di versante",
        "group": "Geologico Tecnica",
        "qlr_path": "instab_geotec.qlr",
        "value_relations": {
            "Tipo_i": {
                "relation_table": "vw_cod_instab",
                "relation_key": "cod",
                "relation_value": "descrizione",
                "order_by_value": True,
                "filter_expression": '"cod" NOT IN (3001,3002,3050,3051,3052,3053,3054,3055,3056,3060,3061,3062,3069,3070,3080,3081,3082,3090,3091,3092)',
            },
        },
    },
    "geotec": {
        "role": "editing",
        "type": "vector",
        "layer_name": "Unita' geologico-tecniche",
        "group": "Geologico Tecnica",
        "qlr_path": "geotec.qlr",
        "value_relations": {
            "Tipo_gt": {
                "relation_table": "vw_tipo_gt",
                "relation_key": "cod",
                "relation_value": "descrizione",
                "order_by_value": False,
            },
            "Stato": {
                "relation_table": "vw_stato",
                "relation_key": "cod",
                "relation_value": "descrizione",
                "order_by_value": True,
                "allow_null": True,
                "filter_expression": "\"cod\" > (if( array_contains(array('RI','GW','GP','GM','GC','SW','SP','SM','SC','OL','OH','MH','ML','CL','CH','PT','LC'),current_value('Tipo_gt')), 0, 99))",
            },
            "Gen": {
                "relation_table": "vw_gen",
                "relation_key": "cod",
                "relation_value": "descrizione",
                "order_by_value": True,
                "allow_null": True,
                "filter_expression": "\"cod\" > (if( array_contains(array('RI','GW','GP','GM','GC','SW','SP','SM','SC','OL','OH','MH','ML','CL','CH','PT','LC'),current_value('Tipo_gt')), 0, 'zz'))",
            },
        },
    },
    "tabelle_accessorie": {
        "role": "editing",
        "type": "group",
        "layer_name": "Tabelle accessorie",
        "group": None,
        "qlr_path": "tabelle_accessorie.qlr",
    },
}

REMOVED_EDITING_LAYERS = [
    "isosub_l2",
    "instab_l2",
    "stab_l2",
    "isosub_l3",
    "instab_l3",
    "stab_l3",
    "indice",
]

DEFAULT_TABLE_LAYERS_NAMES = [
    "metadati",
    "vw_amb",
    "vw_attend_mis",
    "vw_cat_s",
    "vw_classe_ind_l",
    "vw_classe_ind_p",
    "vw_cod_instab",
    "vw_cod_stab",
    "vw_gen",
    "vw_mod_identcoord",
    "vw_modo_quota",
    "vw_param_l",
    "vw_param_p",
    "vw_qualita",
    "vw_stato",
    "vw_tipo_el",
    "vw_tipo_ep",
    "vw_tipo_f",
    "vw_tipo_gi",
    "vw_tipo_gt",
    "vw_tipo_hvsr",
    "vw_tipo_ind_l",
    "vw_tipo_ind_p",
]

DEFAULT_LAYOUT_GROUPS = {
    "Carta delle Indagini": "carta_delle_indagini.qlr",
    "Carta geologico-tecnica": "carta_geologico_tecnica.qlr",
    "Carta delle microzone omogenee in prospettiva sismica (MOPS)": "carta_mops.qlr",
    "Carta di microzonazione sismica (FA)": "carta_fa.qlr",
    "Carta di microzonazione sismica (FA 0.1-0.5 s)": "carta_fa_01_05.qlr",
    "Carta di microzonazione sismica (FA 0.4-0.8 s)": "carta_fa_04_08.qlr",
    "Carta di microzonazione sismica (FA 0.7-1.1 s)": "carta_fa_07_11.qlr",
    "Carta delle frequenze naturali dei terreni (f0)": "carta_frequenze_f0.qlr",
    "Carta delle frequenze naturali dei terreni (fr)": "carta_frequenze_fr.qlr",
}

DEFAULT_RELATIONS = {
    "siti_indagini_puntuali": {
        "parent": "sito_puntuale",
        "child": "indagini_puntuali",
        "parent_key": "id_spu",
        "child_key": "id_spu",
    },
    "indagini_hvsr_puntuali": {
        "parent": "indagini_puntuali",
        "child": "hvsr",
        "parent_key": "id_indpu",
        "child_key": "id_indpu",
    },
    "indagini_parametri_puntuali": {
        "parent": "indagini_puntuali",
        "child": "parametri_puntuali",
        "parent_key": "id_indpu",
        "child_key": "id_indpu",
    },
    "parametri_curve_puntuali": {
        "parent": "parametri_puntuali",
        "child": "curve",
        "parent_key": "id_parpu",
        "child_key": "id_parpu",
    },
    "siti_indagini_lineari": {
        "parent": "sito_lineare",
        "child": "indagini_lineari",
        "parent_key": "id_sln",
        "child_key": "id_sln",
    },
    "indagini_parametri_lineari": {
        "parent": "indagini_lineari",
        "child": "parametri_lineari",
        "parent_key": "id_indln",
        "child_key": "id_indln",
    },
}

PRINT_LAYOUT_MODELS = {
    "CdI carta delle indagini": "carta_delle_indagini.qpt",
    "CGT carta geologico tecnica": "carta_geologico_tecnica.qpt",
    "MOPS carta di microzonazione sismica liv1": "carta_delle_mops.qpt",
    "MS23 carta di microzonazione sismica liv2-3 FA": "carta_ms_fa.qpt",
    "MS23 carta di microzonazione sismica liv2-3 FA 01-05s": "carta_ms_fa_01_05.qpt",
    "MS23 carta di microzonazione sismica liv2-3 FA 04-08s": "carta_ms_fa_04_08.qpt",
    "MS23 carta di microzonazione sismica liv2-3 FA 07-11s": "carta_ms_fa_07_11.qpt",
    "Carta delle frequenze naturali dei terreni f0": "carta_frequenze_f0.qpt",
    "Carta delle frequenze naturali dei terreni fr": "carta_frequenze_fr.qpt",
}

NO_OVERLAPS_LAYER_GROUPS = [
    ["instab_l1", "stab_l1"],
    ["instab_l23", "stab_l23"],
]

# polygon tables whose features must not overlap each other (Std 4.2 p.94, p.100, p.110)
NO_SELF_OVERLAPS_TABLES = ("stab_l1", "instab_l1", "stab_l23", "instab_l23", "geotec")

STANDARD_SHAPEFILES_INT_FIELDS = {
    "elineari": ["ID_el", "Tipo_el"],
    "epuntuali": ["ID_ep", "Tipo_ep"],
    "forme": ["ID_f", "Tipo_f"],
    "geoidr": ["ID_gi"],
    "geotec": ["ID_gt", "Stato"],
    "instab_l1": ["ID_i", "Tipo_i"],
    "instab_l23": ["ID_i", "Tipo_i"],
    "stab_l1": ["ID_z", "Tipo_z"],
    "stab_l23": ["ID_z", "Tipo_z"],
    "isosub_l1": ["ID_isosub", "Quota"],
    "isosub_l23": ["ID_isosub", "Quota"],
}
